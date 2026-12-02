"""Configuration de la mémoire et état de son moteur actif."""
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from . import settings_service as svc
from .ai_endpoints import DEFAULT_EMBEDDING_ENDPOINT, allowed_endpoint


class MemorySettings(BaseModel):
    engine: Literal["eg2"] = "eg2"
    prefix: str = Field(default="pb", pattern=r"^[a-zA-Z0-9_-]{1,32}$")
    embedding_provider: Literal["openai_compatible"] = "openai_compatible"
    embedding_model: str = Field(default="text-embedding-embeddinggemma-2", max_length=256)
    embedding_endpoint: str = Field(default=DEFAULT_EMBEDDING_ENDPOINT, max_length=512)
    index_path: str = Field(default="", max_length=1024)
    timeout_s: int = Field(default=600, ge=1, le=86400)
    batch_size: int = Field(default=8, ge=1, le=32)

    @field_validator("embedding_endpoint")
    @classmethod
    def approved_embedding_provider(cls, value):
        return allowed_endpoint(value)


def update_memory(db: Session, body: MemorySettings) -> dict:
    if body.engine not in ("eg2",):
        raise HTTPException(400, "engine doit être eg2")
    from ..services.eg2_memory import InvalidIndexPath

    try:
        return svc.save_section(db, "memory", body.model_dump())
    except InvalidIndexPath as error:
        raise HTTPException(422, str(error)) from error


def memory_engines(db: Session) -> dict:
    from ..services.memory_factory import get_memory_adapter
    from ..db import SessionLocal
    active = get_memory_adapter(SessionLocal)
    return {"configured": svc.get_section(db, "memory"),
            "active": {"engine": type(active).__name__,
                       "health": active.health_snapshot()}}
