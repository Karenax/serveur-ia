"""Canonical proposal decisions and their follow-up projections."""
from contextlib import ExitStack
from datetime import datetime, timezone
from threading import Lock, RLock
import uuid
from typing import Literal

from anyio.from_thread import start_blocking_portal
from fastapi import HTTPException
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, sessionmaker

from ..models import AuditLog, KnowledgeItem, MemoryProjection, Proposal, ProvenanceLink, Source, SourceArtifact, ValidationDecision
from ..schemas import ProposalDecision
from .memory_factory import get_memory_adapter

canonical_validation_lock = RLock()
_projection_lock = Lock()
_projection_context = ExitStack()
_projection_portal = None


def record_audit(db, event_type, project_id, actor, payload):
    from backend.app.services.project_operator import current_operator
    operator = current_operator()
    payload = {**payload, 'operator_id': operator.id, 'operator_role': operator.role}
    db.add(AuditLog(event_type=event_type, project_id=project_id, actor=actor,
                    payload=payload, correlation_id=str(uuid.uuid4())))


def project_truth(db: Session, project_id: str, kind: str, subject: str, value: str,
                   actor: str, source_id: str | None, confidence: float | None,
                   operation: str = "propose_create", supersedes_id: str | None = None,
                   default_accept: bool = False) -> KnowledgeItem:
    from .projections import enqueue
    if kind == "project_attach":
        raise HTTPException(400, "Utiliser la validation du classement")
    if not value.strip():
        raise HTTPException(400, "Valeur vide")
    if source_id:
        source = db.get(Source, source_id)
        if not source or source.status != "resolved" or source.project_id != project_id:
            raise HTTPException(409, "La source doit être validée dans le même projet")
    previous = db.query(KnowledgeItem).filter_by(project_id=project_id, kind=kind,
                                                subject=subject, status="validated").all()
    same = next((i for i in previous if i.value == value), None)
    if previous and not same and not default_accept and operation != "propose_update" and not supersedes_id:
        raise HTTPException(409, detail={"message": "Valeur contradictoire : choisir la connaissance à remplacer",
                                         "knowledge_ids": [i.id for i in previous]})
    old = None
    if previous and not same and not default_accept:
        old = next((i for i in previous if i.id == supersedes_id), None) if supersedes_id else (previous[0] if len(previous) == 1 else None)
        if old is None:
            raise HTTPException(409, "Version à remplacer ambiguë ou absente")
        from sqlalchemy import update
        changed = db.execute(update(KnowledgeItem).where(KnowledgeItem.id == old.id,
                             KnowledgeItem.status == "validated", KnowledgeItem.version == old.version)
                             .values(status="superseded", valid_to=datetime.now(timezone.utc)))
        if changed.rowcount != 1:
            raise HTTPException(409, "La connaissance a changé : relire la version")
        for projection in db.query(MemoryProjection).filter_by(knowledge_item_id=old.id).all():
            projection.status = "obsolete"
    item = same or KnowledgeItem(project_id=project_id, kind=kind, subject=subject, value=value,
                         confidence=confidence, created_by=actor, validated_by=actor,
                         version=old.version + 1 if old else 1, supersedes_id=old.id if old else None,
                         validated_at=datetime.now(timezone.utc))
    db.add(item)
    db.flush()
    if source_id and not db.query(ProvenanceLink).filter_by(knowledge_item_id=item.id, source_id=source_id).first():
        import hashlib
        artifact = db.query(SourceArtifact).filter(SourceArtifact.source_id == source_id,
                    SourceArtifact.kind.in_(["body_text", "transcription", "ocr"])).first()
        text = artifact.content_text or "" if artifact else ""
        start = text.find(value)
        locator = {"artifact_id": artifact.id if artifact else None,
                   "mode": "exact" if start >= 0 else "context"}
        excerpt = value if start >= 0 else text
        if start >= 0:
            locator.update({"start": start, "end": start + len(value)})
        db.add(ProvenanceLink(knowledge_item_id=item.id, source_id=source_id,
                              locator=locator, excerpt_hash=hashlib.sha256(excerpt.encode()).hexdigest()))
    if not default_accept:
        enqueue(db, project_id, "truth", knowledge_id=item.id)
    record_audit(db, "knowledge.validated.v1", project_id, actor, {"knowledge_id": item.id})
    if not default_accept:
        record_audit(db, "memory.truth_queued.v1", project_id, "system", {"knowledge_id": item.id})
    return item

def decide(db: Session, proposal_id: str, decision: Literal["accept", "edit-and-accept"],
           body: ProposalDecision) -> dict:
    editing = decision == "edit-and-accept"
    with canonical_validation_lock:
        proposal = db.get(Proposal, proposal_id)
        if not proposal or proposal.status != "pending":
            raise HTTPException(404, "Proposition introuvable ou déjà traitée")
        if not proposal.project_id:
            detail = "Proposition sans projet" if editing else "Proposition sans projet : rattacher d'abord la source"
            raise HTTPException(400, detail)
        item = project_truth(db, proposal.project_id, proposal.kind,
                             (body.subject or proposal.subject) if editing else proposal.subject,
                             (body.value or proposal.value) if editing else proposal.value,
                             body.actor, proposal.source_id, proposal.confidence, proposal.operation, body.supersedes_id)
        proposal.status = "accepted"
        db.add(ValidationDecision(proposal_id=proposal.id, decision=decision, actor=body.actor,
                                  comment=body.comment, resulting_knowledge_id=item.id))
        result = {"knowledge_id": item.id, "status": "validated", "version": item.version}
        db.commit()

    # The canonical commit is durable before processing. The projection task
    # opens and closes its own session on its own thread, from the same DB.
    bind = db.get_bind()
    factory = sessionmaker(bind=bind.engine if isinstance(bind, Connection) else bind, autoflush=False)
    _run_projections(factory)
    return result


async def _project_pending(factory):
    from .projections import process

    with factory() as db:
        await process(db, get_memory_adapter(factory))


def _run_projections(factory):
    global _projection_portal
    with _projection_lock:
        if _projection_portal is None:
            _projection_portal = _projection_context.enter_context(start_blocking_portal(name="brain-projections"))
        task = _projection_portal.start_task_soon(_project_pending, factory)
    task.result()


def stop_projection_worker():
    global _projection_portal
    with _projection_lock:
        try:
            _projection_context.close()
        finally:
            _projection_portal = None
