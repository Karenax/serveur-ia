"""Canonical project queries and creation shared by Brain and the ERP bridge."""
from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..models import KnowledgeItem, MemoryProjection, Project, Proposal, Source
from ..schemas import ProjectCreate
from .memory_factory import get_memory_adapter
from .project_access import filter_brain, filter_proposals


class ProposalList(BaseModel):
    status: str = "pending"
    offset: int = 0
    limit: int = 200



def create_project(db: Session, p: ProjectCreate):
    if db.query(Project).filter_by(code=p.code).first():
        raise HTTPException(409, "Code projet déjà utilisé")
    obj = Project(code=p.code, name=p.name, status=p.status,
                  customer_id=p.customer_id, aliases=p.aliases or [])
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return {"id": obj.id, "code": obj.code, "name": obj.name}


def list_projects(db: Session):
    return [{"id": p.id, "code": p.code, "name": p.name, "status": p.status,
             "aliases": p.aliases} for p in filter_brain(db.query(Project), Project.id).all()]


def pending(db: Session):
    rows = filter_brain(db.query(Source), Source.project_id).filter_by(status="resolution_pending").all()
    return [{"source_id": s.id, "type": s.source_type, "author": s.author,
             "metadata": s.source_metadata} for s in rows]


def list_proposals(db: Session, query: ProposalList):
    q = filter_proposals(db.query(Proposal))
    if query.status != "all":
        q = q.filter_by(status=query.status)
    return [{"id": x.id, "project_id": x.project_id, "source_id": x.source_id, "kind": x.kind,
             "subject": x.subject, "value": x.value, "confidence": x.confidence,
             "status": x.status, "reason": x.reason} for x in q.order_by(Proposal.created_at.desc()).offset(max(0, query.offset)).limit(min(max(1, query.limit), 1000))]


def knowledge_stats(db: Session):
    return {"pending_count": filter_brain(db.query(Source), Source.project_id).filter_by(status="resolution_pending").count(),
            "proposals_count": filter_proposals(db.query(Proposal)).filter(Proposal.status == "pending",
                                                         Proposal.kind != "project_attach").count()}


async def retry_memory(db: Session, project_id: str):
    if not db.get(Project, project_id):
        raise HTTPException(404, "Projet inconnu")
    from .projections import process
    return await process(db, get_memory_adapter(SessionLocal), project_id)


def mem_status(db: Session, pid: str):
    n_ev = db.query(MemoryProjection).filter_by(project_id=pid, purpose="evidence", status="indexed").count()
    n_tr = db.query(MemoryProjection).filter_by(project_id=pid, purpose="truth", status="indexed").count()
    health = get_memory_adapter(SessionLocal).health_snapshot()
    return {"project_id": pid, "evidence_projections": n_ev, "truth_projections": n_tr,
            "truth_items": db.query(KnowledgeItem).filter_by(project_id=pid, status='validated').count(),
            "health": {key: value for key, value in health.items() if key not in {"data_dir", "error"}},
            "failed": db.query(MemoryProjection).filter_by(project_id=pid, status="failed").count(),
            "obsolete": db.query(MemoryProjection).filter_by(project_id=pid, status="obsolete").count(),
            "pending": db.query(MemoryProjection).filter_by(project_id=pid, status="pending").count()}
