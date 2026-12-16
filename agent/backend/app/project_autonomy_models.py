"""Rebuildable, project-scoped progress notes. No canonical Notes or Planning writes."""
from sqlalchemy import Boolean, Float, ForeignKey, Index, Integer, JSON, String, text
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


class ProjectAutonomyPreferences(Base):
    __tablename__ = "project_autonomy_preferences"

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    history: Mapped[list] = mapped_column(JSON)


class ProjectAutonomyQuestion(Base):
    __tablename__ = "project_autonomy_questions"

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    key: Mapped[str] = mapped_column(String(180), primary_key=True)
    detected: Mapped[bool] = mapped_column(Boolean)
    revision: Mapped[int] = mapped_column(Integer)
    data: Mapped[dict] = mapped_column(JSON)


class ProjectAutonomyQuestionEvent(Base):
    __tablename__ = "project_autonomy_question_events"

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    key: Mapped[str] = mapped_column(String(180), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, primary_key=True)
    data: Mapped[dict] = mapped_column(JSON)


class ProjectAutonomySchedule(Base):
    __tablename__ = "project_autonomy_schedules"

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer)
    settings: Mapped[dict] = mapped_column(JSON)
    checked_at: Mapped[float] = mapped_column(Float)


class ProjectAutonomyAudit(Base):
    __tablename__ = "project_autonomy_audits"
    __table_args__ = (
        Index("ix_project_autonomy_audit_pending", "project_id", unique=True,
              sqlite_where=text("status = 'pending'")),
        Index("ix_project_autonomy_audit_history", "project_id", "requested_at", "id"),
    )

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    status: Mapped[str] = mapped_column(String(16))
    requested_at: Mapped[float] = mapped_column(Float)
    finished_at: Mapped[float | None] = mapped_column(Float)
    requested_by: Mapped[str | None] = mapped_column(String(128))
    triggers: Mapped[list] = mapped_column(JSON)
    note_revision: Mapped[int | None] = mapped_column(Integer)
    summary: Mapped[dict | None] = mapped_column(JSON)


class ProjectAutonomyAuditRequest(Base):
    __tablename__ = "project_autonomy_audit_requests"

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    request_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    audit_id: Mapped[str] = mapped_column(String(32))


class ProjectAutonomySolicitation(Base):
    __tablename__ = "project_autonomy_solicitations"
    __table_args__ = (Index("ix_project_autonomy_solicitation_time", "project_id", "created_at"),)

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    created_at: Mapped[float] = mapped_column(Float)
    data: Mapped[dict] = mapped_column(JSON)


class ProjectAutonomyQuestionContact(Base):
    __tablename__ = "project_autonomy_question_contacts"

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    key: Mapped[str] = mapped_column(String(180), primary_key=True)
    last_sent_at: Mapped[float | None] = mapped_column(Float)
    last_critical_occurrence: Mapped[str | None] = mapped_column(String(32))


class ProjectAutonomyProposal(Base):
    __tablename__ = "project_autonomy_proposals"
    __table_args__ = (
        Index("ix_project_autonomy_proposal_fingerprint", "project_id", "fingerprint", unique=True),
        Index("ix_project_autonomy_proposal_status", "project_id", "status", "created_at"),
    )

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    revision: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[float] = mapped_column(Float)
    data: Mapped[dict] = mapped_column(JSON)


class ProjectAutonomyProposalEvent(Base):
    __tablename__ = "project_autonomy_proposal_events"

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    proposal_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, primary_key=True)
    data: Mapped[dict] = mapped_column(JSON)


class ProjectAutonomySolicitationRead(Base):
    __tablename__ = "project_autonomy_solicitation_reads"

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    solicitation_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    actor_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    read_at: Mapped[float] = mapped_column(Float)
