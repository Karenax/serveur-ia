"""Brain mail triage HTTP entry points."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..db import get_db
from ..services import brain_mail
from ..services.brain_mail import TriageAssign, TriageDecision

router = APIRouter(prefix="/v1/triage", tags=["triage"])


@router.post("/run")
def run_triage(limit: int = 50, offset: int = 0, force: bool = False, db: Session = Depends(get_db)):
    return brain_mail.run_triage(db, brain_mail.TriageRun(limit=limit, offset=offset, force=force))


@router.get("/queue")
def triage_queue(offset: int = 0, limit: int = 200, db: Session = Depends(get_db)):
    return brain_mail.triage_queue(db, brain_mail.TriageQueue(offset=offset, limit=limit))


@router.get("/learning")
def triage_learning(db: Session = Depends(get_db)):
    return brain_mail.triage_learning(db)


@router.get("/stats")
def triage_stats(db: Session = Depends(get_db)):
    return brain_mail.triage_stats(db)


@router.post("/{proposal_id}/accept")
def triage_accept(proposal_id: str, body: TriageDecision, db: Session = Depends(get_db)):
    return brain_mail.validate_triage(db, proposal_id, None, body.actor, body.comment)


@router.post("/{proposal_id}/reject")
def triage_reject(proposal_id: str, db: Session = Depends(get_db)):
    return brain_mail.triage_reject(db, proposal_id)


@router.post("/{proposal_id}/assign")
def triage_assign(proposal_id: str, body: TriageAssign, db: Session = Depends(get_db)):
    return brain_mail.validate_triage(db, proposal_id, body.project_id, body.actor, body.comment)
