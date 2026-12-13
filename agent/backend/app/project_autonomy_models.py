"""Rebuildable, project-scoped progress notes. No canonical Notes or Planning writes."""
from sqlalchemy import Boolean, Float, ForeignKey, Index, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


class ProjectAutonomyState(Base):
    __tablename__ = "project_autonomy_states"
    __table_args__ = (
        Index("ix_project_autonomy_due", "mode", "paused", "next_due"),
        Index("ix_project_autonomy_lease", "lease_until"),
    )

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    mode: Mapped[str] = mapped_column(String(12), default="off")
    paused: Mapped[bool] = mapped_column(Boolean, default=False)
    revision: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(24), default="disabled")
    reason: Mapped[str] = mapped_column(String(64), default="")
    next_due: Mapped[float] = mapped_column(Float, default=0)
    observed_at: Mapped[float | None] = mapped_column(Float)
    observed_fingerprint: Mapped[str] = mapped_column(String(64), default="")
    complete_fingerprint: Mapped[str] = mapped_column(String(64), default="")
    head: Mapped[int] = mapped_column(Integer, default=0)
    cursor: Mapped[int] = mapped_column(Integer, default=0)
    lot_failures: Mapped[int] = mapped_column(Integer, default=0)
    work: Mapped[dict] = mapped_column(JSON, default=dict)
    lease: Mapped[str | None] = mapped_column(String(32))
    lease_until: Mapped[float] = mapped_column(Float, default=0)


class ProjectAutonomyNote(Base):
    __tablename__ = "project_autonomy_notes"

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[float] = mapped_column(Float)
    observed_at: Mapped[float] = mapped_column(Float)
    digest: Mapped[str] = mapped_column(String(64))
    input_fingerprint: Mapped[str] = mapped_column(String(64))
    data: Mapped[dict] = mapped_column(JSON)


class ProjectAutonomyControl(Base):
    __tablename__ = "project_autonomy_controls"

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor: Mapped[str] = mapped_column(String(128))
    action: Mapped[str] = mapped_column(String(16))
    mode: Mapped[str] = mapped_column(String(12))
    paused: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[float] = mapped_column(Float)


class ProjectAutonomyEngineSlice(Base):
    __tablename__ = "project_autonomy_engine_slices"
    __table_args__ = (Index("ix_project_autonomy_engine_clock", "started_at"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    # A project deletion cannot replenish a shared in-flight engine budget.
    project_id: Mapped[str] = mapped_column(String(36))
    started_at: Mapped[float] = mapped_column(Float)
    seconds: Mapped[float] = mapped_column(Float)
    outcome: Mapped[str] = mapped_column(String(24), default="reserved")
    usage: Mapped[dict] = mapped_column(JSON, default=dict)


class ProjectAutonomyCircuit(Base):
    __tablename__ = "project_autonomy_circuit"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    failures: Mapped[int] = mapped_column(Integer, default=0)
    open_until: Mapped[float] = mapped_column(Float, default=0)
