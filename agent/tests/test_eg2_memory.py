"""Production EG2 contract: persistence, ownership, atomic failure and profile isolation."""
import asyncio
from contextlib import closing
import sqlite3
import uuid

import pytest

from app.db import SessionLocal
from app.models import Project, Source, SourceArtifact
from app.services.eg2_memory import EG2MemoryAdapter, eg2_passages, split_passages


class Channel:
    profile = "eg2-test"
    model = "text-embedding-embeddinggemma-2"

    async def embed(self, texts, query=False):
        return [[1.0, 0.0] if "316L" in t else [0.0, 1.0] for t in texts]


def seed(source_type="email"):
    with SessionLocal() as db:
        p = Project(code="EG2-" + uuid.uuid4().hex, name="Isolation")
        db.add(p)
        db.flush()
        s = Source(project_id=p.id, status="resolved", source_type=source_type,
                   original_uri="test://eg2", sha256=uuid.uuid4().hex)
        db.add(s)
        db.flush()
        db.add(SourceArtifact(source_id=s.id, kind="body_text", content_text="Inox 316L"))
        db.commit()
        return p.id, s.id


@pytest.mark.parametrize(("version", "fixed"), [
    ((3, 44, 5), False), ((3, 44, 6), True), ((3, 49, 2), False),
    ((3, 50, 4), False), ((3, 50, 7), True), ((3, 51, 2), False),
    ((3, 51, 3), True), ((3, 53, 1), True),
])
def test_wal_reset_fix_versions(version, fixed):
    from app.db_support import wal_reset_is_fixed

    assert wal_reset_is_fixed(version) is fixed


def test_legacy_eg2_index_changes_journal_and_retains_passages(tmp_path, monkeypatch):
    from app.db_support import backup_sqlite

    async def exercise():
        project, source = seed()
        path = tmp_path / "index.db"
        adapter = EG2MemoryAdapter(SessionLocal, channel=Channel(), path=path)
        with closing(sqlite3.connect(path)) as db:
            assert db.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        with monkeypatch.context() as override:
            override.setattr(sqlite3, "sqlite_version_info", (3, 53, 1))
            await adapter.remember_evidence(project, "Inox 316L", {"source_id": source})

        with monkeypatch.context() as override:
            override.setattr(sqlite3, "sqlite_version_info", (3, 50, 4))
            assert (await adapter.recall(project, "316L", ["evidence"]))[0]["text"] == "Inox 316L"
            with adapter._connect() as db:
                assert db.execute("PRAGMA journal_mode").fetchone() == ("delete",)
                assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)

        restored = tmp_path / "backup.db"
        backup_sqlite(path, restored)
        with closing(sqlite3.connect(restored)) as db:
            assert db.execute("SELECT text FROM passages").fetchall() == [("Inox 316L",)]

    asyncio.run(exercise())


def test_persistent_index_provenance_project_filter_and_canonical_invalidation(tmp_path):
    async def run():
        project, source = seed()
        path = tmp_path / "index.db"
        adapter = EG2MemoryAdapter(SessionLocal, channel=Channel(), path=path)
        ref = await adapter.remember_evidence(project, "Inox 316L", {"source_id": source})
        adapter = EG2MemoryAdapter(SessionLocal, channel=Channel(), path=path)
        assert not await adapter.recall("foreign", "316L", ["evidence"])
        hits = await adapter.recall(project, "316L", ["evidence"])
        assert hits[0]["source_id"] == source and hits[0]["level"] == "proposed"
        with SessionLocal() as db:
            db.get(Source, source).status = "discarded"
            db.commit()
        assert not await adapter.recall(project, "316L", ["evidence"])
        assert await adapter.forget_projection("foreign", ref)
        assert (await adapter.health())["passages"] == 1
        assert await adapter.forget_projection(project, ref)
        assert (await adapter.health())["passages"] == 0
    asyncio.run(run())


def test_failed_replacement_preserves_old_index_and_profile_change_fails_closed(tmp_path):
    async def run():
        project, source = seed()
        adapter = EG2MemoryAdapter(SessionLocal, channel=Channel(), path=tmp_path / "index.db")
        await adapter.remember_evidence(project, "Inox 316L", {"source_id": source})
        class Failing(Channel):
            async def embed(self, texts, query=False):
                raise RuntimeError("server unavailable")
        failing = EG2MemoryAdapter(SessionLocal, channel=Failing(), path=adapter.path)
        with pytest.raises(RuntimeError):
            await failing.remember_evidence(project, "Updated material", {"source_id": source})
        assert (await adapter.recall(project, "316L", ["evidence"]))[0]["text"] == "Inox 316L"
        class Different(Channel):
            profile = "new-profile"
        changed = EG2MemoryAdapter(SessionLocal, channel=Different(), path=adapter.path)
        with pytest.raises(ValueError, match="reconstruction"):
            await changed.recall(project, "316L", ["evidence"])
    asyncio.run(run())


def test_profile_change_is_reported_then_rebuilt_from_canonical_project(tmp_path, monkeypatch):
    from app.config import settings

    async def exercise():
        project, source = seed("document")
        index = tmp_path / "index.db"
        original = EG2MemoryAdapter(SessionLocal, channel=Channel(), path=index)
        await original.remember_evidence(project, "Inox 316L", {"source_id": source})

        channel = Channel()
        channel.profile = "profile-v2"
        candidate = EG2MemoryAdapter(SessionLocal, channel=channel, path=index)
        assert candidate.health_snapshot()["status"] == "reindex_required"
        with pytest.raises(ValueError, match="reconstruction nécessaire"):
            await candidate.recall(project, "316L", ["evidence"])

        rebuilt = await candidate.rebuild_project(project)
        assert rebuilt["status"] == "rebuilt"
        assert rebuilt["projections"]["indexed"] == 1
        assert candidate.health_snapshot()["status"] == "ok"
        hits = await candidate.recall(project, "316L", ["evidence"])
        assert [hit["source_id"] for hit in hits] == [source]
        with candidate._connect() as db:
            assert db.execute("SELECT DISTINCT profile FROM passages").fetchall() == [("profile-v2",)]

    monkeypatch.setattr(settings, "memory_engine", "eg2")
    asyncio.run(exercise())


def test_long_chunking_retains_every_word_including_final_decision():
    text = " ".join(f"word{i}" for i in range(2000)) + "\n\nDécision finale inox 316L."
    chunks = split_passages(text)
    assert len(chunks) > 10 and all(len(c.split()) <= 160 for c in chunks)
    assert set(text.split()) <= set(" ".join(chunks).split())
    assert chunks[-1] == "Décision finale inox 316L."


def test_recall_uses_only_migrated_sources_and_reports_partial_index(tmp_path):
    async def run():
        project, old_source = seed()
        _, ready_source = seed()
        with SessionLocal() as db:
            db.get(Source, ready_source).project_id = project
            db.commit()
        old = EG2MemoryAdapter(SessionLocal, channel=Channel(), path=tmp_path / 'index.db')
        await old.remember_evidence(project, 'Inox 316L', {'source_id': old_source})
        channel = Channel()
        channel.profile = 'new-profile'
        current = EG2MemoryAdapter(SessionLocal, channel=channel, path=old.path)
        await current.remember_evidence(project, 'Inox 316L', {'source_id': ready_source})
        results = await current.recall(project, '316L', ['evidence'])
        assert [item['source_id'] for item in results if 'source_id' in item] == [ready_source]
        assert any('reconstruction' in item.get('error', '') for item in results)

    asyncio.run(run())


def test_eg2_chunks_a_long_run_without_losing_characters():
    text = 'a1' * 21000 + ' fin'
    passages = eg2_passages(text)
    assert all(len(passage) <= 1536 for passage in passages)
    assert ''.join(passages) == text


def test_replaced_artifact_is_excluded_before_reindexing(tmp_path):
    async def run():
        project, source = seed()
        adapter = EG2MemoryAdapter(SessionLocal, channel=Channel(), path=tmp_path / "index.db")
        await adapter.remember_evidence(project, "Inox 316L", {"source_id": source})
        with SessionLocal() as db:
            db.query(SourceArtifact).filter_by(source_id=source).one().content_text = "Document remplacé"
            db.commit()
        assert not await adapter.recall(project, "316L", ["evidence"])
    asyncio.run(run())


def test_remote_failure_keeps_validated_truth_available(tmp_path):
    async def run():
        from app.models import KnowledgeItem
        project, source = seed()
        adapter = EG2MemoryAdapter(SessionLocal, channel=Channel(), path=tmp_path / "index.db")
        await adapter.remember_evidence(project, "Inox 316L", {"source_id": source})
        with SessionLocal() as db:
            db.add(KnowledgeItem(project_id=project, status="validated", kind="requirement",
                                 subject="Matière", value="Inox 316L", validated_by="human"))
            db.commit()
        class Failing(Channel):
            async def embed(self, texts, query=False):
                raise RuntimeError("remote unavailable")
        failed = EG2MemoryAdapter(SessionLocal, channel=Failing(), path=adapter.path)
        hits = await failed.recall(project, "316L", ["truth", "evidence"])
        assert hits[0]["value"] == "Inox 316L" and hits[0]["level"] == "validated"
        assert hits[-1]["error"]
    asyncio.run(run())


def test_memory_index_settings_guard_only_new_paths(tmp_path, monkeypatch):
    from pathlib import Path

    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.config import settings
    from app.models import AppSetting
    from app.routers import settings as routes

    storage = tmp_path / "storage"
    monkeypatch.setattr(settings, "storage_dir", str(storage))
    old_index = tmp_path / "ancien" / "index.db"
    engine = create_engine(f"sqlite:///{tmp_path / 'settings.db'}")
    AppSetting.__table__.create(engine)
    session = sessionmaker(bind=engine)
    with session.begin() as db:
        db.add(AppSetting(key="memory", value={"index_path": str(old_index)}))

    def isolated_db():
        with session() as db:
            yield db

    app = FastAPI()
    app.include_router(routes.router)
    app.dependency_overrides[routes.get_db] = isolated_db

    try:
        with TestClient(app) as client:
            url = "/v1/settings/memory"
            assert client.put(url, json={"index_path": str(old_index)}).status_code == 200
            assert client.put(url, json={"index_path": str(storage / "autre.db")}).status_code == 422
            outside = storage / "eg2" / ".." / "hors-index.db"
            assert client.put(url, json={"index_path": str(outside)}).status_code == 422
            invalid_name = storage / "eg2" / "invalid\x00.db"
            assert client.put(url, json={"index_path": str(invalid_name)}).status_code == 422
            colon = storage / "eg2" / "index:second.db"
            assert client.put(url, json={"index_path": str(colon)}).status_code == 422
            assert client.get("/v1/settings").json()["memory"]["index_path"] == str(old_index)

            managed = storage / "eg2" / "profil" / "index.db"
            accepted = client.put(url, json={"index_path": str(managed)})
            assert accepted.status_code == 200, accepted.text
            assert Path(accepted.json()["index_path"]) == managed.resolve()
            assert not managed.exists()
            assert client.put(url, json={"index_path": ""}).json()["index_path"] == ""
    finally:
        engine.dispose()


PROBE_ROUTES = ("/v1/settings/memory/test", "/api/v1/brain/memory-test")


def test_memory_probe_never_contacts_server_in_fixture_mode(monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app

    async def forbidden(self):
        raise AssertionError("External probe in isolated tests")

    monkeypatch.setattr(EG2MemoryAdapter, "probe", forbidden)
    with TestClient(app) as client:
        for path in PROBE_ROUTES:
            response = client.post(path)
            assert response.status_code == 200 and response.json()["status"] == "skipped"


def test_memory_probe_reuses_service_loop_and_respects_both_roles(monkeypatch):
    from fastapi.testclient import TestClient

    from app.config import settings
    from app.main import app

    observed = []

    async def probe(self):
        await asyncio.sleep(0)
        observed.append(asyncio.get_running_loop())
        return {"status": "ok", "engine": "eg2"}

    monkeypatch.setattr(settings, "memory_engine", "eg2")
    monkeypatch.setattr(EG2MemoryAdapter, "probe", probe)
    monkeypatch.setenv("AGENT_START_WORKERS", "0")
    with TestClient(app) as client:
        service_loop = client.portal.call(asyncio.get_running_loop)
        for path in PROBE_ROUTES:
            response = client.post(path)
            assert response.status_code == 200 and response.json()["engine"] == "eg2"
        monkeypatch.setenv("AGENT_OPERATOR_ROLE", "editor")
        for path in PROBE_ROUTES:
            assert client.post(path).status_code == 403
    assert observed == [service_loop, service_loop]
