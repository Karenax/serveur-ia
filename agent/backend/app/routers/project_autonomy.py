"""Scoped progress-note reads and explicit, revision-checked control."""
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import SessionLocal as Brain

from ..db import get_db
from ..models import Milestone, Project
from ..project_autonomy_models import ProjectAutonomyNote as Note, ProjectAutonomyState as State
from ..services import project_autonomy as autonomy
from ..services.project_operator import require_project_access

router = APIRouter(prefix="/api/v1/projects/{project_id}/autonomy", tags=["project-autonomy"])


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: Annotated[int, Field(strict=True, ge=0)]


class Policy(Command):
    mode: Literal["off", "observe", "propose"]


def _read_project(db, project_id):
    actor = require_project_access(project_id)
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(404, "Projet introuvable")
    return actor, project


def _visible_note(db, brain, scope, row, cache=None):
    """Filter even old note versions against the *current* project association."""
    from ..services.progress_evidence import load_proof

    cache = {} if cache is None else cache
    data = row.data
    sections, hidden = [], False
    for section in data["sections"]:
        items = []
        for fact in section["items"]:
            ref, quote = fact["proof"], fact["quote"]
            key = autonomy.inputs.digest([ref, quote])
            if key not in cache:
                proof = load_proof(db, brain, scope, {**ref, "quote": quote})
                cache[key] = None if proof is None else {
                    "source_id": proof["source_id"], "artifact_id": proof["artifact_id"],
                    "title": proof.get("label") or "Source du projet", "excerpt": quote,
                    "locator": proof.get("locator") or {},
                }
            visible = cache[key]
            if visible is None:
                hidden = True
                continue
            items.append({"id": fact["id"], "text": quote, "proofs": [visible]})
        if items:
            sections.append({"kind": section["kind"], "items": items})
    # Never report an older coverage total as evidence of current access.
    coverage = dict(data["coverage"])
    if hidden:
        visible = len({proof["artifact_id"] for section in sections for item in section["items"] for proof in item["proofs"]})
        coverage = {"processed": visible, "total": visible, "limited": True, "failed": 0}
    metrics = dict(data["metrics"])
    for key in ("current_milestone", "next_deadline"):
        milestone = metrics.get(key)
        if milestone and not db.scalar(select(Milestone.id).where(
                Milestone.project_id == row.project_id, Milestone.id == milestone["id"])):
            metrics[key] = None
            hidden = True
    return {"revision": row.revision, "created_at": autonomy.iso(row.created_at),
            "observation_at": autonomy.iso(row.observed_at), "coverage": coverage,
            "metrics": metrics, "sections": sections, "questions": data["questions"]}, hidden


@router.get("")
def describe(project_id: str, db: Session = Depends(get_db)):
    actor, project = _read_project(db, project_id)
    row = db.get(State, project_id)
    available = autonomy.available()
    enabled = bool(row and row.mode != "off")
    paused = bool(row and row.paused)
    note = None
    hidden = False
    if row and row.head:
        from ..services.progress_evidence import project_scope

        head = db.get(Note, (project_id, row.head))
        if head:
            scope = project_scope(db, project_id)
            with Brain() as brain:
                note, hidden = _visible_note(db, brain, scope, head)
    if not available or not enabled or project.status != "active":
        status = "disabled"
    elif paused:
        status = "paused"
    elif row.lease_until > autonomy.time.time():
        status = "running"
    else:
        status = row.status
    stale = bool(note and (hidden or row.observed_fingerprint != row.complete_fingerprint
                           or status == "failed"))
    reason = "Des preuves de ce bilan ne sont plus disponibles dans ce projet." if hidden else (
        autonomy.REASONS.get(row.reason) if row else None)
    if not available:
        reason = "Le suivi automatique est arrêté sur ce serveur."
    return {"status": status, "reason": reason, "available": available, "enabled": enabled,
            "paused": paused, "mode": row.mode if row else "off", "stale": stale,
            "observation_at": autonomy.iso(row.observed_at if row else None), "revision": row.revision if row else 0,
            "note": note, "review": {"date_candidates": None},
            "can_control": actor.role != "reader" and project.status == "active"}


@router.get("/history")
def history(project_id: str, limit: int = Query(10, ge=1, le=20), db: Session = Depends(get_db)):
    from ..services.progress_evidence import project_scope

    _read_project(db, project_id)
    scope = project_scope(db, project_id)
    rows = db.scalars(select(Note).where(Note.project_id == project_id).order_by(Note.revision.desc()).limit(limit))
    cache = {}
    with Brain() as brain:
        items = [_visible_note(db, brain, scope, row, cache)[0] for row in rows]
    return {"items": items}


@router.post("/policy")
def policy(project_id: str, command: Policy, db: Session = Depends(get_db)):
    autonomy.control(db, project_id, "policy", command.revision, command.mode)
    return describe(project_id, db)


@router.post("/pause")
def pause(project_id: str, command: Command, db: Session = Depends(get_db)):
    autonomy.control(db, project_id, "pause", command.revision)
    return describe(project_id, db)


@router.post("/resume")
def resume(project_id: str, command: Command, db: Session = Depends(get_db)):
    autonomy.control(db, project_id, "resume", command.revision)
    return describe(project_id, db)


@router.post("/refresh")
def refresh(project_id: str, command: Command, db: Session = Depends(get_db)):
    autonomy.control(db, project_id, "refresh", command.revision)
    return describe(project_id, db)
