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
from sqlalchemy import select, text, update

from ..db import SessionLocal
from ..models import Project
from ..project_autonomy_models import (
    ProjectAutonomyCircuit as Circuit,
    ProjectAutonomyControl as Control,
    ProjectAutonomyEngineSlice as EngineSlice,
    ProjectAutonomyNote as Note,
    ProjectAutonomyState as State,
)
from . import project_autonomy_inputs as inputs
from .project_operator import configured_operator, require_project_access

logger = logging.getLogger(__name__)

IDLE_SECONDS = 30
ADMISSION_SECONDS = 1
INFERENCE_SECONDS = 18
RESERVE_SECONDS = 30
LEASE_SECONDS = 90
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


def _valid(row, claim, instant):
    return (row is not None and row.revision == claim.revision and row.lease == claim.token
            and row.lease_until > instant and row.mode == claim.mode and not row.paused)


def _guard(db, claim, now):
    if _STOP.is_set() or not available():
        return None
    row = db.get(State, claim.project_id)
    project = db.get(Project, claim.project_id)
    if not (_valid(row, claim, now) and project and project.status == "active"):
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
        query = select(State).join(Project, Project.id == State.project_id).where(
            State.mode != "off", State.paused.is_(False), Project.status == "active", State.next_due <= now)
        if operator.project_ids is not None:
            query = query.where(State.project_id.in_(operator.project_ids))
        row = db.scalar(query.order_by(State.next_due, State.project_id).limit(1))
        if row is None:
            return None
        row.lease, row.lease_until = uuid4().hex, now + LEASE_SECONDS
        claim = Claim(row.project_id, row.lease, row.revision, row.mode)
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
    return _locked(claim, clock, lambda db, row, now: _release(row, now, status, reason, delay))


def control(db, project_id, action, revision, mode=None, *, clock=time.time):
    actor = require_project_access(project_id, write=True)
    _write_lock(db)
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(404, "Projet introuvable")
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
        if action != "policy":
            raise HTTPException(409, "Activez d’abord le suivi automatique.")
        row = State(project_id=project_id, mode="off", paused=False, revision=0)
        db.add(row)
        db.flush()
    if action != "policy" and row.mode == "off":
        raise HTTPException(409, "Activez d’abord le suivi automatique.")
    if action == "refresh":
        if row.paused:
            raise HTTPException(409, "Reprenez d’abord le suivi automatique.")
        if row.lease and row.lease_until > clock():
            db.rollback()
            return
    if (action == "pause" and row.paused) or (action == "resume" and not row.paused):
        db.rollback()
        return

    now = clock()
    row.revision += 1
    if action == "policy":
        row.mode, row.paused = mode, False
        row.complete_fingerprint = ""
        row.work, row.cursor, row.lot_failures = {}, 0, 0
    elif action == "pause":
        row.paused = True
    elif action == "resume":
        row.paused = False
    else:
        row.complete_fingerprint = ""
        row.cursor, row.lot_failures = 0, 0
        row.work = {**(row.work or {}), "reconcile": True}
    # A running request keeps its physical reservation until it returns or
    # expires. Policy revision fencing prevents it from publishing or applying
    # a candidate after pause, stop or changing opt-in.
    row.status = "disabled" if row.mode == "off" else "paused" if row.paused else "queued"
    row.reason, row.next_due = "", now
    db.add(Control(project_id=project_id, revision=row.revision, actor=actor.id, action=action,
                   mode=row.mode, paused=row.paused, created_at=now))
    db.commit()
    _WAKE.set()


def _reserve(claim, clock):
    with SessionLocal() as db:
        _write_lock(db)
        now = clock()
        if _guard(db, claim, now) is None:
            return None, 0
        circuit = db.get(Circuit, 1)
        if circuit and circuit.open_until > now:
            return "waiting_model", circuit.open_until - now
        charges = list(db.execute(select(EngineSlice.started_at, EngineSlice.seconds)
            .where(EngineSlice.started_at > now - 3600, EngineSlice.seconds > 0)
            .order_by(EngineSlice.started_at)))
        used = sum(row.seconds for row in charges)
        if used + RESERVE_SECONDS > BUDGET_SECONDS:
            for stamp, value in charges:
                used -= value
                if used + RESERVE_SECONDS <= BUDGET_SECONDS:
                    return "waiting_budget", max(1, stamp + 3600 - now)
        db.add(EngineSlice(id=claim.token, project_id=claim.project_id, started_at=now,
                           seconds=RESERVE_SECONDS, outcome="reserved"))
        db.commit()
        return "reserved", 0


def _record_engine(claim, now, kind, usage=None):
    """Charge interrupted/uncertain calls in full; only known refusals cost zero."""
    with SessionLocal() as db:
        _write_lock(db)
        entry = db.get(EngineSlice, claim.token)
        if entry is None or entry.outcome != "reserved":
            return
        entry.outcome, entry.usage = kind, usage or {}
        if kind == "admission_refused":
            entry.seconds = 0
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


def _observe(project_id, mode):
    from app.db import SessionLocal as Brain
    from .progress_evidence import project_scope

    with SessionLocal() as db, Brain() as brain:
        scope = project_scope(db, project_id, worker=True)
        return inputs.observation(db, brain, scope, mode)


def _plan(observation, previous, gateway):
    catalog = [{"id": target["id"], "title": target["title"]} for target in observation["targets"]]
    keys = [inputs.lot_key(ref, catalog, observation["mode"]) for ref in observation["refs"]]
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
    return {"metrics": o["metrics"], "sections": sections, "questions": inputs.questions(o), "coverage": coverage}


def _publish(db, row, now, work, fingerprint, *, waiting_model=False):
    data = _content(work)
    digest = inputs.digest(data)
    note = db.get(Note, (row.project_id, row.head)) if row.head else None
    if note is None or note.digest != digest:
        row.head += 1
        db.add(Note(project_id=row.project_id, revision=row.head, created_at=now, observed_at=now,
                    digest=digest, input_fingerprint=fingerprint, data=data))
    row.observed_at = now
    row.observed_fingerprint = row.complete_fingerprint = fingerprint
    row.work, row.cursor, row.lot_failures = work, len(work["keys"]), 0
    if waiting_model:
        _release(row, now, "waiting_model", "model", RECONCILE_SECONDS)
    elif data["coverage"]["failed"] or data["coverage"]["limited"]:
        _release(row, now, "partial", "model_error" if data["coverage"]["failed"] else "", RECONCILE_SECONDS)
    else:
        _release(row, now, "ready", "", RECONCILE_SECONDS)


def _observed(claim, clock, work, head, last_complete, gateway):
    fresh = _observe(claim.project_id, claim.mode)
    fingerprint = inputs.digest([fresh, bool(gateway)])
    old_fingerprint = inputs.digest([work.get("observation"), work.get("gateway")])
    chosen = work if fingerprint == old_fingerprint and not work.get("reconcile") else _plan(fresh, work, gateway)
    cursor = next((i for i, key in enumerate(chosen["keys"]) if key not in chosen["results"]), len(chosen["keys"]))
    waiting = bool(chosen["keys"] and not gateway and cursor < len(chosen["keys"]))
    if not waiting and cursor < len(chosen["keys"]):
        def prepared(db, row, now):
            row.observed_at, row.observed_fingerprint = now, fingerprint
            row.work, row.cursor, row.lot_failures = chosen, cursor, 0
            _release(row, now, "queued")
        return _locked(claim, clock, prepared)

    # Reconciliation polling changes the schedule, not the note history.
    if fingerprint == last_complete and head and not work.get("reconcile"):
        def unchanged(db, row, now):
            row.observed_at = now
            status = "waiting_model" if waiting else "partial" if (
                _content(chosen)["coverage"]["limited"] or _content(chosen)["coverage"]["failed"]) else "ready"
            _release(row, now, status, "model" if waiting else
                     ("model_error" if _content(chosen)["coverage"]["failed"] else ""), RECONCILE_SECONDS)
        return _locked(claim, clock, unchanged)
    return _locked(claim, clock, lambda db, row, now: _publish(db, row, now, chosen, fingerprint, waiting_model=waiting))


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
    from app.services.inference_scheduler import engine_key, lease
    from app.services.llm_activity import Deferred, foreground
    from app.services.llm_usage import observe_request

    # HTTPConnection does not follow redirects or honor ambient proxy settings.
    # An older gateway lacks this private route and cannot run a job accidentally.
    if gateway != inputs.local_gateway():
        raise OSError("Passerelle locale indisponible")
    payload = {"model": "fred-qwen", "messages": messages, "max_tokens": 640, "temperature": 0,
               "reasoning_effort": "none", "chat_template_kwargs": {"enable_thinking": False}}
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if len(body) > 24 * 1024:
        raise inputs.InvalidResult
    with foreground(timeout=ADMISSION_SECONDS, cancel=_STOP, count_as_interaction=False), lease(
            engine_key(gateway), timeout=ADMISSION_SECONDS, cancel=_STOP):
        conn = http.client.HTTPConnection("127.0.0.1", urlsplit(gateway).port, timeout=INFERENCE_SECONDS)
        try:
            with observe_request("openai_compatible", "fred-qwen") as measured:
                conn.request("POST", "/v1/project-progress/completions", body,
                             {"Content-Type": "application/json", "Authorization": "Bearer " + os.environ["PB_API_KEY"]})
                with conn.getresponse() as reply:
                    # All output is short; never accept an oversized or partial reply.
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

    messages = inputs.prompt_for(windows, current["targets"], claim.mode)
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
        return _defer(claim, clock, "waiting_model", "model", delay=retry)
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
            if (not work.get("keys") or cursor >= len(work["keys"]) or work.get("gateway") != bool(gateway)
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


def start_worker():
    global _thread
    with _LIFECYCLE:
        if os.environ.get("AGENT_TESTING") == "1" or not available() or (_thread and _thread.is_alive()):
            return
        _STOP.clear()
        _WAKE.clear()

        def run():
            while not _STOP.is_set():
                _WAKE.clear()
                try:
                    more = process_next()
                except Exception as exc:
                    logger.warning("Suivi projet indisponible (%s)", type(exc).__name__)
                    more = False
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
