"""The normal async ERP memory retry keeps its scope and durable projection queue."""
import asyncio

from fastapi.testclient import TestClient
import httpx
import pytest

from app.db import SessionLocal
from app.main import app
from app.models import KnowledgeItem, MemoryDatasetMapping, MemoryProjection
from app.services import brain_projects, local_dispatch
from backend.app.routers import brain
from .test_project_access import context, role


def test_erp_retry_releases_its_session_and_keeps_interrupted_projection_retriable(context, monkeypatch):
    monkeypatch.setenv('AGENT_BRAIN_TRANSPORT', 'internal')
    project, foreign = context['bids']
    erp, foreign_erp = context['pids']
    projection_ids = []
    with SessionLocal() as db:
        for owner in (project, foreign):
            fact = db.query(KnowledgeItem).filter_by(project_id=owner, status='validated').one()
            mapping = MemoryDatasetMapping(project_id=owner, purpose='truth', engine='fixture-memory',
                                           dataset_name='fixture-retry-' + owner)
            db.add(mapping)
            db.flush()
            projection = MemoryProjection(project_id=owner, purpose='truth', knowledge_item_id=fact.id,
                                          dataset_mapping_id=mapping.id, status='pending', content_hash='')
            db.add(projection)
            db.flush()
            projection_ids.append(projection.id)
        db.commit()

    def no_dispatch(*args, **kwargs):
        pytest.fail('Le POST ERP utilise toujours le répartiteur réflexif')

    monkeypatch.setattr(local_dispatch, 'call', no_dispatch)
    observed_sessions = []
    closed_sessions = []
    observed_loops = []
    recalled_projects = []
    retry = brain_projects.retry_memory

    async def observe_session(db, project_id):
        observed_sessions.append(db)
        original_close = db.close

        def close():
            closed_sessions.append(db)
            original_close()

        db.close = close
        return await retry(db, project_id)

    monkeypatch.setattr(brain_projects, 'retry_memory', observe_session)

    def status(offset):
        with SessionLocal() as db:
            row = db.get(MemoryProjection, projection_ids[offset])
            return row.status, row.external_ref

    async def scenario():
        entered = asyncio.Event()
        cancelled = asyncio.Event()
        asgi_loop = asyncio.get_running_loop()

        class Memory:
            async def health(self):
                observed_loops.append(asyncio.get_running_loop())
                return {'engine': 'fixture-memory'}

            async def remember_truth(self, project_id, item):
                recalled_projects.append(project_id)
                if len(recalled_projects) == 1:
                    entered.set()
                    try:
                        await asyncio.Event().wait()
                    finally:
                        cancelled.set()
                return 'fixture-ref'

        monkeypatch.setattr(brain_projects, 'get_memory_adapter', lambda *_: Memory())
        path = f'/api/v1/projects/{erp}/brain/memory/retry'
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://testserver') as client:
            role(monkeypatch, 'reader', [erp])
            assert (await client.post(path)).status_code == 403
            role(monkeypatch, 'editor', [erp])
            assert (await client.post(f'/api/v1/projects/{foreign_erp}/brain/memory/retry')).status_code == 404
            assert (await client.post(f'/v1/projects/{foreign}/memory/retry')).status_code == 404
            assert not observed_sessions
            request = asyncio.create_task(client.post(path))
            await asyncio.wait_for(entered.wait(), 5)
            request.cancel()
            with pytest.raises(asyncio.CancelledError):
                await request
            await asyncio.wait_for(cancelled.wait(), 5)
            assert closed_sessions == observed_sessions and len(closed_sessions) == 1
            assert status(0) == ('pending', None)
            assert (reply := await client.post(path)).status_code == 200, reply.text
            assert reply.json() == {'indexed': 1, 'failed': 0, 'forgotten': 0}
            assert status(0) == ('indexed', 'fixture-ref')
            assert status(1) == ('pending', None)
            canonical = await client.post(f'/v1/projects/{project}/memory/retry')
            assert canonical.status_code == 200, canonical.text
            assert canonical.json() == {'indexed': 0, 'failed': 0, 'forgotten': 0}
        assert observed_loops == [asgi_loop] * 3
        assert recalled_projects == [project, project]
        assert len({id(session) for session in observed_sessions}) == 3
        assert set(closed_sessions) == set(observed_sessions)

    asyncio.run(scenario())


def test_erp_retry_preserves_optional_http_transport(context, monkeypatch):
    monkeypatch.setenv('AGENT_BRAIN_TRANSPORT', 'http')
    seen = []

    def external(method, path, body, timeout):
        with pytest.raises(RuntimeError):
            asyncio.get_running_loop()
        seen.append((method, path, body, timeout))
        return {'indexed': 2, 'failed': 1, 'forgotten': 3}

    monkeypatch.setattr(brain, '_call', external)
    response = TestClient(app).post(f"/api/v1/projects/{context['pids'][0]}/brain/memory/retry")
    assert response.status_code == 200 and response.json() == {'indexed': 2, 'failed': 1, 'forgotten': 3}
    assert seen == [('POST', f"/v1/projects/{context['bids'][0]}/memory/retry", {}, 300)]
