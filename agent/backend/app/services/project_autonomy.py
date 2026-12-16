"""Scoped projection with durable observations, fenced jobs and one small local AI call at a time."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import http.client
import json
import logging
import os
import threading
import time
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import or_, select, text, update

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
from . import project_autonomy_memory as memory
from . import project_autonomy_proposals as review
from . import project_autonomy_solicitations as solicitations
from .project_operator import configured_operator, current_operator, require_project_access

logger = logging.getLogger(__name__)

IDLE_SECONDS = 30
ADMISSION_SECONDS = 1
INFERENCE_SECONDS = 18
RESERVE_SECONDS = 30
LEASE_SECONDS = 120
BUDGET_SECONDS = 900
RECONCILE_SECONDS = 45
MAX_FAILURES = 2
MAX_SECTION_ITEMS = 5

_STOP = threading.Event()
_WAKE = threading.Event()
_DELTA = threading.Event()
_LIFECYCLE = threading.Lock()
_thread = None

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
        pending = select(Audit.id).where(Audit.project_id == State.project_id, Audit.status == "pending").exists()
        query = select(State).join(Project, Project.id == State.project_id).where(
            or_(State.mode != "off", pending), State.paused.is_(False),
            Project.status == "active", State.next_due <= now)
        if operator.project_ids is not None:
            query = query.where(State.project_id.in_(operator.project_ids))
        row = db.scalar(query.order_by(State.next_due, State.project_id).limit(1))
        if row is None:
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


def _reserve(claim, clock, *, deep=False):
    with SessionLocal() as db:
        _write_lock(db)
        now = clock()
        state = _guard(db, claim, now)
        if state is None:
            return None, 0
        circuit = db.get(Circuit, 1)
        if circuit and circuit.open_until > now:
            return "waiting_model", circuit.open_until - now
        charges = list(db.execute(select(EngineSlice.started_at, EngineSlice.seconds)
            .where(EngineSlice.started_at > now - 3600, EngineSlice.seconds > 0)
            .order_by(EngineSlice.started_at)))
        used = sum(row.seconds for row in charges)
        reserve = RESERVE_SECONDS
        if used + reserve > BUDGET_SECONDS:
            for stamp, value in charges:
                used -= value
                if used + reserve <= BUDGET_SECONDS:
                    return "waiting_budget", max(1, stamp + 3600 - now)
        if deep:
            # One analysis may use the remaining shared background time. The
            # original short claim remains the grace period for finalization.
            reserve = BUDGET_SECONDS - used
            state.lease_until = now + reserve + LEASE_SECONDS
        db.add(EngineSlice(id=claim.token, project_id=claim.project_id, started_at=now,
                           seconds=reserve, outcome="reserved"))
        db.commit()
        return "reserved", 0


def _record_engine(claim, now, kind, usage=None, *, deep=False):
    """Charge interrupted/uncertain calls in full; only known refusals cost zero."""
    with SessionLocal() as db:
        _write_lock(db)
        entry = db.get(EngineSlice, claim.token)
        if entry is None or entry.outcome != "reserved":
            return
        entry.outcome, entry.usage = kind, usage or {}
        if kind == "admission_refused":
            entry.seconds = 0
        elif deep:
            entry.seconds = max(1, now - entry.started_at)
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


def _observe(project_id, mode, now):
    from app.db import SessionLocal as Brain
    from .progress_evidence import project_scope

    with SessionLocal() as db, Brain() as brain:
        scope = project_scope(db, project_id, worker=True)
        settings = audits.settings(db.get(Schedule, project_id))
        today = datetime.fromtimestamp(now, calendar.resolve_zone(settings["timezone"])).date().isoformat()
        return inputs.observation(db, brain, scope, mode, today=today, families=settings["families"])


def _plan(observation, previous, gateway):
    catalog = [{"id": target["id"], "title": target["title"]} for target in observation["targets"]]
    phase = observation["business_audit"]["phase"]["id"]
    keys = [inputs.lot_key(ref, catalog, observation["mode"], phase) for ref in observation["refs"]]
    prior = previous.get("results", {})
    results = {key: prior[key] for key in keys if key in prior and prior[key]["valid"]}
    return {"observation": observation, "keys": keys, "results": results, "gateway": bool(gateway)}


def _content(work):
    o = work["observation"]
    results = work.get("results", {})
    saved = [results[key] for key in work["keys"] if key in results]
    sections = []
    for kind in inputs.SECTION_KINDS:
        seen, items = set(), []
        for result in saved:
            for item in result.get("items", ()):
                if item["kind"] == kind and item["quote"] not in seen and len(items) < MAX_SECTION_ITEMS:
                    seen.add(item["quote"])
                    items.append(item)
        if items:
            sections.append({"kind": kind, "items": items})
    coverage = {"processed": sum(result["valid"] for result in saved), "total": len(work["keys"]),
                "limited": o["limited"] or any(result.get("limited") for result in saved),
                "failed": sum(not result["valid"] for result in saved)}
    return {**({"brief": work["brief"]} if work.get("brief") else {}),
            "metrics": o["metrics"], "sections": sections, "questions": inputs.questions(o), "coverage": coverage,
            "business_audit": o.get("business_audit"),
            "families": o.get("families", list(audits.FAMILIES))}


def _check_audit_phase(db, project_id, work):
    from .project_audit_checks import current_phase

    phase = work["observation"]["business_audit"]["phase"]
    if current_phase(db, project_id) != phase:
        raise inputs.InputsChanged


def _publish(db, row, now, work, fingerprint, *, waiting_model=False):
    _check_audit_phase(db, row.project_id, work)
    data = _content(work)
    memory.reconcile(db, row.project_id, data["questions"], now, business=data["business_audit"])
    digest = inputs.digest(data)
    note = db.get(Note, (row.project_id, row.head)) if row.head else None
    if note is None or note.digest != digest:
        row.head += 1
        db.add(Note(project_id=row.project_id, revision=row.head, created_at=now, observed_at=now,
                    digest=digest, input_fingerprint=fingerprint, data=data))
    audit = audits.pending(db, row.project_id)
    if audit is not None:
        partial = (waiting_model or work.get("brief_failed") or data["coverage"]["failed"] or data["coverage"]["limited"]
                   or data["coverage"]["processed"] < data["coverage"]["total"])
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
    row.observed_fingerprint = row.complete_fingerprint = fingerprint
    row.work, row.cursor, row.lot_failures = work, len(work["keys"]), 0
    if waiting_model:
        _release(row, now, "waiting_model", "model", RECONCILE_SECONDS)
    elif work.get("brief_failed") or data["coverage"]["failed"] or data["coverage"]["limited"]:
        _release(row, now, "partial", "model_error" if data["coverage"]["failed"] else "", RECONCILE_SECONDS)
    else:
        _release(row, now, "ready", "", RECONCILE_SECONDS)


def _observed(claim, clock, work, head, last_complete, gateway):
    fresh = _observe(claim.project_id, claim.mode, clock())
    fingerprint = inputs.digest([fresh, bool(gateway)])
    old_fingerprint = inputs.digest([work.get("observation"), work.get("gateway")])
    chosen = work if fingerprint == old_fingerprint and not work.get("reconcile") else _plan(fresh, work, gateway)
    cursor = next((i for i, key in enumerate(chosen["keys"]) if key not in chosen["results"]), len(chosen["keys"]))
    waiting = bool(chosen["keys"] and not gateway and cursor < len(chosen["keys"]))
    changed = fingerprint != last_complete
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
            _check_audit_phase(db, row.project_id, chosen)
            data = _content(chosen)
            note = db.get(Note, (row.project_id, row.head))
            audit = audits.pending(db, row.project_id)
            if audit is None and (note is None or note.digest != inputs.digest(data)):
                audit = audits.request(db, row.project_id, now, ("recovery",))
            if audit is not None:
                _publish(db, row, now, chosen, fingerprint, waiting_model=waiting)
                return
            row.observed_at = now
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
    with llm_activity.idle(IDLE_SECONDS) as idle:
        if not idle:
            return _defer(claim, clock, "waiting_idle", "interactive", delay=8)
        status, delay = _reserve(claim, clock, deep=True)
        if status is None:
            return False
        if status != "reserved":
            return _defer(claim, clock, status, "budget" if status == "waiting_budget" else "model", delay)
        with llm_usage.collect() as receipts:
            try:
                messages = project_brief.prompt(_content(work), today)
                if work.get("brief_retry"):
                    messages[0]["content"] += " Reformule brièvement en restant sur les faits, sans proposer de date."
                result["brief"] = generate_brief(gateway, messages)
                outcome = "success"
            except (llm_activity.Deferred, InferenceBusy) as exc:
                retry = getattr(exc, "retry_after_seconds", 0)
                outcome = "admission_refused"
            except (OSError, http.client.HTTPException):
                outcome = "unavailable"
            except (ValueError, KeyError, TypeError, IndexError, AttributeError):
                outcome = "invalid"
    _record_engine(claim, clock(), outcome, llm_usage.summarize(receipts), deep=True)
    if outcome == "admission_refused":
        return _defer(claim, clock, "waiting_budget" if retry else "waiting_idle",
                      "budget" if retry else "interactive", retry or 8)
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


def generate(gateway, messages):
    return _completion(gateway, messages, deep=False)


def generate_brief(gateway, messages):
    text = _completion(gateway, messages, deep=True)
    return project_brief.clean(text, messages[1]["content"])


def _read_brief_stream(reply, measured):
    """Keep the final answer only. A long reasoning trace need not fit in memory."""
    parts, usage, stopped = [], {}, False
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
        if event.get("error"):
            raise OSError("Analyse interrompue")
        if event.get("usage"):
            usage = event["usage"]
        for choice in event.get("choices", []):
            delta = choice.get("delta") or {}
            if delta.get("tool_calls") or choice.get("finish_reason") not in (None, "stop"):
                raise inputs.InvalidResult
            if delta.get("content"):
                parts.append(delta["content"])
            stopped |= choice.get("finish_reason") == "stop"
    raise inputs.InvalidResult


def _completion(gateway, messages, *, deep):
    from app.services.inference_scheduler import engine_key, lease
    from app.services.llm_activity import Deferred, foreground
    from app.services.llm_usage import observe_request

    # HTTPConnection does not follow redirects or honor ambient proxy settings.
    # An older gateway lacks this private route and cannot run a job accidentally.
    if gateway != inputs.local_gateway():
        raise OSError("Passerelle locale indisponible")
    payload = {"model": "fred-qwen", "messages": messages}
    if deep:
        payload.update(stream=True, temperature=0.35, reasoning_effort="high",
                       chat_template_kwargs={"enable_thinking": True, "reasoning_effort": "high"})
    else:
        payload.update(max_tokens=640, temperature=0, reasoning_effort="none",
                       chat_template_kwargs={"enable_thinking": False})
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if len(body) > 24 * 1024:
        raise inputs.InvalidResult
    with foreground(timeout=ADMISSION_SECONDS, cancel=_STOP, count_as_interaction=False), lease(
            engine_key(gateway), timeout=ADMISSION_SECONDS, cancel=_STOP):
        conn = http.client.HTTPConnection("127.0.0.1", urlsplit(gateway).port, timeout=LEASE_SECONDS if deep else INFERENCE_SECONDS)
        try:
            with observe_request("openai_compatible", "fred-qwen") as measured:
                conn.request("POST", "/v1/project-progress/completions", body,
                             {"Content-Type": "application/json", "Authorization": "Bearer " + os.environ["PB_API_KEY"]})
                with conn.getresponse() as reply:
                    if deep and reply.status == 200:
                        return _read_brief_stream(reply, measured)
                    # Only short extraction responses and errors are buffered.
                    response = reply.read(64 * 1024 + 1)
                    if reply.status == 429:
                        problem = json.loads(response).get("error") or {}
                        if problem.get("code") == "interactive_busy":
                            raise Deferred("Demande interactive prioritaire")
                        seconds = problem.get("retry_after_seconds")
                        if problem.get("code") == "background_budget" and type(seconds) is int and 0 < seconds <= 3600:
                            raise Deferred("Budget horaire atteint", retry_after_seconds=seconds)
                    if reply.status != 200:
                        raise OSError("Passerelle locale indisponible")
                    if len(response) > 64 * 1024:
                        raise inputs.InvalidResult
                    parsed = json.loads(response)
                    measured(parsed)
                choice = parsed["choices"][0]
                message = choice["message"]
                if choice.get("finish_reason") != "stop" or message.get("tool_calls"):
                    raise inputs.InvalidResult
                return message.get("content")
        finally:
            conn.close()


def _stored_lot(claim, clock, key, *, output=None, proposals=()):
    from app.db import SessionLocal as Brain
    from .progress_evidence import project_scope, proof_is_current
    from .milestone_proposals import store_progress_date_candidates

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
                    _release(row, now, "queued", "model_error", delay=10)
                    return
            result = output or {"valid": False, "items": []}
            valid_items = [item for item in result["items"] if proof_is_current(db, brain, scope, item["proof"])]
            if len(valid_items) != len(result["items"]):
                raise inputs.InputsChanged
            if claim.mode == "propose" and proposals:
                store_progress_date_candidates(db, brain, scope, proposals)
                review.register_evidence_dates(db, brain, scope,
                    {(item["milestone_id"], item["date_type"], item["date"]) for item in proposals}, now)
            row.work = {**data, "results": {**data["results"], key: result}}
            row.cursor = next((i for i in range(row.cursor + 1, len(data["keys"]))
                               if data["keys"][i] not in row.work["results"]), len(data["keys"]))
            row.lot_failures = 0
            _release(row, now, "queued")
    return _locked(claim, clock, advance)


def _model_lot(claim, clock, work, cursor, gateway):
    from app.services import llm_activity, llm_usage
    from app.services.inference_scheduler import InferenceBusy

    current = work["observation"]
    ref, key = current["refs"][cursor], work["keys"][cursor]
    proof = _get_proof(claim, ref)
    windows, limited = inputs.proof_windows(proof)
    if not any(window.strip() for window in windows):
        return _stored_lot(claim, clock, key, output={"valid": True, "items": [], "limited": limited})

    messages = inputs.prompt_for(windows, current["targets"], claim.mode, current["business_audit"]["phase"]["id"])
    with llm_activity.idle(IDLE_SECONDS) as idle:
        if not idle:
            return _defer(claim, clock, "waiting_idle", "interactive", delay=8)
        status, delay = _reserve(claim, clock)
        if status is None:
            return False
        if status == "waiting_budget":
            return _defer(claim, clock, status, "budget", delay)
        if status == "waiting_model":
            return _defer(claim, clock, status, "model", delay)
        with llm_usage.collect() as receipts:
            try:
                raw = generate(gateway, messages)
                outcome, retry = "success", 0
            except (llm_activity.Deferred, InferenceBusy) as exc:
                outcome, retry = "admission_refused", getattr(exc, "retry_after_seconds", 0)
            except (OSError, http.client.HTTPException):
                outcome, retry = "unavailable", 60
            except (ValueError, KeyError, TypeError, IndexError, AttributeError):
                outcome, retry = "invalid", 0

    # Release the interactive resource before validating/persisting results.
    if outcome == "success":
        try:
            items, proposals = inputs.checked_selection(raw, proof, windows, current["targets"], claim.mode)
        except inputs.InvalidResult:
            outcome = "invalid"
    _record_engine(claim, clock(), outcome, llm_usage.summarize(receipts))
    if outcome == "admission_refused":
        return _defer(claim, clock, "waiting_budget" if retry else "waiting_idle",
                      "budget" if retry else "interactive", retry or 8)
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
                       output={"valid": True, "items": items, "limited": limited}, proposals=proposals)


def process_next(clock=time.time):
    if not available() or _STOP.is_set():
        return False
    if _DELTA.is_set():
        _DELTA.clear()
        with SessionLocal() as db:
            instant = clock()
            # Wake reconciliations, not past the budget/backoff/pause.
            db.execute(update(State).where(State.status.in_(("ready", "partial")), State.next_due > instant)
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
            if (work.get("observation", {}).get("policy_version") != inputs.POLICY_VERSION
                    or not work.get("keys") or cursor >= len(work["keys"]) or work.get("gateway") != bool(gateway)
                    or work.get("reconcile") or not gateway):
                return _observed(claim, clock, work, head, last_complete, gateway)
            return _model_lot(claim, clock, work, cursor, gateway)
    except inputs.InputsChanged:
        def restart(db, row, now):
            # Keep completed selections only as cache candidates for unchanged
            # primary refs. The next observation chooses the actual scope.
            row.work = {**row.work, "reconcile": True}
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
