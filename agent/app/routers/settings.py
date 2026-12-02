"""API paramétrage IA + dossier mails."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from typing import Literal
from sqlalchemy.orm import Session
from ..db import get_db
from ..schemas import MailSettings
from backend.app.services.project_operator import current_operator
from ..services import settings_service as svc
from ..services import ai_client as ai
from ..services.diagnostic_errors import diagnostic_message
from ..services.settings_ai import AISettings, probe_ai, update_ai
from ..services.settings_memory import MemorySettings, memory_engines, update_memory

router = APIRouter(prefix="/v1/settings", tags=["settings"])


@router.get('/memory/recovery')
def memory_recovery_status(db: Session = Depends(get_db)):
    from ..services.memory_recovery import snapshot
    return snapshot(db)


@router.post('/memory/recovery', status_code=202)
def memory_recovery_start(db: Session = Depends(get_db)):
    from ..services.memory_recovery import start
    return start(db)


@router.get("")
def get_settings(db: Session = Depends(get_db)):
    return svc.get_all(db)


@router.put("/ai")
def put_ai(body: AISettings, db: Session = Depends(get_db)):
    return update_ai(db, body)


@router.put("/mail")
def put_mail(body: MailSettings, db: Session = Depends(get_db)):
    return svc.update_mail(db, current_operator(), body)


@router.put("/memory")
def put_memory(body: MemorySettings, db: Session = Depends(get_db)):
    return update_memory(db, body)


@router.get("/memory/engines")
def engines(db: Session = Depends(get_db)):
    return memory_engines(db)


@router.post("/ai/test")
def test_ai(db: Session = Depends(get_db)):
    return probe_ai(db)


@router.get("/ai/routing")
def ai_routing_status(db: Session = Depends(get_db)):
    from ..services.ai_routing import status
    return status(svc.get_section(db, "ai"))


class OfflineDecision(BaseModel):
    outage_id: str = Field(min_length=1, max_length=64)
    decision: Literal['offline', 'wait']


@router.post('/ai/offline-decision')
def offline_decision(body: OfflineDecision, db: Session = Depends(get_db)):
    from ..services.ai_routing import decide_offline
    try:
        return decide_offline(svc.get_section(db, 'ai'), body.outage_id, body.decision)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None


@router.post("/ai/fallback/test")
def test_ai_fallback(db: Session = Depends(get_db)):
    from ..services.ai_routing import local_config
    try:
        cfg = local_config(svc.get_section(db, "ai"))
        if cfg is None:
            return {"ok": False, "reason": "Secours local désactivé"}
        return {**ai.check_connection(cfg), "model": cfg["model"], "base_url": cfg["base_url"]}
    except Exception as exc:
        message = diagnostic_message("Test du modèle de secours", exc,
                                     "Test du modèle de secours impossible. Vérifiez ses réglages et sa disponibilité.")
        return {"ok": False, "reason": message}


@router.post("/memory/test")
async def test_memory():
    from ..services.memory_probe import probe_memory

    return await probe_memory()


@router.get("/ai/models")
def list_models(db: Session = Depends(get_db)):
    cfg = svc.get_section(db, "ai")
    res = ai.check_connection(cfg)
    return res
