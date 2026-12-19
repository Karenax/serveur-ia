"""Read project solicitations for the companion panel.

A batch is always read in its own affair and for the current operator. The
global view never merges questions from two projects and keeps the per-account
read receipt used by the project conversation.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select

from app.db import SessionLocal as Brain
from ..project_autonomy_models import ProjectAutonomyQuestion as Question
from ..project_autonomy_models import ProjectAutonomySolicitation as Solicitation
from ..project_autonomy_models import ProjectAutonomySolicitationRead as SolicitationRead
from ..project_autonomy_models import ProjectAutonomyState as State
from . import project_autonomy as autonomy
from . import project_autonomy_dialog as dialog
from . import project_autonomy_memory as memory
from .progress_evidence import project_scope
from .project_autonomy_solicitations import ACTIVE, task_group


def _iso(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat().replace("+00:00", "Z") if value else None


def project_batches(db, project, actor_id, limit=5, *, brain=None):
    """Return the same batches as the per-project endpoint.

    ``enabled`` describes whether new solicitations may be published now; it
    does not hide batches already stored for the affair. ``brain`` lets the
    global reader share one knowledge session across projects.
    """
    state = db.get(State, project.id)
    level = memory.settings(db, project.id, state.mode if state else "off")["level"]
    enabled = bool(project.status == "active" and state and state.mode != "off"
                   and not state.paused and level != "silent" and autonomy.available())
    if brain is None:
        with Brain() as owned:
            items = _batches(db, owned, project, actor_id, limit, enabled, level)
    else:
        items = _batches(db, brain, project, actor_id, limit, enabled, level)
    return {"enabled": enabled, "items": items}


def _batches(db, brain, project, actor_id, limit, enabled, level):
    batches = db.execute(select(Solicitation, SolicitationRead.read_at).outerjoin(SolicitationRead,
        (SolicitationRead.project_id == Solicitation.project_id)
        & (SolicitationRead.solicitation_id == Solicitation.id)
        & (SolicitationRead.actor_id == actor_id)).where(Solicitation.project_id == project.id)
        .order_by(Solicitation.created_at.desc(), Solicitation.id.desc()).limit(limit))
    scope = project_scope(db, project.id)
    result = []
    seen = set()
    for batch, read_at in batches:
        items = {}
        groups = {}
        asked = set()
        for kind in ("questions", "alerts"):
            items[kind] = []
            for key in batch.data[kind]:
                row = db.get(Question, (project.id, key))
                if row is None:
                    continue
                data = memory.visible(db, brain, scope, row.data)
                if data["status"] in ACTIVE:
                    item = dialog.present(row, data)
                    if kind == "alerts":
                        item = {field: item[field] for field in ("key", "why", "target", "object_id", "priority")}
                    item["active"] = (enabled and batch.data["level"] == level and (kind, key) not in seen
                                      and batch.data["revisions"].get(key) == row.revision)
                    seen.add((kind, key))
                    group = task_group(data)
                    if group and item["active"]:
                        # Older batches can contain dozens of identical alerts, also
                        # repeated as questions. Preserve the individual records.
                        if kind == "questions" and data["status"] in {"open", "unconfirmed"}:
                            if group in {"owner", "prerequisite"} or group in asked:
                                continue
                            asked.add(group)
                        if kind == "alerts":
                            if group in groups:
                                groups[group]["count"] += 1
                                continue
                            item.update(group=group, count=1)
                            groups[group] = item
                    items[kind].append(item)
        for group, alert in groups.items():
            count = alert["count"]
            if group == "owner":
                alert["why"] = ("Une tâche critique sans responsable." if count == 1
                                else f"{count} tâches critiques sans responsable.")
            elif group == "delay":
                alert["why"] = ("Une tâche critique risque de dépasser son échéance." if count == 1
                                else f"{count} tâches critiques risquent de dépasser leur échéance.")
        result.append({"id": batch.id, "at": autonomy.iso(batch.created_at), "level": batch.data["level"],
                       "read_at": autonomy.iso(read_at), **items})
    return result


def unread_batches(items):
    return [batch for batch in items if not batch.get("read_at")]
