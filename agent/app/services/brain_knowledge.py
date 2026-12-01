"""Project knowledge views shared by Brain and the ERP bridge."""
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..models import KnowledgeItem, ProvenanceLink, Source
from .knowledge_context import source_citation


class KnowledgeList(BaseModel):
    kind: str | None = None
    offset: int = 0
    limit: int = 200
    status: str = "validated"


def list_knowledge(db: Session, project_id: str, filters: KnowledgeList):
    query = db.query(KnowledgeItem).filter_by(project_id=project_id)
    if filters.status != "all":
        query = query.filter_by(status=filters.status)
    if filters.kind:
        query = query.filter_by(kind=filters.kind)
    rows = (query.order_by(KnowledgeItem.created_at.desc()).offset(max(0, filters.offset))
            .limit(min(max(1, filters.limit), 1000)).all())
    evidence = {row.id: [] for row in rows}
    if rows:
        for link in db.query(ProvenanceLink).filter(ProvenanceLink.knowledge_item_id.in_(evidence)).all():
            citation = source_citation(db, link.source_id, project_id, link.locator)
            if citation:
                evidence[link.knowledge_item_id].append(citation)
    return [{"id": row.id, "kind": row.kind, "subject": row.subject, "value": row.value,
             "status": row.status, "validated_at": row.validated_at.isoformat() if row.validated_at else None,
             "validation_mode": "default" if row.validated_by == "auto-default" else "human",
             "version": row.version, "citations": evidence[row.id]} for row in rows]


def timeline(db: Session, project_id: str):
    items = (db.query(KnowledgeItem).filter_by(project_id=project_id)
             .order_by(KnowledgeItem.created_at.desc()).limit(100).all())
    sources = (db.query(Source).filter_by(project_id=project_id)
               .order_by(Source.received_at.desc()).limit(100).all())
    return {"knowledge": [{"id": row.id, "kind": row.kind, "subject": row.subject} for row in items],
            "sources": [{"id": row.id, "type": row.source_type} for row in sources]}


def validated_by_kind(db: Session, project_id: str, kind: str):
    rows = db.query(KnowledgeItem).filter_by(project_id=project_id, kind=kind, status="validated").all()
    return [{"id": row.id, "subject": row.subject, "value": row.value} for row in rows]


def sources(db: Session, project_id: str):
    rows = db.query(Source).filter_by(project_id=project_id).all()
    return [{"id": row.id, "type": row.source_type, "status": row.status} for row in rows]
