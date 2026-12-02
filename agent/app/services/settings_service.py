"""Settings persistés (IA + dossier mails)."""
import os
from sqlalchemy.orm import Session

from backend.app.services.project_operator import Operator, operator_context
from .secrets_store import protect, reveal
from ..models import AppSetting
from ..schemas import MailSettings
from ..config import settings
from .ai_client import DEFAULTS as AI_DEFAULTS
from .ai_endpoints import DEFAULT_EMBEDDING_ENDPOINT, allowed_endpoint
from .mail_ingest import DEFAULT_WATCH_DIR

MEETING_PREFERENCES_PREFIX = 'meet:'

DEFAULTS = {
    "ai": {**AI_DEFAULTS},
    "mail": {"source": "thunderbird", "thunderbird_folder_ids": None,
             "folder": DEFAULT_WATCH_DIR, "auto_scan": True,
             "scan_interval_minutes": 5, "auto_classification_threshold": 0.75},
    "memory": {"engine": settings.memory_engine, "prefix": "pb",
               "embedding_provider": "openai_compatible",
               "embedding_model": "text-embedding-embeddinggemma-2",
               "embedding_endpoint": DEFAULT_EMBEDDING_ENDPOINT,
               "index_path": "", "timeout_s": 600, "batch_size": 8},
}


def get_all(db: Session) -> dict:
    out = {k: dict(v) for k, v in DEFAULTS.items()}
    for row in db.query(AppSetting).all():
        if row.key.startswith(("thunderbird_", MEETING_PREFERENCES_PREFIX)):
            continue
        out[row.key] = row.value
    out["ai"] = public_ai(get_section(db, 'ai') if os.environ.get('AGENT_KIARA_INFERENCE_URL') else out["ai"])
    out["mail"] = get_section(db, "mail")
    out["memory"] = get_section(db, "memory")
    return public_settings(out)


def public_settings(value):
    """All sections are public DTOs; encrypted blobs are still secret material."""
    if isinstance(value, list):
        return [public_settings(item) for item in value]
    if not isinstance(value, dict):
        return value
    result = {}
    for name, item in value.items():
        if name in {'api_key', 'access_token', 'refresh_token', 'client_secret', 'password', 'secret'}:
            result[name + '_set'] = bool(item)
        else:
            result[name] = public_settings(item)
    return result


def get_section(db: Session, key: str) -> dict:
    kiara_endpoint = os.environ.get('AGENT_KIARA_INFERENCE_URL')
    row = db.query(AppSetting).filter_by(key=key).first()
    if row:
        merged = dict(DEFAULTS.get(key, {}))
        merged.update(row.value or {})
        if key == "memory":
            merged = {k: merged[k] for k in DEFAULTS["memory"]}
            merged["engine"] = settings.memory_engine if os.environ.get("AGENT_TESTING") == "1" else "eg2"
            if kiara_endpoint:
                merged.update(embedding_provider='openai_compatible', embedding_endpoint=kiara_endpoint,
                              embedding_model='google/embeddinggemma-2')
        if key == "ai":
            try:
                merged["api_key"] = os.environ.get("PB_API_KEY") or reveal(merged.get("api_key", ""))
            except (OSError, ValueError):
                merged.update(api_key="", api_key_unavailable=True, enabled=False)
            if kiara_endpoint and os.environ.get('PB_API_KEY'):
                merged.update(provider='openai_compatible', base_url=kiara_endpoint, model='fred-qwen', enabled=True)
        return merged
    defaults = dict(DEFAULTS.get(key, {}))
    if key == "ai" and os.environ.get("PB_API_KEY"):
        defaults["api_key"] = os.environ["PB_API_KEY"]
    if kiara_endpoint and key == 'ai' and os.environ.get('PB_API_KEY'):
        defaults.update(provider='openai_compatible', base_url=kiara_endpoint, model='fred-qwen', enabled=True)
    if kiara_endpoint and key == 'memory':
        defaults.update(embedding_provider='openai_compatible', embedding_endpoint=kiara_endpoint,
                        embedding_model='google/embeddinggemma-2')
    return defaults


def update_mail(db: Session, operator: Operator, payload: MailSettings) -> dict:
    from .project_access import authorize

    with operator_context(operator):
        authorize("PUT", "/v1/settings/mail")
    changes = payload.model_dump(exclude_unset=True)
    # Historical clients submitting only an EML folder keep that explicit choice.
    if "source" not in changes and "folder" in changes:
        changes["source"] = "folder"
    return save_section(db, "mail", changes)


def save_section(db: Session, key: str, value: dict) -> dict:
    row = db.query(AppSetting).filter_by(key=key).first()
    merged = {**DEFAULTS.get(key, {}), **(row.value or {} if row else {})}
    updates = dict(value or {})
    if key == "ai":
        reset_key = False
        if "base_url" in updates:
            updates["base_url"] = allowed_endpoint(updates["base_url"])
            reset_key = (str(merged.get("base_url") or "").rstrip("/") != updates["base_url"]
                         and not updates.get("api_key"))
        if updates.pop("clear_api_key", False) or reset_key:
            updates["api_key"] = ""
        elif not updates.get("api_key"):
            updates.pop("api_key", None)
    if key == "memory":
        if "embedding_endpoint" in updates:
            updates["embedding_endpoint"] = allowed_endpoint(updates["embedding_endpoint"])
        if "index_path" in updates and updates["index_path"] != merged["index_path"]:
            from .eg2_memory import validate_index_setting
            updates["index_path"] = validate_index_setting(updates["index_path"])
    merged.update(updates)
    if key == "memory":
        merged = {k: merged[k] for k in DEFAULTS["memory"]}
    stored = dict(merged)
    if key == "ai":
        stored["api_key"] = protect(stored.get("api_key", ""))
    if not row:
        row = AppSetting(key=key, value=stored)
        db.add(row)
    else:
        row.value = stored
    if key == 'ai':
        from .ai_routing import settings_update
        with settings_update(merged):
            db.commit()
    else:
        db.commit()
    return merged


def public_ai(value: dict) -> dict:
    out = dict(value)
    raw = out.pop("api_key", "")
    out["api_key_set"] = bool(os.environ.get("PB_API_KEY") or raw)
    if raw.startswith("dpapi:") and not os.environ.get("PB_API_KEY"):
        try:
            reveal(raw)
        except (OSError, ValueError):
            out["api_key_unavailable"] = True
    return out
