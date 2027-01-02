"""Separate opt-ins, one reserved AI action per tick; no human note edits."""
import asyncio
from datetime import timezone
import logging
import os
import threading
from uuid import NAMESPACE_URL, uuid5

from fastapi import HTTPException
from sqlalchemy import select, text

from .inference_scheduler import DEFAULT_WAIT_SECONDS

LOG = logging.getLogger(__name__)
_stop = threading.Event()
_wake = threading.Event()
_thread = None
_tick_lock = threading.Lock()
_lifecycle_lock = threading.RLock()
_active_attempt = None
TICK_SECONDS = 8
STABLE_SECONDS = 8
QUEUE_WAIT_SECONDS = DEFAULT_WAIT_SECONDS
GENERATION_TIMEOUT_SECONDS = 600
ADMISSION_RETRY_SECONDS = 15
MAX_ADMISSION_RETRY_SECONDS = 60


def _archived_ids(db):
    """Identifiants des affaires archivées : (ERP, Brain).

    Le Brain est lu dans la session courante ; l'ERP est interrogé séparément.
    `safe_archived_brain_ids` fournit les correspondances Brain des affaires ERP
    archivées. Une source indisponible renvoie `None` pour son volet : l'appelant
    suspend alors l'automatisation (échec fermé, aucune réservation).
    """
    try:
        from .project_automation import safe_archived_brain_ids
    except ImportError:
        brain_ids = None
    else:
        try:
            brain_ids = safe_archived_brain_ids(db)
        except Exception:
            brain_ids = None
    erp_ids = set()
    try:
        from sqlalchemy import select as _select
        from backend.app.db import SessionLocal as ErpSession
        from backend.app.models import Project as ErpProject
        with ErpSession() as erp:
            erp_ids = set(erp.scalars(_select(ErpProject.id).where(ErpProject.status == 'archived')))
    except Exception:
        erp_ids = None
    return erp_ids, brain_ids


def _suspended(archived):
    """Un état d'archive incomplet interdit toute action automatique."""
    erp_ids, brain_ids = archived
    return erp_ids is None or brain_ids is None


def _archived(row, archived):
    erp_ids, brain_ids = archived
    if _suspended(archived):
        return True
    return bool((row.project_id and row.project_id in erp_ids)
                or (row.brain_project_id and row.brain_project_id in brain_ids))


def _outside_archived(query, archived):
    """Filtre la sélection avant son LIMIT : une affaire archivée n'est pas reprise."""
    from sqlalchemy import false, or_
    from ..meeting_session_models import MeetingSession
    if _suspended(archived):
        return query.where(false())
    erp_ids, brain_ids = archived
    if erp_ids:
        query = query.where(or_(MeetingSession.project_id.is_(None),
                                MeetingSession.project_id.not_in(erp_ids)))
    if brain_ids:
        query = query.where(or_(MeetingSession.brain_project_id.is_(None),
                                MeetingSession.brain_project_id.not_in(brain_ids)))
    return query


def _event(db, sid, kind, *, stamp=None):
    from ..meeting_session_models import MeetingSessionEvent
    query = select(MeetingSessionEvent).where(MeetingSessionEvent.session_id == sid, MeetingSessionEvent.kind == kind)
    if stamp is not None:
        query = query.where(MeetingSessionEvent.data['stamp'].as_string() == stamp)
    return db.scalar(query.order_by(MeetingSessionEvent.id.desc()).limit(1))


def _age(event):
    from .meeting_sessions import now
    return (now() - event.created_at.replace(tzinfo=timezone.utc)).total_seconds()


def _admission_failure(failure, attempt):
    """Only a known pre-generation admission refusal is safe to reschedule."""
    if failure is None or failure.id <= attempt.id:
        return False
    if 'retryable' in failure.data:
        return failure.data['retryable'] is True
    # Recover the old queue-only receipts without changing their audit data.
    # Transport errors, cancellations and uncertain crash outcomes never retry.
    return failure.data.get('error') in {
        'Activité IA de fond occupée ; délai d’attente dépassé',
        "Moteur IA occupé ; délai d'attente dépassé",
        'File IA pleine ; réessayer après les demandes en cours',
    }


def _admission_delay(attempt):
    retries = min(int(attempt.data.get('admission_retries', 0)), 2)
    return min(MAX_ADMISSION_RETRY_SECONDS, ADMISSION_RETRY_SECONDS * 2 ** retries)


def _observe(db, row, archived=None):
    from . import meeting_sessions as sessions, scoped_assistant as assistant
    from .meeting_preferences import preferences
    # SQLite's writer lock makes observations/reservations atomic across workers.
    db.execute(text('UPDATE meeting_sessions SET revision=revision WHERE 0'))
    db.refresh(row)
    sessions.get_session(db, row.id, write=True)
    if _archived(row, _archived_ids(db) if archived is None else archived):
        db.rollback()
        return None
    stamp, note, segments = assistant.session_snapshot(db, row)
    if (row.state not in {'created', 'recording', 'paused', 'completed'} or row.pending_command_id
            or not preferences(db, row.operator_id)['auto_enhancement_enabled']):
        db.rollback()
        return None
    if not note and not any(segment.text.strip() for segment in segments):
        db.rollback()
        return None
    observed = _event(db, row.id, 'enhancement.auto-observed', stamp=stamp)
    if observed is None:
        sessions.append_event(db, row, 'enhancement.auto-observed', {'stamp': stamp})
        db.commit()
        return None
    if _age(observed) < STABLE_SECONDS or _stop.is_set():
        db.rollback()
        return None
    previous = _event(db, row.id, 'enhancement.auto-attempt', stamp=stamp)
    retries = 0
    if previous:
        failure = _event(db, row.id, 'enhancement.auto-error', stamp=stamp)
        if not _admission_failure(failure, previous) or _age(failure) < _admission_delay(previous):
            db.rollback()
            return None
        retries = int(previous.data.get('admission_retries', 0)) + 1
    identity = f'auto-enhancement:{row.id}:{stamp}' + (f':retry:{previous.id}' if previous else '')
    attempt = str(uuid5(NAMESPACE_URL, identity))
    sessions.append_event(db, row, 'enhancement.auto-attempt', {
        'stamp': stamp, 'attempt_id': attempt, 'admission_retries': retries})
    db.commit()  # Persist before scheduling; only confirmed admission refusals retry.
    return stamp, attempt


def automatic_status(db, row):
    from ..meeting_session_models import MeetingSessionEvent
    from . import meeting_sessions as sessions, scoped_assistant as assistant
    from .meeting_preferences import preferences
    enabled = sessions.feature_enabled(db) and preferences(db, row.operator_id)['auto_enhancement_enabled']
    value = {'enabled': enabled, 'state': 'disabled', 'detail': 'Enrichissement automatique désactivé.',
             'error': None, 'note_version_id': None,
             'stable_seconds': STABLE_SECONDS, 'attempt_id': None}
    if not enabled:
        return value
    # Availability and archive decide before any snapshot: an unavailable source
    # must not read the notes, whose ERP lookup could fail in turn.
    archived = _archived_ids(db)
    if _suspended(archived):
        return {**value, 'state': 'disabled',
                'detail': 'État d’archive indisponible : amélioration automatique suspendue ; '
                          '« Améliorer les notes » reste disponible sur demande.'}
    if _archived(row, archived):
        return {**value, 'state': 'disabled',
                'detail': 'Projet archivé : aucune amélioration automatique des réunions ; '
                          '« Améliorer les notes » reste disponible sur demande.'}
    stamp, note, _ = assistant.session_snapshot(db, row)
    value['note_version_id'] = note.get('version_id') if note else None
    if _stop.is_set():
        return {**value, 'state': 'stopped', 'detail': 'Nouvelles analyses suspendues ; une génération déjà engagée peut encore se terminer.'}
    attempt = _event(db, row.id, 'enhancement.auto-attempt', stamp=stamp)
    if attempt is None:
        return {**value, 'state': 'waiting', 'detail': 'Attente de stabilité : au moins huit secondes sur les notes et segments enregistrés.'}
    value['attempt_id'] = attempt.data['attempt_id']
    proposal = db.scalar(select(MeetingSessionEvent).where(MeetingSessionEvent.session_id == row.id,
                        MeetingSessionEvent.kind == 'enhancement.proposed', MeetingSessionEvent.data['session_stamp'].as_string() == stamp)
                        .order_by(MeetingSessionEvent.id.desc()).limit(1))
    if proposal:
        current = assistant.context_current(db, row, proposal.data)
        return {**value, 'state': 'completed' if current else 'obsolete', 'detail': 'Proposition disponible ; acceptation humaine requise.' if current else 'Proposition périmée ; relancer depuis le contexte enregistré actuel.'}
    failure = _event(db, row.id, 'enhancement.auto-error', stamp=stamp)
    if failure and failure.id > attempt.id:
        if _admission_failure(failure, attempt):
            remaining = max(0, round(_admission_delay(attempt) - _age(failure)))
            return {**value, 'state': 'waiting', 'retry_after_seconds': remaining,
                    'detail': 'Moteur IA occupé ; nouvelle tentative automatique dès qu’il est disponible. Vos notes sont conservées.'}
        return {**value, 'state': 'failed', 'error': failure.data['error'],
                'detail': 'La tentative n’est pas répétée automatiquement. « Améliorer les notes » permet de réessayer explicitement.'}
    # A reservation recovered after a crash stays visible instead of retrying.
    if _active_attempt != attempt.data['attempt_id'] and _age(attempt) > GENERATION_TIMEOUT_SECONDS + QUEUE_WAIT_SECONDS + TICK_SECONDS:
        return {**value, 'state': 'failed', 'error': 'Résultat de tentative non confirmé après reprise ; la fin de l’ancienne exécution n’est pas attestée.',
                'detail': 'Réessayer explicitement avec « Améliorer les notes » ; aucun rejeu automatique de cet instantané.'}
    return {**value, 'state': 'running', 'detail': 'Analyse de la dernière version enregistrée ; vos saisies non enregistrées sont exclues.'}


def _tick():
    global _active_attempt
    from ..db import SessionLocal
    from ..meeting_session_models import MeetingSession
    from . import meeting_sessions as sessions, session_enhancements as enhancements
    from .meeting_preferences import any_enabled, enabled_for_session
    from .inference_scheduler import wait_policy
    with SessionLocal() as db:
        if not sessions.feature_enabled(db) or not any_enabled(db, 'auto_enhancement_enabled'):
            return
        rows = []
        archived = _archived_ids(db)
        query = select(MeetingSession).where(MeetingSession.state.in_(['created', 'recording', 'paused', 'completed']),
                              enabled_for_session(db, 'auto_enhancement_enabled'))
        for row in db.scalars(_outside_archived(query, archived)
                              .order_by(MeetingSession.updated_at.desc()).limit(20)):
            try:
                sessions.get_session(db, row.id, write=True)
                rows.append(row)
            except Exception:
                continue
        for row in rows:
            try:
                # Fresh read per session: an archive change during this tick is
                # honoured before any reservation is written.
                reserved = _observe(db, row)
            except HTTPException:
                db.rollback()
                continue
            if reserved is None:
                continue
            stamp, attempt = reserved
            current = _archived_ids(db)
            if _suspended(current) or _archived(row, current):
                # Recheck right before the proposal: cancel the reservation
                # explicitly, without retry and without any generation.
                _record_outcome(db, row, 'enhancement.auto-error', {
                    'stamp': stamp, 'attempt_id': attempt, 'retryable': False,
                    'error': 'État d’archive indisponible : génération automatique suspendue.'
                             if _suspended(current) else
                             'Projet archivé : génération automatique annulée.'})
                return
            _active_attempt = attempt
            try:
                try:
                    with wait_policy(timeout=QUEUE_WAIT_SECONDS, cancel=_stop):
                        result = asyncio.run(enhancements.propose(db, row, automatic=True, expected_stamp=stamp))
                    _record_outcome(db, row, 'enhancement.auto-finished', {'stamp': stamp, 'attempt_id': attempt, 'proposal_id': result['id'], 'status': result['status']})
                except Exception as exc:
                    db.rollback()
                    from .inference_scheduler import InferenceBusy
                    from .llm_activity import Deferred
                    retryable = isinstance(exc, (InferenceBusy, Deferred)) and not _stop.is_set()
                    _record_outcome(db, row, 'enhancement.auto-error', {
                        'stamp': stamp, 'attempt_id': attempt, 'error': str(exc)[:1000],
                        'retryable': retryable})
                    LOG.warning('Automatic enhancement failed: %s', exc)
            finally:
                _active_attempt = None
            return


def _record_outcome(db, row, kind, data):
    from . import meeting_sessions as sessions
    # A project reassignment can revoke this worker's rights during generation.
    # Do not write even its error on the now-inaccessible session.
    db.execute(text('UPDATE meeting_sessions SET revision=revision WHERE 0'))
    db.refresh(row)
    try:
        sessions.get_session(db, row.id, write=True)
    except HTTPException:
        db.rollback()
        return
    sessions.append_event(db, row, kind, data)
    db.commit()


def tick():
    if _stop.is_set() or not _tick_lock.acquire(blocking=False):
        return
    try:
        _tick()
    finally:
        _tick_lock.release()


def wake_worker():
    """Coalesce committed transcript changes without starting another worker."""
    _wake.set()


def start_worker():
    global _thread
    if os.environ.get('AGENT_TESTING') == '1':
        return
    def loop():
        global _thread
        while True:
            _wake.wait(TICK_SECONDS)
            # Clear before tick: an update during inference must remain pending.
            _wake.clear()
            with _lifecycle_lock:
                # start_worker can rearm a stopped, still-running generation.
                # Exit and clearing the handle share its lock to avoid a lost
                # restart or two simultaneous worker loops.
                if _stop.is_set():
                    _thread = None
                    return
            try:
                tick()
            except Exception:
                LOG.exception('Proactive tick failed')
    with _lifecycle_lock:
        _stop.clear()
        if _thread and _thread.is_alive():
            return
        _thread = threading.Thread(target=loop, name='session-proactive', daemon=True)
        _thread.start()


def stop_worker():
    with _lifecycle_lock:
        _stop.set()
        _wake.set()


def status():
    return {'worker_running': bool(_thread and _thread.is_alive()), 'stop_requested': _stop.is_set(),
        'tick_seconds': TICK_SECONDS, 'wake_on_transcript_commit': True,
        'max_sessions_per_tick': 20, 'queue_wait_seconds': QUEUE_WAIT_SECONDS,
        'max_ai_actions_per_tick': 1, 'enhancement_stable_seconds': STABLE_SECONDS,
        'generation_timeout_seconds': GENERATION_TIMEOUT_SECONDS,
        'generation_timeout_scope': 'single transport timeout; not a global wall-clock deadline',
        'cancel_waiting_on_stop': True, 'preempt_running_generation': False}
