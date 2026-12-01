"""Routers projets / connaissance / résolution / propositions / mémoire."""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from ..db import get_db, SessionLocal
from ..models import Project, Proposal, ValidationDecision
from ..schemas import ProjectCreate, ResolutionConfirm, ProposalDecision, RecallQuery, ChatQuery
from ..services import brain_knowledge, brain_mail, brain_projects
from ..services.memory_factory import get_memory_adapter
from ..services.brain_conversation import answer, chat_inputs, prepare_chat

from ..services.proposal_validation import decide

projects_router = APIRouter(prefix="/v1/projects", tags=["projects"])
knowledge_router = APIRouter(prefix="/v1", tags=["knowledge"])
resolution_router = APIRouter(prefix="/v1/resolution", tags=["resolution"])
proposals_router = APIRouter(prefix="/v1/proposals", tags=["proposals"])
memory_router = APIRouter(prefix="/v1/projects", tags=["memory"])



# --- Projects ---
@projects_router.post("")
def create_project(p: ProjectCreate, db: Session = Depends(get_db)):
    return brain_projects.create_project(db, p)


@projects_router.get("")
def list_projects(db: Session = Depends(get_db)):
    return brain_projects.list_projects(db)


# --- Resolution ---
@resolution_router.get("/pending")
def pending(db: Session = Depends(get_db)):
    return brain_projects.pending(db)


@resolution_router.post("/{source_id}/confirm")
def confirm(source_id: str, body: ResolutionConfirm, db: Session = Depends(get_db)):
    return brain_mail.confirm_source(db, source_id, body)


# --- Proposals / validation ---
@proposals_router.get("")
def list_proposals(status: str = "pending", offset: int = 0, limit: int = 200, db: Session = Depends(get_db)):
    return brain_projects.list_proposals(db, brain_projects.ProposalList(status=status, offset=offset, limit=limit))


@proposals_router.post("/{pid}/accept")
def accept(pid: str, body: ProposalDecision, db: Session = Depends(get_db)):
    return decide(db, pid, "accept", body)


@proposals_router.post("/{pid}/reject")
def reject(pid: str, body: ProposalDecision, db: Session = Depends(get_db)):
    prop = db.query(Proposal).filter_by(id=pid).first()
    if not prop or prop.status != "pending":
        raise HTTPException(404, "Proposition introuvable ou déjà traitée")
    prop.status = "rejected"
    db.add(ValidationDecision(proposal_id=prop.id, decision="reject", actor=body.actor, comment=body.comment))
    db.commit()
    return {"status": "rejected"}


@proposals_router.post("/{pid}/edit-and-accept")
def edit_accept(pid: str, body: ProposalDecision, db: Session = Depends(get_db)):
    return decide(db, pid, "edit-and-accept", body)


# --- Knowledge read ---
@knowledge_router.post("/projects/{pid}/knowledge/{kid}/{action}")
def change_knowledge(pid: str, kid: str, action: str, body: ProposalDecision, db: Session = Depends(get_db)):
    from ..services.knowledge_defaults import change_status
    return change_status(db, pid, kid, action, body.actor, body.comment)


@knowledge_router.get("/stats")
def knowledge_stats(db: Session = Depends(get_db)):
    return brain_projects.knowledge_stats(db)


@knowledge_router.get("/projects/{pid}/knowledge")
def knowledge(pid: str, kind: str | None = None, offset: int = 0, limit: int = 200,
              status: str = "validated", db: Session = Depends(get_db)):
    query = brain_knowledge.KnowledgeList(kind=kind, offset=offset, limit=limit, status=status)
    return brain_knowledge.list_knowledge(db, pid, query)


@knowledge_router.get("/projects/{pid}/timeline")
def timeline(pid: str, db: Session = Depends(get_db)):
    return brain_knowledge.timeline(db, pid)


@knowledge_router.get("/projects/{pid}/open-actions")
def open_actions(pid: str, db: Session = Depends(get_db)):
    return brain_knowledge.validated_by_kind(db, pid, "action")


@knowledge_router.get("/projects/{pid}/risks")
def risks(pid: str, db: Session = Depends(get_db)):
    return brain_knowledge.validated_by_kind(db, pid, "risk")


@knowledge_router.get("/projects/{pid}/sources")
def project_sources(pid: str, db: Session = Depends(get_db)):
    return brain_knowledge.sources(db, pid)


# --- Memory ---
@memory_router.post("/{pid}/memory/recall")
async def recall(pid: str, body: RecallQuery, db: Session = Depends(get_db)):
    if not db.query(Project).filter_by(id=pid).first():
        raise HTTPException(404, "Projet inconnu")
    return {"results": await get_memory_adapter(SessionLocal).recall(pid, body.query, body.scopes)}


@memory_router.get("/{pid}/memory/status")
def mem_status(pid: str, db: Session = Depends(get_db)):
    return brain_projects.mem_status(db, pid)



@memory_router.post("/{pid}/memory/reindex")
async def reindex(pid: str, db: Session = Depends(get_db)):
    if not db.get(Project, pid):
        raise HTTPException(404, "Projet inconnu")
    result = await get_memory_adapter(SessionLocal).rebuild_project(pid)
    if result.get("status") != "rebuilt":
        raise HTTPException(503, result)
    return result


@memory_router.post("/{pid}/memory/retry")
async def retry_projections(pid: str, db: Session = Depends(get_db)):
    if not db.get(Project, pid):
        raise HTTPException(404, "Projet inconnu")
    from ..services.projections import process
    return await process(db, get_memory_adapter(SessionLocal), pid)


@memory_router.post("/chat")
async def chat(body: ChatQuery, db: Session = Depends(get_db)):
    return await answer(body, db)


@memory_router.post("/chat/stream")
async def chat_stream(body: ChatQuery, request: Request, db: Session = Depends(get_db)):
    from ..services.ai_stream import AssistantStreamingResponse, prepared_sse_events
    from ..services.chat_freshness import finalize
    inputs = chat_inputs(body, db)
    return AssistantStreamingResponse(
        prepared_sse_events(lambda: prepare_chat(body, db, inputs=inputs), request,
                            finalize_metadata=lambda metadata: finalize(db, metadata),
                            reasoning_effort="low", max_tokens=4096),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})
