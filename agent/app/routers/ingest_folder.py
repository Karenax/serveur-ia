"""Router scan dossier mails."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from ..db import get_db, SessionLocal
from ..services import brain_ingest
from ..services.brain_ingest import ScanRequest
from ..services.memory_factory import get_memory_adapter

router = APIRouter(prefix="/v1/ingest", tags=["ingest"])


@router.get("/default-folder")
def default_folder(db: Session = Depends(get_db)):
    return brain_ingest.default_folder(db)


@router.post("/scan")
def scan(req: ScanRequest, db: Session = Depends(get_db)):
    return brain_ingest.scan(db, req)


@router.get("/auto-status")
def auto_status(db: Session = Depends(get_db)):
    return brain_ingest.auto_status(db)


@router.post("/reanalyze-pending")
def reanalyze_pending(limit: int = 20, db: Session = Depends(get_db)):
    """Relance l'IA sur les sources pending (sans réimporter les fichiers)."""
    from ..services.settings_service import get_section
    from ..services.triage import triage_pending
    from ..services.workspace_jobs import active_job
    from ..services.triage import TRIAGE_LOCK
    from fastapi import HTTPException
    if active_job(db):
        raise HTTPException(409, "Une analyse durable des mails est déjà en attente ou en cours")
    with TRIAGE_LOCK:
        if active_job(db):
            raise HTTPException(409, "Une analyse durable des mails est déjà en attente ou en cours")
        return triage_pending(db, get_memory_adapter(SessionLocal), get_section(db, "ai"), limit=limit)
