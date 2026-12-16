"""Rank and persist internal project questions and reminders."""
from datetime import date, datetime, time
from uuid import uuid4

from sqlalchemy import select

from ..models import Meeting
from ..project_autonomy_models import (
    ProjectAutonomyQuestionContact as Contact, ProjectAutonomySolicitation as Solicitation,
)
from . import project_autonomy_audits as audits
from . import project_autonomy_memory as memory
from . import project_autonomy_proposals as proposals
from . import project_autonomy_question_sources as sources
from .project_autonomy_calendar import resolve_zone
from .project_autonomy_reminder_text import add_workdays

LEVELS = {"silent": (0, 0), "discreet": (1, 5), "balanced": (3, 3), "sustained": (5, 1)}
ORDINARY = {"open", "unconfirmed"}
ACTIVE = ORDINARY | {"deferred", "waiting"}


def current_time(config, stamp):
    return datetime.fromtimestamp(stamp, resolve_zone(config["timezone"]))


def _meeting_due(db, project_id, meeting_id, now):
    meeting = db.get(Meeting, meeting_id)
    if meeting is None or meeting.project_id != project_id:
        return False
    try:
        return now.date() > date.fromisoformat(meeting.date)
    except ValueError:
        return False


def _eligible(db, row, data, contact, now, days):
    status = data["status"]
    sent = contact.last_sent_at if contact else None
    if status not in ACTIVE:
        return False
    if due := data.get("remind_at"):
        stamp = datetime.fromisoformat(due).timestamp()
        return stamp <= now.timestamp() and (sent is None or sent < stamp)
    if status == "waiting":
        if not data.get("meeting_id") or not _meeting_due(db, row.project_id, data["meeting_id"], now):
            return False
        # A previous ordinary question is distinct from this requested reminder.
        return sent is None or sent < data.get("changed_at", 0)
    if status == "deferred":
        return False
    if data.get("phase") and not row.detected:
        return False
    return sent is None or now.date() >= add_workdays(datetime.fromtimestamp(sent, now.tzinfo).date(), days)


def task_group(data):
    code = data.get("id", "")
    if code.startswith("audit-gantt-prerequisite-"):
        return "prerequisite"
    return {"audit-critical-owner": "owner", "audit-gantt-delay": "delay"}.get(code)


def _rank(row):
    data = row.data
    return (data["status"] not in {"waiting", "deferred"}, -audits.SEVERITY.get(data.get("priority"), 0), data.get("due_date") or "9999-12-31",
            -data.get("impact", 0), data.get("first_seen_at", 0), row.key)


def publish(db, brain, scope, state, config, stamp):
    level = memory.settings(db, scope.project_id, state.mode)["level"]
    cap, days = LEVELS[level]
    if not cap or state.paused or state.mode == "off":
        return
    now = current_time(config, stamp)
    start = time.fromisoformat(config.get("contact_start", "08:00"))
    end = time.fromisoformat(config.get("contact_end", "18:00"))
    if now.weekday() >= 5 or not start <= now.time() < end:
        return
    midnight = datetime.combine(now.date(), time.min, tzinfo=now.tzinfo).timestamp()
    batches = list(db.scalars(select(Solicitation).where(Solicitation.project_id == scope.project_id,
                                                        Solicitation.created_at >= midnight)))
    grouped = [batch for batch in batches if batch.data["questions"]]
    slot_open = not grouped or (level == "sustained" and len(grouped) == 1 and
        datetime.fromtimestamp(grouped[0].created_at, now.tzinfo).hour < 13 <= now.hour)
    contacts = {item.key: item for item in db.scalars(select(Contact).where(Contact.project_id == scope.project_id))}
    candidates = []
    alerts = []
    waiting_for_sources = []
    for row in sorted(db.scalars(memory.rows(db, scope.project_id)), key=_rank):
        data = memory.visible(db, brain, scope, row.data)
        contact = contacts.get(row.key)
        if data["status"] in {"waiting", "deferred"} and not data.get("answer"):
            waiting_for_sources.append(row)
        if (row.detected and data["status"] in ORDINARY and data.get("priority") == "critical"
                and level != "discreet"):
            occurrence = data.get("occurrence", row.key[:32])
            if not contact or contact.last_critical_occurrence != occurrence:
                alerts.append((row, occurrence))
        if not _eligible(db, row, data, contact, now, days):
            continue
        # Responsibility gaps and scheduling diagnostics belong in the review.
        # An explicit reminder always remains eligible.
        if data["status"] in ORDINARY and task_group(data) in {"owner", "prerequisite"}:
            continue
        priority = audits.SEVERITY.get(data.get("priority"), 0)
        if slot_open and (level == "sustained" or priority >= 2 or data["status"] in {"deferred", "waiting"}):
            candidates.append(row)
    check = {row.key: row for row in candidates + waiting_for_sources}
    found = sources.search(db, brain, scope, list(check.values())) if "documents" in config["families"] else {}
    resolved = {key for key, row in check.items()
                if sources.resolve(db, brain, scope, row, found.get(key, {}), stamp, for_review=state.mode == "propose")}
    if state.mode == "propose":
        for key in resolved:
            question = check[key]
            proposals.from_reply(db, brain, scope, question, question.data, stamp)
    selected = []
    asked = set()
    for row in candidates:
        if row.key in resolved:
            continue
        group = task_group(row.data)
        if group and row.data["status"] in ORDINARY:
            if group in asked:
                continue
            asked.add(group)
        selected.append(row)
        if len(selected) == cap:
            break
    alerts = [(row, occurrence) for row, occurrence in alerts if row.data["status"] in ACTIVE]
    if not selected and not alerts:
        return
    for row in selected + [row for row, _ in alerts]:
        if row.key not in contacts:
            contacts[row.key] = Contact(project_id=scope.project_id, key=row.key)
            db.add(contacts[row.key])
    for row in selected:
        contacts[row.key].last_sent_at = stamp
    for row, occurrence in alerts:
        contacts[row.key].last_critical_occurrence = occurrence
    db.add(Solicitation(project_id=scope.project_id, id=uuid4().hex, created_at=stamp, data={
        "level": level, "questions": [row.key for row in selected], "alerts": [row.key for row, _ in alerts],
        "revisions": {row.key: row.revision for row in selected + [row for row, _ in alerts]},
    }))
