"""Persisted enrichment after a committed human mail classification."""
import asyncio
import logging
import os
import threading
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import or_, update

from ..db import SessionLocal
from ..models import Source, MemoryProjection, ProvenanceLink
from ..workspace_models import MailEnrichmentJob

logger = logging.getLogger(__name__)
_stop = threading.Event()
_wake = threading.Event()
_threads = {}

def _archived(db):
    """Identifiants archivés, ou None si l'état est indéterminé (échec fermé)."""
    from .project_automation import safe_archived_brain_ids
    return safe_archived_brain_ids(db)


def wake():
    _wake.set()


def enqueue(db, source, project, needs_ai, items=0):
    # Aucun enrichissement automatique sur une affaire archivée ; sans état
    # d'archive fiable, on n'enfile rien (échec fermé).
    archived = _archived(db)
    if project is None or archived is None or project.id in archived:
        return None
    db.flush()
    knowledge_ids = [row.knowledge_item_id for row in db.query(ProvenanceLink).filter_by(source_id=source.id)]
    ids = [row.id for row in db.query(MemoryProjection).filter(or_(
        MemoryProjection.source_id == source.id, MemoryProjection.knowledge_item_id.in_(knowledge_ids)))]
    job = db.query(MailEnrichmentJob).filter_by(source_id=source.id).first()
    if job is None:
        job = MailEnrichmentJob(source_id=source.id, project_id=project.id)
        db.add(job)
    else:
        job.revision += 1
        job.project_id = project.id
    job.projection_ids = sorted(set(ids + (job.projection_ids or [])))
    job.status, job.stage, job.error = "queued", "extraction" if needs_ai else "memory", None
    job.checkpoint = None
    job.items = items
    job.updated_at = datetime.now(timezone.utc)
    db.flush()
    return job


def retry(db, job_id):
    job = db.get(MailEnrichmentJob, job_id)
    if not job:
        raise HTTPException(404, "Enrichissement introuvable")
    if job.status != "failed":
        raise HTTPException(409, "Cet enrichissement ne nécessite pas de reprise")
    source = db.get(Source, job.source_id)
    if not source or source.status != "resolved" or source.project_id != job.project_id:
        raise HTTPException(409, "Le classement du mail a changé")
    archived = _archived(db)
    if archived is None:
        raise HTTPException(409, "État d’archive indisponible : reprise impossible pour l’instant.")
    if job.project_id in archived:
        raise HTTPException(409, "Affaire archivée : réactivez l’affaire avant de relancer l’enrichissement.")
    if job.stage == "attachments":
        job.stage = "extraction"
    job.status, job.error = "queued", None
    job.updated_at = datetime.now(timezone.utc)
    db.commit()
    wake()
    return {"id": job.id, "status": job.status}


def recover_interrupted(db):
    db.query(MailEnrichmentJob).filter_by(status="running").update(
        {"status": "queued", "error": "Reprise après interruption"})
    db.commit()


NIGHTLY_HOUR, NIGHTLY_MINUTE = 1, 30


def _as_utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def next_nightly_run(now=None):
    """Prochaine passe nocturne : 01 h 30, heure locale du serveur."""
    now = now or datetime.now().astimezone()
    candidate = now.replace(hour=NIGHTLY_HOUR, minute=NIGHTLY_MINUTE, second=0, microsecond=0)
    if candidate <= now:
        candidate += timedelta(days=1)
    return candidate


def requeue_failed(db, min_age=None):
    """Remet en file les enrichissements en échec dont le classement est toujours valide.

    Même garde que retry() unitaire : source résolue et toujours rattachée au
    projet du job. min_age limite la passe aux échecs anciens. Retourne le
    nombre de jobs remis en file (0 si aucun).
    """
    now = datetime.now(timezone.utc)
    archived = _archived(db)
    if archived is None:  # échec fermé : aucune reprise automatique
        return 0
    jobs = db.query(MailEnrichmentJob).filter_by(status="failed") \
        .order_by(MailEnrichmentJob.updated_at, MailEnrichmentJob.id).all()
    count = 0
    for job in jobs:
        if job.stage == "attachments":
            continue
        if job.project_id in archived:
            continue
        if min_age is not None and _as_utc(job.updated_at) > now - min_age:
            continue
        source = db.get(Source, job.source_id)
        if not source or source.status != "resolved" or source.project_id != job.project_id:
            continue
        job.status, job.error = "queued", None
        job.updated_at = now
        count += 1
    if count:
        db.commit()
        wake()
    return count


def _nightly_loop():
    while not _stop.is_set():
        wait = max(0.0, (next_nightly_run() - datetime.now().astimezone()).total_seconds())
        if _stop.wait(timeout=wait):
            return
        try:
            with SessionLocal() as db:
                count = requeue_failed(db, min_age=timedelta(hours=4))
            if count:
                logger.info("Passe nocturne mails : %s enrichissement(s) remis en file", count)
        except Exception:
            logger.exception("Passe nocturne des enrichissements mails")


def _current(db, job_id, revision, project_id):
    db.expire_all()
    job = db.get(MailEnrichmentJob, job_id)
    if not job or job.revision != revision or job.status != "running":
        return None
    source = db.get(Source, job.source_id)
    if not source or source.status != "resolved" or source.project_id != project_id:
        job.status, job.error = "cancelled", "Classement modifié ; résultat ignoré"
        db.commit()
        return None
    archived = _archived(db)
    if archived is None or project_id in archived:
        # L'affaire a été archivée pendant la lecture (ou son état est
        # indéterminé) : le job repart en file, sans erreur, pour reprendre
        # dès la réactivation de l'affaire.
        job.status, job.error = "queued", None
        job.updated_at = datetime.now(timezone.utc)
        db.commit()
        return None
    return job


def process_next(source_id=None, worker_stage=None):
    from .triage import _mail_text, extract_mail_candidates, store_mail_candidates
    from .inference_scheduler import priority_scope, wait_policy
    from .ai_client import MailAnalysisIncomplete, MailYielded
    from .settings_service import get_section
    from .memory_factory import get_memory_adapter
    from .projections import process
    with SessionLocal() as db:
        # Filtrer les affaires archivées AVANT de choisir le job : un job en
        # attente sur une affaire archivée reste "queued", intact, sans erreur
        # ni réservation, et les autres affaires continuent d'être traitées.
        # État d'archive indisponible : aucune réservation (échec fermé).
        archived = _archived(db)
        if archived is None:
            return False
        query = db.query(MailEnrichmentJob).filter_by(status="queued")
        if worker_stage:
            query = query.filter_by(stage=worker_stage)
        if source_id:
            query = query.filter_by(source_id=source_id)
        if archived:
            query = query.filter(~MailEnrichmentJob.project_id.in_(archived))
        job = query.order_by(MailEnrichmentJob.updated_at, MailEnrichmentJob.id).first()
        if not job:
            return False
        key, revision, project_id = job.id, job.revision, job.project_id
        claimed = db.execute(update(MailEnrichmentJob).where(
            MailEnrichmentJob.id == key, MailEnrichmentJob.status == "queued", MailEnrichmentJob.revision == revision)
            .where(MailEnrichmentJob.stage == job.stage)
            .values(status="running", error=None, updated_at=datetime.now(timezone.utc)))
        db.commit()
        if claimed.rowcount != 1:
            return True
        job = _current(db, key, revision, project_id)
        if not job:
            return True
        source = db.get(Source, job.source_id)
        source_key, stage = source.id, job.stage
        subject, body, author = (source.source_metadata or {}).get("subject", ""), _mail_text(db, source), source.author or ""
        cfg = get_section(db, "ai")
        has_attachments = bool((source.source_metadata or {}).get("attachments"))
        checkpoint = job.checkpoint
        participants = list(source.participants or [])

    def save_progress(state):
        with SessionLocal() as progress_db:
            changed = progress_db.execute(update(MailEnrichmentJob).where(
                MailEnrichmentJob.id == key, MailEnrichmentJob.revision == revision,
                MailEnrichmentJob.project_id == project_id, MailEnrichmentJob.status == "running",
                MailEnrichmentJob.stage == "extraction").values(checkpoint=state, updated_at=datetime.now(timezone.utc)))
            if changed.rowcount != 1:
                raise RuntimeError("Le classement a changé pendant la lecture")
            progress_db.commit()

    # AI runs with no live transaction/session. Other classifications can commit.
    try:
        candidates, origin = [], ""
        coverage = {}
        missing_parts = []
        if stage == "extraction":
            if has_attachments:
                from .ai_endpoints import allowed_endpoint
                from .mail_attachments import prepare
                try:
                    allowed_endpoint(cfg.get("base_url"), loopback_only=True)
                except ValueError as exc:
                    raise MailAnalysisIncomplete("La lecture des pièces jointes requiert le moteur local") from exc
                with SessionLocal() as db:
                    if not _current(db, key, revision, project_id):
                        return True
                    source = db.get(Source, source_key)
                    asyncio.run(prepare(db, source))
                    if not _current(db, key, revision, project_id):
                        return True
                    details = (source.source_metadata or {}).get("attachment_extraction") or {}
                    if not details:
                        missing_parts = [p.get("filename") or "Pièce jointe" for p in source.source_metadata["attachments"]]
                    else:
                        missing_parts = [p["filename"] for p in details.get("parts", [])
                                         if set(p["states"]) - {"extracted", "empty"}]
                    body = _mail_text(db, source, attachments=True)
            with priority_scope("background"), wait_policy(timeout=cfg.get("timeout_s") or 600, cancel=_stop):
                candidates, origin = extract_mail_candidates(
                    subject, body, author, cfg, participants, require_ai=True,
                    checkpoint=checkpoint, save_progress=save_progress, report_errors=True, coverage=coverage)
        with SessionLocal() as db:
            # Acquire a short write lock and recheck revision/status before applying inference.
            valid = db.query(Source).filter_by(id=source_key, status="resolved", project_id=project_id).update(
                {Source.status: "resolved"}, synchronize_session=False)
            job = _current(db, key, revision, project_id)
            if not valid or not job:
                db.rollback()
                return True
            if stage == "extraction":
                job.checkpoint = {"missing_parts": missing_parts} if missing_parts else None
                source = db.get(Source, source_key)
                if coverage:
                    source.source_metadata = {**(source.source_metadata or {}), "mail_analysis_coverage": {
                        **coverage, "revision": revision, "unread_attachments": missing_parts}}
                job.items = store_mail_candidates(db, source, project_id, candidates, origin)
            job.stage = "memory"
            if worker_stage == "extraction":
                # Persist the handoff before any SDK call. Slow memory must not hold up AI extraction.
                job.status = "queued"
                job.updated_at = datetime.now(timezone.utc)
                db.commit()
                wake()
                return True
            ids = list(job.projection_ids)
            db.commit()
            result = asyncio.run(process(db, get_memory_adapter(SessionLocal), projection_ids=ids, limit=max(1, len(ids))))
            job = _current(db, key, revision, project_id)
            if not job:
                return True
            job.status = "failed" if result["failed"] else "completed"
            job.error = "Indexation à reprendre ; le mail reste classé" if result["failed"] else None
            if not result["failed"]:
                missing_parts = (job.checkpoint or {}).get("missing_parts", [])
                if missing_parts:
                    job.status, job.stage = "failed", "attachments"
                    job.error = "Lecture partielle. Pièces à vérifier : " + ", ".join(missing_parts)
                else:
                    job.stage = "completed"
            job.updated_at = datetime.now(timezone.utc)
            db.commit()
    except MailYielded:
        with SessionLocal() as db:
            job = _current(db, key, revision, project_id)
            if job:
                job.status, job.error = "queued", "Lecture suspendue pour une conversation"
                job.updated_at = datetime.now(timezone.utc)
                db.commit()
        return False
    except Exception as exc:
        with SessionLocal() as db:
            job = _current(db, key, revision, project_id)
            if job:
                reason = str(exc) if isinstance(exc, MailAnalysisIncomplete) else type(exc).__name__
                passes = (job.checkpoint or {}).get("passes", 0)
                job.status, job.error = "failed", f"Enrichissement à reprendre ({passes} passages enregistrés) : {reason}"
                job.updated_at = datetime.now(timezone.utc)
                db.commit()
        logger.exception("Échec de l'enrichissement %s", key)
    return True


def start_worker():
    if os.environ.get("AGENT_TESTING") == "1" or any(thread.is_alive() for thread in _threads.values()):
        return
    with SessionLocal() as db:
        recover_interrupted(db)
        # Filet si la passe nocturne a été manquée (serveur arrêté à 01 h 30) :
        # seuls les échecs vieux d'au moins un jour sont repris au démarrage.
        stale = requeue_failed(db, min_age=timedelta(hours=24))
    if stale:
        logger.info("Démarrage : %s enrichissement(s) mail ancien(s) remis en file", stale)
    _stop.clear()

    def work(stage):
        while not _stop.is_set():
            try:
                if process_next(worker_stage=stage):
                    continue
            except Exception:
                logger.exception("Worker d'enrichissement des mails")
            _wake.wait(timeout=2)
            _wake.clear()
    for stage in ("extraction", "memory"):
        thread = threading.Thread(target=work, args=(stage,), name=f"mail-{stage}-worker", daemon=True)
        _threads[stage] = thread
        thread.start()
    nightly = threading.Thread(target=_nightly_loop, name="mail-nightly-retry", daemon=True)
    _threads["nightly"] = nightly
    nightly.start()


def stop_worker():
    _stop.set()
    wake()
    for thread in _threads.values():
        if thread is not threading.current_thread():
            thread.join(timeout=5)
