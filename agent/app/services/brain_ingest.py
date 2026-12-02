"""État et déclenchement de l'ingestion de courrier Brain."""
from pathlib import Path

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..db import SessionLocal
from . import thunderbird
from .mail_ingest import DEFAULT_WATCH_DIR, mail_scan_directory, scan_folder
from .memory_factory import get_memory_adapter
from .settings_service import get_section


class ScanRequest(BaseModel):
    folder: str | None = None
    candidate_project_id: str | None = None
    limit: int = Field(default=500, ge=1, le=1000)


def default_folder(db: Session) -> dict:
    config = get_section(db, "mail")
    folder = config.get("folder") or DEFAULT_WATCH_DIR
    auto = config.get("auto_scan", True)
    ai_cfg = get_section(db, "ai")
    p = Path(folder)
    n = len(list(p.glob("*.eml"))) if p.exists() else 0
    return {"folder": folder, "exists": p.exists(), "eml_count": n, "auto_scan": auto,
            "ai": {"provider": ai_cfg.get("provider"), "model": ai_cfg.get("model"),
                   "enabled": ai_cfg.get("enabled")}}


def scan(db: Session, req: ScanRequest) -> dict:
    config = get_section(db, "mail")
    if not req.folder and config.get("source") == "thunderbird":
        folders = config.get("thunderbird_folder_ids")
        if folders is None:
            folders = (thunderbird.status(db).get("sync") or {}).get("folder_ids", [])
        result = thunderbird.queue_sync(db, thunderbird.SyncRequest(folder_ids=folders))
        return {**result, "source": "thunderbird", "scanned": 0, "imported": 0, "duplicates": 0}
    allowed = config.get("folder") or DEFAULT_WATCH_DIR
    try:
        folder = mail_scan_directory(req.folder or allowed, allowed)
    except PermissionError as exc:
        raise HTTPException(403, "Le dossier est hors de l’emplacement EML configuré") from exc
    except ValueError as exc:
        raise HTTPException(400, "Un chemin de dossier EML absolu est requis") from exc
    except (OSError, RuntimeError) as exc:
        raise HTTPException(400, "Impossible d’accéder au dossier EML") from exc
    stats = scan_folder(folder, SessionLocal, get_memory_adapter(SessionLocal), req.candidate_project_id, req.limit)
    return stats


def auto_status(db: Session) -> dict:
    """État du scan automatique périodique (nouveaux mails uniquement)."""
    from .auto_scan import AUTO_SCAN_STATE

    mail_cfg = get_section(db, "mail")
    return {**AUTO_SCAN_STATE,
            "source": mail_cfg.get("source", "thunderbird"),
            "enabled": mail_cfg.get("auto_scan", True),
            "interval_minutes": mail_cfg.get("scan_interval_minutes", 5),
            "folder": mail_cfg.get("folder") or DEFAULT_WATCH_DIR}
