"""Small project-autonomy contracts with temporary ERP/Brain and a fake local model."""
from contextlib import contextmanager
import hashlib
import json
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app import db as brain_db
from app import models as brain_models
from app.db_support import configure_sqlite
from app.services import llm_activity
from backend.app import db as erp_db
from backend.app.models import BrainLink, Milestone, MilestoneCandidate, Project, TimeEntry
from backend.app.project_autonomy_models import (
    ProjectAutonomyControl, ProjectAutonomyEngineSlice, ProjectAutonomyNote, ProjectAutonomyState,
)
from backend.app.routers import project_autonomy as api
from backend.app.services import progress_evidence, project_autonomy as worker, xproji
from backend.app.services.project_operator import Operator, operator_context


QUOTE = "La date prévisionnelle du jalon Réception atelier est le 14/12/2026."


@pytest.fixture()
def stores(tmp_path, monkeypatch):
    engines = [create_engine(f"sqlite:///{(tmp_path / name).as_posix()}", connect_args={"check_same_thread": False})
               for name in ("autonomy-erp.db", "autonomy-brain.db")]
    for engine in engines:
        configure_sqlite(engine)
    erp_db.Base.metadata.create_all(engines[0])
    xproji.PilotImportBase.metadata.create_all(engines[0])
    brain_db.Base.metadata.create_all(engines[1])
    erp, brain = (sessionmaker(bind=engine, autoflush=False) for engine in engines)
    for module, name, value in ((worker, "SessionLocal", erp), (progress_evidence, "ERP", erp),
                                (api, "Brain", brain), (brain_db, "SessionLocal", brain)):
        monkeypatch.setattr(module, name, value)
    for env in ("AGENT_START_WORKERS", "AGENT_WORKER_GROUPS", "AGENT_PROJECT_AUTONOMY_ENABLED", "AGENT_OPERATOR_ROLE",
                "AGENT_OPERATOR_ID", "AGENT_OPERATOR_PROJECT_IDS", "AGENT_XPROJI_WORKER", "AGENT_XPROJI_EXPORT_ROOT"):
        monkeypatch.delenv(env, raising=False)
    monkeypatch.setenv("AGENT_KIARA_INFERENCE_URL", "http://127.0.0.1:19871")
    monkeypatch.setenv("PB_API_KEY", "isolated-gateway-fixture-token")

    @contextmanager
    def idle(*args):
        yield True

    monkeypatch.setattr(llm_activity, "idle", idle)
    worker._STOP.clear()
    worker._DELTA.clear()
    worker._WAKE.clear()
    calls = []

    def fake(gateway, messages):
        assert gateway == "http://127.0.0.1:19871"
        calls.append(messages)
        return json.dumps({"items": [{"kind": "facts", "quote": QUOTE}],
                           "dates": [{"target": "1", "field": "forecast_date", "date": "2026-12-14",
                                      "quote": QUOTE}]} if '"jalons": []' not in messages[1]["content"] else
                          {"items": [{"kind": "facts", "quote": QUOTE}], "dates": []})

    monkeypatch.setattr(worker, "generate", fake)
    with erp() as db:
        db.add_all([Project(id="erp-a", code="DEMO-142", title="Affaire A"),
                    Project(id="erp-b", code="DEMO-124", title="Affaire B")])
        db.flush()
        db.add_all([BrainLink(project_id="erp-a", brain_project_id="brain-shared"),
                    BrainLink(project_id="erp-b", brain_project_id="brain-shared"),
                    Milestone(id="jalon-a", title="Réception atelier", project_id="erp-a")])
        db.commit()
    with brain() as db:
        db.add(brain_models.Project(id="brain-shared", code="DIRECTORY", name="Affaires fictives"))
        db.commit()

    clock = SimpleNamespace(instant=1797112800.0)
    clock.now = lambda: clock.instant

    def add_source(sid="a", project_id="erp-a", value=QUOTE):
        with brain() as db:
            db.add(brain_models.Source(id=sid, project_id="brain-shared", source_type="email", status="resolved",
                                      sha256=hashlib.sha256(sid.encode()).hexdigest(), original_uri=f"fixture://{sid}",
                                      source_metadata={"erp_project_id": project_id, "subject": "Courriel fictif"}))
            db.flush()
            db.add(brain_models.SourceArtifact(id="att-" + sid, source_id=sid, kind="body_text", content_text=value))
            db.commit()

    store = SimpleNamespace(erp=erp, brain=brain, clock=clock, add_source=add_source, calls=calls, default_fake=fake)
    yield store
    for engine in engines:
        engine.dispose()


def command(store, action, revision, mode=None):
    with store.erp() as db:
        worker.control(db, "erp-a", action, revision, mode, clock=store.clock.now)


def state(store):
    with store.erp() as db:
        return api.describe("erp-a", db)


def tick(store, count=1):
    for _ in range(count):
        assert worker.process_next(store.clock.now)


def test_empty_read_does_not_opt_in_and_controls_are_scoped(stores, monkeypatch):
    original = state(stores)
    assert original["status"] == "disabled" and original["mode"] == "off" and original["note"] is None
    with stores.erp() as db:
        assert db.get(ProjectAutonomyState, "erp-a") is None
    assert not worker.process_next(stores.clock.now)
    with operator_context(Operator("reader", "reader", frozenset({"erp-a"}))):
        assert state(stores)["can_control"] is False
        with pytest.raises(HTTPException) as denied:
            command(stores, "policy", 0, "propose")
        assert denied.value.status_code == 403
    with operator_context(Operator("editor", "editor", frozenset({"erp-b"}))):
        with pytest.raises(HTTPException) as concealed:
            state(stores)
        assert concealed.value.status_code == 404
    monkeypatch.setenv("AGENT_WORKER_GROUPS", '["audio"]')
    assert state(stores)["available"] is False
    with pytest.raises(HTTPException) as disabled:
        command(stores, "policy", 0, "observe")
    assert disabled.value.status_code == 409
    monkeypatch.setenv("AGENT_WORKER_GROUPS", '["knowledge"]')
    command(stores, "policy", 0, "observe")
    with pytest.raises(HTTPException) as outdated:
        command(stores, "pause", 0)
    assert outdated.value.status_code == 409


def test_reconcile_note_uses_delta_and_no_new_model_on_metrics_only(stores):
    stores.add_source()
    stores.add_source("foreign", "erp-b", "AUTRE AFFAIRE STRICTEMENT EXCLUE")
    command(stores, "policy", 0, "observe")
    tick(stores, 3)  # prepare -> persisted single lot -> publish
    first = state(stores)["note"]
    assert first["revision"] == 1 and first["coverage"]["processed"] == 1
    assert first["sections"][0]["items"][0]["proofs"][0]["source_id"] == "a"
    assert len(stores.calls) == 1 and "STRICTEMENT EXCLUE" not in repr(stores.calls)
    stores.clock.instant += 60
    tick(stores)
    assert state(stores)["note"]["revision"] == 1
    with stores.erp() as db:
        db.add(TimeEntry(id="heure-simple", project_id="erp-a", person="Ne pas exposer", hours=2, date="2026-12-12"))
        db.commit()
    worker.notify_delta()
    tick(stores)
    updated = state(stores)["note"]
    assert updated["revision"] == 2 and updated["metrics"]["consumed_hours"] == 2
    assert len(stores.calls) == 1 and "Ne pas exposer" not in repr(updated)
    with stores.erp() as db:
        assert [row["revision"] for row in api.history("erp-a", 10, db)["items"]] == [2, 1]


def test_crash_recovery_does_not_repeat_committed_cursor_and_durable_budget(stores, monkeypatch):
    stores.add_source("first")
    stores.add_source("second")
    command(stores, "policy", 0, "observe")
    tick(stores, 2)
    with stores.erp() as db:
        assert db.get(ProjectAutonomyState, "erp-a").cursor == 1
    interrupted = worker.claim_due(stores.clock.now())
    assert interrupted is not None and worker._reserve(interrupted, stores.clock.now)[0] == "reserved"
    # Simulate another process with the same authority and an unexpired lease.
    assert not worker.process_next(stores.clock.now)
    stores.clock.instant += worker.LEASE_SECONDS + 1
    monkeypatch.setattr(worker, "BUDGET_SECONDS", 2 * worker.RESERVE_SECONDS)
    tick(stores)
    assert state(stores)["status"] == "waiting_budget" and len(stores.calls) == 1
    with stores.erp() as db:
        assert db.get(ProjectAutonomyState, "erp-a").cursor == 1
        assert db.get(ProjectAutonomyEngineSlice, interrupted.token).outcome == "reserved"
    stores.clock.instant += 3600
    tick(stores, 2)
    assert state(stores)["note"]["coverage"]["processed"] == 2
    assert len(stores.calls) == 2


def test_pause_revokes_a_running_result_then_resumes_same_cursor(stores, monkeypatch):
    stores.add_source()
    command(stores, "policy", 0, "propose")
    tick(stores)

    def interrupted(gateway, messages):
        with operator_context(Operator("local-editor", "editor", frozenset({"erp-a"}))):
            command(stores, "pause", 1)
        return stores.default_fake(gateway, messages)

    monkeypatch.setattr(worker, "generate", interrupted)
    assert not worker.process_next(stores.clock.now)
    assert state(stores)["status"] == "paused"
    with stores.erp() as db:
        assert db.get(ProjectAutonomyState, "erp-a").cursor == 0
        assert db.scalar(select(func.count(MilestoneCandidate.id))) == 0
        assert db.scalar(select(func.count(ProjectAutonomyNote.revision))) == 0
    command(stores, "resume", 2)
    monkeypatch.setattr(worker, "generate", stores.default_fake)
    tick(stores, 2)
    assert state(stores)["note"]["revision"] == 1
    with stores.erp() as db:
        assert db.get(Milestone, "jalon-a").forecast_date == ""
        assert db.scalar(select(func.count(MilestoneCandidate.id))) == 1
        assert db.scalar(select(func.count(ProjectAutonomyControl.revision))) == 3


def test_source_reassignment_revokes_note_and_history(stores):
    stores.add_source()
    command(stores, "policy", 0, "observe")
    tick(stores, 3)
    with stores.brain() as db:
        db.get(brain_models.Source, "a").source_metadata = {"erp_project_id": "erp-b", "subject": "Retiré"}
        db.commit()
    snapshot = state(stores)
    assert snapshot["stale"] and QUOTE not in str(snapshot)
    with stores.erp() as db:
        assert QUOTE not in str(api.history("erp-a", 10, db))
    worker.notify_delta()
    tick(stores)
    assert not state(stores)["note"]["sections"] and len(stores.calls) == 1


def test_never_uses_nonlocal_urls_or_fallback_but_projects_deterministic_data(stores, monkeypatch):
    stores.add_source()
    monkeypatch.setenv("AGENT_KIARA_INFERENCE_URL", "https://127.0.0.1.example.org:19871")
    command(stores, "policy", 0, "observe")
    tick(stores)
    value = state(stores)
    assert value["status"] == "waiting_model" and not stores.calls
    assert value["note"]["coverage"]["processed"] == 0
    assert value["note"]["coverage"]["total"] == 1
    assert not value["note"]["sections"]


def test_recent_observation_reports_truncated_scan_and_ignores_derived(stores, monkeypatch):
    stores.add_source("original")
    stores.add_source("new")
    with stores.brain() as db:
        db.get(brain_models.Source, "new").source_metadata = {"erp_project_id": "erp-a", "derived": True}
        db.commit()
    monkeypatch.setattr(worker.inputs, "MAX_PROOF_CANDIDATES", 1)
    command(stores, "policy", 0, "observe")
    tick(stores)
    note = state(stores)["note"]
    assert note["coverage"] == {"processed": 0, "total": 0, "limited": True, "failed": 0}
    assert not stores.calls and not note["sections"]


def test_project_projections_cannot_reenter_portable_archives(stores):
    from backend.app.services.project_archive import _validate_tables

    with pytest.raises(HTTPException) as denied:
        _validate_tables(erp_db.Base.metadata, {"projects": [{"id": "erp-a"}], "project_autonomy_states": []})
    assert denied.value.status_code == 400
