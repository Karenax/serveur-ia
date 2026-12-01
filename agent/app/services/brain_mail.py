"""Mail decisions and queries shared by Brain and the ERP bridge."""
from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..models import Project, Proposal, Source, ValidationDecision
from ..schemas import ResolutionConfirm
from .mail_discard_learning import build_discard_context
from .memory_factory import get_memory_adapter
from .resolution import proposal_details
from .triage import ensure_divers_project, pending_triage_query, resolve_source, triage_pending


class SourceList(BaseModel):
    status: str = "all"
    offset: int = 0
    limit: int = 100
    source_type: str | None = None
    project_id: str | None = None


class TriageQueue(BaseModel):
    offset: int = 0
    limit: int = 200


class TriageRun(BaseModel):
    limit: int = 50
    offset: int = 0
    force: bool = False


class TriageDecision(BaseModel):
    actor: str = "validator"
    comment: str | None = None


class TriageAssign(BaseModel):
    project_id: str = Field(min_length=1, max_length=36)
    actor: str = "validator"
    comment: str | None = None


def _ai_cfg(db: Session) -> dict:
    from .settings_service import get_section
    try:
        return get_section(db, "ai") or {}
    except Exception:
        return {}


def run_triage(db: Session, query: TriageRun):
    """Classe jusqu'à `limit` mails en attente (idempotent).

    `force=False` : nouveaux mails uniquement (déjà analysés ignorés).
    `force=True` : ré-analyse tout, anciennes propositions soldées."""
    from .workspace_jobs import active_job
    from .triage import TRIAGE_LOCK
    if active_job(db):
        raise HTTPException(409, "Une analyse durable des mails est déjà en attente ou en cours")
    with TRIAGE_LOCK:
        if active_job(db):
            raise HTTPException(409, "Une analyse durable des mails est déjà en attente ou en cours")
        return triage_pending(db, get_memory_adapter(SessionLocal), _ai_cfg(db),
                              limit=query.limit, offset=query.offset, force=query.force)


def triage_queue(db: Session, query: TriageQueue):
    """File de validation : une entrée par mail à classer."""
    props = (db.query(Proposal)
             .filter_by(kind="project_attach", status="pending")
             .order_by(Proposal.created_at.asc()).offset(max(0, query.offset)).limit(min(max(1, query.limit), 1000)).all())
    out = []
    discard_context = build_discard_context(db)
    for p in props:
        s = db.query(Source).filter_by(id=p.source_id).first() if p.source_id else None
        if not s:
            continue
        target = db.query(Project).filter_by(id=p.project_id).first() if p.project_id else None
        meta = s.source_metadata or {}
        arts = s.artifacts or []
        excerpt = next(((a.content_text or "")[:400] for a in arts
                        if a.kind == "body_text" and a.content_text), "")
        out.append({
            "proposal_id": p.id,
            "source_id": s.id,
            "sender": s.author or "",
            "subject": meta.get("subject", ""),
            "received_at": s.received_at.isoformat() if s.received_at else None,
            "excerpt": excerpt,
            "target_project_id": target.id if target else None,
            "target_code": target.code if target else None,
            "target_name": target.name if target else None,
            "confidence": p.confidence,
            "reason": p.reason or "",
            "discard_suggestion": discard_context.estimate(s),
            **proposal_details(p.value, p.project_id),
        })
    return out


def triage_learning(db: Session):
    """Critères appris des classements validés, sans modifier les données."""
    from .mail_learning import build_learning_context
    from .triage import _real_projects
    projects = _real_projects(db)
    context = build_learning_context(db, projects)
    return {"validated_mails": sum(context.samples.values()),
            "projects": [{"project_id": p.id, "code": p.code, **context.describe(p.id)} for p in projects]}


def triage_stats(db: Session):
    divers = ensure_divers_project(db)
    pending = pending_triage_query(db, force=True).count()
    new_sources = pending_triage_query(db).count()
    queued = db.query(Proposal).filter_by(kind="project_attach", status="pending").count()
    divers_count = db.query(Source).filter_by(project_id=divers.id).count()
    return {"pending_sources": pending, "new_sources": new_sources, "queued": queued,
            "divers_project_id": divers.id, "divers_count": divers_count}


def validate_triage(db: Session, proposal_id: str, project_id: str | None,
              actor: str, comment: str | None) -> dict:
    from .project_access import brain_ids, require_brain, require_mail_proposal
    from backend.app.services.project_operator import current_operator
    scope = brain_ids()
    if scope is not None:
        # Take the SQLite write lock before checking the proposal and its source.
        db.query(Proposal).filter_by(id=proposal_id, kind='project_attach', status='pending').update(
            {Proposal.status: Proposal.status}, synchronize_session=False)
        require_mail_proposal(db, proposal_id, scope)
        actor = current_operator().id
    prop = db.query(Proposal).filter_by(id=proposal_id).first()
    if not prop or prop.status != "pending" or prop.kind != "project_attach":
        raise HTTPException(404, "Proposition de classement introuvable ou déjà traitée")
    target_id = project_id or prop.project_id
    if scope is not None:
        require_brain(target_id)
    target = db.query(Project).filter_by(id=target_id).first()
    if not target:
        raise HTTPException(404, "Projet cible introuvable")
    source = db.query(Source).filter_by(id=prop.source_id).first()
    if not source:
        raise HTTPException(404, "Source introuvable")
    # Commit the human decision before inference/indexing; those run durably later.
    deferred = source.source_type == "email"
    res = resolve_source(db, None if deferred else get_memory_adapter(SessionLocal), source, target,
                         _ai_cfg(db), actor, defer_enrichment=deferred)
    prop.status = "accepted"
    suggested = db.query(Project).filter_by(id=prop.project_id).first()
    note = (comment or "") + (f" [suggestion IA : {suggested.code}]"
                              if suggested and suggested.id != target.id else "")
    db.add(ValidationDecision(proposal_id=prop.id, decision="accept", actor=actor,
                              comment=note.strip() or None,
                              resulting_knowledge_id=None))
    db.commit()
    return {**res, "proposal_id": prop.id, "validated_to": target.code}


def triage_reject(db: Session, proposal_id: str):
    from backend.app.services.project_operator import current_operator
    from .project_access import brain_ids, require_mail_proposal

    # Serialize with analysis and validation before checking the current scope.
    db.query(Proposal).filter_by(id=proposal_id, kind="project_attach", status="pending").update(
        {Proposal.status: Proposal.status}, synchronize_session=False)
    scope = brain_ids()
    require_mail_proposal(db, proposal_id, scope)
    proposal = db.get(Proposal, proposal_id)
    source = db.get(Source, proposal.source_id)
    pending = db.query(Proposal).filter_by(
        source_id=source.id, kind="project_attach", status="pending").all()
    if scope is not None and any(item.project_id not in scope for item in pending):
        raise HTTPException(404, "Proposition de classement introuvable ou déjà traitée")

    actor = current_operator().id
    source.status = "rejected"
    for item in pending:
        item.status = "rejected"
        db.add(ValidationDecision(proposal_id=item.id, decision="reject", actor=actor,
                                  comment="Mail exclu du classement"))
    db.commit()
    return {"source_id": source.id, "status": "rejected"}


def list_sources(db: Session, filters: SourceList):
    from .project_access import filter_brain, require_brain
    if filters.project_id:
        require_brain(filters.project_id)
    query = filter_brain(db.query(Source), Source.project_id).filter(Source.status != "discarded")
    if filters.status != "all":
        query = query.filter_by(status=filters.status)
    if filters.source_type:
        query = query.filter_by(source_type=filters.source_type)
    if filters.project_id:
        query = query.filter_by(project_id=filters.project_id)
    rows = query.order_by(Source.received_at.desc()).offset(max(0, filters.offset)).limit(min(max(1, filters.limit), 1000)).all()
    return [{"source_id": s.id, "type": s.source_type, "status": s.status,
             "received_at": s.received_at.isoformat() if s.received_at else None,
             "excerpt": next(((a.content_text or "")[:300] for a in s.artifacts
                              if a.kind == "body_text" and a.content_text), ""),
             "project_id": s.project_id, "author": s.author, "metadata": s.source_metadata}
            for s in rows]


def confirm_source(db: Session, source_id: str, body: ResolutionConfirm):
    from .settings_service import get_section
    s = db.query(Source).filter_by(id=source_id).first()
    if not s:
        raise HTTPException(404, "Source inconnue")
    p = db.query(Project).filter_by(id=body.project_id).first()
    if not p:
        raise HTTPException(404, "Projet inconnu")
    # rattachement + indexation evidence + extraction (chemin partagé avec le tri)
    deferred = body.defer_enrichment and s.source_type == "email"
    return resolve_source(db, None if deferred else get_memory_adapter(SessionLocal), s, p,
                          get_section(db, "ai"), "validator", defer_enrichment=deferred,
                          pending_only=body.pending_only)


def discard_source(db: Session, source_id: str):
    from .mail_discard import discard_mail
    return discard_mail(db, get_memory_adapter(SessionLocal), source_id)
