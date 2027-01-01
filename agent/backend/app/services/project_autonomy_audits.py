"""Persistence for project audit schedules, requests and results."""
from typing import Annotated, Literal
from uuid import uuid4
from zoneinfo import ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator
from sqlalchemy import String, cast, select

from ..project_autonomy_models import ProjectAutonomyAudit as Audit, ProjectAutonomySchedule as Schedule
from . import project_autonomy_calendar as calendar
from .project_autonomy_memory import REVISION

FAMILIES = ("planning", "operations", "documents")
SEVERITY = {"information": 0, "watch": 1, "important": 2, "critical": 3}
TARGET_FAMILY = {"jalons": "planning", "pilotage": "planning", "temps": "operations", "documents": "documents"}
ClockTime = Annotated[str, StringConstraints(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")]


class ScheduleChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: REVISION
    timezone: Annotated[str, StringConstraints(min_length=1, max_length=80)] = "Europe/Paris"
    daily: ClockTime | None = "07:00"
    weekly: ClockTime | None = "06:00"
    weekday: Annotated[int, Field(strict=True, ge=0, le=6)] = 0
    families: list[Literal["planning", "operations", "documents"]] = Field(
        default_factory=lambda: list(FAMILIES), min_length=1, max_length=3)
    contact_start: ClockTime = "08:00"
    contact_end: ClockTime = "18:00"

    @model_validator(mode="after")
    def contact_window(self):
        if self.contact_start >= self.contact_end:
            raise ValueError("La fin des sollicitations doit suivre leur début.")
        return self

    @field_validator("timezone")
    @classmethod
    def available_timezone(cls, value):
        try:
            calendar.resolve_zone(value)
        except (ValueError, ZoneInfoNotFoundError) as exc:
            raise ValueError("Fuseau horaire indisponible sur ce serveur.") from exc
        return value

    @field_validator("families")
    @classmethod
    def distinct_families(cls, value):
        return [family for family in FAMILIES if family in value]


def settings(row):
    defaults = {**calendar.DEFAULTS, "families": list(FAMILIES), "contact_start": "08:00", "contact_end": "18:00"}
    return {**defaults, **row.settings} if row else defaults


def schedule(db, project_id, now):
    row = db.get(Schedule, project_id)
    if row is None:
        row = Schedule(project_id=project_id, settings=settings(None), revision=0, checked_at=now)
        db.add(row)
    return row


def pending(db, project_id):
    return db.scalar(select(Audit).where(Audit.project_id == project_id, Audit.status == "pending"))


def request(db, project_id, now, triggers, actor=None):
    audit = pending(db, project_id)
    if audit is None:
        audit = Audit(project_id=project_id, id=uuid4().hex, status="pending", requested_at=now,
                      requested_by=actor, triggers=list(triggers))
        db.add(audit)
        db.flush()
    else:
        audit.triggers = list(dict.fromkeys([*audit.triggers, *triggers]))
        if actor is not None and audit.requested_by is None:
            audit.requested_by = actor
    return audit


def check_schedule(db, row, now):
    config = schedule(db, row.project_id, row.observed_at or now)
    if now <= config.checked_at:
        return
    due = calendar.due_slots(config.settings, config.checked_at, now)
    config.checked_at = now
    triggers = [name for name, instant in zip(("daily", "weekly"), due, strict=True) if instant is not None]
    if triggers:
        request(db, row.project_id, now, triggers)


def finish(audit, now, status, *, note_revision=None, summary=None):
    if audit is not None:
        audit.status = status
        audit.finished_at = now
        audit.note_revision = note_revision
        audit.summary = summary


def previous_weekly_note(db, audit, note_model):
    prior = db.scalar(select(Audit.note_revision).where(
        Audit.project_id == audit.project_id, Audit.status.in_(("completed", "partial")),
        Audit.note_revision.is_not(None), cast(Audit.triggers, String).contains('"weekly"'),
        Audit.requested_at < audit.requested_at).order_by(Audit.requested_at.desc(), Audit.id.desc()).limit(1))
    return db.get(note_model, (audit.project_id, prior)) if prior is not None else None


def audit_summary(data, prior):
    from .project_audit_checks import rechecked

    def indexed(items):
        return {(item["id"], item.get("object_id")): item for item in items}

    def observations(note):
        if note is None:
            return []
        return note["findings"] if "findings" in note else note.get("questions", [])

    current = indexed(data.get("findings", []))
    previous = indexed(observations(prior))
    findings = []
    for key, item in current.items():
        old = previous.get(key)
        if old is None:
            status = "new"
        elif SEVERITY.get(item.get("priority"), 0) > SEVERITY.get(old.get("priority"), 0):
            status = "aggravated"
        else:
            status = "persistent"
        findings.append({**item, "status": status})
    families = data.get("families", FAMILIES)
    business = data.get("business_audit") or {}
    findings.extend({"status": "not_rechecked" if not rechecked(business, item)
                     else "no_longer_detected", **item}
                    for key, item in previous.items()
                    if key not in current and TARGET_FAMILY.get(item["target"]) in families)
    return {"coverage": data["coverage"], "families": families, "findings": findings,
            "phase": (business.get("phase") or {}).get("id")}



def weekly_review(data, prior, note_revision):
    summary = audit_summary(data, prior)
    findings = summary["findings"]
    severe = [row for row in findings if row.get("priority") in {"critical", "important"}
              and row["status"] in {"new", "aggravated", "persistent"}]
    return {"reference_note_revision": note_revision,
            "counts": {status: sum(row["status"] == status for row in findings)
                       for status in ("new", "aggravated", "persistent", "no_longer_detected", "not_rechecked")},
            "priority_targets": sorted({row["target"] for row in severe}),
            "decision_count": sum(row.get("state") == "decision_required" for row in severe)}
