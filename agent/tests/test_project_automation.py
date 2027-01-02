"""Aucun automatisme mail sur une affaire archivée (Brain ou affaire ERP liée).

Les données sont synthétiques et les tests n'appellent jamais le moteur IA.
"""
import asyncio
import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException

from app.db import SessionLocal
from app.models import Project, Proposal, Source, SourceArtifact, ValidationDecision
from app.services import ai_client, mail_enrichment, mail_ingest, triage
from app.services.mail_ingest import ingest_eml_bytes
from app.services.project_automation import archived_brain_ids, safe_archived_brain_ids
from app.services.settings_service import save_section
from app.workspace_models import MailEnrichmentJob

_CREATED_SOURCES: set[str] = set()


def _erp_session():
    from backend.app.db import SessionLocal
    return SessionLocal()


def _erp_models():
    from backend.app.models import BrainLink, Project as ErpProject
    return BrainLink, ErpProject


@pytest.fixture(autouse=True)
def clean_synthetic_mail():
    """Les mails de ce fichier ne doivent pas nourrir les scénarios suivants."""
    _CREATED_SOURCES.clear()
    yield
    ids = list(_CREATED_SOURCES)
    if ids:
        with SessionLocal() as db:
            db.query(MailEnrichmentJob).filter(MailEnrichmentJob.source_id.in_(ids)).delete(
                synchronize_session=False)
            proposal_ids = db.query(Proposal.id).filter(Proposal.source_id.in_(ids))
            db.query(ValidationDecision).filter(
                ValidationDecision.proposal_id.in_(proposal_ids)).delete(synchronize_session=False)
            db.query(Proposal).filter(Proposal.source_id.in_(ids)).delete(synchronize_session=False)
            db.query(Source).filter(Source.id.in_(ids)).update(
                {"status": "discarded"}, synchronize_session=False)
            db.commit()
    _CREATED_SOURCES.clear()


def _brain_project(db, *, status="active"):
    project = Project(code=f"ARCH-{uuid.uuid4().hex[:12]}", name="Affaire fictive", status=status)
    db.add(project)
    db.flush()
    return project


def _erp_project(erp, status):
    _, ErpProject = _erp_models()
    project = ErpProject(code=f"ERP-{uuid.uuid4().hex[:12]}", title="Affaire ERP fictive",
                         status=status)
    erp.add(project)
    erp.flush()
    return project


def _link(erp, erp_project, brain_project_id):
    BrainLink, _ = _erp_models()
    erp.add(BrainLink(project_id=erp_project.id, brain_project_id=brain_project_id,
                      brain_code=erp_project.code))
    erp.commit()


def _mail(db, subject):
    source = Source(source_type="email", status="resolution_pending",
                    original_uri="test://mail-archive", sha256=uuid.uuid4().hex,
                    source_metadata={"subject": subject})
    db.add(source)
    db.flush()
    db.add(SourceArtifact(source_id=source.id, kind="body_text",
                          content_text="Corps synthétique du message."))
    _CREATED_SOURCES.add(source.id)
    db.commit()
    return source


def _pending_attach(db, source_id):
    return db.query(Proposal).filter_by(
        source_id=source_id, kind="project_attach", status="pending").one()


def _resolved_history(db, project, sender, count=3):
    """Historique validé synthétique qui crée un indice d'expéditeur appris."""
    for _ in range(count):
        source = Source(source_type="email", status="resolved", project_id=project.id,
                        author=sender, original_uri="test://history", sha256=uuid.uuid4().hex,
                        source_metadata={"subject": "Historique", "message_id": f"<{uuid.uuid4()}@test>"})
        db.add(source)
        db.flush()
        db.add(SourceArtifact(source_id=source.id, kind="body_text",
                              content_text="Historique synthétique."))
        _CREATED_SOURCES.add(source.id)
    db.commit()


def test_archived_brain_ids_combines_brain_and_linked_erp_statuses():
    with SessionLocal() as db:
        active = _brain_project(db)
        archived = _brain_project(db, status="archived")
        erp_archived = _brain_project(db)
        db.commit()
        active_id, archived_id, erp_archived_id = active.id, archived.id, erp_archived.id
        with _erp_session() as erp:
            live = _erp_project(erp, "active")
            gone = _erp_project(erp, "archived")
            _link(erp, live, active_id)
            _link(erp, gone, erp_archived_id)

        ids = archived_brain_ids(db)
        assert {archived_id, erp_archived_id} <= ids
        assert active_id not in ids

        # Réactivation : l'état est relu, rien n'est mémorisé.
        db.get(Project, archived_id).status = "active"
        db.commit()
        assert archived_id not in archived_brain_ids(db)
        assert erp_archived_id in archived_brain_ids(db)


def test_automatic_triage_falls_back_to_divers_for_brain_archived_affair():
    with SessionLocal() as db:
        save_section(db, "mail", {"auto_classification_threshold": 1.0})
        gone = _brain_project(db, status="archived")
        keep = _brain_project(db)
        db.commit()
        archived_mail = _mail(db, f"[{gone.code}] Sujet archivé")
        active_mail = _mail(db, f"[{keep.code}] Sujet actif")
        divers = triage.ensure_divers_project(db)

        result = triage.triage_pending(db, None, None,
                                       source_ids=[archived_mail.id, active_mail.id])
        assert result["errors"] == []
        assert _pending_attach(db, archived_mail.id).project_id == divers.id
        assert "archivée" in _pending_attach(db, archived_mail.id).reason
        # L'affaire active n'est pas bloquée par l'affaire archivée.
        assert _pending_attach(db, active_mail.id).project_id == keep.id


def test_automatic_triage_avoids_erp_archived_affair_but_keeps_other_projects():
    with SessionLocal() as db:
        save_section(db, "mail", {"auto_classification_threshold": 1.0})
        linked = _brain_project(db)
        other = _brain_project(db)
        db.commit()
        with _erp_session() as erp:
            gone = _erp_project(erp, "archived")
            _link(erp, gone, linked.id)
        divers = triage.ensure_divers_project(db)
        linked_mail = _mail(db, f"[{linked.code}] Sujet lié")
        other_mail = _mail(db, f"[{other.code}] Sujet autre")

        triage.triage_pending(db, None, None, source_ids=[linked_mail.id])
        assert _pending_attach(db, linked_mail.id).project_id == divers.id
        triage.triage_pending(db, None, None, source_ids=[other_mail.id])
        assert _pending_attach(db, other_mail.id).project_id == other.id


def test_historical_divers_candidate_on_archived_affair_stays_manual():
    with SessionLocal() as db:
        save_section(db, "mail", {"auto_classification_threshold": 1.0})
        gone = _brain_project(db, status="archived")
        db.commit()
        source = _mail(db, "Sujet historique")
        divers = triage.ensure_divers_project(db)
        proposal = Proposal(
            source_id=source.id, project_id=divers.id, kind="project_attach",
            subject="Classement historique", confidence=0.35, status="pending",
            value=json.dumps({"candidates": [{
                "project_id": gone.id, "code": gone.code, "score": 1.0,
                "reasons": ["explicit_code"], "evidence": []}]}),
            reason="triage IA : aucun projet fiable → DIVERS")
        db.add(proposal)
        db.commit()

        assert triage.auto_classification_target(db, proposal) is None
        assert triage.auto_classify_proposal(db, proposal, {"enabled": False}) is False
        db.rollback()
        assert db.get(Source, source.id).status == "resolution_pending"

        db.get(Project, gone.id).status = "active"
        db.commit()
        assert triage.auto_classification_target(db, proposal) == (gone.id, 1.0)


def test_archived_affair_blocks_queued_enrichment_then_resumes(monkeypatch):
    def forbidden(*_args, **_kwargs):
        pytest.fail("Aucune exécution IA sur une affaire archivée")

    monkeypatch.setattr(triage, "extract_mail_candidates", forbidden)
    with SessionLocal() as db:
        project = _brain_project(db, status="archived")
        db.commit()
        source = _mail(db, f"[{project.code}] Mail enrichi")
        source.status, source.project_id = "resolved", project.id
        job = MailEnrichmentJob(source_id=source.id, project_id=project.id, status="queued",
                                stage="extraction", projection_ids=[])
        failed_source = _mail(db, f"[{project.code}] Mail en échec")
        failed_source.status, failed_source.project_id = "resolved", project.id
        failed = MailEnrichmentJob(source_id=failed_source.id, project_id=project.id, status="failed",
                                   stage="extraction", projection_ids=[],
                                   updated_at=datetime.now(timezone.utc) - timedelta(days=2))
        db.add_all([job, failed])
        db.commit()
        project_id, source_id, job_id = project.id, source.id, job.id
        failed_id = failed.id

    with SessionLocal() as db:
        job = db.get(MailEnrichmentJob, job_id)
        before = (job.status, job.error, job.revision, job.updated_at)

    # Un job en attente sur une affaire archivée n'est ni réservé ni en échec.
    assert mail_enrichment.process_next(source_id=source_id) is False
    with SessionLocal() as db:
        job = db.get(MailEnrichmentJob, job_id)
        assert (job.status, job.error, job.revision, job.updated_at) == before
        # Reprise nocturne : l'affaire archivée reste bloquée, y compris en échec.
        mail_enrichment.requeue_failed(db, min_age=timedelta(hours=4))
        assert db.get(MailEnrichmentJob, failed_id).status == "failed"
        with pytest.raises(HTTPException) as denied:
            mail_enrichment.retry(db, failed_id)
        assert denied.value.status_code == 409

        # Réactivation : la reprise redevient possible.
        db.get(Project, project_id).status = "active"
        db.commit()
        assert project_id not in archived_brain_ids(db)
        assert mail_enrichment.requeue_failed(db, min_age=timedelta(hours=4)) >= 1
        assert db.get(MailEnrichmentJob, failed_id).status == "queued"

        # Le job laissé en file est de nouveau éligible.
        from app.services.memory_port import FakeMemoryAdapter
        monkeypatch.setattr("app.services.memory_factory.get_memory_adapter",
                            lambda factory: FakeMemoryAdapter(SessionLocal))
        monkeypatch.setattr(triage, "extract_mail_candidates", lambda *args, **kwargs: ([], ""))
        assert mail_enrichment.process_next(source_id=source_id) is True
        db.expire_all()
        assert db.get(MailEnrichmentJob, job_id).status == "completed"


def test_manual_attachment_to_archived_affair_is_kept_without_automatic_work(monkeypatch):
    from app.services import projections

    calls = []
    monkeypatch.setattr(triage, "extract_mail_candidates",
                        lambda *args, **kwargs: pytest.fail("Extraction automatique interdite"))
    monkeypatch.setattr(projections, "enqueue",
                        lambda *args, **kwargs: calls.append("enqueue"))
    monkeypatch.setattr(projections, "process",
                        lambda *args, **kwargs: calls.append("process"))
    with SessionLocal() as db:
        project = _brain_project(db, status="archived")
        db.commit()
        source = _mail(db, "Mail rattaché à la main")
        result = triage.resolve_source(db, None, source, project, {"enabled": True},
                                       "humain")
        assert result == {"source_id": source.id, "project_id": project.id,
                          "status": "resolved", "items": 0}
        assert db.get(Source, source.id).project_id == project.id
        assert db.query(MailEnrichmentJob).filter_by(source_id=source.id).count() == 0
        assert calls == []


def test_import_does_not_suggest_an_erp_archived_affair():
    with SessionLocal() as db:
        linked = _brain_project(db)
        db.commit()
        with _erp_session() as erp:
            gone = _erp_project(erp, "archived")
            _link(erp, gone, linked.id)
        raw = (f"From: client@example.test\r\nSubject: [{linked.code}] plan\r\n"
               f"Message-ID: <{uuid.uuid4()}@test>\r\n\r\nBonjour.").encode()
        result = asyncio.run(ingest_eml_bytes(db, raw, None))
        _CREATED_SOURCES.add(result["source_id"])
        assert result["status"] == "resolution_pending"
        assert result["project_id"] is None
        assert _pending_attach(db, result["source_id"]).project_id is None


def test_manual_import_into_archived_affair_stays_possible():
    with SessionLocal() as db:
        project = _brain_project(db, status="archived")
        db.commit()
        raw = (f"From: client@example.test\r\nSubject: dépôt manuel\r\n"
               f"Message-ID: <{uuid.uuid4()}@test>\r\n\r\nBonjour.").encode()
        result = asyncio.run(ingest_eml_bytes(db, raw, None, assigned_project=project))
        _CREATED_SOURCES.add(result["source_id"])
        assert result["status"] == "resolved" and result["project_id"] == project.id
        assert db.query(MailEnrichmentJob).filter_by(source_id=result["source_id"]).count() == 0
        assert db.query(Proposal).filter_by(source_id=result["source_id"]).count() == 0


def test_archive_lookup_failure_blocks_automatic_classification(monkeypatch):
    from app.services import project_automation

    with SessionLocal() as db:
        save_section(db, "mail", {"auto_classification_threshold": 1.0})
        project = _brain_project(db)
        db.commit()
        source = _mail(db, "Sujet à classer")
        proposal = Proposal(source_id=source.id, project_id=project.id, kind="project_attach",
                            subject="Classer", value="{}", confidence=1.0, status="pending",
                            reason="triage IA : explicit_code")
        db.add(proposal)
        db.commit()
        monkeypatch.setattr(project_automation, "_erp_archived_brain_ids",
                            lambda: (_ for _ in ()).throw(RuntimeError("ERP indisponible")))

        # Lecture Brain conservée, mais état incomplet : échec fermé.
        assert project.id not in archived_brain_ids(db)
        assert safe_archived_brain_ids(db) is None
        assert triage.auto_classification_target(db, proposal) is None
        assert triage.auto_classify_proposal(db, proposal, {"enabled": False}) is False
        result = triage.triage_pending(db, None, None, source_ids=[source.id])
        assert result["errors"] and not result["triaged"]
        db.rollback()
        assert db.get(Source, source.id).status == "resolution_pending"


def test_triage_ai_and_learning_never_include_archived_projects(monkeypatch):
    with SessionLocal() as db:
        gone = _brain_project(db, status="archived")
        keep = _brain_project(db)
        db.commit()
        mail = _mail(db, f"[{keep.code}] Sujet")
        seen = {}

        original = triage.build_learning_context

        def spy_learning(session, projects, **kwargs):
            seen["learning"] = {p.id for p in projects}
            return original(session, projects, **kwargs)

        def spy_ai(cfg, subject, body, sender, projects, timeout=None,
                   participants=None, **kwargs):
            seen["ai"] = {p["code"] for p in projects}
            return {"project_hints": [], "items": [], "summary": ""}

        monkeypatch.setattr(triage, "build_learning_context", spy_learning)
        monkeypatch.setattr(ai_client, "classify_email", spy_ai)

        result = triage.triage_pending(db, None, {"enabled": True}, source_ids=[mail.id])
        assert result["errors"] == []
        assert gone.id not in seen["learning"] and keep.id in seen["learning"]
        assert gone.code not in seen["ai"] and keep.code in seen["ai"]


def test_ingest_ai_and_learning_exclude_archived_and_do_not_switch_affair(monkeypatch):
    with SessionLocal() as db:
        gone = _brain_project(db, status="archived")
        keep = _brain_project(db)
        db.commit()
        seen = {}

        original = mail_ingest.build_learning_context

        def spy_learning(session, projects, **kwargs):
            seen["learning"] = {p.id for p in projects}
            return original(session, projects, **kwargs)

        def spy_ai(cfg, subject, body, sender, projects, timeout=None,
                   participants=None, **kwargs):
            seen["ai"] = {p["code"] for p in projects}
            return {"project_hints": [], "items": [], "summary": ""}

        monkeypatch.setattr(mail_ingest, "build_learning_context", spy_learning)
        monkeypatch.setattr(ai_client, "classify_email", spy_ai)
        monkeypatch.setattr(
            "app.services.settings_service.get_section",
            lambda session, key: ({"enabled": True, "provider": "ollama"} if key == "ai"
                                  else {"auto_classification_threshold": 0.3}))
        raw = (f"From: client@example.test\r\nSubject: [{gone.code}] plan\r\n"
               f"Message-ID: <{uuid.uuid4()}@test>\r\n\r\nBonjour.").encode()
        result = asyncio.run(ingest_eml_bytes(db, raw, None))
        _CREATED_SOURCES.add(result["source_id"])
        assert gone.id not in seen["learning"] and keep.id in seen["learning"]
        assert gone.code not in seen["ai"] and keep.code in seen["ai"]
        # Référence exacte à l'archive : aucune bascule vers une autre affaire.
        assert result["status"] == "resolution_pending"
        proposal = _pending_attach(db, result["source_id"])
        assert proposal.project_id is None
        assert "archivée" in proposal.reason


def test_archived_reference_does_not_auto_switch_to_weak_active_hint(monkeypatch):
    with SessionLocal() as db:
        save_section(db, "mail", {"auto_classification_threshold": 0.3})
        gone = _brain_project(db, status="archived")
        keep = _brain_project(db)
        db.commit()
        _resolved_history(db, keep, "client@example.test", count=3)
        mail = _mail(db, f"[{gone.code}] Rappel")
        mail.author = "client@example.test"
        db.commit()
        divers = triage.ensure_divers_project(db)

        result = triage.triage_pending(db, None, None, source_ids=[mail.id])
        assert result["errors"] == []
        proposal = _pending_attach(db, mail.id)
        assert proposal.project_id == divers.id
        assert "archivée" in proposal.reason
        assert json.loads(proposal.value).get("archived_reference") is True
        # Le marqueur interdit aussi un classement différé sur l'indice faible.
        assert triage.auto_classification_target(db, proposal) is None
        db.rollback()
        assert db.get(Source, mail.id).status == "resolution_pending"


def test_manual_archive_assignment_skips_ai_and_eg2_even_when_enabled(monkeypatch):
    from app.services import projections

    calls = []

    def forbidden_ai(*args, **kwargs):
        calls.append("ai")
        raise AssertionError("Aucun appel IA sur une affaire archivée")

    monkeypatch.setattr(ai_client, "classify_email", forbidden_ai)
    monkeypatch.setattr(projections, "enqueue",
                        lambda *args, **kwargs: calls.append("enqueue"))
    monkeypatch.setattr(projections, "process",
                        lambda *args, **kwargs: calls.append("process"))
    monkeypatch.setattr(
        "app.services.settings_service.get_section",
        lambda session, key: ({"enabled": True, "provider": "ollama"} if key == "ai"
                              else {"auto_classification_threshold": 0.75}))
    with SessionLocal() as db:
        project = _brain_project(db, status="archived")
        db.commit()
        raw = (f"From: client@example.test\r\nSubject: dépôt manuel\r\n"
               f"Message-ID: <{uuid.uuid4()}@test>\r\n\r\nBonjour.").encode()
        result = asyncio.run(ingest_eml_bytes(db, raw, None, assigned_project=project))
        _CREATED_SOURCES.add(result["source_id"])
        assert result["status"] == "resolved" and result["project_id"] == project.id
        assert calls == []
        assert db.query(Proposal).filter_by(source_id=result["source_id"]).count() == 0
        assert db.query(MailEnrichmentJob).filter_by(source_id=result["source_id"]).count() == 0


def test_ingest_archive_state_unavailable_suspends_automatic_work(monkeypatch):
    from app.services import project_automation, projections

    calls = []

    def forbidden_ai(*args, **kwargs):
        calls.append("ai")
        raise AssertionError("L'état d'archive est inconnu : aucun appel IA")

    monkeypatch.setattr(ai_client, "classify_email", forbidden_ai)
    monkeypatch.setattr(projections, "enqueue",
                        lambda *args, **kwargs: calls.append("enqueue"))
    monkeypatch.setattr(
        "app.services.settings_service.get_section",
        lambda session, key: ({"enabled": True, "provider": "ollama"} if key == "ai"
                              else {"auto_classification_threshold": 0.3}))
    monkeypatch.setattr(project_automation, "_erp_archived_brain_ids",
                        lambda: (_ for _ in ()).throw(RuntimeError("ERP indisponible")))
    with SessionLocal() as db:
        project = _brain_project(db)
        db.commit()
        raw = (f"From: client@example.test\r\nSubject: [{project.code}] plan\r\n"
               f"Message-ID: <{uuid.uuid4()}@test>\r\n\r\nBonjour.").encode()
        result = asyncio.run(ingest_eml_bytes(db, raw, None))
        _CREATED_SOURCES.add(result["source_id"])
        assert result["status"] == "resolution_pending" and result["project_id"] is None
        assert calls == []
        assert _pending_attach(db, result["source_id"]).project_id is None
