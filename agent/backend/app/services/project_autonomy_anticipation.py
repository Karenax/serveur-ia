"""Weekly risk signals and project-bound authorizations for scenario drafts."""

from datetime import datetime, timedelta
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import String, cast, func, select

from ..project_autonomy_models import (
    ProjectAutonomyAudit as Audit, ProjectAutonomyNote as Note,
    ProjectAutonomyProposal as Proposal, ProjectAutonomySchedule as Schedule,
    ProjectAutonomyState as State,
)
from . import project_autonomy_calendar as calendar
from . import project_autonomy_scenarios as scenarios
from . import project_autonomy_trends as trends
from .project_autonomy_memory import REVISION
from .project_autonomy_proposals import SHA256

Option = Literal["delay", "reinforce", "reassign"]
CLOSED = {"done", "archived", "cancelled"}


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: REVISION
    automatic: bool = Field(strict=True)
    avoid: list[Option] = Field(default_factory=list, max_length=3)


class Choice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    option: Option
    sha256: SHA256
    automatic: bool = Field(default=False, strict=True)


def settings(config):
    nested = config.settings.get("anticipation", {}) if config else {}
    return {"revision": nested.get("revision", 0), "automatic": bool(nested.get("grant")),
            "avoid": nested.get("avoid", []), "grant": nested.get("grant"),
            "actor": nested.get("actor"), "changed_at": nested.get("changed_at")}


def change_settings(config, command, actor, now):
    from fastapi import HTTPException

    current = settings(config)
    if current["revision"] != command.revision:
        raise HTTPException(409, "Les réglages des scénarios ont changé. Actualise la conversation.")
    avoid = sorted(set(command.avoid))
    if command.automatic != current["automatic"] or avoid != current["avoid"]:
        config.settings = {**config.settings, "anticipation": {
            "revision": current["revision"] + 1, "avoid": avoid, "actor": actor, "changed_at": now,
            "grant": (current["grant"] or uuid4().hex) if command.automatic else None,
        }}
        config.revision += 1
    return settings(config)


def allowed(db, project_id, scenario):
    if not scenario or not scenario.get("grant"):
        return True
    config = db.get(Schedule, project_id, populate_existing=True)
    state = db.get(State, project_id, populate_existing=True)
    return bool(state and not state.paused and state.mode != "off"
                and settings(config)["grant"] == scenario["grant"])


def latest(db, project_id, config):
    since = config.settings.get("anticipation_lifecycle", 0) if config else 0
    return db.scalar(select(Audit.summary["anticipation"]).where(Audit.project_id == project_id,
        Audit.finished_at >= since, Audit.summary["anticipation"].as_string().is_not(None))
        .order_by(Audit.requested_at.desc(), Audit.id.desc()).limit(1))


def lifecycle(db, project_id, actor, now, status):
    from .project_autonomy_audits import schedule

    config = schedule(db, project_id, now)
    current = settings(config)
    settings_after = {**config.settings, "anticipation_lifecycle": now, "anticipation": {
        "revision": current["revision"] + 1, "avoid": current["avoid"], "actor": actor,
        "changed_at": now, "grant": None}}
    if status in CLOSED:
        state = db.get(State, project_id)
        note = db.get(Note, (project_id, state.head)) if state and state.head else None
        settings_after["anticipation_closure"] = {**closure(db, project_id, note, latest(db, project_id, config)),
                                                   "closed_at": now}
    config.settings = settings_after
    config.revision += 1


def local_day(config, stamp):
    zone = calendar.resolve_zone(config.settings.get("timezone", "Europe/Paris") if config else "Europe/Paris")
    return datetime.fromtimestamp(stamp, zone).date()


def _week(config, stamp):
    day = local_day(config, stamp)
    return day - timedelta(days=day.weekday())


def _signature(note):
    business = note.get("business_audit") or {}
    return ((business.get("phase") or {}).get("id"), tuple(sorted(note.get("families", ()))))


def weekly_points(db, project_id, config, now, note, revision):
    week = _week(config, now)
    if _signature(note)[0] in {None, "unknown"}:
        return []
    historical = db.execute(select(Audit.finished_at, Note).join(Note,
        (Note.project_id == Audit.project_id) & (Note.revision == Audit.note_revision))
        .where(Audit.project_id == project_id, Audit.status.in_(("completed", "partial")),
               cast(Audit.triggers, String).contains('"weekly"'),
               Audit.finished_at >= max(now - 36 * 86400,
                   config.settings.get("anticipation_lifecycle", 0) if config else 0), Audit.finished_at <= now)
        .order_by(Audit.finished_at.desc(), Audit.id.desc()).limit(12)).all()
    picked = {}
    for stamp, item in historical:
        picked.setdefault(_week(config, stamp), item)
    points = [{"week": week.isoformat(), "revision": revision, "note": note}]
    for ago in range(1, 4):
        previous = week - timedelta(weeks=ago)
        item = picked.get(previous)
        if item is None or _signature(item.data) != _signature(note):
            break
        points.append({"week": previous.isoformat(), "revision": item.revision, "note": item.data})
    return list(reversed(points))


def _rejected(db, project_id):
    kind = Proposal.data["scenario"]["kind"].as_string()
    rows = db.execute(select(kind, func.count()).where(Proposal.project_id == project_id,
        Proposal.status == "rejected", kind.in_(tuple(scenarios.LABELS))).group_by(kind))
    return sorted(key for key, count in rows if count >= 2)


def snapshot_settings(db, project_id, config):
    current = settings(config)
    return {"revision": current["revision"], "automatic": current["automatic"], "avoid": current["avoid"],
            "actor": current["actor"], "changed_at": current["changed_at"], "suggested_avoid": _rejected(db, project_id)}


def comparison(db, project_id, config, now):
    return scenarios.compare(db, project_id, today=local_day(config, now).isoformat(),
                             avoid=settings(config)["avoid"])


def evaluate(db, project_id, now, note, revision, *, automatic_enabled):
    config = db.get(Schedule, project_id)
    result = trends.analyse(weekly_points(db, project_id, config, now, note, revision))
    grant = settings(config)["grant"]
    if automatic_enabled and grant and result["risks"]:
        compared = comparison(db, project_id, config, now)
        if settings(db.get(Schedule, project_id, populate_existing=True))["grant"] == grant:
            result["automatic_comparison"] = scenarios.public(compared)
            result["grant"] = grant
    return result


def visible(db, project_id, result):
    if not result:
        return None
    value = {key: item for key, item in result.items() if key != "grant"}
    if result.get("grant") and not allowed(db, project_id, result):
        value.pop("automatic_comparison", None)
    return value


def closure(db, project_id, note, latest):
    actions = db.execute(select(Proposal.status, func.count()).where(Proposal.project_id == project_id,
        Proposal.data["scenario"]["kind"].as_string().in_(tuple(scenarios.LABELS))).group_by(Proposal.status))
    business = (note.data.get("business_audit") or {}) if note else {}
    return {"note_revision": note.revision if note else None, "decisions": dict(actions.all()),
            "findings": [item["text"] for item in business.get("checks", ())[:5]],
            "watchpoints": [item["label"] for item in (latest or {}).get("risks", ())[:3]]}
