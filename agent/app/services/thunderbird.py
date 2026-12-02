"""Liaison locale authentifiée et commandes durables Thunderbird."""
import os
import secrets
from datetime import datetime, timezone

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.services.project_operator import current_operator

from ..db import SessionLocal
from ..models import AppSetting, ThunderbirdJob
from .secrets_store import protect, reveal

PRESENCE_GRACE_SECONDS = 180


def presence_connected(last_seen):
    try:
        seen = datetime.fromisoformat(last_seen)
        age = (datetime.now(timezone.utc) - seen.replace(tzinfo=seen.tzinfo or timezone.utc)).total_seconds()
        return 0 <= age < PRESENCE_GRACE_SECONDS
    except (TypeError, ValueError):
        return False


def pairing_token(create=False):
    configured = os.environ.get("PB_THUNDERBIRD_TOKEN")
    if configured:
        return configured
    with SessionLocal() as db:
        row = db.get(AppSetting, "thunderbird_pairing")
        if row:
            return reveal(row.value["token"])
        if create:
            token = secrets.token_urlsafe(32)
            db.add(AppSetting(key="thunderbird_pairing", value={"token": protect(token)}))
            db.commit()
            return token
    return ""


def heartbeat(db, payload):
    row = db.get(AppSetting, "thunderbird_status")
    value = {**payload, "last_seen": datetime.now(timezone.utc).isoformat()}
    if row:
        row.value = value
    else:
        db.add(AppSetting(key="thunderbird_status", value=value))
    db.commit()
    return {"status": "ok", "mail_config": mail_control(db)}


def mail_control(db):
    from .settings_service import get_section
    cfg = get_section(db, "mail")
    return {"source": cfg.get("source", "thunderbird"),
            "auto_scan": cfg.get("auto_scan", True),
            "folder_ids": cfg.get("thunderbird_folder_ids"),
            "interval_minutes": cfg.get("scan_interval_minutes", 5)}


def status(db: Session) -> dict:
    row = db.get(AppSetting, "thunderbird_status")
    value = row.value if row else {}
    seen = value.get("last_seen")
    connected = presence_connected(seen)
    if current_operator().id == 'kiara-thunderbird-reply':
        return {'connected': connected, 'reply_only': True, 'accounts': [
            {'id': account['id'], 'identities': account.get('identities', [])}
            for account in value.get('accounts', []) if isinstance(account, dict) and 'id' in account]}
    jobs = db.query(ThunderbirdJob).order_by(ThunderbirdJob.created_at.desc()).limit(20).all()
    return {**value, "connected": connected,
            "mail_config": mail_control(db),
            "jobs": [{"id": j.id, "kind": j.kind, "status": j.status, "result": j.result} for j in jobs]}


class SyncRequest(BaseModel):
    folder_ids: list[str] = Field(default_factory=list, max_length=1000)


def queue_sync(db: Session, body: SyncRequest) -> dict:
    from ..services.settings_service import get_section, save_section
    if get_section(db, "mail").get("source") != "thunderbird":
        raise HTTPException(409, "Choisissez Thunderbird comme source dans Réglages → Mails")
    if not body.folder_ids:
        raise HTTPException(400, "Sélectionnez au moins un dossier Thunderbird")
    save_section(db, "mail", {"thunderbird_folder_ids": list(dict.fromkeys(body.folder_ids))})
    existing = db.query(ThunderbirdJob).filter_by(kind="sync", status="queued").first()
    if existing:
        existing.payload = body.model_dump()
        db.commit()
        return {"job_id": existing.id, "status": existing.status}
    job = ThunderbirdJob(kind="sync", payload=body.model_dump())
    db.add(job)
    db.commit()
    return {"job_id": job.id, "status": job.status}
