"""Scoped, batched business projection used by the project cockpit and portfolio.

The response carries two distinct clocks: the business day for planning and the
last observable ERP statement for hours. This module never writes either source.
"""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime

from fastapi import HTTPException
from sqlalchemy import case, func, select

from ..models import CdcItem, Milestone, MilestoneCandidate, Project, Task
from ..project_planning_models import MilestonePlan, ProjectPlanningState, TaskPlan
from .milestone_proposals import PENDING as PROGRESS_PENDING
from .project_operator import require_project_access
from .project_planning import _milestone
from .work_hours import project_hours
from .xproji_schedule import PARIS

COMPLETE_TIME_SOURCES = frozenset({"current", "empty"})
FINISHED_MILESTONES = frozenset({"validated", "skipped"})
PENDING_DATE_STATUSES = ("pending", PROGRESS_PENDING)


@dataclass
class DashboardRead:
    dashboard: dict
    milestones: list[dict]
    legacy_tasks: dict
    legacy_hours: dict
    cdc_counts: dict


def business_day():
    return datetime.now(PARIS).date().isoformat()


def iso_day(value):
    """Historic files can carry invalid or non-ISO dates. Do not rank them."""
    if not value:
        return None
    try:
        return value if date.fromisoformat(value).isoformat() == value else None
    except (ValueError, TypeError):
        return None


def milestone_due(row):
    for field, kind in (("forecast_date", "forecast"), ("contractual_date", "contractual"),
                        ("due_date", "unspecified")):
        if due := iso_day(row.get(field)):
            return due, kind
    return None, None


def milestone_past(row, today):
    if row["workflow_status"] == "open":
        return False
    if row["workflow_status"] in FINISHED_MILESTONES or row["actual_date"]:
        return True
    due, _ = milestone_due(row)
    return bool(due and due < today)


def _agenda(rows, today):
    # An open workflow step is distinct from a nearby deadline. Dates and
    # workflow state do not update each other.
    current = next((row for row in rows if row["workflow_status"] == "open"), None)
    upcoming = []
    summary_fields = ("id", "title", "contractual_date", "forecast_date", "actual_date")
    for row in rows:
        if row["workflow_status"] in FINISHED_MILESTONES or row["actual_date"]:
            continue
        due, kind = milestone_due(row)
        if due and due >= today:
            upcoming.append((due, row["order"], row["id"], kind, row))
    deadline = None
    if upcoming:
        due, _, _, kind, row = min(upcoming, key=lambda value: value[:3])
        deadline = {**{field: row[field] for field in summary_fields}, "due_date": due, "date_kind": kind}
    return ({field: current[field] for field in summary_fields} if current else None), deadline


def _task_counts(rows, today):
    parents = {row.parent_task_id for row in rows if row.parent_task_id}
    active = [row for row in rows if row.active is not False]
    opened = [row for row in active if row.status not in {"done", "cancelled"}]
    leaves = [row for row in active if row.id not in parents and row.status != "cancelled"]
    overdue = [row for row in leaves if row.status != "done" and (iso_day(row.due_date) or today) < today]
    tasks = {"total": len(leaves), "done": sum(row.status == "done" for row in leaves),
             "blocked": sum(row.status == "blocked" for row in leaves), "overdue": len(overdue)}
    legacy = {"total": len(rows), "done": sum(row.status == "done" for row in rows), "active": len(active),
              "open": len(opened), "blocked": sum(row.status == "blocked" for row in opened),
              "overdue": sum(bool(row.due_date and row.due_date < today) for row in opened)}
    return tasks, legacy


def _revisions(db, ids):
    rows = db.execute(select(ProjectPlanningState.project_id, ProjectPlanningState.revision)
                      .where(ProjectPlanningState.project_id.in_(ids)))
    return {pid: revision for pid, revision in rows}


def _hours(project, cdc_hours, time):
    consumed = time.get("booked_hours")
    health = time.get("source_health") or {"source": None, "status": "missing", "source_date": None}
    strict = project_hours(project, cdc_hours, consumed, strict=True)
    budget = strict["initial_hours"]
    ready = (health["status"] in COMPLETE_TIME_SOURCES and health.get("complete", True)
             and health.get("source") not in {"manual", "manuel"})
    # Even known hours can be only a partial observation. A missing feed never
    # makes the difference look like an available balance.
    balance = round(max(0, budget - consumed), 2) if ready and budget is not None and consumed is not None else None
    overrun = round(max(0, consumed - budget), 2) if balance is not None else None
    result = {"budget": budget, "budget_origin": ("cdc" if cdc_hours else "tdao") if budget is not None else None,
              "consumed": strict["consumed_hours"], "validated": time.get("validated_hours"),
              "provisional": time.get("provisional_hours"),
              "remaining": strict["raf"] if strict["remaining_mode"] == "reestimated" else None,
              "balance": balance, "overrun": overrun, "source_health": health,
              "balance_reason": None if balance is not None else (
                  "missing_budget" if budget is None else "missing_hours" if consumed is None else "incomplete_hours")}
    return result, project_hours(project, cdc_hours or 0, consumed or 0)


def read_dashboards(db, projects, *, today=None):
    """Read only the requested projects, with one query per source family."""
    from .xproji import project_time_totals

    projects = tuple(projects)
    ids = [row.id for row in projects]
    if not ids:
        return {}
    for pid in ids:
        require_project_access(pid)
    today = today or business_day()
    first = _revisions(db, ids)
    tasks_by_id, milestones_by_id = defaultdict(list), defaultdict(list)
    for row in db.query(Task.project_id, Task.id, Task.status, Task.due_date, TaskPlan.active,
                        TaskPlan.parent_task_id, TaskPlan.project_id.label("plan_project_id")).outerjoin(
                            TaskPlan, TaskPlan.task_id == Task.id).filter(Task.project_id.in_(ids)):
        if row.plan_project_id not in {None, row.project_id}:
            raise HTTPException(409, "Rattachement de tâche incohérent")
        tasks_by_id[row.project_id].append(row)
    for row, plan in db.query(Milestone, MilestonePlan).outerjoin(MilestonePlan, MilestonePlan.milestone_id == Milestone.id).filter(
            Milestone.project_id.in_(ids), func.coalesce(MilestonePlan.active, True).is_(True)):
        value = _milestone(row, plan)
        value["past"] = milestone_past(value, today)
        milestones_by_id[row.project_id].append(value)
    cdc_by_id = {}
    for pid, budget, pending, open_points, corrections in db.query(
            CdcItem.project_id, func.sum(CdcItem.estimated_hours),
            func.sum(case((CdcItem.knowledge_status != "confirmed", 1), else_=0)),
            func.sum(case((CdcItem.kind == "open_point", 1), else_=0)),
            func.sum(case(((CdcItem.knowledge_status != "confirmed") | (CdcItem.kind == "open_point"), 1), else_=0))
        ).filter(CdcItem.project_id.in_(ids), CdcItem.knowledge_status.notin_(["rejected", "superseded"])
                 ).group_by(CdcItem.project_id):
        cdc_by_id[pid] = budget or None, {"unconfirmed": pending, "open_points": open_points, "corrections": corrections}
    pointages = project_time_totals(db, ids)
    if first != _revisions(db, ids):
        raise HTTPException(409, "Le planning a changé pendant le chargement ; actualisez le tableau de bord")
    output = {}
    for project in projects:
        pid = project.id
        cdc_hours, cdc_counts = cdc_by_id.get(pid, (None, {"unconfirmed": 0, "open_points": 0, "corrections": 0}))
        tasks, old_tasks = _task_counts(tasks_by_id[pid], today)
        rows = sorted(milestones_by_id[pid], key=lambda row: (row["order"], row["id"]))
        current, deadline = _agenda(rows, today)
        hours, old_hours = _hours(project, cdc_hours, pointages.get(pid, {}))
        dashboard = {"as_of_date": today, "planning_revision": first.get(pid, 0), "current_milestone": current,
                     "next_deadline": deadline, "tasks": tasks, "hours": hours,
                     "progress": round(100 * tasks["done"] / tasks["total"]) if tasks["total"] else None}
        output[pid] = DashboardRead(dashboard, rows, old_tasks, old_hours, cdc_counts)
    return output


def read_date_decisions(db, project_ids):
    """Reuse the scoped/revalidated date review; expose one action per group.

    Only projects with pending rows need the existing review read. Its page
    limit also bounds the candidates that can be deep-linked from a dashboard.
    Never pass raw candidate counts, labels or excerpts to dashboard readers.
    """
    from ..routers.milestones import review

    ids = sorted(set(project_ids))
    for pid in ids:
        require_project_access(pid)
    if not ids:
        return
    pending = db.query(MilestoneCandidate.project_id).filter(
        MilestoneCandidate.project_id.in_(ids), MilestoneCandidate.status.in_(PENDING_DATE_STATUSES)
    ).distinct().order_by(MilestoneCandidate.project_id)
    for (pid,) in pending:
        seen = set()
        for candidate in review(pid, db)["candidates"]:
            key = candidate.get("group_revision") or candidate["id"]
            if key not in seen:
                seen.add(key)
                yield pid, candidate


def read_dashboard(db, project_id, *, today=None):
    require_project_access(project_id)
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(404, "Projet introuvable")
    return read_dashboards(db, [project], today=today)[project_id].dashboard
