"""Evidence review and durable scanning for the project's milestone table."""
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Milestone, MilestoneCandidate, MilestoneChange, MilestoneScanJob, NetworkLink, Project
from ..schemas import DomainInput
from ..services import milestones, milestone_scan, milestone_proposals
from ..services.planning_revision import revision
from ..services.progress_evidence import project_scope
from ..services.project_operator import require_project_access

router = APIRouter(prefix="/api/v1/projects/{project_id}/milestones", tags=["milestones"])


def require_project(db, project_id):
    require_project_access(project_id)
    if not db.get(Project, project_id):
        raise HTTPException(404, "Projet introuvable")


def _legacy_evidence_visible(db, brain, project_id, evidence):
    if (evidence or {}).get("kind") not in {"brain", "attachment"}:
        return True
    from app.models import Source, SourceArtifact
    source_id = evidence.get("source_id")
    source = brain.get(Source, source_id) if source_id else None
    if not milestones.legacy_brain_source_visible(db, source, project_id):
        return False
    if evidence["kind"] == "brain":
        artifact_id = evidence.get("artifact_id")
        artifact = brain.get(SourceArtifact, artifact_id) if artifact_id else None
        return bool(artifact and artifact.source_id == source_id
                    and milestones.legacy_artifact_visible(artifact, project_id)
                    and milestone_scan.digest(artifact.content_text or "") == evidence.get("hash"))
    return True


@router.get("/review")
def review(project_id: str, db: Session = Depends(get_db)):
    from app.db import SessionLocal as BrainSession
    scope = project_scope(db, project_id)
    kind = MilestoneCandidate.evidence["kind"].as_string()
    rows = db.query(MilestoneCandidate).filter_by(project_id=project_id, status="pending").filter(
        or_(kind.is_(None), kind != milestone_proposals.PROOF_KIND)).order_by(
        MilestoneCandidate.created_at.desc(), MilestoneCandidate.id).all()
    with BrainSession() as brain:
        candidates = milestone_proposals.review_progress_candidates(db, brain, scope)
        for row in rows:
            if row.date_type not in milestones.DATE_FIELDS or not _legacy_evidence_visible(db, brain, project_id, row.evidence):
                continue
            target = milestones.matching(db, project_id, row.title)
            current = (getattr(target, row.date_type) or "") if target else ""
            candidates.append({"id": row.id, "title": row.title, "date_type": row.date_type, "date": row.value,
                               "quote": row.quote, "evidence": row.evidence, "confidence": row.confidence,
                               "current_value": current, "conflict": bool(current and current != row.value),
                               "milestone_id": target.id if target else None})
    latest = db.query(MilestoneScanJob).filter_by(project_id=project_id).order_by(MilestoneScanJob.created_at.desc()).first()
    return {"planning_revision": revision(db, project_id), "candidates": candidates[:300],
            "approvals": milestone_scan.pending_approvals(db, project_id), "pending_total": len(candidates),
            "job": milestone_scan.describe(latest) if latest else None}


@router.post("/scan", status_code=202)
def scan(project_id: str, db: Session = Depends(get_db)):
    require_project(db, project_id)
    return milestone_scan.enqueue(db, project_id)


class WorkstationInventory(DomainInput):
    generation: str = Field(pattern=r'^[a-f0-9]{64}$')
    hashes: list[Annotated[str, Field(pattern=r'^[a-f0-9]{64}$')]] = Field(max_length=500)
    skipped: int = Field(default=0, ge=0, le=5000)


@router.get('/workstation')
def waiting_workstation(project_id: str, db: Session = Depends(get_db)):
    require_project(db, project_id)
    _, generation = milestone_scan.workstation_job(db, project_id)
    return {'generation': generation}


@router.post('/workstation/enroll')
def enroll_workstation(project_id: str, db: Session = Depends(get_db)):
    require_project_access(project_id, write=True)
    require_project(db, project_id)
    with milestone_scan._lock:
        if not db.query(NetworkLink).filter_by(project_id=project_id, code='analyse_sur_poste').first():
            db.add(NetworkLink(project_id=project_id, code='analyse_sur_poste', libelle='Analyse depuis un poste Windows',
                               chemin=None, ordre=1000))
            db.commit()
            milestone_scan.enqueue(db, project_id)
    return {'enrolled': True}


@router.post('/workstation/inventory')
def workstation_inventory(project_id: str, payload: WorkstationInventory, db: Session = Depends(get_db)):
    require_project_access(project_id, write=True)
    milestone_scan.require_workstation_job(db, project_id, payload.generation)
    return {'missing': milestone_scan.missing_documents(db, project_id, payload.hashes)}


@router.post('/workstation/{generation}/upload')
def workstation_upload(project_id: str, generation: str, file: UploadFile = File(), db: Session = Depends(get_db)):
    from .cdc import store_uploaded_source

    require_project_access(project_id, write=True)
    with milestone_scan._lock:
        milestone_scan.require_workstation_job(db, project_id, generation)
        return store_uploaded_source(project_id, file, db, content_type=milestone_scan.WORKSTATION_DOCUMENT_TYPE,
                                     limit=milestone_scan.MAX_FILE_BYTES)


@router.post('/workstation/complete')
def workstation_complete(project_id: str, payload: WorkstationInventory, db: Session = Depends(get_db)):
    require_project_access(project_id, write=True)
    with milestone_scan._lock:
        return milestone_scan.resume_from_workstation(db, project_id, payload.generation, payload.hashes, payload.skipped)


class LongerResponseDecision(DomainInput):
    revision: str = Field(pattern=r"^[0-9a-f]{64}$")
    approve: bool


@router.post("/passages/{input_id}/longer-response")
def longer_response(project_id: str, input_id: str, payload: LongerResponseDecision, db: Session = Depends(get_db)):
    require_project_access(project_id, write=True)
    milestone_scan.decide_longer(db, project_id, input_id, payload.revision, payload.approve)
    return {"status": "approved" if payload.approve else "declined"}


class Decision(DomainInput):
    decision: str = Field(pattern="^(accept|reject)$")
    expected_value: str | None = Field(default=None, max_length=32)
    milestone_id: str | None = Field(default=None, max_length=36)
    expected_revision: int | None = Field(default=None, ge=0, strict=True)
    expected_group: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


@router.post("/candidates/{candidate_id}/decision")
def decide(project_id: str, candidate_id: str, payload: Decision, db: Session = Depends(get_db)):
    require_project_access(project_id, write=True)
    candidate = db.query(MilestoneCandidate).filter_by(id=candidate_id, project_id=project_id).first()
    if not candidate:
        raise HTTPException(404, "Proposition introuvable")
    if milestone_proposals.is_progress_candidate(candidate):
        from app.db import SessionLocal as BrainSession
        with BrainSession() as brain:
            result = milestone_proposals.decide_progress_candidate(
                db, brain, candidate, decision=payload.decision, expected_revision=payload.expected_revision,
                expected_group=payload.expected_group, expected_value=payload.expected_value,
                milestone_id=payload.milestone_id)
            db.commit()
        return result

    # Legacy clients retain the old format but cannot revive a processed row.
    changed = db.query(MilestoneCandidate).filter_by(id=candidate_id, project_id=project_id, status="pending").update(
        {"status": "pending"}, synchronize_session=False)
    if changed != 1:
        raise HTTPException(409, "Proposition déjà traitée")
    db.refresh(candidate)
    from app.db import SessionLocal as BrainSession
    with BrainSession() as brain:
        if not _legacy_evidence_visible(db, brain, project_id, candidate.evidence):
            raise HTTPException(409, "La source ne relève plus de ce projet")
    if payload.decision == "reject":
        candidate.status = "rejected"
        result = {"status": "rejected"}
    else:
        result = milestones.accept_candidate(db, candidate, payload.expected_value or "", payload.milestone_id,
                                             expected_revision=payload.expected_revision)
    db.commit()
    return result


@router.get("/{milestone_id}/history")
def history(project_id: str, milestone_id: str, db: Session = Depends(get_db)):
    from app.db import SessionLocal as BrainSession
    from app.db_support import utc_iso
    scope = project_scope(db, project_id)
    target = db.query(Milestone).filter_by(id=milestone_id, project_id=project_id).first()
    if not target:
        raise HTTPException(404, "Jalon introuvable")
    rows = db.query(MilestoneChange).filter_by(milestone_id=milestone_id, project_id=project_id).order_by(
        MilestoneChange.created_at.desc(), MilestoneChange.id.desc()).limit(200).all()
    result = []
    with BrainSession() as brain:
        for row in rows:
            evidence = milestone_proposals.progress_history_evidence(db, brain, scope, row)
            if evidence is None:
                evidence = (row.evidence if _legacy_evidence_visible(db, brain, project_id, row.evidence)
                            else {"kind": "unavailable", "label": "Source remplacée ou indisponible"})
            result.append({"id": row.id, "field": row.field, "previous": row.previous, "value": row.value,
                           "evidence": evidence, "created_at": utc_iso(row.created_at),
                           "can_undo": scope.active and scope.operator.role != "reader"
                           and milestone_proposals.can_undo_change(db, target, row)})
    return result


class UndoDate(DomainInput):
    expected_revision: int = Field(ge=0, strict=True)


@router.post("/{milestone_id}/history/{change_id}/undo")
def undo(project_id: str, milestone_id: str, change_id: str, payload: UndoDate, db: Session = Depends(get_db)):
    result = milestone_proposals.undo_progress_change(
        db, project_id, milestone_id, change_id, expected_revision=payload.expected_revision)
    db.commit()
    return result
