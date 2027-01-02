"""Single local worker and a durable SQLite queue, resumable at batch boundaries."""
import logging
import threading
from datetime import datetime, timezone

from fastapi import HTTPException
from app.db_support import utc_iso
from sqlalchemy import or_, select, update

from ..db import SessionLocal
from ..models import CdcAnalysisJob, CdcSource, CdcSourcePage, Project

logger = logging.getLogger(__name__)
ANALYSIS_LOCK = threading.RLock()
_wake = threading.Event()
_stop = threading.Event()
_thread = None
_queue_lock = threading.RLock()

# Analyse complète déclenchée par un import exploitable : la seconde lecture
# IA (verification) fait partie du contrat, y compris après une reprise.
AUTO_OPTIONS = {"auto": True, "pages_per_batch": 2, "verify": True}


def _archived_projects():
    """Sous-requête des affaires archivées, appliquée avant tout LIMIT."""
    return select(Project.id).where(Project.status == "archived")


def project_archived(db, project_id):
    """Une affaire archivée ne reçoit aucun traitement automatique."""
    project = db.get(Project, project_id)
    return project is not None and project.status == "archived"


def wake():
    """Réveille le worker ; à appeler seulement après un commit effectif."""
    _wake.set()


def describe(job):
    return {"id": job.id, "project_id": job.project_id, "source_id": job.source_id,
            "status": job.status, "cancel_requested": job.cancel_requested,
            "completed_batches": job.completed_batches, "total_batches": job.total_batches,
            "progress": (round(job.completed_batches / job.total_batches * 95) if job.total_batches else 0)
                        if job.status != "completed" else 100,
            "result": job.result, "error": job.error, "created_at": utc_iso(job.created_at),
            "updated_at": utc_iso(job.updated_at)}


def enqueue(db, project_id, source_id, options):
    """Demande explicite du client : elle reste possible sur une affaire archivée."""
    if not db.get(Project, project_id):
        raise HTTPException(404, "Projet introuvable")
    source = db.get(CdcSource, source_id)
    if not source or source.project_id != project_id:
        raise HTTPException(404, "Source CDC introuvable")
    with _queue_lock:
        previous = db.query(CdcAnalysisJob).filter_by(project_id=project_id, source_id=source_id).filter(
            CdcAnalysisJob.status.in_(["queued", "running"])).first()
        if previous:
            # Une demande explicite du client remplace une analyse automatique
            # encore en attente : ses paramètres et sa demande de vérification
            # sont ceux du client, sans créer un second job.
            if (previous.status == "queued" and (previous.options or {}).get("auto")
                    and not (options or {}).get("auto")):
                previous.options = dict(options or {})
                previous.updated_at = datetime.now(timezone.utc)
                db.commit()
                wake()
            return describe(previous)
        job = CdcAnalysisJob(project_id=project_id, source_id=source_id, options=options)
        db.add(job)
        db.commit()
        wake()
        return describe(job)


def plan_automatic(db, project_id, source_id, *, has_text=True):
    """Ajoute le job automatique dans la transaction de l'appelant, sans commit.

    La source, ses pages et le job sont ainsi enregistrés ensemble : aucun
    import ne peut annoncer un succès en laissant une source sans analyse.
    Retourne le job ajouté, ou None si la source ne doit pas être analysée
    (pas de texte exploitable, analyse déjà en attente, en cours ou terminée).
    Une affaire archivée reste consultable mais ne reçoit aucune analyse
    automatique ; une demande explicite du client passe par `enqueue`.
    """
    if not has_text or project_archived(db, project_id):
        return None
    existing = db.query(CdcAnalysisJob).filter_by(
        project_id=project_id, source_id=source_id).all()
    if any(job.status in ("queued", "running", "completed") for job in existing):
        return None
    job = CdcAnalysisJob(project_id=project_id, source_id=source_id,
                         options=dict(AUTO_OPTIONS))
    db.add(job)
    return job


def enqueue_after_import(db, project_id, source_id):
    """Analyse complète automatique d'une source exploitable fraîchement importée.

    Ne relance rien si la source n'a pas de texte, si une analyse est déjà en
    attente, en cours ou terminée, ou si elle a échoué. L'appel reste sans effet
    de bord sur l'import : une erreur de file d'attente ne fait pas perdre la source.
    """
    from sqlalchemy import func  # noqa: PLC0415

    source = db.get(CdcSource, source_id)
    if not source or source.project_id != project_id or source.status == "failed":
        return None
    if project_archived(db, project_id):
        return None
    has_text = db.query(CdcSourcePage.id).filter(
        CdcSourcePage.source_id == source.id,
        func.length(func.trim(CdcSourcePage.extracted_text)) > 0).first()
    job = plan_automatic(db, project_id, source.id, has_text=bool(has_text))
    if job is None:
        return None
    db.commit()
    wake()
    return describe(job)


def recover_interrupted(db):
    """Reprise automatique au démarrage : les affaires archivées restent en l'état."""
    db.query(CdcAnalysisJob).filter(
        CdcAnalysisJob.status == "running",
        CdcAnalysisJob.project_id.not_in(_archived_projects()),
    ).update({"status": "queued", "error": "Reprise après interruption"}, synchronize_session=False)
    db.commit()


def process_next(should_stop=None):
    from ..routers.cdc import brain_ai_settings
    from .cdc_generation import generate_analysis, CdcAnalysisCancelled, CdcAnalysisInterrupted
    with ANALYSIS_LOCK, SessionLocal() as db:
        # Le filtre précède le LIMIT : les affaires archivées ne sont ni
        # analysées automatiquement ni abandonnées dans la file. Les jobs
        # explicitement demandés par le client restent éligibles.
        job = db.query(CdcAnalysisJob).filter(
            CdcAnalysisJob.status == "queued",
            or_(CdcAnalysisJob.project_id.not_in(_archived_projects()),
                CdcAnalysisJob.options["auto"].as_boolean().is_not(True),
                CdcAnalysisJob.options["manual"].as_boolean().is_(True)),
        ).order_by(CdcAnalysisJob.created_at, CdcAnalysisJob.id).first()
        if job is None:
            return False
        claimed = db.execute(update(CdcAnalysisJob).where(CdcAnalysisJob.id == job.id, CdcAnalysisJob.status == "queued")
                             .values(status="running", error=None, updated_at=datetime.now(timezone.utc)))
        db.commit()
        if claimed.rowcount != 1:
            return True
        db.refresh(job)
        try:
            # `auto` marque l'origine du job : il ne fait pas partie des
            # paramètres du moteur d'analyse.
            allowed = {"pages_per_batch", "max_tokens", "verify"}
            options = {key: value for key, value in (job.options or {}).items()
                       if key in allowed and value is not None}
            job.result = generate_analysis(db, job.project_id, job.source_id, ai_cfg=brain_ai_settings(),
                                           **options, job_id=job.id, should_stop=should_stop)
            job.status = "completed"
            job.error = None
        except CdcAnalysisCancelled:
            db.rollback()
            db.refresh(job)
            job.status = "cancelled"
            job.error = "Analyse annulée ; les lots déjà enregistrés sont conservés."
        except CdcAnalysisInterrupted:
            db.rollback()
            db.refresh(job)
            job.status = "queued"
            job.error = "Reprise au prochain démarrage"
        except Exception as exc:
            db.rollback()
            db.refresh(job)
            job.status = "failed"
            job.error = "Analyse interrompue : " + (str(exc)[:500] if type(exc).__name__.startswith("Cdc") else type(exc).__name__)
            logger.exception("Échec du job CDC %s", job.id)
        job.updated_at = datetime.now(timezone.utc)
        db.commit()
        return True


def change_state(db, project_id, job_id, action):
    with _queue_lock:
        return _change_state(db, project_id, job_id, action)


def _change_state(db, project_id, job_id, action):
    job = db.get(CdcAnalysisJob, job_id)
    if not job or job.project_id != project_id:
        raise HTTPException(404, "Analyse introuvable")
    if action == "cancel":
        if job.status not in {"queued", "running"}:
            raise HTTPException(409, "Cette analyse est déjà terminée")
        job.cancel_requested = True
        if job.status == "queued":
            job.status = "cancelled"
    elif action == "retry":
        if job.status not in {"failed", "cancelled", "interrupted"}:
            raise HTTPException(409, "Cette analyse ne nécessite pas de reprise")
        if db.query(CdcAnalysisJob).filter(CdcAnalysisJob.project_id == project_id,
            CdcAnalysisJob.source_id == job.source_id, CdcAnalysisJob.id != job.id,
            CdcAnalysisJob.status.in_(["queued", "running"])).first():
            raise HTTPException(409, "Une analyse de cette source est déjà en attente ou en cours")
        job.cancel_requested = False
        job.status = "queued"
        job.error = None
        # Une reprise d'analyse automatique conserve la seconde lecture IA :
        # le résultat doit rester vérifié comme lors de l'import.
        options = dict(job.options or {})
        if options.get("auto"):
            options.setdefault("verify", True)
            if project_archived(db, project_id):
                # Reprise explicite du client sur une affaire archivée : elle
                # reste marquée manuelle, la mise en veille ne vise que l'automatique.
                options["manual"] = True
            job.options = options
    job.updated_at = datetime.now(timezone.utc)
    db.commit()
    wake()
    return describe(job)


def _loop():
    while not _stop.is_set():
        try:
            if process_next(_stop.is_set):
                continue
        except Exception:
            logger.exception("Échec du worker CDC")
        _wake.wait(timeout=2)
        _wake.clear()


def start_worker():
    global _thread
    if _thread and _thread.is_alive():
        return
    with SessionLocal() as db:
        recover_interrupted(db)
    _stop.clear()
    _thread = threading.Thread(target=_loop, name="cdc-worker", daemon=True)
    _thread.start()


def stop_worker():
    _stop.set()
    _wake.set()
    if _thread and _thread is not threading.current_thread():
        _thread.join(timeout=5)
