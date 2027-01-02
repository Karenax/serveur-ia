"""Une affaire archivée reste consultable sans aucun traitement automatique.

Les files ne sont pas vidées : les jobs, événements et lots en attente restent
en place et reprennent si l'affaire est rouverte. Les actions explicites du
client restent possibles. Toutes les données sont synthétiques.
"""
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.db_support import configure_sqlite
from app.services import note_evidence_bridge as bridge
from app.services import session_proactive as worker
from backend.app.db import Base as ERPBase
from backend.app.models import BrainLink, CdcAnalysisJob, CdcSource, CdcSourcePage, Project
from backend.app.note_evidence_models import NoteEvidenceOutbox
from backend.app.project_document_job_models import DocumentJob
from backend.app.project_note_schemas import NoteCreate
from backend.app.services import cdc_jobs
from backend.app.services import project_notes as notes
from backend.app.services.document_job_worker import DocumentCoordinator
from backend.app.services.note_projection_port import confirmed_current_events, pending_events
from backend.app.services.project_operator import Operator
from tests.test_meeting_sessions import content, key
from tests.test_meeting_sessions import stores as stores_fixture
from tests.test_project_document_jobs import enqueue, install
from tests.test_project_document_jobs import queue as queue_fixture

stores = stores_fixture
queue = queue_fixture


@pytest.fixture
def cdc(tmp_path, monkeypatch):
    # Le schéma CDC doit être complet avant create_all : importer le module de
    # modèles enregistre aussi la trace des appels IA (cdc_llm_runs).
    from backend.app.models import CdcLlmRun  # noqa: F401
    assert 'cdc_llm_runs' in ERPBase.metadata.tables
    engine = create_engine('sqlite:///' + (tmp_path / 'cdc.db').as_posix(),
                           connect_args={'check_same_thread': False})
    configure_sqlite(engine)
    ERPBase.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(cdc_jobs, 'SessionLocal', factory)
    monkeypatch.setattr('backend.app.routers.cdc.brain_ai_settings', lambda: {})
    analysed = []

    def generate(db, project_id, source_id, **_kwargs):
        analysed.append((project_id, source_id))
        return {'items': []}

    monkeypatch.setattr('backend.app.services.cdc_generation.generate_analysis', generate)
    yield factory, analysed
    engine.dispose()


def _project(db, title, status='active'):
    project = Project(code=title[:12], title=title, status=status)
    db.add(project)
    db.flush()
    return project


def _source(db, project_id, text='Exigence fictive de recette.'):
    source = CdcSource(project_id=project_id, filename='cdc-fictif.txt', pages=1)
    db.add(source)
    db.flush()
    db.add(CdcSourcePage(source_id=source.id, physical_page=1, extracted_text=text))
    return source


def test_import_into_an_archived_project_is_not_analysed_automatically(cdc):
    factory, analysed = cdc
    with factory() as db:
        archived = _project(db, 'Affaire archivée', 'archived')
        source = _source(db, archived.id)
        db.commit()
        project_id, source_id = archived.id, source.id
    with factory() as db:
        assert cdc_jobs.plan_automatic(db, project_id, source_id, has_text=True) is None
        assert cdc_jobs.enqueue_after_import(db, project_id, source_id) is None
    with factory() as db:
        assert db.scalar(select(CdcAnalysisJob)) is None
    assert analysed == []


def test_archived_cdc_jobs_stay_queued_while_other_projects_are_processed(cdc):
    factory, analysed = cdc
    with factory() as db:
        archived = _project(db, 'Affaire archivée', 'archived')
        active = _project(db, 'Affaire active')
        archived_source = _source(db, archived.id)
        active_source = _source(db, active.id)
        db.add(CdcAnalysisJob(project_id=archived.id, source_id=archived_source.id,
                              options=dict(cdc_jobs.AUTO_OPTIONS)))
        db.add(CdcAnalysisJob(project_id=active.id, source_id=active_source.id,
                              options=dict(cdc_jobs.AUTO_OPTIONS)))
        db.commit()
        active_id = active.id
        archived_job = db.scalar(select(CdcAnalysisJob).where(CdcAnalysisJob.project_id == archived.id)).id
        active_job = db.scalar(select(CdcAnalysisJob).where(CdcAnalysisJob.project_id == active.id)).id
    assert cdc_jobs.process_next() is True
    assert analysed[0][0] == active_id
    with factory() as db:
        assert db.get(CdcAnalysisJob, archived_job).status == 'queued'
        assert db.get(CdcAnalysisJob, active_job).status == 'completed'
    # Une reprise du worker ne doit pas regrouper les jobs archivés dans la file active.
    assert cdc_jobs.process_next() is False
    assert len(analysed) == 1


def test_explicit_client_resume_on_an_archived_project_still_runs(cdc):
    factory, analysed = cdc
    with factory() as db:
        archived = _project(db, 'Affaire archivée', 'archived')
        source = _source(db, archived.id)
        job = CdcAnalysisJob(project_id=archived.id, source_id=source.id, status='failed',
                             options=dict(cdc_jobs.AUTO_OPTIONS))
        db.add(job)
        db.commit()
        project_id, source_id, job_id = archived.id, source.id, job.id
    with factory() as db:
        assert cdc_jobs.change_state(db, project_id, job_id, 'retry')['status'] == 'queued'
        assert db.get(CdcAnalysisJob, job_id).options.get('manual') is True
    assert cdc_jobs.process_next() is True
    assert analysed == [(project_id, source_id)]
    with factory() as db:
        job = db.get(CdcAnalysisJob, job_id)
        assert job.status == 'completed' and job.options.get('verify') is True


def test_startup_recovery_does_not_resume_archived_analyses(cdc):
    factory, _ = cdc
    with factory() as db:
        archived = _project(db, 'Affaire archivée', 'archived')
        active = _project(db, 'Affaire active')
        archived_job = CdcAnalysisJob(project_id=archived.id, source_id=_source(db, archived.id).id,
                                      status='running', options=dict(cdc_jobs.AUTO_OPTIONS))
        active_job = CdcAnalysisJob(project_id=active.id, source_id=_source(db, active.id).id,
                                    status='running', options=dict(cdc_jobs.AUTO_OPTIONS))
        db.add_all([archived_job, active_job])
        db.commit()
        archived_id, active_id = archived_job.id, active_job.id
    with factory() as db:
        cdc_jobs.recover_interrupted(db)
    with factory() as db:
        assert db.get(CdcAnalysisJob, archived_id).status == 'running'
        assert db.get(CdcAnalysisJob, active_id).status == 'queued'


def _coordinator(queue):
    return DocumentCoordinator(queue[1], storage_root=queue[3], operator=Operator('worker', 'owner'))


def test_archived_project_document_jobs_are_neither_dispatched_nor_recovered(queue):
    install(queue)
    archived_job = enqueue(queue, command_id='archived')
    with queue[1]() as db:
        db.get(Project, 'project').status = 'archived'
        db.commit()
    coordinator = _coordinator(queue)
    assert coordinator._next() is None
    with queue[1]() as db:
        db.get(DocumentJob, archived_job['id']).status = 'running'
        db.commit()
    coordinator._recover()
    with queue[1]() as db:
        row = db.get(DocumentJob, archived_job['id'])
        assert row.status == 'running' and row.active_attempt_id is None


def test_other_projects_keep_their_document_dispatch(queue):
    install(queue)
    kept = enqueue(queue, command_id='kept')
    with queue[1]() as db:
        db.get(Project, 'foreign').status = 'archived'
        db.commit()
    coordinator = _coordinator(queue)
    assert coordinator._next() == ('project', kept['id'])


def test_archived_project_note_stays_pending_and_is_not_projected(stores):
    brain, erp, pid, _ = stores
    with erp() as db:
        notes.create_note(db, pid, NoteCreate(command_id=key(), title='Note archivée',
                                              content=content('Texte synthétique archivé')))
        db.get(Project, pid).status = 'archived'
        db.commit()
    assert bridge.process_pending(erp_factory=erp, brain_factory=brain) == {
        'received': 0, 'obsolete': 0, 'waiting_project': 0, 'failed': 0}
    with erp() as db:
        event = db.scalar(select(NoteEvidenceOutbox))
        assert event.status == 'pending' and event.attempts == 0
        assert pending_events(erp, datetime.now(timezone.utc), 10) == []


def test_archived_project_note_does_not_starve_the_bounded_batch(stores):
    brain, erp, pid, bid = stores
    with erp() as db:
        notes.create_note(db, pid, NoteCreate(command_id=key(), title='Note archivée',
                                              content=content('Texte synthétique archivé')))
        db.get(Project, pid).status = 'archived'
        other = _project(db, 'Affaire active')
        db.add(BrainLink(project_id=other.id, brain_project_id=bid))
        db.commit()
        active_id = other.id
        notes.create_note(db, active_id, NoteCreate(command_id=key(), title='Note active',
                                                    content=content('Texte synthétique actif')))
        db.commit()
    assert bridge.process_pending(erp_factory=erp, brain_factory=brain, limit=1)['received'] == 1
    with erp() as db:
        statuses = {event.project_id: event.status for event in db.scalars(select(NoteEvidenceOutbox))}
        assert statuses == {pid: 'pending', active_id: 'received'}


def test_archived_project_confirmed_note_is_not_reconciled(stores):
    from app.models import Project as BrainProject
    from app.meeting_session_models import NoteEvidenceBinding

    brain, erp, pid, brain_id = stores
    with erp() as db:
        notes.create_note(db, pid, NoteCreate(command_id=key(), title='Note confirmée',
                                              content=content('Texte synthétique')))
        db.commit()
    assert bridge.process_pending(erp_factory=erp, brain_factory=brain)['received'] == 1
    with brain() as db:
        other = BrainProject(code='OTHER', name='Autre projet fictif')
        db.add(other)
        db.commit()
        other_id = other.id
    with erp() as db:
        db.get(BrainLink, pid).brain_project_id = other_id
        db.get(Project, pid).status = 'archived'
        db.commit()
        assert confirmed_current_events(erp, limit=10) == []
    result = bridge.reconcile_project_links(erp_factory=erp, brain_factory=brain)
    assert result['visited'] == 0 and result['relinked'] == 0 and not result['busy']
    with brain() as db:
        binding = db.scalar(select(NoteEvidenceBinding))
        assert binding.brain_project_id == brain_id


@pytest.fixture
def reactivated_worker():
    worker._stop.clear()
    yield
    worker._stop.clear()


def _archive_erp(erp, project_id, status='archived'):
    with erp() as db:
        db.get(Project, project_id).status = status
        db.commit()


def test_archived_erp_project_gets_no_automatic_enhancement(stores, monkeypatch, reactivated_worker):
    from tests.test_auto_enhancement import seed, events
    from tests.test_session_assistant import model

    brain, erp, pid, _ = stores
    seed(stores)
    model(monkeypatch, lambda *args, **kwargs: pytest.fail('archived project must not generate'))
    _archive_erp(erp, pid)
    worker.tick()
    assert not events(brain, 'enhancement.auto-observed')


def test_archived_brain_project_gets_no_automatic_enhancement(stores, monkeypatch, reactivated_worker):
    from tests.test_auto_enhancement import seed, events
    from tests.test_session_assistant import model

    brain, erp, pid, brain_id = stores
    seed(stores)
    model(monkeypatch, lambda *args, **kwargs: pytest.fail('archived brain project must not generate'))
    _archive_erp(erp, pid)
    with brain() as db:
        erp_ids, brain_ids = worker._archived_ids(db)
    assert pid in erp_ids and brain_id in brain_ids
    worker.tick()
    assert not events(brain, 'enhancement.auto-observed')


def test_unknown_archive_state_suspends_automatic_enhancement(stores, monkeypatch, reactivated_worker):
    from app.services import project_automation
    from tests.test_auto_enhancement import seed, events
    from tests.test_session_assistant import model

    brain, erp, pid, _ = stores
    seed(stores)
    monkeypatch.setattr(project_automation, 'safe_archived_brain_ids', lambda db: None)
    model(monkeypatch, lambda *args, **kwargs: pytest.fail('unknown archive state must suspend'))
    worker.tick()
    assert not events(brain, 'enhancement.auto-observed')


def test_archived_project_is_skipped_without_blocking_an_open_one(stores, monkeypatch, reactivated_worker):
    from app.models import Project as BrainProject
    from app.meeting_session_models import MeetingSessionEvent
    from tests.test_auto_enhancement import enhancement_session, seed, settle, events
    from tests.test_session_assistant import model, enhancement_reply

    brain, erp, pid, archived_brain_id = stores
    archived_sid = seed(stores)
    # L'affaire active a sa propre affaire Brain : relier deux ERP au même
    # Brain rendrait l'archive indiscernable et fausserait la sélection.
    with brain() as db:
        active_brain = BrainProject(code='ACTIF', name='Affaire active')
        db.add(active_brain)
        db.commit()
        active_brain_id = active_brain.id
    with erp() as db:
        other = _project(db, 'Affaire active')
        db.add(BrainLink(project_id=other.id, brain_project_id=active_brain_id))
        db.commit()
        active_id = other.id
    with brain() as db:
        row, _ = enhancement_session(db, active_id)
        active_sid = row.id
        assert row.brain_project_id == active_brain_id
    assert active_brain_id != archived_brain_id and active_sid != archived_sid
    _archive_erp(erp, pid)
    model(monkeypatch, lambda cfg, messages, **kwargs: enhancement_reply(messages))
    worker.tick()
    settle(brain, active_sid, 9)
    worker.tick()
    observed = events(brain, 'enhancement.auto-observed')
    assert len(observed) == 1
    with brain() as db:
        session_ids = list(db.scalars(select(MeetingSessionEvent.session_id).where(
            MeetingSessionEvent.kind == 'enhancement.auto-observed')))
        archived_auto = list(db.scalars(select(MeetingSessionEvent.id).where(
            MeetingSessionEvent.session_id == archived_sid,
            MeetingSessionEvent.kind.in_(('enhancement.auto-observed',
                                          'enhancement.auto-attempt')))))
    assert session_ids == [active_sid]
    assert archived_sid not in session_ids
    assert archived_auto == []


def test_automatic_status_explains_archived_project_and_keeps_manual_action(stores, reactivated_worker):
    from app.services import meeting_sessions as sessions
    from tests.test_auto_enhancement import seed

    brain, erp, pid, _ = stores
    sid = seed(stores)
    _archive_erp(erp, pid)
    with brain() as db:
        row = sessions.get_session(db, sid)
        status = worker.automatic_status(db, row)
        assert status['state'] == 'disabled' and 'archivé' in status['detail']
        assert status['enabled'] is True
        assert worker._observe(db, row) is None
