"""Scoped progress-note reads and explicit, revision-checked control."""
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from app.db import SessionLocal as Brain
from app.services.memory_port import search_words

from ..db import get_db
from ..models import BrainLink, Milestone, Project, ProjectOwnership
from ..project_autonomy_models import ProjectAutonomyNote as Note, ProjectAutonomyState as State
from ..project_autonomy_models import ProjectAutonomyAudit as Audit, ProjectAutonomySchedule as Schedule
from ..project_autonomy_models import ProjectAutonomyQuestion as Question, ProjectAutonomyQuestionEvent as Event
from ..project_autonomy_models import ProjectAutonomySolicitation as Solicitation
from ..project_autonomy_models import ProjectAutonomySolicitationRead as SolicitationRead
from ..project_autonomy_models import ProjectAutonomyProposal as Proposal, ProjectAutonomyProposalEvent as ProposalEvent
from ..services import project_autonomy as autonomy
from ..services import project_autonomy_anticipation as anticipation
from ..services import project_autonomy_audits as audits
from ..services import project_autonomy_calendar as calendar
from ..services import project_autonomy_companion as companion
from ..services import project_autonomy_dialog as dialog
from ..services import project_autonomy_memory as memory
from ..services import project_autonomy_proposals as proposals
from ..services import project_autonomy_question_sources as question_sources
from app.services.project_access import filter_erp

from ..services.project_autonomy_solicitations import current_time
from ..services.progress_evidence import project_scope
from ..services.project_operator import current_operator, require_project_access

router = APIRouter(prefix="/api/v1/projects/{project_id}/autonomy", tags=["project-autonomy"])
companion_router = APIRouter(prefix="/api/v1/autonomy", tags=["project-autonomy"])


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: Annotated[int, Field(strict=True, ge=0)]


class Policy(Command):
    mode: Literal["off", "observe", "propose"]


class Refresh(Command):
    request_id: Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9_-]{7,63}$")] | None = None


def _read_project(db, project_id):
    actor = require_project_access(project_id)
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(404, "Projet introuvable")
    return actor, project


def _visible_note(db, brain, scope, row, cache=None):
    """Filter even old note versions against the *current* project association."""
    from ..services.progress_evidence import load_proof

    cache = {} if cache is None else cache
    data = row.data
    # A note published before the current content shape is no longer a current
    # brief, even when the reading policy itself did not change.
    stale_digest = row.digest != autonomy._note_digest(data)
    sections, hidden = [], False
    for section in data["sections"]:
        items = []
        for fact in section["items"]:
            ref, quote = fact["proof"], fact["quote"]
            key = autonomy.inputs.digest([ref, quote])
            if key not in cache:
                proof = load_proof(db, brain, scope, {**ref, "quote": quote})
                cache[key] = None if proof is None else {
                    "source_id": proof["source_id"], "artifact_id": proof["artifact_id"],
                    "title": proof.get("label") or "Source du projet", "excerpt": quote,
                    "locator": proof.get("locator") or {},
                }
            visible = cache[key]
            if visible is None:
                hidden = True
                continue
            items.append({"id": fact["id"], "text": quote, "proofs": [visible]})
        if items:
            sections.append({"kind": section["kind"], "items": items})
    # The brief may rest on deterministic pieces kept outside the sections. They
    # are revalidated here, but their references never leave this function.
    delivery_lost = False
    for ref in data.get("delivery_refs") or []:
        key = autonomy.inputs.digest(["delivery", ref])
        if key not in cache:
            cache[key] = load_proof(db, brain, scope, ref) is not None
        if not cache[key]:
            delivery_lost = True
            break
    # The free reading offered every authorized documentary piece. A piece that
    # has since left the project scope makes the whole brief unreadable, exactly
    # like a deterministic delivery reference.
    reading_lost = False
    for ref in data.get("audited_refs") or []:
        key = autonomy.inputs.digest(["audit", ref])
        if key not in cache:
            cache[key] = load_proof(db, brain, scope, ref) is not None
        if not cache[key]:
            reading_lost = True
            break
    # Never report an older coverage total as evidence of current access.
    coverage = dict(data["coverage"])
    if hidden:
        visible = len({proof["artifact_id"] for section in sections for item in section["items"] for proof in item["proofs"]})
        coverage = {"processed": visible, "total": visible, "limited": True, "failed": 0}
    metrics = dict(data["metrics"])
    for key in ("current_milestone", "next_deadline"):
        milestone = metrics.get(key)
        if milestone and not db.scalar(select(Milestone.id).where(
                Milestone.project_id == row.project_id, Milestone.id == milestone["id"])):
            metrics[key] = None
            hidden = True
    return {"revision": row.revision, "created_at": autonomy.iso(row.created_at),
            "observation_at": autonomy.iso(row.observed_at), "coverage": coverage,
            "metrics": metrics, "sections": sections, "questions": [] if hidden else data["questions"],
            "brief": None if hidden or delivery_lost or reading_lost or stale_digest else data.get("brief"),
            "business_audit": None if hidden else data.get("business_audit")}, hidden


def conversation_reading(db, brain, project_id, *, query=""):
    """Only material still visible to this operator may enter this turn."""
    from ..services.project_brief import facts

    state = db.get(State, project_id)
    if not state or not state.head or state.paused:
        return None
    scope = project_scope(db, project_id)
    head = db.get(Note, (project_id, state.head))
    if not head or not scope.active:
        return None
    note, hidden = _visible_note(db, brain, scope, head)
    if hidden or state.observed_fingerprint != state.complete_fingerprint:
        return {"etat": "Bilan à actualiser. Ne reprends pas les conclusions précédentes."}
    reading = facts(note)
    reading["date_du_bilan"] = autonomy.iso(state.observed_at or head.observed_at)
    if note.get("brief"):
        reading["analyse_a_discuter"] = note["brief"]
    reading["extraits"] = [
        {"source": proof["title"], "texte": item["text"], "repere": proof["locator"]}
        for section in note["sections"] for item in section["items"] for proof in item["proofs"]
    ]
    answers = memory.rows(db, project_id).where(
        Question.data["answer"].as_string().is_not(None),
        Question.data["status"].as_string().in_(("resolved", "pending_validation", "unconfirmed"))
    ).order_by(Question.data["answered_at"].as_float().desc(), Question.key)
    words = search_words(query)
    recent = db.scalars(answers)
    candidates = sorted(recent, key=lambda row: len(words & search_words(
        (row.data.get("question") or row.data["text"]) + "\n" + row.data["answer"])),
        reverse=True) if words else recent
    reading["reponses"] = []
    for row in candidates:
        value = memory.visible(db, brain, scope, row.data)
        if value.get("answer"):
            reading["reponses"].append({"sujet": value.get("question") or value["text"],
                                        "reponse": value["answer"], "nature": value.get("kind")})
    return reading


@router.get("")
def describe(project_id: str, db: Session = Depends(get_db)):
    actor, project = _read_project(db, project_id)
    row = db.get(State, project_id)
    available = autonomy.available()
    enabled = bool(row and row.mode != "off")
    paused = bool(row and row.paused)
    note = None
    hidden = False
    if row and row.head:
        from ..services.progress_evidence import project_scope

        head = db.get(Note, (project_id, row.head))
        if head:
            scope = project_scope(db, project_id)
            with Brain() as brain:
                note, hidden = _visible_note(db, brain, scope, head)
    active_audit = audits.pending(db, project_id)
    if not available or (not enabled and active_audit is None and not paused) or project.status != "active":
        status = "disabled"
    elif paused:
        status = "paused"
    elif row.lease_until > autonomy.time.time():
        status = "running"
    else:
        status = row.status
    stale = bool(note and (hidden or row.observed_fingerprint != row.complete_fingerprint
                           or status == "failed"))
    reason = "Des preuves de ce bilan ne sont plus disponibles dans ce projet." if hidden else (
        autonomy.REASONS.get(row.reason) if row else None)
    if not available:
        reason = "Le suivi automatique est arrêté sur ce serveur."
    forecast = anticipation.latest(db, project_id, db.get(Schedule, project_id)) if note and enabled and not paused else None
    progress = autonomy.reading_progress(row.work) if row and row.work and not hidden and status != "disabled" else None
    return {"status": status, "reason": reason, "available": available, "enabled": enabled,
            "paused": paused, "mode": row.mode if row else "off", "stale": stale,
            "observation_at": autonomy.iso(row.observed_at if row else None), "revision": row.revision if row else 0,
            "note": note, "reading_progress": progress, "review": {"date_candidates": None},
            "can_read_audit_finance": actor.role == "owner" and bool(note and
                "purchases" in (note.get("business_audit") or {}).get("focus", ())),
            "anticipation_count": len((forecast or {}).get("risks", ())) if project.status == "active" else 0,
            "audit": _audit_view(active_audit or next(iter(_audit_page(db, project_id, 1)), None), row, status,
                                 hidden=hidden),
            "proactivity": memory.settings(db, project_id, row.mode if row else "off"),
            "can_control": actor.role != "reader" and project.status == "active"}


@router.get("/business-finance")
def business_finance(project_id: str, db: Session = Depends(get_db)):
    """Current ERP figures are kept outside the shared and historical audit notes."""
    from .workshop import read_project_metrics
    from ..services.gantt.access import require_couts

    require_couts(project_id)
    view = read_project_metrics(db, project_id, summary=True)
    financial = view["financial"] or {}
    return {"values": {key: financial.get(key) for key in
                       ("purchase_actual", "actual_hours_cost", "projected_total_cost", "final_margin")},
            "source_dates": view["source_dates"]}


@router.get("/history")
def history(project_id: str, limit: int = Query(10, ge=1, le=20), db: Session = Depends(get_db)):
    from ..services.progress_evidence import project_scope

    _read_project(db, project_id)
    scope = project_scope(db, project_id)
    rows = db.scalars(select(Note).where(Note.project_id == project_id).order_by(Note.revision.desc()).limit(limit))
    cache = {}
    with Brain() as brain:
        items = [_visible_note(db, brain, scope, row, cache)[0] for row in rows]
    return {"items": items}


@router.post("/policy")
def policy(project_id: str, command: Policy, db: Session = Depends(get_db)):
    autonomy.control(db, project_id, "policy", command.revision, command.mode)
    return describe(project_id, db)


@router.post("/pause")
def pause(project_id: str, command: Command, db: Session = Depends(get_db)):
    autonomy.control(db, project_id, "pause", command.revision)
    return describe(project_id, db)


@router.post("/resume")
def resume(project_id: str, command: Command, db: Session = Depends(get_db)):
    autonomy.control(db, project_id, "resume", command.revision)
    return describe(project_id, db)


@router.post("/refresh")
def refresh(project_id: str, command: Refresh, db: Session = Depends(get_db)):
    audit_id = autonomy.control(db, project_id, "refresh", command.revision,
                                clock=autonomy.time.time, request_id=command.request_id)
    value = describe(project_id, db)
    value["audit"] = _audit_view(db.get(Audit, (project_id, audit_id)), db.get(State, project_id), value["status"])
    return value


def _audit_page(db, project_id, limit, offset=0):
    return db.scalars(select(Audit).where(Audit.project_id == project_id)
                      .order_by(Audit.requested_at.desc(), Audit.id.desc()).offset(offset).limit(limit))


def _audit_view(audit, row, status, *, hidden=False):
    if audit is None:
        return None
    phase = status if audit.status == "pending" else audit.status
    summary = {key: value for key, value in audit.summary.items() if key != "anticipation"} if audit.summary and not hidden else None
    return {"id": audit.id, "status": phase, "triggers": audit.triggers,
            "requested_at": autonomy.iso(audit.requested_at), "finished_at": autonomy.iso(audit.finished_at),
            "note_revision": audit.note_revision, "summary": summary,
            "reason": autonomy.REASONS.get(row.reason) if row and audit.status == "pending" else None}


@router.get("/audits")
def audit_history(project_id: str, limit: int = Query(20, ge=1, le=100),
                  offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    _, project = _read_project(db, project_id)
    row = db.get(State, project_id)
    status = _audit_status(project, row, autonomy.time.time())
    items = []
    with Brain() as brain:
        scope = project_scope(db, project_id)
        cache = {}
        for audit in _audit_page(db, project_id, limit, offset):
            note = db.get(Note, (project_id, audit.note_revision)) if audit.note_revision is not None else None
            hidden = _visible_note(db, brain, scope, note, cache)[1] if note else bool(audit.summary)
            items.append(_audit_view(audit, row, status, hidden=hidden))
    return {"items": items}


def _audit_status(project, state, now):
    if not autonomy.available() or project.status != "active":
        return "disabled"
    if state is None:
        return "queued"
    if state.lease_until > now:
        return "running"
    return state.status


@router.get("/audits/{audit_id}")
def audit_detail(project_id: str, audit_id: str, db: Session = Depends(get_db)):
    _, project = _read_project(db, project_id)
    audit = db.get(Audit, (project_id, audit_id))
    if audit is None:
        raise HTTPException(404, "Analyse introuvable")
    state = db.get(State, project_id)
    now = autonomy.time.time()
    status = _audit_status(project, state, now)
    note = db.get(Note, (project_id, audit.note_revision)) if audit.note_revision is not None else None
    with Brain() as brain:
        result, hidden = _visible_note(db, brain, project_scope(db, project_id), note) if note else (None, True)
    return {**_audit_view(audit, state, status, hidden=hidden), "note": result}


def _schedule_view(config, state, now):
    settings = audits.settings(config)
    settings = {key: value for key, value in settings.items() if not key.startswith("anticipation")}
    due = (None, None)
    if state and state.mode != "off" and not state.paused:
        due = calendar.next_slots(settings, now)
    return {**settings, "revision": config.revision if config else 0,
            "next_daily": autonomy.iso(due[0]), "next_weekly": autonomy.iso(due[1])}


@router.get("/schedule")
def read_schedule(project_id: str, db: Session = Depends(get_db)):
    _, project = _read_project(db, project_id)
    state = db.get(State, project_id) if project.status == "active" and autonomy.available() else None
    return _schedule_view(db.get(Schedule, project_id), state, autonomy.time.time())


@router.get("/folder-summary")
def folder_summary(project_id: str, db: Session = Depends(get_db)):
    """Synthèse automatique du dossier, réservée au propriétaire de l'affaire.

    Le rapport n'est servi que pour la dernière lecture encore autorisée de ce
    projet : un nouveau scan, un changement de droits ou un échec le retire. La
    propriété est vérifiée ici, même sans portée limitée et même si la portée
    du contexte est obsolète ; elle est recontrôlée par la synthèse pour fermer
    la course avec un changement de propriétaire.
    """
    actor, _project = _read_project(db, project_id)
    ownership = db.get(ProjectOwnership, project_id)
    if ownership is None or ownership.owner_id != actor.id:
        raise HTTPException(404, "Projet introuvable")
    from ..services import project_folder_summary_worker as summary_worker

    return summary_worker.report(project_id, expected_owner=actor.id)


@router.put("/schedule")
def update_schedule(project_id: str, command: audits.ScheduleChange, db: Session = Depends(get_db)):
    _lock_active_project(db, project_id)
    now = autonomy.time.time()
    config = audits.schedule(db, project_id, now)
    if command.revision != config.revision:
        raise HTTPException(409, "Les horaires ont changé. Actualisez le projet.")
    state = db.get(State, project_id)
    fields = command.model_dump(exclude={"revision"})
    if fields != {key: value for key, value in audits.settings(config).items() if key in fields}:
        families_changed = fields["families"] != config.settings["families"]
        config.settings, config.checked_at = {**config.settings, **fields}, now
        config.revision += 1
        if families_changed and state and not state.paused:
            state.revision += 1
            state.work = {**(state.work or {}), "reconcile": True}
            state.next_due = now
    value = _schedule_view(config, state if autonomy.available() else None, now)
    db.commit()
    autonomy._WAKE.set()
    return value


@router.get("/anticipation")
def read_anticipation(project_id: str, db: Session = Depends(get_db)):
    _, project = _read_project(db, project_id)
    config = db.get(Schedule, project_id)
    latest = anticipation.visible(db, project_id, anticipation.latest(db, project_id, config))
    state = db.get(State, project_id)
    if latest and (not state or state.paused or state.mode == "off" or project.status != "active"):
        latest.pop("automatic_comparison", None)
    note = db.get(Note, (project_id, state.head)) if state and state.head else None
    previous_closure = (config.settings.get("anticipation_closure") if config else None)
    closure = (previous_closure or anticipation.closure(db, project_id, note, latest)
               if project.status in anticipation.CLOSED else None)
    return {"result": latest, "settings": anticipation.snapshot_settings(db, project_id, config),
            "closure": closure, "previous_closure": previous_closure}


@router.put("/anticipation/settings")
def set_anticipation_settings(project_id: str, command: anticipation.Settings, db: Session = Depends(get_db)):
    actor = _lock_active_project(db, project_id)
    now = autonomy.time.time()
    config = audits.schedule(db, project_id, now)
    anticipation.change_settings(config, command, actor.id, now)
    result = anticipation.snapshot_settings(db, project_id, config)
    db.commit()
    return result


@router.get("/anticipation/scenarios")
def compare_scenarios(project_id: str, db: Session = Depends(get_db)):
    _, project = _read_project(db, project_id)
    if project.status != "active":
        raise HTTPException(409, "Rouvre le projet pour simuler de nouveaux scénarios.")
    from ..services.project_autonomy_scenarios import public

    return public(anticipation.comparison(db, project_id, db.get(Schedule, project_id), autonomy.time.time()))


@router.post("/anticipation/scenarios")
def choose_scenario(project_id: str, command: anticipation.Choice, db: Session = Depends(get_db)):
    _lock_active_project(db, project_id)
    config = db.get(Schedule, project_id)
    grant = None
    if command.automatic:
        current = anticipation.settings(config)
        last = anticipation.latest(db, project_id, config)
        state = db.get(State, project_id)
        if (not current["grant"] or not last or last.get("grant") != current["grant"]
                or not state or state.paused or state.mode == "off"
                or not any(option.get("sha256") == command.sha256 for option in
                           (last.get("automatic_comparison") or {}).get("options", ()))):
            raise HTTPException(409, "Ce scénario automatique n’est plus disponible. Relance la comparaison.")
        grant = current["grant"]
    now = autonomy.time.time()
    compared = anticipation.comparison(db, project_id, config, now)
    option = next((item for item in compared["options"] if item["id"] == command.option), None)
    if not option or not option["available"] or option["sha256"] != command.sha256:
        raise HTTPException(409, "Le planning a changé depuis la comparaison. Relance les scénarios.")
    scope = project_scope(db, project_id)
    with Brain() as brain:
        row = proposals.prepare(db, brain, scope, proposals.Prepare(
            change={"kind": "gantt", "operations": option["operations"]},
            reason=f"{option['label']} — {compared['baseline']['task']}. {option['assumption']}"),
            now, scenario={"kind": command.option, "grant": grant, "comparison_sha256": command.sha256})
        value = proposals.view(db, brain, scope, row)
        db.commit()
    return value


def _lock_active_project(db, project_id):
    actor = require_project_access(project_id, write=True)
    autonomy._write_lock(db)
    _, project = _read_project(db, project_id)
    if project.status != "active":
        raise HTTPException(409, "Le projet n’est pas actif.")
    return actor


@router.put("/proactivity")
def proactivity(project_id: str, command: memory.LevelChange, db: Session = Depends(get_db)):
    actor = _lock_active_project(db, project_id)
    state = db.get(State, project_id)
    value = memory.set_level(db, project_id, state.mode if state else "off",
                             command, actor.id, autonomy.time.time())
    db.commit()
    return value


@router.get("/questions")
def questions(project_id: str, limit: int = Query(50, ge=1, le=100),
              after: str = Query("", max_length=180), db: Session = Depends(get_db)):
    scope = project_scope(db, project_id)
    page = list(db.scalars(memory.rows(db, project_id).where(Question.key > after)
                           .order_by(Question.key).limit(limit + 1)))
    with Brain() as brain:
        items = [{"key": row.key, "revision": row.revision, "detected": row.detected,
                  **memory.visible(db, brain, scope, row.data)} for row in page[:limit]]
        for row, item in zip(page, items):
            item["prompt"] = dialog.present(row, item)
    return {"items": items, "next": page[limit - 1].key if len(page) > limit else None}


@router.get("/questions/{key}/history")
def question_history(project_id: str, key: str, before: int | None = Query(None, ge=1),
                     limit: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)):
    scope = project_scope(db, project_id)
    if db.get(Question, (project_id, key)) is None:
        raise HTTPException(404, "Question introuvable")
    query = select(Event).where(Event.project_id == project_id, Event.key == key)
    if before is not None:
        query = query.where(Event.revision < before)
    page = list(db.scalars(query.order_by(Event.revision.desc()).limit(limit + 1)))
    with Brain() as brain:
        items = [{"revision": row.revision, **row.data,
                  "value": memory.visible(db, brain, scope, row.data["value"])} for row in page[:limit]]
    return {"items": items, "next": page[limit - 1].revision if len(page) > limit else None}


@router.get("/questions/{key}")
def read_question(project_id: str, key: str, db: Session = Depends(get_db)):
    scope = project_scope(db, project_id)
    row = db.get(Question, (project_id, key))
    if row is None:
        raise HTTPException(404, "Question introuvable dans ce projet.")
    with Brain() as brain:
        value = memory.visible(db, brain, scope, row.data)
    return {"key": key, "revision": row.revision, "detected": row.detected,
            **value, "prompt": dialog.present(row, value)}


@router.put("/questions/{key}")
def update_question(project_id: str, key: str, command: memory.QuestionChange, db: Session = Depends(get_db)):
    _lock_active_project(db, project_id)
    row = db.get(Question, (project_id, key))
    if row is None:
        raise HTTPException(404, "Question introuvable")
    scope = project_scope(db, project_id)
    with Brain() as brain:
        value = memory.apply_change(db, brain, scope, row, command, autonomy.time.time())
        proposal = proposals.from_reply(db, brain, scope, row, value, autonomy.time.time())
    response = {"key": key, "revision": row.revision, "detected": row.detected,
                **value, "prompt": dialog.present(row, value),
                **({"proposal_id": proposal.id} if proposal is not None else {})}
    db.commit()
    return response


@router.get("/dialog/solicitations")
def read_solicitations(project_id: str, limit: int = Query(10, ge=1, le=50), db: Session = Depends(get_db)):
    actor, project = _read_project(db, project_id)
    return {"project_id": project_id, **companion.project_batches(db, project, actor.id, limit)}


@companion_router.get("/solicitations")
def read_companion_solicitations(limit: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)):
    """One project at a time, for every affair the current account may read.

    The response never mixes questions from two projects. A broken affair is
    counted as partial instead of hiding the other affairs or returning an
    error for the whole panel.
    """
    actor = current_operator()
    # Rank affairs by their most recent batch, never by creation date: an old
    # affair that just raised an alert must not fall behind a project cap.
    ranked = (db.query(Solicitation.project_id, func.max(Solicitation.created_at).label("at"))
              .group_by(Solicitation.project_id).subquery())
    projects = filter_erp(db.query(Project).filter(Project.status == "active"), Project.id)
    projects = (projects.join(ranked, ranked.c.project_id == Project.id)
                .order_by(ranked.c.at.desc(), ranked.c.project_id).all())
    result = []
    failed = 0
    with Brain() as brain:
        for project in projects:
            try:
                data = companion.project_batches(db, project, actor.id, 5, brain=brain)
            except Exception:
                failed += 1
                continue
            if not data["enabled"]:
                continue
            # Only points still active for this account and this level remain.
            batches = []
            for batch in data["items"]:
                questions = [item for item in batch["questions"] if item["active"]]
                alerts = [item for item in batch["alerts"] if item["active"]]
                if questions or alerts:
                    batches.append({**batch, "questions": questions, "alerts": alerts})
            if not batches:
                continue
            unread = companion.unread_batches(batches)
            # A read solicitation stays available so a pinned affair never
            # jumps to another one while the person consults the answer.
            latest = unread[0] if unread else batches[0]
            count = sum(len(batch["questions"]) + len(batch["alerts"]) for batch in unread)
            link = db.get(BrainLink, project.id)
            result.append({
                "project_id": project.id,
                "brain_project_id": link.brain_project_id if link else None,
                "project_title": project.title,
                "level": latest["level"],
                "at": latest["at"],
                "unread": count,
                "batches": len(unread),
                "solicitation": latest,
            })
    result.sort(key=lambda item: (item["at"] or "", item["solicitation"]["id"]), reverse=True)
    total = sum(item["unread"] for item in result)
    return {"items": result[:limit], "unread": total, "partial": failed > 0,
            "truncated": len(result) > limit, "can_control": actor.role != "reader"}


@router.put("/dialog/solicitations/{solicitation_id}/read")
def mark_solicitation_read(project_id: str, solicitation_id: str, db: Session = Depends(get_db)):
    actor, _ = _read_project(db, project_id)
    if db.get(Solicitation, (project_id, solicitation_id)) is None:
        raise HTTPException(404, "Notification introuvable dans ce projet.")
    db.execute(insert(SolicitationRead).values(
        project_id=project_id, solicitation_id=solicitation_id, actor_id=actor.id,
        read_at=autonomy.time.time(),
    ).on_conflict_do_nothing())
    receipt = db.get(SolicitationRead, (project_id, solicitation_id, actor.id))
    db.commit()
    return {"read_at": autonomy.iso(receipt.read_at)}


def _dialog_rows(db, project_id, refs):
    rows = []
    for ref in refs:
        row = db.get(Question, (project_id, ref.key))
        if row is None:
            raise HTTPException(404, "Question introuvable dans ce projet.")
        if row.revision != ref.revision:
            raise HTTPException(409, "La question a changé. Actualisez le projet.")
        rows.append(row)
    return rows


def _dialog_generate(prompt):
    from http import client as http_client

    from app.services.inference_scheduler import InferenceBusy
    from app.services.llm_activity import Deferred

    gateway = autonomy.inputs.local_gateway()
    if not gateway:
        return "{}"
    try:
        return autonomy.generate(gateway, prompt)
    except (OSError, http_client.HTTPException, InferenceBusy, Deferred, ValueError, KeyError, TypeError, IndexError):
        return "{}"


@router.post("/dialog/reply")
def reply_to_questions(project_id: str, command: dialog.Reply, db: Session = Depends(get_db)):
    require_project_access(project_id, write=True)
    if command.project_id != project_id:
        raise HTTPException(409, "La réponse appartient à une autre affaire.")
    _, project = _read_project(db, project_id)
    if project.status != "active":
        raise HTTPException(409, "Le projet n’est pas actif.")
    rows = _dialog_rows(db, project_id, command.questions)
    spans = dialog.interpret(command.text, rows, generate=_dialog_generate)
    db.rollback()
    _lock_active_project(db, project_id)
    rows = _dialog_rows(db, project_id, command.questions)
    stamp = autonomy.time.time()
    now = current_time(audits.settings(db.get(Schedule, project_id)), stamp)
    scope = project_scope(db, project_id)
    result = []
    phase_answered = False
    with Brain() as brain:
        matches = question_sources.search(db, brain, scope, [rows[index] for index in spans])
        for index, row in enumerate(rows):
            change, clarification = dialog.build_change(
                db, project_id, row, spans[index], now, matches.get(row.key, {})
            ) if index in spans else (None, {"message": "Quelle réponse concerne cette question ?"})
            if change is not None:
                data = memory.apply_change(db, brain, scope, row, change, stamp)
                phase_answered |= data["id"] == "audit-phase-unknown" and data["status"] == "resolved"
                prepared = proposals.from_reply(db, brain, scope, row, data, stamp)
                item = {"key": row.key, "revision": row.revision, "value": data}
                if prepared is not None:
                    item["proposal_id"] = prepared.id
                result.append(item)
            else:
                result.append({"key": row.key, "revision": row.revision, "clarification": clarification})
    if phase_answered:
        db.execute(update(State).where(State.project_id == project_id, State.mode != "off",
            State.paused.is_(False), State.status.in_(("ready", "partial")), State.next_due > stamp)
            .values(next_due=stamp))
    db.commit()
    return {"project_id": project_id, "items": result}


def _proposal(db, project_id, proposal_id):
    row = db.get(Proposal, (project_id, proposal_id))
    if row is None:
        raise HTTPException(404, "Proposition introuvable dans ce projet.")
    return row


@router.get("/proposals")
def read_proposals(project_id: str, limit: int = Query(20, ge=1, le=50),
                   offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    scope = project_scope(db, project_id)
    rows = db.scalars(select(Proposal).where(Proposal.project_id == project_id)
                      .order_by(Proposal.created_at.desc(), Proposal.id.desc()).offset(offset).limit(limit))
    with Brain() as brain:
        return {"items": [proposals.view(db, brain, scope, row, check_impact=False) for row in rows]}


@router.get("/proposals/{proposal_id}")
def read_proposal(project_id: str, proposal_id: str, db: Session = Depends(get_db)):
    scope = project_scope(db, project_id)
    row = _proposal(db, project_id, proposal_id)
    with Brain() as brain:
        return proposals.view(db, brain, scope, row)


@router.get("/proposals/{proposal_id}/history")
def proposal_history(project_id: str, proposal_id: str,
                     limit: int = Query(30, ge=1, le=100), offset: int = Query(0, ge=0),
                     db: Session = Depends(get_db)):
    require_project_access(project_id)
    _proposal(db, project_id, proposal_id)
    rows = db.scalars(select(ProposalEvent).where(ProposalEvent.project_id == project_id,
                      ProposalEvent.proposal_id == proposal_id)
                      .order_by(ProposalEvent.revision.desc()).offset(offset).limit(limit))
    return {"items": [{"revision": item.revision, **item.data} for item in rows]}


@router.post("/proposals")
def prepare_proposal(project_id: str, command: proposals.Prepare, db: Session = Depends(get_db)):
    _lock_active_project(db, project_id)
    scope = project_scope(db, project_id)
    with Brain() as brain:
        row = proposals.prepare(db, brain, scope, command, autonomy.time.time())
        result = proposals.view(db, brain, scope, row, check_impact=False)
        db.commit()
    return result


@router.post("/proposals/{proposal_id}/decision")
def decide_proposal(project_id: str, proposal_id: str, command: proposals.Decision,
                    db: Session = Depends(get_db)):
    _lock_active_project(db, project_id)
    scope = project_scope(db, project_id)
    row = _proposal(db, project_id, proposal_id)
    with Brain() as brain:
        proposals.decide(db, brain, scope, row, command, autonomy.time.time())
        result = proposals.view(db, brain, scope, row, check_impact=False)
        db.commit()
    return result


@router.post("/proposals/{proposal_id}/correction")
def correct_proposal(project_id: str, proposal_id: str, command: proposals.Correct,
                     db: Session = Depends(get_db)):
    _lock_active_project(db, project_id)
    scope = project_scope(db, project_id)
    row = _proposal(db, project_id, proposal_id)
    with Brain() as brain:
        replacement = proposals.correct(db, brain, scope, row, command, autonomy.time.time())
        result = proposals.view(db, brain, scope, replacement, check_impact=False)
        db.commit()
    return result


@router.post("/proposals/{proposal_id}/reversal")
def reverse_proposal(project_id: str, proposal_id: str, db: Session = Depends(get_db)):
    _lock_active_project(db, project_id)
    scope = project_scope(db, project_id)
    row = _proposal(db, project_id, proposal_id)
    with Brain() as brain:
        replacement = proposals.reverse(db, brain, scope, row, autonomy.time.time())
        result = proposals.view(db, brain, scope, replacement, check_impact=False)
        db.commit()
    return result
