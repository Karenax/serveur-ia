"""Archived ERP projects never resume automatic memory or meeting audio work.

Synthetic fixtures only: temporary databases from the shared conftest, no real data.
Each test registers the rows it creates so the cleanup removes only those rows,
never neighbouring data left by other tests.
"""
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.db import SessionLocal as Brain
from app.models import MemoryProjection, MeetingRecording, Project, Source
from app.services import meeting_audio as audio
from app.services import memory_recovery as recovery
from app.workspace_models import MailEnrichmentJob
from backend.app.db import SessionLocal as ERP
from backend.app.models import Project as ErpProject

ROWS = {'brain_projects': [], 'erp_projects': [], 'projections': [],
        'sources': [], 'recordings': [], 'mail_jobs': []}


@pytest.fixture(autouse=True)
def quiet_flags():
    audio._stop.clear()
    audio._wake.clear()
    recovery._stop.clear()
    yield
    audio._stop.clear()
    recovery._stop.clear()


@pytest.fixture(autouse=True)
def isolated_rows():
    for created in ROWS.values():
        created.clear()
    yield
    with Brain() as db:
        for model, name in ((MeetingRecording, 'recordings'),
                            (MailEnrichmentJob, 'mail_jobs'),
                            (Source, 'sources'),
                            (MemoryProjection, 'projections'),
                            (Project, 'brain_projects')):
            ids = ROWS[name]
            if ids:
                db.query(model).filter(model.id.in_(ids)).delete(synchronize_session=False)
        db.commit()
    with ERP() as erp:
        if ROWS['erp_projects']:
            erp.query(ErpProject).filter(
                ErpProject.id.in_(ROWS['erp_projects'])).delete(synchronize_session=False)
            erp.commit()


def brain_project(prefix='ARCH'):
    with Brain() as db:
        project = Project(code=f'{prefix}-{uuid.uuid4().hex}', name=prefix)
        db.add(project)
        db.flush()
        ROWS['brain_projects'].append(project.id)
        db.commit()
        return project.id


def projection(project_id, status='failed', purpose='evidence', projected_at=None):
    with Brain() as db:
        row = MemoryProjection(project_id=project_id, purpose=purpose, content_hash='', status=status)
        if projected_at is not None:
            row.projected_at = projected_at
        db.add(row)
        db.flush()
        ROWS['projections'].append(row.id)
        db.commit()
        return row.id


def source(*, project_id=None, source_type='meeting', uri='synthetic://audio.wav'):
    with Brain() as db:
        row = Source(source_type=source_type, original_uri=uri,
                     sha256=uuid.uuid4().hex, project_id=project_id)
        db.add(row)
        db.flush()
        ROWS['sources'].append(row.id)
        db.commit()
        return row.id


def recording(brain_id, *, kind, status, erp_id=None, segments=None):
    erp_id = erp_id or f'erp-{uuid.uuid4()}'
    source_id = source(project_id=brain_id)
    with Brain() as db:
        row = MeetingRecording(project_id=brain_id, source_id=source_id, erp_project_id=erp_id,
                               title='Réunion synthétique', filename='audio.wav', segments=segments or [],
                               job_kind=kind, job_status=status, stage='queued')
        db.add(row)
        db.flush()
        ROWS['recordings'].append(row.id)
        db.commit()
        return row.id


def mail_job(source_id, project_id, projection_id):
    with Brain() as db:
        row = MailEnrichmentJob(source_id=source_id, project_id=project_id, status='failed',
                                stage='memory', projection_ids=[projection_id])
        db.add(row)
        db.flush()
        ROWS['mail_jobs'].append(row.id)
        db.commit()
        return row.id


def erp_project(status):
    with ERP() as erp:
        project = ErpProject(id=str(uuid.uuid4()), title='Projet synthétique', status=status)
        erp.add(project)
        erp.flush()
        ROWS['erp_projects'].append(project.id)
        erp.commit()
        return project.id


def test_automatic_recovery_selection_skips_archived_projects(monkeypatch):
    from app.services import memory_factory
    archived, active = brain_project('ARCH'), brain_project('ACTIF')
    # Seules les projections plus vieilles que MIN_RETRY_SECONDS sont reprises.
    old = datetime.now(timezone.utc) - timedelta(seconds=recovery.MIN_RETRY_SECONDS + 5)
    archived_id, active_id = (projection(archived, projected_at=old),
                              projection(active, projected_at=old))
    monkeypatch.setattr(recovery, '_archived_brain_ids', lambda db: {archived})
    monkeypatch.setattr(memory_factory, 'resolve_engine', lambda factory: 'eg2')
    monkeypatch.setattr(recovery, '_thread', None)
    monkeypatch.setattr(recovery, '_state', dict(running=False))
    calls = []

    class Thread:
        def __init__(self, **kwargs):
            calls.extend(kwargs['args'][0])

        def start(self):
            pass

    monkeypatch.setattr(recovery.threading, 'Thread', Thread)
    with Brain() as db:
        recovery.start(db, automatic=True)
    assert calls == [active_id]
    assert archived_id not in calls


def test_manual_recovery_keeps_archived_projects(monkeypatch):
    from app.services import memory_factory
    archived = brain_project('ARCH')
    with Brain() as db:
        before = {row.id for row in db.query(MemoryProjection).filter_by(status='failed')}
    old = datetime.now(timezone.utc) - timedelta(seconds=recovery.MIN_RETRY_SECONDS + 5)
    archived_id = projection(archived, projected_at=old)
    monkeypatch.setattr(recovery, '_archived_brain_ids', lambda db: {archived})
    monkeypatch.setattr(memory_factory, 'resolve_engine', lambda factory: 'eg2')
    monkeypatch.setattr(recovery, '_thread', None)
    monkeypatch.setattr(recovery, '_state', dict(running=False))
    calls = []

    class Thread:
        def __init__(self, **kwargs):
            calls.extend(kwargs['args'][0])

        def start(self):
            pass

    monkeypatch.setattr(recovery.threading, 'Thread', Thread)
    with Brain() as db:
        recovery.start(db, automatic=False)
    # La reprise manuelle garde l'affaire archivée, sans ramasser les lignes voisines.
    assert archived_id in calls
    assert set(calls) - before == {archived_id}
    with Brain() as db:
        assert db.get(MemoryProjection, archived_id).status == 'failed'


def test_automatic_run_skips_archived_even_when_queued(monkeypatch):
    from app.services import memory_factory, projections
    archived, active = brain_project('ARCH'), brain_project('ACTIF')
    archived_id, active_id = projection(archived, 'pending'), projection(active, 'pending')
    processed = []

    async def process(db, mem, **kwargs):
        processed.extend(kwargs['projection_ids'])
        db.get(MemoryProjection, kwargs['projection_ids'][0]).status = 'indexed'
        db.commit()
        return {'indexed': 1, 'failed': 0}

    monkeypatch.setattr(projections, 'process', process)
    monkeypatch.setattr(memory_factory, 'get_memory_adapter', lambda factory: object())
    monkeypatch.setattr(recovery, 'reconcile', lambda db: None)
    monkeypatch.setattr(recovery, '_archived_brain_ids', lambda db: {archived})
    monkeypatch.setattr(recovery, '_state', dict(running=True, total=2, processed=0, indexed=0, failed=0, error=None))
    recovery._stop.clear()
    recovery._run([archived_id, active_id], automatic=True)
    assert processed == [active_id]
    with Brain() as db:
        assert db.get(MemoryProjection, archived_id).status == 'pending'
    assert recovery._state['skipped'] == 1
    assert recovery._state['processed'] == 2
    assert not recovery._state['running']


def test_reconcile_ignores_archived_jobs(monkeypatch):
    archived, active = brain_project('ARCH'), brain_project('ACTIF')
    monkeypatch.setattr(recovery, '_archived_brain_ids', lambda db: {archived})
    kept = projection(archived, 'indexed')
    done = projection(active, 'indexed')
    kept_source = source(source_type='email', uri='synthetic://kept.eml')
    ready_source = source(source_type='email', uri='synthetic://ready.eml')
    kept_job = mail_job(kept_source, archived, kept)
    ready_job = mail_job(ready_source, active, done)
    with Brain() as db:
        recovery.reconcile(db)
    with Brain() as db:
        assert db.get(MailEnrichmentJob, kept_job).status == 'failed'
        assert db.get(MailEnrichmentJob, kept_job).error is None
        assert db.get(MailEnrichmentJob, ready_job).status == 'completed'


def test_queue_captured_meeting_ignores_archived_project(monkeypatch):
    brain = brain_project('ARCH')
    erp = f'erp-{uuid.uuid4()}'
    row_id = recording(brain, kind='', status='idle', erp_id=erp)
    monkeypatch.setattr(audio, '_archived_brain_ids', lambda db: {brain})

    class Session:
        kind, project_id, brain_project_id = 'meeting', erp, brain
        recording_id = row_id

    with Brain() as db:
        audio.queue_captured_meeting(db, Session())
        db.commit()
    with Brain() as db:
        row = db.get(MeetingRecording, row_id)
        assert row.job_kind == '' and row.job_status == 'idle'


def test_automatic_run_blocks_archived_without_brain_link(monkeypatch):
    brain = brain_project('ARCH')
    erp = erp_project('archived')  # No BrainLink row: the direct ERP id must be enough.
    row_id = recording(brain, kind=audio.DRAFT_SYNTHESIS, status='queued', erp_id=erp)
    monkeypatch.setattr(audio, '_archived_brain_ids', lambda db: set())
    monkeypatch.setattr(audio, '_run_job', lambda _: pytest.fail('archived job must not start'))
    assert audio.run_job(row_id) is False
    with Brain() as db:
        row = db.get(MeetingRecording, row_id)
        assert row.job_status == 'interrupted'
        assert row.error == audio.ARCHIVED_ERROR


def test_effective_start_parks_archived_job_without_data_loss(monkeypatch):
    brain = brain_project('ARCH')
    row_id = recording(brain, kind=audio.CAPTURE_TRANSCRIPTION, status='queued',
                       segments=[{'id': 'seg-1', 'text': 'conservé'}])
    monkeypatch.setattr(audio, '_archived_brain_ids', lambda db: {brain})
    monkeypatch.setattr(audio, '_transcribe', lambda *_: pytest.fail('archived job must not transcribe'))
    audio._run_job(row_id)
    with Brain() as db:
        row = db.get(MeetingRecording, row_id)
        assert row.job_status == 'interrupted'
        assert row.error == audio.ARCHIVED_ERROR
        assert row.segments == [{'id': 'seg-1', 'text': 'conservé'}]


def test_active_project_automatic_job_still_runs(monkeypatch):
    brain = brain_project('ACTIF')
    row_id = recording(brain, kind=audio.DRAFT_SYNTHESIS, status='queued')
    monkeypatch.setattr(audio, '_archived_brain_ids', lambda db: set())
    started = []
    monkeypatch.setattr(audio, '_run_job', lambda rid: started.append(rid))
    assert audio.run_job(row_id) is True
    assert started == [row_id]


def test_archived_before_draft_chain_does_not_queue_synthesis(monkeypatch):
    brain = brain_project('ARCH')
    row_id = recording(brain, kind=audio.CAPTURE_TRANSCRIPTION, status='queued')
    answers = iter([set(), {brain}])
    monkeypatch.setattr(audio, '_archived_brain_ids', lambda db: next(answers))
    monkeypatch.setattr(audio, '_transcribe', lambda row, path: {'segments': [{'id': 'seg-1', 'text': 'Texte'}]})
    audio._run_job(row_id)
    with Brain() as db:
        row = db.get(MeetingRecording, row_id)
        assert row.job_status == 'completed'
        assert row.job_kind == audio.CAPTURE_TRANSCRIPTION
