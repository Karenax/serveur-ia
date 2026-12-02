"""Shared AI settings contract for the Brain and ERP entry points."""
from typing import Literal

from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from . import ai_client as ai
from . import settings_service as svc
from .ai_endpoints import allowed_endpoint


class AISettings(BaseModel):
    provider: Literal["none", "ollama", "openai_compatible"] = "ollama"
    base_url: str = "http://localhost:11434"
    model: str = "llama3.1"
    api_key: str | None = None
    clear_api_key: bool = False
    enabled: bool = False
    timeout_s: int = Field(default=600, ge=1, le=86400)
    fallback_enabled: bool = False
    fallback_base_url: str = "http://127.0.0.1:1234"
    fallback_model: str = Field(default="google/gemma-4-e4b", min_length=1, max_length=256)
    fallback_autostart: bool = False

    @field_validator("base_url")
    @classmethod
    def approved_provider(cls, value):
        return allowed_endpoint(value)

    @field_validator("fallback_base_url")
    @classmethod
    def local_only(cls, value):
        from .ai_routing import local_config
        local_config({"enabled": True, "fallback_enabled": True, "fallback_base_url": value})
        return value.rstrip("/")


def update_ai(db: Session, body: AISettings) -> dict:
    return svc.public_ai(svc.save_section(db, "ai", body.model_dump(exclude_unset=True)))


def probe_ai(db: Session) -> dict:
    from .connection_health import record_llm_test

    cfg = svc.get_section(db, "ai")
    outcome = ai.check_connection(cfg)
    record_llm_test(cfg, outcome)
    return outcome
