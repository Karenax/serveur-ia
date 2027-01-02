"""Archive state is re-read per item; an unknown state suspends automation.

Synthetic fixtures only: temporary databases from the shared conftest, no real data.
"""
import uuid

import pytest

from app.db import SessionLocal as Brain
from app.models import MemoryProjection, Project
from app.services import memory_recovery as recovery
from app.services import project_automation
from app.services import session_proactive as worker
from tests.test_meeting_sessions import stores as stores_fixture

stores = stores_fixture


@pytest.fixture(autouse=True)
def stopped_workers():
    recovery._stop.clear()
    worker._stop.clear()
    yield
    recovery._stop.clear()
    worker._stop.clear()


def brain_project(prefix='ARCH'):
    with Brain() as db:
        project = Project(code=f'{prefix}-{uuid.uuid4().hex}', name=prefix)
        db.add(project)
        db.commit()
        return project.id


def projection(project_id, status='pending'):
    with Brain() as db:
        row = MemoryProjection(project_id=project_id, purpose='evidence', content_hash='', status=status)
        db.add(row)
        db.commit()
        return row.id


def _process_stub(monkeypatch, processed):
    from app.services import memory_factory, projections

    async def process(db, mem, **kwargs):
        processed.extend(kwargs['projection_ids'])
        db.get(MemoryProjection, kwargs['projection_ids'][0]).status = 'indexed'
        db.commit()
        return {'indexed': 1, 'failed': 0}

    monkeypatch.setattr(projections, 'process', process)
    monkeypatch.setattr(memory_factory, 'get_memory_adapter', lambda factory: object())
    monkeypatch.setattr(recovery, 'reconcile', lambda db: None)
    monkeypatch.setattr(recovery, '_state', dict(running=True, total=2, processed=0, indexed=0,
                                                 failed=0, skipped=0, error=None))


def test_automatic_run_rereads_archive_before_each_projection(monkeypatch):
    archived, active = brain_project('ARCH'), brain_project('ACTIF')
    archived_id, active_id = projection(archived), projection(active)
    processed, calls = [], []
    answers = iter([set(), {archived}])  # Opened at the start, archived mid-batch.

    def archived_ids(db):
        calls.append(1)
        return next(answers)

    _process_stub(monkeypatch, processed)
    monkeypatch.setattr(recovery, '_archived_brain_ids', archived_ids)
    recovery._run([active_id, archived_id], automatic=True)

    assert len(calls) == 2
    assert processed == [active_id]
    assert recovery._state['skipped'] == 1
    assert recovery._state['error'] is None
    with Brain() as db:
        assert db.get(MemoryProjection, archived_id).status == 'pending'


def test_automatic_run_resumes_a_project_reopened_mid_batch(monkeypatch):
    archived, active = brain_project('ARCH'), brain_project('ACTIF')
    archived_id, active_id = projection(archived), projection(active)
    processed = []
    answers = iter([{archived}, set()])  # Reopened before the second projection.

    _process_stub(monkeypatch, processed)
    monkeypatch.setattr(recovery, '_archived_brain_ids', lambda db: next(answers))
    recovery._run([archived_id, active_id], automatic=True)

    assert processed == [active_id]
    assert recovery._state['skipped'] == 1
    assert recovery._state['error'] is None


def test_manual_run_never_reads_archive_state(monkeypatch):
    archived = brain_project('ARCH')
    archived_id = projection(archived)
    processed = []

    def archived_ids(db):
        pytest.fail('manual recovery must not depend on the archive state')

    _process_stub(monkeypatch, processed)
    monkeypatch.setattr(recovery, '_archived_brain_ids', archived_ids)
    recovery._run([archived_id], automatic=False)

    assert processed == [archived_id]
    assert recovery._state['error'] is None


def test_erp_archive_state_unavailable_suspends_the_turn(stores, monkeypatch):
    from tests.test_auto_enhancement import seed, events
    from tests.test_session_assistant import model, enhancement_reply

    brain, _, pid, _ = stores
    sid = seed(stores)
    model(monkeypatch, lambda cfg, messages, **kwargs: enhancement_reply(messages))
    monkeypatch.setattr(project_automation, 'safe_archived_brain_ids', lambda db: set())
    monkeypatch.setattr('backend.app.db.SessionLocal', lambda: (_ for _ in ()).throw(RuntimeError('ERP indisponible')))

    with brain() as db:
        erp_ids, brain_ids = worker._archived_ids(db)
    assert erp_ids is None and brain_ids == set()
    assert worker._suspended((erp_ids, brain_ids)) is True

    worker.tick()
    assert not events(brain, 'enhancement.auto-observed')
    assert not events(brain, 'enhancement.auto-attempt')
    with brain() as db:
        from app.services import meeting_sessions as sessions
        status = worker.automatic_status(db, sessions.get_session(db, sid))
    assert status['state'] == 'disabled' and 'indisponible' in status['detail']


def test_brain_archive_state_unavailable_suspends_the_turn(stores, monkeypatch):
    from tests.test_auto_enhancement import seed, events
    from tests.test_session_assistant import model, enhancement_reply

    brain, _, _, _ = stores
    seed(stores)
    model(monkeypatch, lambda cfg, messages, **kwargs: enhancement_reply(messages))
    monkeypatch.setattr(project_automation, 'safe_archived_brain_ids', lambda db: None)

    with brain() as db:
        erp_ids, brain_ids = worker._archived_ids(db)
    assert erp_ids == set() and brain_ids is None
    worker.tick()
    assert not events(brain, 'enhancement.auto-observed')
    assert not events(brain, 'enhancement.auto-attempt')


def test_unknown_state_writes_no_reservation(stores, monkeypatch):
    from tests.test_auto_enhancement import seed, events
    from app.services import meeting_sessions as sessions

    brain, _, _, _ = stores
    sid = seed(stores)
    with brain() as db:
        row = sessions.get_session(db, sid)
        assert worker._observe(db, row, (None, set())) is None
        assert worker._observe(db, row, (set(), None)) is None
    assert not events(brain, 'enhancement.auto-attempt')


def test_session_without_project_is_kept(stores, monkeypatch):
    from tests.test_auto_enhancement import seed, events
    from tests.test_session_assistant import model, enhancement_reply

    brain, _, _, _ = stores
    seed(stores, project=False)
    model(monkeypatch, lambda cfg, messages, **kwargs: enhancement_reply(messages))
    worker.tick()
    assert len(events(brain, 'enhancement.auto-observed')) == 1


def test_archive_is_rechecked_before_the_proposal(stores, monkeypatch):
    from tests.test_auto_enhancement import seed, settle, events
    from tests.test_session_assistant import model, enhancement_reply

    brain, _, pid, _ = stores
    sid = seed(stores)
    model(monkeypatch, lambda cfg, messages, **kwargs: enhancement_reply(messages))
    worker.tick()  # First pass only records the stable snapshot.
    settle(brain, sid, 9)
    answers = iter([(set(), set()), (set(), set()), ({pid}, set())])

    def archived_ids(db):
        return next(answers)

    monkeypatch.setattr(worker, '_archived_ids', archived_ids)
    monkeypatch.setattr('app.services.session_enhancements.propose',
                        lambda *args, **kwargs: pytest.fail('archived project must not generate'))
    worker.tick()

    assert not events(brain, 'enhancement.proposed')
    errors = events(brain, 'enhancement.auto-error')
    assert errors and 'annulée' in errors[-1]['error'] and errors[-1]['retryable'] is False
