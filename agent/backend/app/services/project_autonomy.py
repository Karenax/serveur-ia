"""Scoped projection with durable observations, fenced jobs and one small local AI call at a time."""
from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timezone
import http.client
import json
import logging
import os
import re
import threading
import time
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import func, or_, select, text, update

from ..db import SessionLocal
from ..models import Project
from ..project_autonomy_models import (
    ProjectAutonomyAudit as Audit,
    ProjectAutonomyAuditRequest as AuditRequest,
    ProjectAutonomyCircuit as Circuit,
    ProjectAutonomyControl as Control,
    ProjectAutonomyEngineSlice as EngineSlice,
    ProjectAutonomyNote as Note,
    ProjectAutonomyState as State,
    ProjectAutonomySchedule as Schedule,
)
from . import project_autonomy_audits as audits
from . import project_autonomy_calendar as calendar
from . import project_autonomy_inputs as inputs
from . import project_brief
from . import project_delivery_summary
from . import project_autonomy_memory as memory
from . import project_autonomy_solicitations as solicitations
from . import project_audit_reading as audit_reading
from .project_operator import configured_operator, current_operator, require_project_access

logger = logging.getLogger(__name__)

IDLE_SECONDS = 30
ADMISSION_SECONDS = 1
LEASE_SECONDS = 120
RENEW_INTERVAL_SECONDS = 20
RECONCILE_SECONDS = 45
MAX_FAILURES = 2
# Bump only the published-note digest, never the reading policy: an old brief is
# recomputed after deployment even when its sources are unchanged.
NOTE_DIGEST_VERSION = 3
# Deterministic delivery facts are rebuilt from every relevant documentary piece:
# no count, page or character ceiling silently drops a verified proof. A mail body
# is not a documentary piece, so ``body_text`` stays out; the documents attached
# to a mail remain readable.
DELIVERY_KINDS = frozenset({
    "attachment_text", "document_page", "document_text", "note_text", "published_note_text",
    "sheet_row", "ocr",
})
# Acronyms label file names such as ``BLCLIENT-26-12345.pdf``, ``LOP_points.xlsx``
# or ``DCE-26-0142.pdf``: a word boundary never follows the acronym there.
DELIVERY_ACRONYM = re.compile(
    r"(?<![A-Za-z0-9])(?:DCE|LOP|BL|PO|CE)"
    r"(?=\d|$|[^A-Za-z0-9]|[A-Z]{2,}[^A-Za-z0-9]\d)")
DELIVERY_WORD = re.compile(
    r"(?i)\b(?:d[ée]claration|conformit[ée]|livraison|commande|bon\s+de\s+livraison|"
    r"purchase\s+order|r[ée]ception)\b")


_STOP = threading.Event()
_WAKE = threading.Event()
_DELTA = threading.Event()
_LIFECYCLE = threading.Lock()
_thread = None
_PROGRESS = ContextVar("project_analysis_progress", default=None)

REASONS = {
    "interactive": "L’analyse reprendra lorsque le moteur sera disponible.",
    "budget": "Le temps réservé aux analyses de fond est utilisé. Reprise différée.",
    "model": "Le moteur local n’est pas disponible. Aucun service externe ne sera sollicité.",
    "source": "Des informations du projet ont changé. Une nouvelle vérification est nécessaire.",
    "processing": "Un passage est en cours de vérification.",
    "model_error": "Certains passages n’ont pas pu être vérifiés. Les informations confirmées restent visibles.",
    "inputs": "Les informations du projet n’ont pas pu être vérifiées.",
}


@dataclass(frozen=True)
class Claim:
    project_id: str
    token: str
    revision: int
    mode: str


class ProjectYielded(RuntimeError):
    """A conversation took priority over an admitted analysis."""


def available():
    if os.environ.get("AGENT_START_WORKERS") == "0" or os.environ.get("AGENT_PROJECT_AUTONOMY_ENABLED") == "0":
        return False
    groups = os.environ.get("AGENT_WORKER_GROUPS")
    if groups is None:
        return True
    from kiara_shared.agent_workers import validate_groups
    return "knowledge" in validate_groups(json.loads(groups))


def notify_delta():
    """Wake after commits, with periodic reconciliation if a notification is lost."""
    _DELTA.set()
    _WAKE.set()


def _write_lock(db):
    db.execute(text("BEGIN IMMEDIATE"))


def _clear_lease(row):
    row.lease, row.lease_until = None, 0


def _effective_mode(db, row):
    if row.mode == "off" and audits.pending(db, row.project_id) is not None:
        return "observe"
    return row.mode


def _valid(row, claim, instant):
    return (row is not None and row.revision == claim.revision and row.lease == claim.token
            and row.lease_until > instant and not row.paused)


def _guard(db, claim, now):
    if _STOP.is_set() or not available():
        return None
    row = db.get(State, claim.project_id)
    project = db.get(Project, claim.project_id)
    if not (_valid(row, claim, now) and project and project.status == "active"
            and _effective_mode(db, row) == claim.mode):
        return None
    operator = configured_operator()
    if operator.role == "reader" or (operator.project_ids is not None and claim.project_id not in operator.project_ids):
        return None
    return row


def claim_due(now):
    operator = configured_operator()
    if operator.role == "reader":
        return None
    with SessionLocal() as db:
        _write_lock(db)
        # One job across the local engine, even with separate processes sharing
        # this ERP. Expired attempts retain their cursor; no old owner can commit.
        if db.scalar(select(State.project_id).where(State.lease_until > now).limit(1)) is not None:
            return None
        db.execute(update(EngineSlice).where(EngineSlice.outcome == "reserved")
                   .values(outcome="abandoned", seconds=0))
        pending = select(Audit.id).where(Audit.project_id == State.project_id, Audit.status == "pending").exists()
        served = (select(EngineSlice.project_id, func.max(EngineSlice.started_at).label("last_served"))
                  .where(EngineSlice.started_at > now - 86400, EngineSlice.seconds > 0)
                  .group_by(EngineSlice.project_id).subquery())
        query = select(State).join(Project, Project.id == State.project_id).where(
            or_(State.mode != "off", pending), State.paused.is_(False),
            Project.status == "active", or_(State.next_due <= now, State.status == "waiting_budget"))
        if operator.project_ids is not None:
            query = query.where(State.project_id.in_(operator.project_ids))
        query = query.outerjoin(served, served.c.project_id == State.project_id)
        row = db.scalar(query.order_by(served.c.last_served.asc().nulls_first(), State.next_due, State.project_id).limit(1))
        if row is None:
            db.commit()
            return None
        if row.mode != "off":
            audits.check_schedule(db, row, now)
        row.lease, row.lease_until = uuid4().hex, now + LEASE_SECONDS
        claim = Claim(row.project_id, row.lease, row.revision, _effective_mode(db, row))
        db.commit()
        return claim


def _release(row, now, status, reason="", delay=0):
    row.status, row.reason, row.next_due = status, reason, now + delay
    _clear_lease(row)


def _locked(claim, clock, advance):
    with SessionLocal() as db:
        _write_lock(db)
        now = clock()
        row = _guard(db, claim, now)
        if row is None:
            return False
        advance(db, row, now)
        db.commit()
        return True


def _defer(claim, clock, status, reason="", delay=0):
    def advance(db, row, now):
        if status == "failed":
            audits.finish(audits.pending(db, row.project_id), now, "failed")
        _release(row, now, status, reason, delay)
    return _locked(claim, clock, advance)


def initialize_policy(db, project_id, status):
    """Seed follow-up within the transaction that creates the project."""
    if status != "active" or not available() or db.get(State, project_id) is not None:
        return
    actor = current_operator()
    if actor.role == "reader":
        return
    row = State(project_id=project_id, mode="off", paused=False, revision=0)
    db.add(row)
    db.flush()
    _apply_control(db, row, "policy", "propose", actor, time.time(), None)


def _apply_control(db, row, action, mode, actor, now, active_audit):
    project_id = row.project_id
    row.revision += 1
    if action == "policy":
        previous_mode = row.mode
        memory.keep_initial_level(db, project_id, row.mode, actor.id, now)
        row.mode, row.paused = mode, False
        audits.finish(active_audit, now, "cancelled")
        db.flush()
        if mode != "off":
            audits.schedule(db, project_id, now).checked_at = now
            audits.request(db, project_id, now, ("initial" if previous_mode == "off" else "policy",))
        row.complete_fingerprint = ""
        row.work, row.cursor, row.lot_failures = {}, 0, 0
    elif action == "pause":
        row.paused = True
        audits.finish(active_audit, now, "cancelled")
    elif action == "resume":
        row.paused = False
        if row.mode != "off":
            audits.schedule(db, project_id, now).checked_at = now
            audits.request(db, project_id, now, ("resume",))
    # A running request keeps its physical reservation until it returns or
    # expires. Policy revision fencing prevents it from publishing or applying
    # a candidate after pause, stop or changing opt-in.
    row.status = "disabled" if row.mode == "off" else "paused" if row.paused else "queued"
    row.reason, row.next_due = "", now
    db.add(Control(project_id=project_id, revision=row.revision, actor=actor.id, action=action,
                   mode=row.mode, paused=row.paused, created_at=now))


def control(db, project_id, action, revision, mode=None, *, clock=time.time, request_id=None):
    actor = require_project_access(project_id, write=True)
    _write_lock(db)
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(404, "Projet introuvable")
    if action == "refresh" and request_id:
        receipt = db.get(AuditRequest, (project_id, request_id))
        if receipt is not None:
            audit_id = receipt.audit_id
            db.rollback()
            return audit_id
    row = db.get(State, project_id)
    if revision != (row.revision if row else 0):
        raise HTTPException(409, "Les réglages ont changé. Actualisez le projet.")
    if action not in {"policy", "pause", "resume", "refresh"}:
        raise ValueError("Commande de suivi inconnue")
    if action == "policy" and mode not in {"off", "observe", "propose"}:
        raise ValueError("Mode de suivi inconnu")
    if action == "policy" and mode == (row.mode if row else "off"):
        db.rollback()
        return
    if not available() and (action == "resume" or action == "refresh" or mode in {"observe", "propose"}):
        raise HTTPException(409, "Le suivi automatique est arrêté sur ce serveur.")
    if project.status != "active" and (action == "resume" or action == "refresh" or mode in {"observe", "propose"}):
        raise HTTPException(409, "Le projet n’est pas actif.")
    if row is None:
        if action not in {"policy", "refresh"}:
            raise HTTPException(409, "Activez d’abord le suivi automatique.")
        row = State(project_id=project_id, mode="off", paused=False, revision=0)
        db.add(row)
        db.flush()
    now = clock()
    if action == "refresh":
        if row.paused:
            raise HTTPException(409, "Reprenez d’abord le suivi automatique.")
        existing = audits.pending(db, project_id)
        audit = audits.request(db, project_id, now, ("manual",), actor.id)
        if request_id:
            db.add(AuditRequest(project_id=project_id, request_id=request_id, audit_id=audit.id))
        if existing is None and row.lease_until <= now:
            row.work = {**(row.work or {}), "reconcile": True}
            row.status, row.reason, row.next_due = "queued", "", now
        audit_id = audit.id
        db.commit()
        _WAKE.set()
        return audit_id
    active_audit = audits.pending(db, project_id)
    if action in {"pause", "resume"} and row.mode == "off" and not (active_audit or row.paused):
        raise HTTPException(409, "Activez d’abord le suivi automatique.")
    if (action == "pause" and row.paused) or (action == "resume" and not row.paused):
        db.rollback()
        return

    _apply_control(db, row, action, mode, actor, now, active_audit)
    db.commit()
    _WAKE.set()


def _reserve(claim, clock):
    with SessionLocal() as db:
        _write_lock(db)
        now = clock()
        state = _guard(db, claim, now)
        if state is None:
            return None, 0
        circuit = db.get(Circuit, 1)
        if circuit and circuit.open_until > now:
            return "waiting_model", circuit.open_until - now
        state.lease_until = now + LEASE_SECONDS
        db.add(EngineSlice(id=claim.token, project_id=claim.project_id, started_at=now,
                           seconds=0, outcome="reserved"))
        db.commit()
        return "reserved", 0


def _record_engine(claim, now, kind, usage=None):
    """Record time actually spent so the next eligible project gets its turn."""
    with SessionLocal() as db:
        _write_lock(db)
        entry = db.get(EngineSlice, claim.token)
        if entry is None or entry.outcome != "reserved":
            return
        entry.outcome, entry.usage = kind, usage or {}
        entry.seconds = 0 if kind == "admission_refused" else max(1, now - entry.started_at)
        circuit = db.get(Circuit, 1)
        if circuit is None:
            circuit = Circuit(id=1, failures=0, open_until=0)
            db.add(circuit)
        if kind == "unavailable":
            circuit.failures += 1
            if circuit.failures >= 3:
                circuit.open_until = now + 900
        elif kind in {"success", "invalid"}:
            circuit.failures, circuit.open_until = 0, 0
        db.commit()


def _generate_with_lease(claim, clock, generate_response, gateway, messages):
    last_renewed = clock()

    def renew():
        nonlocal last_renewed
        now = clock()
        if now - last_renewed < RENEW_INTERVAL_SECONDS:
            return
        if not _locked(claim, clock, lambda db, row, instant: setattr(row, "lease_until", instant + LEASE_SECONDS)):
            raise inputs.InputsChanged
        last_renewed = now

    token = _PROGRESS.set(renew)
    try:
        return generate_response(gateway, messages)
    finally:
        _PROGRESS.reset(token)


def _last_resort_release(claim, clock):
    """When control fenced a completed call, release only its own reservation."""
    with SessionLocal() as db:
        _write_lock(db)
        row = db.get(State, claim.project_id)
        if row is not None and row.lease == claim.token:
            # Release no successor's lease. Retain the prior cursor and mode.
            _clear_lease(row)
            db.commit()


def _read_claim(claim, now):
    with SessionLocal() as db:
        row = _guard(db, claim, now)
        if row is None:
            return None
        return row.work or {}, row.cursor, row.head, row.complete_fingerprint


def _observe(project_id, mode, now, checkpoint=None):
    from app.db import SessionLocal as Brain
    from .progress_evidence import project_scope

    with SessionLocal() as db, Brain() as brain:
        scope = project_scope(db, project_id, worker=True)
        settings = audits.settings(db.get(Schedule, project_id))
        today = datetime.fromtimestamp(now, calendar.resolve_zone(settings["timezone"])).date().isoformat()
        return inputs.observation(db, brain, scope, mode, today=today, families=settings["families"], checkpoint=checkpoint)


def _plan(observation, previous, gateway):
    phase = observation["business_audit"]["phase"]["id"]
    # One key per piece and per resumable lot: a long document is never reduced to
    # its first and last characters, and an unchanged lot keeps its verified reading.
    lots = [{"ref": ref, "lot": index,
             "key": inputs.lot_key(ref, observation["mode"], phase, index)}
            for ref in observation["refs"]
            for index in range(inputs.lot_count(ref.get("text_chars", 0)))]
    keys = [entry["key"] for entry in lots]
    prior = previous.get("results", {})
    results = {key: prior[key] for key in keys if key in prior and prior[key]["valid"]}
    return {"observation": observation, "lots": lots, "keys": keys, "results": results,
            "gateway": bool(gateway)}


def reading_progress(work):
    keys, results = work.get("keys", ()), work.get("results", {})
    completed = sum(bool(results[key].get("valid")) for key in keys if key in results)
    failures = sum(not results[key].get("valid") for key in keys if key in results)
    return {"processed": completed, "total": len(keys), "remaining": len(keys) - completed, "failed": failures}


def _verified_sections(work):
    results = work.get("results", {})
    saved = [results[key] for key in work["keys"] if key in results]
    sections = []
    for kind in inputs.SECTION_KINDS:
        seen, items = set(), []
        for result in saved:
            for item in result.get("items", ()):
                if item["kind"] == kind and item["quote"] not in seen:
                    seen.add(item["quote"])
                    items.append(item)
        if items:
            sections.append({"kind": kind, "items": items})
    return sections


def _note_digest(data):
    """Version the published shape without touching the reading policy."""
    return inputs.digest([NOTE_DIGEST_VERSION, data])


def _content(work):
    o = work["observation"]
    results = work.get("results", {})
    verified = _verified_sections(work)
    # Every verified excerpt is kept, in section order: no byte budget, no
    # selection order and no omission count. The coverage alone reports a
    # partial reading, never an excerpt that was already revalidated.
    coverage = {**reading_progress(work),
                "limited": o["limited"] or any(results[key].get("limited") for key in work["keys"] if key in results),
                "pieces": (o.get("inventory") or {}).get("pieces"),
                "targets": (o.get("inventory") or {}).get("targets")}
    data = {**({"brief": work["brief"]} if work.get("brief") else {}),
            "metrics": o["metrics"], "sections": verified,
            "questions": inputs.questions(o), "findings": inputs.findings(o), "coverage": coverage,
            "business_audit": o.get("business_audit"),
            "families": o.get("families", list(audits.FAMILIES))}
    # Deterministic delivery facts never mix with excerpts or audit findings.
    summary = work.get("delivery_summary")
    if isinstance(summary, dict) and summary:
        data["delivery_summary"] = summary
        data["delivery_refs"] = work.get("delivery_refs") or []
    # Only the revalidated references of the pieces offered to the free reading
    # are kept: no document text is ever persisted with the note.
    audited = work.get("audited_refs")
    if audited:
        data["audited_refs"] = audited
    return data


def _check_audit_phase(db, project_id, work):
    from .project_audit_checks import current_phase

    phase = work["observation"]["business_audit"]["phase"]
    if current_phase(db, project_id) != phase:
        raise inputs.InputsChanged


def _resolve_documented_hours(db, row, now, data):
    """Look up a fact when the evidence changes, independently of contact hours."""
    if row.mode == "off" or "documents" not in data["families"]:
        return
    from app.db import SessionLocal as Brain
    from . import project_autonomy_proposals as proposals, project_autonomy_question_sources as sources
    from .progress_evidence import project_scope

    db.flush()
    questions = [q for q in db.scalars(memory.rows(db, row.project_id))
                 if q.detected and q.data.get("id") == "missing-remaining"
                 and q.data["status"] in {"open", "waiting", "deferred"} and not q.data.get("answer")]
    if not questions:
        return
    scope = project_scope(db, row.project_id, worker=True)
    with Brain() as brain:
        found = sources.search(db, brain, scope, questions)
        for question in questions:
            if sources.resolve(db, brain, scope, question, found.get(question.key, {}), now,
                               for_review=row.mode == "propose") and row.mode == "propose":
                proposals.from_reply(db, brain, scope, question, question.data, now)


def _publish(db, row, now, work, fingerprint, *, waiting_model=False):
    _check_audit_phase(db, row.project_id, work)
    data = _content(work)
    note = db.get(Note, (row.project_id, row.head)) if row.head else None
    coverage = data["coverage"]
    partial = bool(waiting_model or work.get("brief_failed") or coverage["limited"]
                   or coverage["remaining"] or coverage["failed"])
    previous = note.data.get("coverage", {}) if note else {}
    retain = bool(partial and note and note.data.get("brief") and not previous.get("limited")
                  and not previous.get("failed") and previous.get("processed") == previous.get("total"))
    if not retain:
        memory.reconcile(db, row.project_id, data["questions"], now, business=data["business_audit"])
        if row.complete_fingerprint != fingerprint and not partial:
            _resolve_documented_hours(db, row, now, data)
        digest = _note_digest(data)
        if note is None or note.digest != digest:
            row.head += 1
            db.add(Note(project_id=row.project_id, revision=row.head, created_at=now, observed_at=now,
                        digest=digest, input_fingerprint=fingerprint, data=data))
        row.complete_fingerprint = fingerprint
    audit = audits.pending(db, row.project_id)
    if audit is not None and retain and not waiting_model:
        audits.finish(audit, now, "partial", summary=audits.audit_summary(data, note.data))
    if audit is not None and not retain:
        summary = audits.audit_summary(data, note.data if note else None)
        from .project_autonomy_anticipation import evaluate

        summary["anticipation"] = evaluate(db, row.project_id, now, data, row.head,
                                           automatic_enabled=row.mode != "off" and not row.paused)
        if "weekly" in audit.triggers:
            baseline = audits.previous_weekly_note(db, audit, Note)
            summary["weekly_review"] = audits.weekly_review(data, baseline.data if baseline else None,
                                                            baseline.revision if baseline else None)
        audits.finish(audit, now, "partial" if partial else "completed", note_revision=row.head,
                      summary=summary)
    row.observed_at = now
    row.observed_fingerprint = fingerprint
    row.work, row.cursor, row.lot_failures = work, len(work["keys"]), 0
    if waiting_model:
        _release(row, now, "waiting_model", "model", RECONCILE_SECONDS)
    elif work.get("brief_failed") or data["coverage"]["failed"] or data["coverage"]["limited"]:
        _release(row, now, "partial", "model_error" if data["coverage"]["failed"] else "", RECONCILE_SECONDS)
    else:
        _release(row, now, "ready", "", RECONCILE_SECONDS)


def _observed(claim, clock, work, head, last_complete, gateway):
    try:
        fresh = _observe(claim.project_id, claim.mode, clock(), work.get("inventory_cursor", {}))
    except inputs.InventoryPending as pending:
        cursor_state = pending.checkpoint

        def save_inventory(db, row, now):
            row.work = {**work, "inventory_cursor": cursor_state}
            _release(row, now, "queued")
        return _locked(claim, clock, save_inventory)
    if "inventory_cursor" in work:
        # Metadata from earlier worker turns may have changed owner or revision.
        # Re-read it under current rights before passing a frozen catalog to inference.
        fresh = _observe(claim.project_id, claim.mode, clock())
        work = {key: value for key, value in work.items() if key != "inventory_cursor"}
    fingerprint = inputs.digest([fresh, bool(gateway)])
    old_fingerprint = inputs.digest([work.get("observation"), work.get("gateway")])
    chosen = work if fingerprint == old_fingerprint and not work.get("reconcile") else _plan(fresh, work, gateway)
    cursor = next((i for i, key in enumerate(chosen["keys"]) if key not in chosen["results"]), len(chosen["keys"]))
    waiting = bool(chosen["keys"] and not gateway and cursor < len(chosen["keys"]))
    changed = fingerprint not in (last_complete, old_fingerprint)
    if not waiting and cursor < len(chosen["keys"]):
        def prepared(db, row, now):
            if changed and audits.pending(db, row.project_id) is None:
                audits.request(db, row.project_id, now, ("change",))
            row.observed_at, row.observed_fingerprint = now, fingerprint
            row.work, row.cursor, row.lot_failures = chosen, cursor, 0
            _release(row, now, "queued")
        return _locked(claim, clock, prepared)

    if gateway and not waiting and not chosen.get("brief") and chosen.get("brief_failed", 0) <= clock():
        return _interpret(claim, clock, chosen, gateway, fingerprint, changed)

    # Reconciliation polling changes the schedule, not the note history.
    if fingerprint == last_complete and head and not work.get("reconcile"):
        def unchanged(db, row, now):
            if "inventory_cursor" in row.work:
                row.work = chosen
            _check_audit_phase(db, row.project_id, chosen)
            data = _content(chosen)
            note = db.get(Note, (row.project_id, row.head))
            audit = audits.pending(db, row.project_id)
            if audit is None and (note is None or note.digest != _note_digest(data)):
                audit = audits.request(db, row.project_id, now, ("recovery",))
            if audit is not None:
                _publish(db, row, now, chosen, fingerprint, waiting_model=waiting)
                return
            row.observed_at = now
            row.work = chosen
            memory.reconcile(db, row.project_id, data["questions"], now, business=data["business_audit"])
            status = "waiting_model" if waiting else "partial" if (
                chosen.get("brief_failed") or data["coverage"]["limited"] or data["coverage"]["failed"]) else "ready"
            _release(row, now, status, "model" if waiting else
                     ("model_error" if data["coverage"]["failed"] else ""), RECONCILE_SECONDS)
        return _locked(claim, clock, unchanged)
    def publish(db, row, now):
        if changed and audits.pending(db, row.project_id) is None:
            audits.request(db, row.project_id, now, ("change" if row.head else "initial",))
        _publish(db, row, now, chosen, fingerprint, waiting_model=waiting)
    return _locked(claim, clock, publish)


def _interpret(claim, clock, work, gateway, fingerprint, changed):
    """One cross-source reading, never inside a database write transaction."""
    from app.services import llm_activity, llm_usage
    from app.services.inference_scheduler import InferenceBusy

    with SessionLocal() as db:
        config = audits.settings(db.get(Schedule, claim.project_id))
    today = solicitations.current_time(config, clock()).date().isoformat()
    result = dict(work)
    result.pop("brief_failed", None)
    # Rebuild the deterministic delivery facts outside any write transaction and
    # before the model reservation: the prompt then receives a plain aggregate,
    # never raw document text.
    result.pop("delivery_summary", None)
    result.pop("delivery_refs", None)
    try:
        delivery, delivery_refs = _documentary_summary(claim, work)
    except inputs.InputsChanged:
        raise
    except (ValueError, KeyError, TypeError, IndexError, AttributeError):
        delivery, delivery_refs = {}, []
    if delivery:
        result["delivery_summary"] = delivery
        result["delivery_refs"] = delivery_refs
    # Re-read every authorized documentary piece inside the same local call: a
    # theme the first selection left uncited must stay readable. Only the proof
    # references of the offered pieces are kept; their text stays in the prompt.
    result.pop("audited_refs", None)
    try:
        offered, audited_refs = audit_reading.material(claim, work)
    except inputs.InputsChanged:
        raise
    except (ValueError, KeyError, TypeError, IndexError, AttributeError):
        offered, audited_refs = [], []
    if audited_refs:
        result["audited_refs"] = audited_refs
    with llm_activity.idle(IDLE_SECONDS) as idle:
        if not idle:
            return _defer(claim, clock, "waiting_idle", "interactive", delay=8)
        status, delay = _reserve(claim, clock)
        if status is None:
            return False
        if status != "reserved":
            return _defer(claim, clock, status, "model", delay)
        with llm_usage.collect() as receipts:
            try:
                content = _content(result)
                # The stored references stay internal: the prompt only carries
                # the piece text, and only for this one local call.
                content.pop("audited_refs", None)
                # The terminal task list stays private: it enters the synthesis only
                # here, never the published note nor the conversation reading.
                terminal = (result.get("observation") or {}).get("terminal_tasks")
                if terminal is not None:
                    content["terminal_tasks"] = terminal
                messages = project_brief.prompt(content, today)
                messages = audit_reading.augment(messages, content, offered, today=today)
                if work.get("brief_retry"):
                    messages[0]["content"] += (" Reprends le bilan complet en restant sur les faits, "
                                               "sans proposer de date.")
                result["brief"] = _generate_with_lease(
                    claim, clock, generate_brief, gateway, messages)
                outcome = "success"
            except ProjectYielded:
                retry, outcome = 0, "preempted"
            except (llm_activity.Deferred, InferenceBusy) as exc:
                retry = getattr(exc, "retry_after_seconds", 0)
                outcome = "admission_refused"
            except (OSError, http.client.HTTPException):
                outcome = "unavailable"
            except (ValueError, KeyError, TypeError, IndexError, AttributeError):
                outcome = "invalid"
    _record_engine(claim, clock(), outcome, llm_usage.summarize(receipts))
    if outcome in ("admission_refused", "preempted"):
        return _defer(claim, clock, "waiting_idle", "interactive", retry or 8)
    if _STOP.is_set():
        return False
    if outcome == "invalid" and not work.get("brief_retry"):
        def retry_brief(db, row, now):
            row.work = {**work, "brief_retry": True}
            row.cursor = len(work["keys"])
            _release(row, now, "queued", delay=2)
        return _locked(claim, clock, retry_brief)
    result.pop("brief_retry", None)
    if outcome != "success":
        result["brief_failed"] = clock() + 300
    # The model may have been running while a document was replaced or a task moved.
    fresh = _observe(claim.project_id, claim.mode, clock())
    if inputs.digest([fresh, bool(gateway)]) != fingerprint:
        raise inputs.InputsChanged

    def publish(db, row, now):
        if audits.pending(db, row.project_id) is None:
            trigger = "initial" if not row.head else "change" if changed else "recovery"
            audits.request(db, row.project_id, now, (trigger,))
        _publish(db, row, now, result, fingerprint, waiting_model=outcome == "unavailable")

    return _locked(claim, clock, publish)


def _get_proof(claim, ref):
    from app.db import SessionLocal as Brain
    from .progress_evidence import load_proof, project_scope

    with SessionLocal() as db, Brain() as brain:
        scope = project_scope(db, claim.project_id, worker=True)
        proof = load_proof(db, brain, scope, ref)
        if proof is None:
            raise inputs.InputsChanged
        return proof


def _delivery_candidate(ref):
    label = ref.get("label")
    return (ref.get("kind") in DELIVERY_KINDS and isinstance(label, str)
            and bool(DELIVERY_ACRONYM.search(label) or DELIVERY_WORD.search(label)))


def _page_index(ref):
    locator = ref.get("locator") or {}
    for field in ("ordinal", "physical_page", "printed_page", "document_part", "attachment_index"):
        value = locator.get(field)
        if type(value) is int:
            return value
        if isinstance(value, str) and value.isdigit():
            return int(value)
    return 0


def _documentary_summary(claim, work):
    """Rebuild the deterministic delivery facts from already verified pieces.

    Only relevant labels and documentary kinds are read, every source of the
    re-verified scope is treated, and pages are regrouped into one text per
    source before the summary is computed. No count, page or character limit
    drops a piece, and a proof is never skipped silently: the whole text of each
    proof is read or the reading fails explicitly. A lot still to process, a
    defective lot of one of these sources, or a lot whose own source cannot be
    determined refuses the summary, so a partial reading never produces a false
    total. A failed lot unrelated to the delivery sources (an offer workbook,
    for instance) no longer masks the BL, CE and LOP computations: the partial
    coverage stays visible in the returned facts.
    """
    progress = reading_progress(work)
    groups = {}
    for ref in work["observation"].get("refs") or []:
        if _delivery_candidate(ref):
            key = ref.get("root_id") or ref.get("source_id") or ref.get("artifact_id") or ""
            groups.setdefault(key, []).append(ref)
    if not groups:
        return {}, []
    # A lot still to process may belong to one of these sources: read the rest
    # of the inventory instead of publishing a total that could still change.
    if progress["remaining"] > progress["failed"]:
        return {}, []
    # A failed lot only refuses the summary when it concerns one of these
    # sources, or when its own source cannot be established at all.
    failed_refs = {entry.get("key"): entry.get("ref") for entry in work.get("lots") or ()}
    for key in work.get("keys") or ():
        result = (work.get("results") or {}).get(key)
        if not result or result.get("valid"):
            continue
        ref = failed_refs.get(key)
        source = ((ref.get("root_id") or ref.get("source_id") or ref.get("artifact_id") or "")
                  if isinstance(ref, dict) else "")
        if not source or source in groups:
            return {}, []
    from .progress_evidence import proof_reference

    ordered = sorted(groups, key=lambda key: ((groups[key][0].get("created_at") or ""), key), reverse=True)
    texts, refs = [], []
    for key in ordered:
        pages = sorted(groups[key], key=lambda ref: (_page_index(ref), ref.get("artifact_id") or ""))
        parts, proofs = [], []
        for ref in pages:
            proof = _get_proof(claim, ref)
            parts.append(proof.get("text") or "")
            proofs.append(proof_reference(proof))
        # A source is read as a whole document; its pages never become separate
        # texts. References are kept only for a source that actually held facts.
        text = "\n".join(parts)
        if not text.strip():
            continue
        texts.append(text)
        refs.extend(proofs)
    if not texts:
        return {}, []
    summary = project_delivery_summary.summarize(texts)
    if not isinstance(summary, dict) or not summary:
        return {}, []
    if progress["failed"]:
        # The delivery sources are complete, but the reading of the other pieces
        # is not: keep that partial coverage attached to the facts rather than
        # letting them look like a complete reading of the whole inventory.
        summary = {**summary, "reading_partial": True}
    return summary, refs


def generate(gateway, messages):
    return _completion(gateway, messages, deep=False)


def generate_brief(gateway, messages):
    # The whole evidence is read, even when it exceeds one transport request:
    # groups are read separately then regrouped into the global brief.
    from kiara_shared.agent_http import PROJECT_PROGRESS_MAX_BYTES

    from . import project_brief_batches

    return project_brief_batches.synthesize(
        messages, lambda batch: _completion(gateway, batch, deep=True),
        max_bytes=PROJECT_PROGRESS_MAX_BYTES)


def _read_brief_stream(reply, measured):
    """Keep the final answer only. A long reasoning trace need not fit in memory."""
    from app.services.llm_activity import Deferred

    parts, usage, stopped = [], {}, False
    renew = _PROGRESS.get()
    for line in reply:
        if _STOP.is_set():
            raise OSError("Arrêt du suivi")
        if not line.startswith(b"data:"):
            continue
        payload = line[5:].strip()
        if payload == b"[DONE]":
            if not stopped:
                raise inputs.InvalidResult
            measured({"usage": usage})
            return "".join(parts)
        event = json.loads(payload)
        if event.get("project_progress") is True:
            if renew:
                renew()
            continue
        error = event.get("error")
        if isinstance(error, dict) and error.get("code") == "interactive_busy":
            raise Deferred("Demande interactive prioritaire")
        if isinstance(error, dict) and error.get("code") == "project_yielded":
            raise ProjectYielded
        if error:
            raise OSError("Analyse interrompue")
        if event.get("usage"):
            usage = event["usage"]
        for choice in event.get("choices", []):
            delta = choice.get("delta") or {}
            if delta.get("tool_calls") or choice.get("finish_reason") not in (None, "stop"):
                raise inputs.InvalidResult
            content = delta.get("content")
            if renew and (content or delta.get("reasoning_content") or delta.get("reasoning")):
                renew()
            if content:
                parts.append(content)
            stopped |= choice.get("finish_reason") == "stop"
    raise inputs.InvalidResult


def _completion(gateway, messages, *, deep):
    from app.services.inference_scheduler import engine_key, lease
    from app.services.llm_activity import Deferred, foreground
    from app.services.llm_usage import observe_request
    from kiara_shared.agent_http import (
        PROJECT_PROGRESS_ERROR_BYTES, PROJECT_PROGRESS_MAX_BYTES,
    )

    # HTTPConnection does not follow redirects or honor ambient proxy settings.
    # An older gateway lacks this private route and cannot run a job accidentally.
    if gateway != inputs.local_gateway():
        raise OSError("Passerelle locale indisponible")
    payload = {"model": "fred-qwen", "messages": messages, "stream": True}
    if deep:
        payload.update(temperature=0.35, reasoning_effort="high",
                       chat_template_kwargs={"enable_thinking": True, "reasoning_effort": "high"})
    else:
        payload.update(temperature=0, reasoning_effort="none",
                       chat_template_kwargs={"enable_thinking": False})
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    # One full lot of a long piece travels with its locator; the reply stays short.
    if len(body) > PROJECT_PROGRESS_MAX_BYTES:
        raise inputs.InvalidResult
    with foreground(timeout=ADMISSION_SECONDS, cancel=_STOP, count_as_interaction=False), lease(
            engine_key(gateway), timeout=ADMISSION_SECONDS, cancel=_STOP):
        conn = http.client.HTTPConnection("127.0.0.1", urlsplit(gateway).port, timeout=LEASE_SECONDS)
        try:
            with observe_request("openai_compatible", "fred-qwen") as measured:
                conn.request("POST", "/v1/project-progress/completions", body,
                             {"Content-Type": "application/json", "Authorization": "Bearer " + os.environ["PB_API_KEY"]})
                with conn.getresponse() as reply:
                    if reply.status == 200 and (deep or reply.getheader("Content-Type", "").startswith("text/event-stream")):
                        return _read_brief_stream(reply, measured)
                    if reply.status != 200:
                        # Only an HTTP error body is read with a bound; a successful
                        # extraction reply is read in full below.
                        response = reply.read(PROJECT_PROGRESS_ERROR_BYTES + 1)
                        if reply.status == 429:
                            problem = json.loads(response).get("error") or {}
                            if problem.get("code") == "interactive_busy":
                                raise Deferred("Demande interactive prioritaire")
                            if problem.get("code") == "project_yielded":
                                raise ProjectYielded
                            seconds = problem.get("retry_after_seconds")
                            if problem.get("code") == "background_budget" and type(seconds) is int and 0 < seconds <= 3600:
                                raise Deferred("Budget horaire atteint", retry_after_seconds=seconds)
                        raise OSError("Passerelle locale indisponible")
                    parsed = json.loads(reply.read())
                    measured(parsed)
                choice = parsed["choices"][0]
                message = choice["message"]
                if choice.get("finish_reason") != "stop" or message.get("tool_calls"):
                    raise inputs.InvalidResult
                return message.get("content")
        finally:
            conn.close()


def _stored_lot(claim, clock, key, *, output=None):
    from app.db import SessionLocal as Brain
    from .progress_evidence import project_scope, proof_is_current

    def advance(db, row, now):
        with Brain() as brain:
            scope = project_scope(db, claim.project_id, worker=True)
            data = row.work
            if data["keys"][row.cursor] != key:
                raise inputs.InputsChanged
            _check_audit_phase(db, claim.project_id, data)
            if output is None:
                row.lot_failures += 1
                if row.lot_failures < MAX_FAILURES:
                    row.work = {**data, "retry_lot": key}
                    _release(row, now, "queued", "model_error", delay=10)
                    return
            result = output or {"valid": False, "items": []}
            valid_items = [item for item in result["items"] if proof_is_current(db, brain, scope, item["proof"])]
            if len(valid_items) != len(result["items"]):
                raise inputs.InputsChanged
            row.work = {**data, "results": {**data["results"], key: result}}
            row.work = {k: v for k, v in row.work.items() if k != "retry_lot"}
            row.cursor = next((i for i in range(row.cursor + 1, len(data["keys"]))
                               if data["keys"][i] not in row.work["results"]), len(data["keys"]))
            row.lot_failures = 0
            _release(row, now, "queued")
    return _locked(claim, clock, advance)


def _transport_fits(messages):
    """The whole request must stay within the private route body bound.

    Mirrors the non-deep payload built by ``_completion``: the selection request
    is checked before inference so an oversized offering falls back locally.
    """
    from kiara_shared.agent_http import PROJECT_PROGRESS_MAX_BYTES

    payload = {"model": "fred-qwen", "messages": messages, "stream": True,
               "temperature": 0, "reasoning_effort": "none",
               "chat_template_kwargs": {"enable_thinking": False}}
    return len(json.dumps(payload, ensure_ascii=False).encode("utf-8")) <= PROJECT_PROGRESS_MAX_BYTES


def _lot_messages(lot, mode, phase, retry):
    """Message choice for one lot: indexed rows first for workbooks, then quotes.

    A workbook table is offered row by row with its indices from the first pass,
    so a long follow-up line is never recopied nor split. The verbatim quotation
    path stays the second path, without duplicating dated rows.
    """
    if inputs.workbook_lot(lot):
        if not retry:
            messages, passages = inputs.indexed_retry(lot, phase)
            if messages and _transport_fits(messages):
                return messages, passages
        return inputs.prompt_for(lot, mode, phase, with_dates=False), None
    if retry:
        messages, passages = inputs.indexed_retry(lot, phase)
        return messages, passages
    return inputs.prompt_for(lot, mode, phase), None


def _model_lot(claim, clock, work, cursor, gateway):
    from app.services import llm_activity, llm_usage
    from app.services.inference_scheduler import InferenceBusy

    current = work["observation"]
    # A frozen plan read under another reading version is not a valid input:
    # restart the observation so former bridled selections are dropped.
    if current.get("reading_version") != inputs.READING_VERSION:
        raise inputs.InputsChanged
    entry = work["lots"][cursor]
    ref, key = entry["ref"], work["keys"][cursor]
    proof = _get_proof(claim, ref)
    lots = inputs.proof_lots(proof)
    # The frozen reading plan and the current piece must still agree lot for lot.
    if len(lots) != inputs.lot_count(ref.get("text_chars", 0)):
        raise inputs.InputsChanged
    index = entry["lot"]
    lot = lots[index]
    if index:
        # Re-offer the previous line or sentence as context, bounded by the
        # transport allowance. A verified quotation is never used as a boundary.
        # For a workbook, the re-offered row keeps its own line so no row is
        # merged with the first row of the next lot.
        overlap = inputs.preceding_context(lots[index - 1]["text"])
        separator = "\n" if overlap and inputs.workbook_lot(lot) else ""
        lot = {**lot, "text": overlap + separator + lot["text"]}
    if not lot["text"].strip():
        return _stored_lot(claim, clock, key, output={"valid": True, "items": [], "limited": False})

    phase = current["business_audit"]["phase"]["id"]
    messages, passages = _lot_messages(lot, claim.mode, phase, work.get("retry_lot") == key)
    if not messages:
        return _stored_lot(claim, clock, key)
    with llm_activity.idle(IDLE_SECONDS) as idle:
        if not idle:
            return _defer(claim, clock, "waiting_idle", "interactive", delay=8)
        status, delay = _reserve(claim, clock)
        if status is None:
            return False
        if status == "waiting_model":
            return _defer(claim, clock, status, "model", delay)
        with llm_usage.collect() as receipts:
            try:
                raw = _generate_with_lease(claim, clock, generate, gateway, messages)
                outcome, retry = "success", 0
            except ProjectYielded:
                outcome, retry = "preempted", 0
            except (llm_activity.Deferred, InferenceBusy) as exc:
                outcome, retry = "admission_refused", getattr(exc, "retry_after_seconds", 0)
            except (OSError, http.client.HTTPException):
                outcome, retry = "unavailable", 60
            except (ValueError, KeyError, TypeError, IndexError, AttributeError):
                outcome, retry = "invalid", 0

    # Release the interactive resource before validating/persisting results.
    if outcome == "success":
        try:
            items = inputs.checked_selection(raw, proof, lot["text"], passages=passages)
        except inputs.InvalidResult:
            outcome = "invalid"
    _record_engine(claim, clock(), outcome, llm_usage.summarize(receipts))
    if outcome in ("admission_refused", "preempted"):
        return _defer(claim, clock, "waiting_idle", "interactive", retry or 8)
    if outcome == "unavailable":
        observation = work["observation"]
        fingerprint = inputs.digest([observation, work["gateway"]])
        return _locked(claim, clock, lambda db, row, now: _publish(
            db, row, now, work, fingerprint, waiting_model=True))
    if outcome == "invalid":
        return _stored_lot(claim, clock, key)

    if _STOP.is_set():
        return False
    # Even a readable proof may have moved during inference, including when
    # the model returned no quotes. Do not mark that frozen lot as complete.
    _get_proof(claim, ref)
    return _stored_lot(claim, clock, key,
                       output={"valid": True, "items": items, "limited": False})


def process_next(clock=time.time):
    if not available() or _STOP.is_set():
        return False
    if _DELTA.is_set():
        _DELTA.clear()
        with SessionLocal() as db:
            instant = clock()
            # Wake reconciliations, not past the budget/backoff/pause. An archived
            # ERP project may still hold a ready schedule; bringing it forward
            # would make it appear due as soon as it is restored.
            db.execute(update(State)
                       .where(State.status.in_(("ready", "partial")), State.next_due > instant,
                              State.project_id.in_(select(Project.id).where(Project.status == "active")))
                       .values(next_due=instant))
            db.commit()
    claim = claim_due(clock())
    if claim is None:
        return False
    try:
        from .progress_evidence import worker_context

        with worker_context(claim.project_id):
            frozen = _read_claim(claim, clock())
            if frozen is None:
                return False
            work, cursor, head, last_complete = frozen
            gateway = inputs.local_gateway()
            if ("inventory_cursor" in work or work.get("observation", {}).get("policy_version") != inputs.POLICY_VERSION
                    or not work.get("keys") or cursor >= len(work["keys"]) or work.get("gateway") != bool(gateway)
                    or work.get("reconcile") or not gateway):
                return _observed(claim, clock, work, head, last_complete, gateway)
            return _model_lot(claim, clock, work, cursor, gateway)
    except inputs.InputsChanged:
        def restart(db, row, now):
            # Keep completed selections only as cache candidates for unchanged
            # primary refs. The next observation chooses the actual scope.
            row.work = {**{k: v for k, v in row.work.items() if k != "inventory_cursor"}, "reconcile": True}
            _release(row, now, "queued", "source", delay=1)
        return _locked(claim, clock, restart)
    except Exception as exc:
        # Never put raw model/transport errors, paths, prompts or tokens in
        # the user-visible note or the persisted exception.
        logger.warning("Suivi projet interrompu (%s)", type(exc).__name__)
        return _defer(claim, clock, "failed", "inputs", delay=60)
    finally:
        _last_resort_release(claim, clock)


def solicitation_tick(now, after=""):
    from app.db import SessionLocal as Brain
    from .progress_evidence import project_scope, worker_context

    operator = configured_operator()
    if not available() or _STOP.is_set() or operator.role == "reader":
        return ""
    with SessionLocal() as db:
        _write_lock(db)
        query = select(State).join(Project, Project.id == State.project_id).where(
            State.project_id > after, State.mode != "off", State.paused.is_(False), Project.status == "active")
        if operator.project_ids is not None:
            query = query.where(State.project_id.in_(operator.project_ids))
        state = db.scalar(query.order_by(State.project_id).limit(1))
        if state is None:
            return ""
        project_id = state.project_id
        with worker_context(project_id), Brain() as brain:
            scope = project_scope(db, project_id, worker=True)
            settings = audits.settings(db.get(Schedule, project_id))
            solicitations.publish(db, brain, scope, state, settings, now)
        db.commit()
        return project_id


def start_worker():
    global _thread
    with _LIFECYCLE:
        if os.environ.get("AGENT_TESTING") == "1" or not available() or (_thread and _thread.is_alive()):
            return
        _STOP.clear()
        _WAKE.clear()

        def run():
            after = ""
            next_contact = 0
            while not _STOP.is_set():
                _WAKE.clear()
                try:
                    more = process_next()
                except Exception as exc:
                    logger.warning("Suivi projet indisponible (%s)", type(exc).__name__)
                    more = False
                now = time.time()
                if now >= next_contact:
                    next_contact = now + 5
                    try:
                        after = solicitation_tick(now, after)
                    except Exception as exc:
                        after = ""
                        logger.warning("Sollicitations projet indisponibles (%s)", type(exc).__name__)
                _WAKE.wait(1 if more else 5)

        _thread = threading.Thread(target=run, daemon=True, name="project-autonomy")
        _thread.start()


def stop_worker():
    _STOP.set()
    _WAKE.set()
    if _thread and _thread is not threading.current_thread():
        _thread.join(timeout=3)


def iso(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat().replace("+00:00", "Z") if value is not None else None
