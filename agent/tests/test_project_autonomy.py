"""Small project-autonomy contracts with temporary ERP/Brain and a fake local model."""
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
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
from backend.app.models import BrainLink, Meeting, Milestone, MilestoneCandidate, Project, Task, TimeEntry
from backend.app.project_autonomy_models import (
    ProjectAutonomyControl, ProjectAutonomyEngineSlice, ProjectAutonomyNote, ProjectAutonomyPreferences,
    ProjectAutonomyQuestion, ProjectAutonomySolicitation, ProjectAutonomyState,
)
from backend.app.project_planning_models import PlanningTaskDetail, PlanningTaskEdge, TaskPlan
from backend.app.routers import project_autonomy as api
from backend.app.services import (
    progress_evidence, project_autonomy as worker, project_autonomy_companion as companion, xproji,
)
from backend.app.services.project_autonomy_audits import ScheduleChange
from backend.app.services.project_autonomy_dialog import Reply
from backend.app.services import project_autonomy_proposals as reviews
from backend.app.services.project_autonomy_memory import LevelChange, QuestionChange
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
                                (api, "Brain", brain), (companion, "Brain", brain),
                                (brain_db, "SessionLocal", brain)):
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
        return json.dumps({"items": [{"kind": "facts", "quote": QUOTE}]})

    monkeypatch.setattr(worker, "generate", fake)
    monkeypatch.setattr(worker, "generate_brief", lambda gateway, messages: "Lecture de recette.")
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


def memory_items(store, project="erp-a"):
    with store.erp() as db:
        return api.questions(project, limit=100, after="", db=db)["items"]


def edit_question(store, question, **changes):
    with store.erp() as db:
        return api.update_question("erp-a", question["key"],
                                   QuestionChange(revision=question["revision"], **changes), db)


def test_memory_keeps_replies_and_reports_across_reconciliation(stores, tmp_path):
    from app.db_support import backup_sqlite
    from backend.app.project_autonomy_models import ProjectAutonomyQuestion, ProjectAutonomyQuestionEvent

    command(stores, "policy", 0, "observe")
    tick(stores)
    original = next(row for row in memory_items(stores) if row["id"] == "missing-remaining")
    reported = edit_question(stores, original, status="deferred", answer="Estimation provisoire",
                             kind="hypothesis", remind_at="2099-12-18T09:00:00+01:00")
    for _ in range(3):
        stores.clock.instant += 60
        tick(stores)
    matches = [row for row in memory_items(stores) if row["id"] == original["id"]]
    assert matches == [reported]
    stores.erp.kw["bind"].dispose()
    assert next(row for row in memory_items(stores) if row["key"] == original["key"]) == reported
    with pytest.raises(HTTPException) as stale:
        edit_question(stores, original, status="resolved")
    assert stale.value.status_code == 409
    corrected = edit_question(stores, reported, status="pending_validation",
                              answer="32 heures", kind="declaration")
    assert corrected["remind_at"] is None
    with stores.erp() as db:
        history = api.question_history("erp-a", original["key"], before=None, limit=10, db=db)
        assert [event["value"].get("answer") for event in history["items"]] == [
            "32 heures", "Estimation provisoire", None]
        assert db.get(Project, "erp-a").remaining_hours is None
    restored = tmp_path / "restored.db"
    backup_sqlite(tmp_path / "autonomy-erp.db", restored)
    engine = create_engine(f"sqlite:///{restored.as_posix()}")
    try:
        with sessionmaker(bind=engine)() as db:
            row = db.get(ProjectAutonomyQuestion, ("erp-a", original["key"]))
            event = db.get(ProjectAutonomyQuestionEvent, ("erp-a", original["key"], reported["revision"]))
            assert row.data["answer"] == "32 heures"
            assert event.data["value"]["remind_at"] == "2099-12-18T09:00:00+01:00"
    finally:
        engine.dispose()


def test_memory_rechecks_proof_access_and_isolates_questions(stores):
    stores.add_source()
    stores.add_source("other", "erp-b")
    command(stores, "policy", 0, "observe")
    tick(stores, 3)
    question = next(row for row in memory_items(stores) if row["id"] == "missing-remaining")
    with pytest.raises(HTTPException) as missing:
        edit_question(stores, question, status="resolved", answer=QUOTE, kind="fact", artifacts=["att-other"])
    assert missing.value.status_code == 404
    edit_question(stores, question, status="resolved", answer=QUOTE, kind="fact", artifacts=["att-a"])
    assert memory_items(stores, "erp-b") == []
    with operator_context(Operator("reader", "reader", frozenset({"erp-a"}))):
        with pytest.raises(HTTPException) as denied:
            edit_question(stores, question, status="open")
        assert denied.value.status_code == 403
    with operator_context(Operator("other", "editor", frozenset({"erp-b"}))):
        with pytest.raises(HTTPException) as concealed:
            memory_items(stores)
        assert concealed.value.status_code == 404
    with stores.brain() as db:
        db.get(brain_models.Source, "a").source_metadata = {"erp_project_id": "erp-b"}
        db.commit()
    current = next(row for row in memory_items(stores) if row["key"] == question["key"])
    assert current["status"] == "unconfirmed" and current["answer"] is None
    with stores.erp() as db:
        history = api.question_history("erp-a", question["key"], before=None, limit=10, db=db)
        assert QUOTE not in repr(history)
    stores.clock.instant += 60
    tick(stores)
    assert next(row for row in memory_items(stores) if row["key"] == question["key"])["revision"] == 3


def test_memory_settings_are_scoped_revision_checked_and_do_not_activate(stores):
    with stores.erp() as db:
        value = api.proactivity("erp-a", LevelChange(revision=0, level="sustained"), db)
        assert value["revision"] == 1
        assert api.describe("erp-a", db)["mode"] == "off"
        assert api.describe("erp-b", db)["proactivity"]["level"] == "balanced"
    with stores.erp() as db, pytest.raises(HTTPException) as stale:
        api.proactivity("erp-a", LevelChange(revision=0, level="silent"), db)
    assert stale.value.status_code == 409
    command(stores, "policy", 0, "observe")
    assert state(stores)["proactivity"]["level"] == "sustained"


def audit_clock(stores, monkeypatch, year=2026, month=12, day=14, hour=4, minute=0):
    stores.clock.instant = datetime(year, month, day, hour, minute, tzinfo=timezone.utc).timestamp()
    monkeypatch.setattr(worker, "time", SimpleNamespace(time=stores.clock.now))


def audit_history(stores, project="erp-a"):
    with stores.erp() as db:
        return api.audit_history(project, limit=20, offset=0, db=db)["items"]


def launch_audit(stores, project="erp-a", revision=0):
    with stores.erp() as db:
        return api.refresh(project, api.Refresh(revision=revision), db)["audit"]


def test_off_project_manual_audit_coalesces_concurrent_requests(stores, monkeypatch):
    audit_clock(stores, monkeypatch)
    stores.add_source()
    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = list(pool.map(lambda _: launch_audit(stores), range(2)))
    assert first["id"] == second["id"] and first["status"] == "queued"
    tick(stores)
    stores.erp.kw["bind"].dispose()
    claim = worker.claim_due(stores.clock.now())
    assert claim.mode == "observe" and state(stores)["audit"]["status"] == "running"
    stores.clock.instant += worker.LEASE_SECONDS + 1
    tick(stores, 2)
    done, = audit_history(stores)
    assert done["id"] == first["id"] and done["status"] == "completed" and done["triggers"] == ["manual"]
    assert state(stores)["mode"] == "off" and done["note_revision"] == state(stores)["note"]["revision"]
    with stores.erp() as db:
        assert db.scalar(select(func.count(MilestoneCandidate.id))) == 0
        assert api.read_schedule("erp-a", db)["next_daily"] is None
    stores.clock.instant += 86400
    assert not worker.process_next(stores.clock.now)
    assert not audit_history(stores, "erp-b")


def test_schedule_and_manual_share_cycle_without_moving_next_slot(stores, monkeypatch):
    audit_clock(stores, monkeypatch)
    command(stores, "policy", 0, "observe")
    tick(stores)
    initial, = audit_history(stores)
    assert initial["triggers"] == ["initial"]
    with stores.erp() as db:
        config = api.update_schedule("erp-a", ScheduleChange(revision=0, timezone="UTC",
                                     daily="05:00", weekly="05:00", families=["planning"]), db)
    assert config["next_daily"] == "2026-12-14T05:00:00Z"
    stores.clock.instant += 3600
    manual = launch_audit(stores, revision=2)
    tick(stores)
    done = next(row for row in audit_history(stores) if row["id"] == manual["id"])
    assert set(done["triggers"]) == {"manual", "daily", "weekly"}
    assert done["status"] == "completed"
    assert done["summary"]["weekly_review"]["reference_note_revision"] is None
    assert all(item["target"] in {"jalons", "pilotage"} for item in state(stores)["note"]["questions"])
    with stores.erp() as db:
        assert api.read_schedule("erp-a", db)["next_daily"] == "2026-12-15T05:00:00Z"
    stores.clock.instant += 60
    tick(stores)
    assert len(audit_history(stores)) == 2
    stores.clock.instant += 86400
    tick(stores)
    assert audit_history(stores)[0]["triggers"] == ["daily"]
    stores.clock.instant += 6 * 86400
    tick(stores)
    repeat = audit_history(stores)[0]
    assert "weekly" in repeat["triggers"]
    assert repeat["summary"]["weekly_review"]["reference_note_revision"] == done["note_revision"]


def test_midnight_and_grouped_source_updates_reuse_verified_passages(stores, monkeypatch):
    audit_clock(stores, monkeypatch, day=14, hour=22, minute=59)
    stores.add_source()
    with stores.erp() as db:
        db.add(Task(project_id="erp-a", title="Préparation", due_date="2026-12-14"))
        db.commit()
    command(stores, "policy", 0, "observe")
    tick(stores, 3)
    assert state(stores)["note"]["metrics"]["overdue"] == 0
    stores.clock.instant += 60
    tick(stores)
    assert state(stores)["note"]["metrics"]["overdue"] == 1
    assert len(stores.calls) == 1
    for sid in ("new-one", "new-two"):
        stores.add_source(sid)
        worker.notify_delta()
    tick(stores, 4)
    assert len(stores.calls) == 3
    assert len(audit_history(stores)) == 3
    assert audit_history(stores)[0]["triggers"] == ["change"]


def test_manual_scope_pause_and_model_unavailable(stores, monkeypatch):
    from app.services import llm_activity

    audit_clock(stores, monkeypatch)
    stores.add_source()
    command(stores, "policy", 0, "observe")
    tick(stores)

    @contextmanager
    def busy(*args):
        yield False

    with monkeypatch.context() as ctx:
        ctx.setattr(llm_activity, "idle", busy)
        tick(stores)
        assert state(stores)["audit"]["status"] == "waiting_idle"
        assert not stores.calls
    command(stores, "pause", 1)
    assert audit_history(stores)[0]["status"] == "cancelled"
    with pytest.raises(HTTPException) as paused:
        launch_audit(stores, revision=2)
    assert paused.value.status_code == 409
    with operator_context(Operator("reader", "reader", frozenset({"erp-b"}))):
        with pytest.raises(HTTPException) as reader:
            launch_audit(stores, "erp-b")
        assert reader.value.status_code == 403
        with pytest.raises(HTTPException) as hidden:
            audit_history(stores)
        assert hidden.value.status_code == 404
    stores.clock.instant += 1
    command(stores, "resume", 2)

    def offline(*args):
        raise OSError("no local model")

    monkeypatch.setattr(worker, "generate", offline)
    tick(stores)
    current = audit_history(stores)[0]
    assert current["status"] == "partial" and current["summary"]["coverage"]["processed"] == 0
    monkeypatch.setattr(worker, "generate", stores.default_fake)
    stores.clock.instant += worker.RECONCILE_SECONDS + 1
    tick(stores, 3)
    assert audit_history(stores)[0]["status"] == "completed"


def test_audit_http_contract_reads_and_requires_valid_schedule(stores, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    audit_clock(stores, monkeypatch)
    application = FastAPI()
    application.include_router(api.router)

    def database():
        with stores.erp() as db:
            yield db

    application.dependency_overrides[api.get_db] = database
    path = "/api/v1/projects/erp-a/autonomy"
    with TestClient(application) as client:
        assert client.get(path).json()["audit"] is None
        assert client.put(path + "/schedule", json={"revision": 0, "timezone": "Invalide/Fuseau"}).status_code == 422
        assert client.put(path + "/schedule", json={"revision": 0, "daily": "08:00"}).status_code == 200
        assert client.put(path + "/schedule", json={"revision": 0, "daily": "09:00"}).status_code == 409
        command = {"revision": 0, "request_id": "exemple-123"}
        start = client.post(path + "/refresh", json=command)
        assert start.status_code == 200 and start.json()["audit"]["status"] == "queued"
        tick(stores)
        history = client.get(path + "/audits").json()["items"]
        assert len(history) == 1 and history[0]["status"] == "completed"
        assert history[0]["id"] == start.json()["audit"]["id"]
        replay = client.post(path + "/refresh", json=command).json()["audit"]
        assert replay["id"] == history[0]["id"] and replay["status"] == "completed"
        assert len(client.get(path + "/audits").json()["items"]) == 1
        detail = client.get(path + "/audits/" + replay["id"]).json()
        assert detail["note"]["revision"] == replay["note_revision"]
        foreign = "/api/v1/projects/erp-b/autonomy/audits/" + replay["id"]
        assert client.get(foreign).status_code == 404
        with stores.erp() as db:
            db.get(Project, "erp-a").status = "closed"
            db.commit()
        assert client.post(path + "/refresh", json={"revision": 0}).status_code == 409


def _dialog_fixture(store, count=8):
    examples = ("missing-remaining", "audit-document-conflict")
    with store.erp() as db:
        for index in range(count):
            entry = {"id": examples[index] if index < len(examples) else "audit-document-conflict",
                     "text": f"Information manquante {index}", "target": "pilotage",
                     "object_id": f"objet-{index}",
                     "status": "open", "priority": "important", "first_seen_at": index}
            db.add(ProjectAutonomyQuestion(project_id="erp-a", key=f"{index:064x}",
                                          detected=True, revision=1, data=entry))
        db.commit()
    return memory_items(store)


def _level(store, level):
    with store.erp() as db:
        revision = api.describe("erp-a", db)["proactivity"]["revision"]
        api.proactivity("erp-a", LevelChange(revision=revision, level=level), db)


def _solicitations(store):
    with store.erp() as db:
        return api.read_solicitations("erp-a", limit=20, db=db)


def _reply(store, rows, text, *, project_id="erp-a", path="erp-a"):
    with store.erp() as db:
        return api.reply_to_questions(path, Reply(project_id=project_id, text=text,
            questions=[{"key": row["key"], "revision": row["revision"]} for row in rows]), db)["items"]


@pytest.mark.parametrize(("level", "expected"), [("silent", 0), ("discreet", 1), ("balanced", 3), ("sustained", 5)])
def test_proactive_caps_are_per_affair_and_read_is_idempotent(stores, monkeypatch, level, expected):
    audit_clock(stores, monkeypatch, hour=8)
    command(stores, "policy", 0, "observe")
    _dialog_fixture(stores)
    _level(stores, level)
    assert _solicitations(stores)["items"] == []
    assert worker.solicitation_tick(stores.clock.now()) == "erp-a"
    result = _solicitations(stores)["items"]
    assert sum(len(batch["questions"]) for batch in result) == expected
    if expected:
        assert result[0]["questions"][0]["input"] == "hours"
    stores.clock.instant += 10
    worker.solicitation_tick(stores.clock.now())
    assert _solicitations(stores)["items"] == result
    assert len(memory_items(stores)) == 8 and not memory_items(stores, "erp-b")
    if level == "sustained":
        stores.clock.instant += 5 * 3600
        worker.solicitation_tick(stores.clock.now())
        assert sorted(len(item["questions"]) for item in _solicitations(stores)["items"]) == [3, 5]


def test_solicitation_read_receipt_is_shared_by_account_and_scoped(stores, monkeypatch):
    audit_clock(stores, monkeypatch, hour=8)
    command(stores, "policy", 0, "observe")
    _dialog_fixture(stores)
    worker.solicitation_tick(stores.clock.now())
    batch, = _solicitations(stores)["items"]
    assert batch["read_at"] is None
    with operator_context(Operator("fred", "reader", frozenset({"erp-a"}))):
        with stores.erp() as db:
            receipt = api.mark_solicitation_read("erp-a", batch["id"], db)
        assert _solicitations(stores)["items"][0]["read_at"] == receipt["read_at"]
        stores.clock.instant += 10
        with stores.erp() as db:
            assert api.mark_solicitation_read("erp-a", batch["id"], db) == receipt
    assert _solicitations(stores)["items"][0]["read_at"] is None
    with stores.erp() as db, pytest.raises(HTTPException) as missing:
        api.mark_solicitation_read("erp-b", batch["id"], db)
    assert missing.value.status_code == 404


def test_hours_proposal_without_xproji_module_tables(stores):
    from backend.app.services.xproji import ProjectForecast

    ProjectForecast.__table__.drop(stores.erp.kw["bind"])
    row = _prepare_review(stores, {"kind": "remaining_hours", "hours": 32})
    assert row["impact"]["after"] == 32
    assert _decision(stores, row)["status"] == "accepted"


def test_dialog_multiple_answers_and_uncertainty_stay_in_project(stores, monkeypatch):
    audit_clock(stores, monkeypatch, hour=8)
    rows = _dialog_fixture(stores, 3)
    with stores.erp() as db:
        # These two free-text questions are manual, without a document choice.
        for item in rows[1:]:
            row = db.get(ProjectAutonomyQuestion, ("erp-a", item["key"]))
            row.data = {**row.data, "id": "manual"}
        db.commit()
    text = "Il reste 32 heures, normalement vendredi pour le jalon, et Marie reprend les tâches."
    spans = ["Il reste 32 heures", "normalement vendredi pour le jalon", "Marie reprend les tâches"]
    monkeypatch.setattr(api, "_dialog_generate", lambda prompt: json.dumps(
        {"items": [{"index": index, "span": span} for index, span in enumerate(spans)]}))
    with pytest.raises(HTTPException) as switched:
        _reply(stores, rows, text, path="erp-b")
    assert switched.value.status_code == 409
    results = [item["value"] for item in _reply(stores, rows, text)]
    assert [item["answer"] for item in results] == spans
    assert results[1]["status"] == "unconfirmed" and results[1]["kind"] == "hypothesis"
    with stores.erp() as db:
        assert db.get(Project, "erp-a").remaining_hours is None
        assert not db.get(Milestone, "jalon-a").forecast_date
    with pytest.raises(HTTPException) as stale:
        _reply(stores, rows, text)
    assert stale.value.status_code == 409
    current = memory_items(stores)
    unknown, = _reply(stores, [current[1]], "Je ne sais pas")
    assert unknown["value"]["status"] == "open" and unknown["value"]["answer"] is None


def test_invalid_model_spans_and_ambiguous_dates_require_clarification(stores, monkeypatch):
    audit_clock(stores, monkeypatch, hour=8)
    rows = _dialog_fixture(stores, 2)
    monkeypatch.setattr(api, "_dialog_generate", lambda _: '{"items":[{"index":0,"span":"42 heures"}]}')
    assert all("clarification" in item for item in _reply(stores, rows, "Je dirais 32 heures et vendredi."))
    assert "clarification" in _reply(stores, rows[:1], "Rappelle-moi jeudi ou vendredi")[0]
    # Une précision ne modifie pas la question : la révision renvoyée reste celle envoyée.
    assert all(item["revision"] == row["revision"] for item, row in zip(
        _reply(stores, rows, "Je dirais 32 heures et vendredi."), rows))
    assert all(row["revision"] == 1 for row in memory_items(stores))


def test_silent_followup_uses_new_evidence_without_contact(stores, monkeypatch):
    audit_clock(stores, monkeypatch, hour=4)
    command(stores, "policy", 0, "observe")
    _level(stores, "silent")
    stores.add_source(value="Le reste à faire est de 24 heures.")
    monkeypatch.setattr(worker, "generate", lambda *_: '{"items":[]}')
    tick(stores, 3)
    question = next(row for row in memory_items(stores) if row["id"] == "missing-remaining")
    assert question["kind"] == "fact" and question["status"] == "resolved"
    assert _solicitations(stores)["items"] == []


def test_project_evidence_answers_question_and_conflicts_are_visible(stores, monkeypatch):
    audit_clock(stores, monkeypatch, hour=8)
    command(stores, "policy", 0, "observe")
    rows = _dialog_fixture(stores, 2)
    stores.add_source(value="Le reste à faire est de 24 heures.")
    stores.add_source("foreign", "erp-b", "Le reste à faire est de 700 heures.")
    conflict, = _reply(stores, rows[:1], "Il reste 32 heures.")
    assert [item["quote"] for item in conflict["clarification"]["sources"]] == ["Le reste à faire est de 24 heures."]
    worker.solicitation_tick(stores.clock.now())
    assert memory_items(stores)[0]["kind"] == "fact"
    assert len(_solicitations(stores)["items"][0]["questions"]) == 1


def test_reminders_respect_level_pause_calendar_and_meeting_identity(stores, monkeypatch):
    audit_clock(stores, monkeypatch, hour=8)
    command(stores, "policy", 0, "observe")
    rows = _dialog_fixture(stores, 2)
    with stores.erp() as db:
        db.add_all([Meeting(id="review-a", project_id="erp-a", title="Revue atelier", date="2026-12-16"),
                    Meeting(id="supplier-a", project_id="erp-a", title="Fournisseur", date="2026-12-16"),
                    Meeting(id="review-b", project_id="erp-b", title="Revue atelier", date="2026-12-16")])
        db.commit()
    first, = _reply(stores, rows[:1], "Rappelle-moi jeudi à 9h")
    assert first["value"]["remind_at"] == "2026-12-17T09:00:00+01:00"
    other, = _reply(stores, rows[1:], "Relance-moi après la réunion")
    assert len(other["clarification"]["meetings"]) == 2
    other, = _reply(stores, rows[1:], "Relance-moi après la réunion Revue atelier")
    assert other["value"]["meeting_id"] == "review-a"
    _level(stores, "sustained")
    worker.solicitation_tick(stores.clock.now())
    assert _solicitations(stores)["items"] == []
    _level(stores, "silent")
    stores.clock.instant += 3 * 86400
    worker.solicitation_tick(stores.clock.now())
    assert _solicitations(stores)["items"] == []
    _level(stores, "balanced")
    command(stores, "pause", 1)
    worker.solicitation_tick(stores.clock.now())
    assert _solicitations(stores)["items"] == []
    command(stores, "resume", 2)
    worker.solicitation_tick(stores.clock.now())
    items, = _solicitations(stores)["items"]
    assert len(items["questions"]) == 2
    stores.clock.instant += 86400
    worker.solicitation_tick(stores.clock.now())
    assert len(_solicitations(stores)["items"]) == 1


def test_critical_alert_stays_separate_and_repeats_only_after_new_occurrence(stores, monkeypatch):
    audit_clock(stores, monkeypatch, day=18, hour=8)  # Friday
    command(stores, "policy", 0, "observe")
    rows = _dialog_fixture(stores, 4)
    with stores.erp() as db:
        row = db.get(ProjectAutonomyQuestion, ("erp-a", rows[0]["key"]))
        row.data = {**row.data, "priority": "critical", "occurrence": "first"}
        db.commit()
    worker.solicitation_tick(stores.clock.now())
    first, = _solicitations(stores)["items"]
    assert len(first["questions"]) == 3 and len(first["alerts"]) == 1
    assert "question" not in first["alerts"][0]
    stores.clock.instant += 86400
    worker.solicitation_tick(stores.clock.now())
    assert len(_solicitations(stores)["items"]) == 1
    stores.clock.instant += 2 * 86400
    worker.solicitation_tick(stores.clock.now())
    next_batch = _solicitations(stores)["items"][0]
    assert len(next_batch["questions"]) == 1 and not next_batch["alerts"]
    stores.clock.instant += 2 * 86400
    worker.solicitation_tick(stores.clock.now())
    latest = _solicitations(stores)["items"][0]
    assert len(latest["questions"]) == 3 and not latest["alerts"]
    with stores.erp() as db:
        row = db.get(ProjectAutonomyQuestion, ("erp-a", rows[0]["key"]))
        row.data = {**row.data, "occurrence": "second"}
        db.commit()
    stores.clock.instant += 1
    worker.solicitation_tick(stores.clock.now())
    new_alert = _solicitations(stores)["items"][0]
    assert len(new_alert["alerts"]) == 1 and not new_alert["questions"]


def test_dialog_reply_http_works_with_numbered_fallback_and_written_delay(stores, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    audit_clock(stores, monkeypatch, hour=8)
    rows = _dialog_fixture(stores, 2)
    application = FastAPI()
    application.include_router(api.router)

    def database():
        with stores.erp() as db:
            yield db

    application.dependency_overrides[api.get_db] = database
    path = "/api/v1/projects/erp-a/autonomy/dialog/reply"
    with TestClient(application) as client:
        response = client.post(path, json={"project_id": "erp-a",
            "questions": [{"key": row["key"], "revision": row["revision"]} for row in rows],
            "text": "1. Il reste 32 h. Rappelle-moi dans quinze jours.\n2. Normalement vendredi."})
        assert response.status_code == 200
        payload = response.json()
        assert payload["project_id"] == "erp-a"
        assert [entry["key"] for entry in payload["items"]] == [row["key"] for row in rows]
        # Une réponse enregistrée renvoie la révision déjà avancée d'un cran :
        # c'est le contrat que vérifie le compagnon, la précision restant à la
        # révision envoyée.
        assert [entry["revision"] for entry in payload["items"]] == [
            row["revision"] + 1 for row in rows]
        first, second = [entry["value"] for entry in payload["items"]]
        assert first["remind_at"] == "2026-12-29T09:00:00+01:00"
        assert second["kind"] == "hypothesis"
    assert _solicitations(stores)["items"] == []


def _prepare_review(store, change, reason="Nouvelle estimation documentée.", artifacts=()):
    with store.erp() as db:
        return api.prepare_proposal("erp-a", reviews.Prepare(
            change=change, reason=reason, artifacts=list(artifacts)), db)


def _review(store, proposal):
    with store.erp() as db:
        return api.read_proposal("erp-a", proposal["id"], db)


def _decision(store, proposal, action="accept", **details):
    with store.erp() as db:
        return api.decide_proposal("erp-a", proposal["id"], reviews.Decision(
            revision=proposal["revision"], preview_sha256=proposal["preview_sha256"],
            action=action, **details), db)


def test_review_hours_impact_and_double_click_apply_once(stores):
    with stores.erp() as db:
        db.get(Project, "erp-a").tdao_budget_h = 100
        db.add(TimeEntry(project_id="erp-a", person="Exemple", date="2026-12-12", hours=84))
        db.commit()
    proposal = _prepare_review(stores, {"kind": "remaining_hours", "hours": 32})
    assert proposal["impact"]["at_completion_after"] == 116
    assert proposal["impact"]["over_budget_after"] == 16
    with stores.erp() as db:
        assert db.get(Project, "erp-a").remaining_hours is None
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: _decision(stores, proposal), range(2)))
    assert all(result["status"] == "accepted" and result["revision"] == 2 for result in results)
    with stores.erp() as db:
        assert db.get(Project, "erp-a").remaining_hours == 32
        items = api.proposal_history("erp-a", proposal["id"], limit=20, offset=0, db=db)["items"]
        assert [item["action"] for item in items] == ["accepted", "prepared"]


def test_review_reject_defer_and_correct_do_not_apply(stores):
    proposal = _prepare_review(stores, {"kind": "remaining_hours", "hours": 32})
    deferred = _decision(stores, proposal, "defer", until="2099-12-17T09:00:00+01:00")
    assert deferred["until"] == "2099-12-17T09:00:00+01:00"
    with stores.erp() as db:
        changed = api.correct_proposal("erp-a", proposal["id"], reviews.Correct(
            revision=deferred["revision"], preview_sha256=deferred["preview_sha256"],
            reason="Estimation détaillée revue", change={"kind": "remaining_hours", "hours": 40}), db)
    assert changed["parent"] == proposal["id"] and changed["impact"]["after"] == 40
    assert _review(stores, proposal)["status"] == "superseded"
    rejected = _decision(stores, changed, "reject", reason="Chiffrage à vérifier")
    again = _prepare_review(stores, {"kind": "remaining_hours", "hours": 40})
    assert again["id"] == rejected["id"] and again["status"] == "rejected"
    with stores.erp() as db:
        assert db.get(Project, "erp-a").remaining_hours is None
        items = api.proposal_history("erp-a", again["id"], limit=20, offset=0, db=db)["items"]
        assert items[0]["reason"] == "Chiffrage à vérifier"


def test_review_rechecks_scope_proof_and_target_before_writing(stores):
    stores.add_source()
    proposal = _prepare_review(stores, {"kind": "remaining_hours", "hours": 32},
                               reason=QUOTE, artifacts=["att-a"])
    with operator_context(Operator("reader", "reader", frozenset({"erp-a"}))):
        assert not _review(stores, proposal)["can_validate"]
        with pytest.raises(HTTPException) as reader:
            _decision(stores, proposal)
        assert reader.value.status_code == 403
    with operator_context(Operator("other", "editor", frozenset({"erp-b"}))):
        with pytest.raises(HTTPException) as concealed:
            _review(stores, proposal)
        assert concealed.value.status_code == 404
    with stores.erp() as db:
        db.get(Project, "erp-a").remaining_hours = 14
        db.commit()
    with pytest.raises(HTTPException) as changed:
        _decision(stores, proposal)
    assert changed.value.status_code == 409
    with stores.brain() as db:
        db.get(brain_models.Source, "a").source_metadata = {"erp_project_id": "erp-b"}
        db.commit()
    stale = _review(stores, proposal)
    assert stale["status"] == "stale" and stale["impact"] is None and QUOTE not in repr(stale)
    with pytest.raises(HTTPException) as no_proof:
        _decision(stores, proposal)
    assert no_proof.value.status_code == 409
    with stores.erp() as db:
        assert db.get(Project, "erp-a").remaining_hours == 14


def test_review_native_date_candidate_is_not_proposed(stores):
    stores.add_source()
    command(stores, "policy", 0, "propose")
    tick(stores, 3)
    # Une date de jalon lue dans une pièce ne devient plus une proposition :
    # aucun dossier de preuve n'est ouvert et la date prévisionnelle reste vide.
    with stores.erp() as db:
        assert api.read_proposals("erp-a", limit=20, offset=0, db=db)["items"] == []
        assert db.scalar(select(func.count(MilestoneCandidate.id))) == 0
        assert db.get(Milestone, "jalon-a").forecast_date == ""
    with pytest.raises(HTTPException) as refused:
        _prepare_review(stores, {"kind": "milestone_date", "milestone_id": "jalon-a",
                                 "field": "forecast_date", "date": "2026-12-22"})
    assert refused.value.status_code == 422
    with stores.erp() as db:
        assert db.get(Milestone, "jalon-a").forecast_date == ""


def test_review_gantt_matches_engine_and_rolls_back_if_decision_fails(stores, monkeypatch):
    from backend.app.services.gantt import critical_path, legacy, simulation

    with stores.erp() as db:
        for key, title, first, last in (
            ("preparation", "Préparation", "2026-12-14", "2026-12-15"),
            ("fabrication", "Fabrication", "2026-12-16", "2026-12-17"),
        ):
            db.add(Task(id=key, project_id="erp-a", title=title))
            db.flush()
            db.add(TaskPlan(task_id=key, project_id="erp-a", start_date=first, end_date=last,
                            milestone_id="jalon-a" if key == "fabrication" else None))
            db.add(PlanningTaskDetail(task_id=key, project_id="erp-a", start_date=first, end_date=last))
        db.flush()
        db.add(PlanningTaskEdge(project_id="erp-a", predecessor_task_id="preparation",
                                successor_task_id="fabrication"))
        db.commit()
    ops = [{"type": "tache_modifier", "valeurs": {"cle": "preparation", "debut": "2026-12-17"}}]
    with stores.erp() as db:
        reference = simulation.simuler(legacy.instantane_projet(db, "erp-a"), ops)
    item = _prepare_review(stores, {"kind": "gantt", "operations": ops}, reason="Retard d’approvisionnement.")
    impact = item["impact"]
    assert impact["simulation_sha256"] == reference.condensat
    # L'impact ne touche aucun jalon projet : seules les dates des tâches changent.
    assert impact["jalons"] == {"lignes": [], "total": 0, "tronque": False}
    margins = critical_path.analyser(reference.plan).marges
    for row in impact["marges"]["lignes"]:
        assert row["apres"]["marge_totale"] == margins[row["cle"]].marge_totale
    original = reviews.gantt_apply.appliquer

    def interrupt(*args, **kwargs):
        original(*args, **kwargs)
        raise HTTPException(409, "Interruption simulée avant le commit.")

    with monkeypatch.context() as context:
        context.setattr(reviews.gantt_apply, "appliquer", interrupt)
        with pytest.raises(HTTPException):
            _decision(stores, item)
    with stores.erp() as db:
        assert db.get(TaskPlan, "preparation").start_date == "2026-12-14"
        assert db.get(Milestone, "jalon-a").forecast_date == ""
    assert _review(stores, item)["status"] == "pending"
    result = _decision(stores, item)
    assert result["status"] == "accepted"
    with stores.erp() as db:
        plan = {row["cle"]: row for row in reference.projection["taches"]}
        assert db.get(TaskPlan, "fabrication").end_date == plan["fabrication"]["fin_affichee"]
        assert db.get(Milestone, "jalon-a").forecast_date == ""


def test_review_http_requires_exact_preview_and_validates_once(stores):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    application = FastAPI()
    application.include_router(api.router)

    def database():
        with stores.erp() as db:
            yield db

    application.dependency_overrides[api.get_db] = database
    path = "/api/v1/projects/erp-a/autonomy/proposals"
    with TestClient(application) as client:
        body = {"change": {"kind": "remaining_hours", "hours": 32}, "reason": "Nouvelle charge déclarée"}
        start = client.post(path, json=body)
        assert start.status_code == 200 and start.json()["requires_validation"]
        row = start.json()
        assert "valide" in row["validation_message"]
        endpoint = path + "/" + row["id"]
        assert client.get(endpoint).json()["impact"]["after"] == 32
        decision = {"action": "accept", "revision": row["revision"], "preview_sha256": "0" * 64}
        assert client.post(endpoint + "/decision", json=decision).status_code == 409
        with stores.erp() as db:
            assert db.get(Project, "erp-a").remaining_hours is None
        decision["preview_sha256"] = row["preview_sha256"]
        assert client.post(endpoint + "/decision", json=decision).json()["status"] == "accepted"
        assert client.post(endpoint + "/decision", json=decision).json()["revision"] == row["revision"] + 1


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


@pytest.mark.parametrize(("tags", "expected"), [
    (("studies",), "studies"), (("manufacturing",), "manufacturing"),
    ((), "unknown"), (("studies", "manufacturing"), "unknown"), (("procurement",), "unknown"),
])
def test_industrial_phase_uses_active_task_tags_and_ignores_milestones(tags, expected):
    from backend.app.services.project_audit_phase import identify

    # Des jalons ouverts, futurs ou contredits ne fixent plus la phase.
    historical = [
        {"id": "current", "code": "cloture", "title": "Clôture", "workflow_status": "open"},
        {"id": "later", "code": "go_fabrication", "title": "Go fabrication",
         "workflow_status": "pending", "forecast_date": "2027-01-03"},
    ]
    result = identify(historical, tags)
    assert result["id"] == expected
    assert result["milestone_ids"] == []
    assert result["basis"] == ("active_tag" if expected != "unknown" else "unknown")
    assert identify([], tags) == result


def test_isolated_audit_changes_questions_with_phase_and_preserves_open_reserves(stores, monkeypatch):
    from backend.app.models import CdcItem, CdcSource
    from backend.app.project_planning_models import MilestonePlan

    audit_clock(stores, monkeypatch)
    monkeypatch.delenv("AGENT_KIARA_INFERENCE_URL")
    with stores.erp() as db:
        db.add_all([
            # Ancien jalon de lancement : la phase vient des tags des tâches actives.
            MilestonePlan(milestone_id="jalon-a", project_id="erp-a", code="kom", workflow_status="open"),
            Milestone(id="jalon-b", project_id="erp-b", title="KOM"),
            Task(id="task-a", project_id="erp-a", title="Étudier le convoyeur", status="in_progress"),
            Task(id="task-b", project_id="erp-b", title="Étudier la ligne B", status="in_progress"),
            CdcItem(id="req-a", project_id="erp-a", kind="requirement", title="Précision de positionnement",
                    source_quote="Précision à mesurer"),
            CdcItem(id="req-b", project_id="erp-b", kind="requirement", title="AUTRE AFFAIRE", source_quote="Texte B"),
            CdcSource(id="plan-1", project_id="erp-a", filename="Plan convoyeur", revision="R2", sha256="1"*64),
            CdcSource(id="plan-2", project_id="erp-a", filename="Plan convoyeur", revision="R2", sha256="2"*64),
            Task(id="reserve-a", project_id="erp-a", title="Réserve : garde à contrôler"),
        ])
        db.flush()
        db.add_all([
            TaskPlan(task_id="task-a", project_id="erp-a", design=True),
            TaskPlan(task_id="task-b", project_id="erp-b", design=True),
            MilestonePlan(milestone_id="jalon-b", project_id="erp-b", code="kom", workflow_status="open"),
        ])
        db.commit()
    initial = launch_audit(stores)
    tick(stores)
    study = state(stores)["note"]["business_audit"]
    assert study["phase"]["id"] == "studies"
    assert {"audit-requirement", "audit-document-conflict"} <= {item["id"] for item in study["checks"]}
    requirement = next(item for item in study["checks"] if item["id"] == "audit-requirement")
    assert requirement["state"] == "to_demonstrate" and requirement["object_id"] == "req-a"
    assert "question" not in requirement and requirement["nature"] == "constat"
    assert requirement["missing"] and requirement["cause"]
    assert "AUTRE AFFAIRE" not in repr(study) and "reserve-a" not in repr(study)
    launch_audit(stores, "erp-b")
    tick(stores)
    with stores.erp() as db:
        other = api.describe("erp-b", db)["note"]["business_audit"]
        assert other["phase"]["id"] == "studies"
        assert {item["id"] for item in other["checks"]} == {"audit-requirement"}
        assert next(item for item in other["checks"] if item["id"] == "audit-requirement")["object_id"] == "req-b"
        assert "req-a" not in repr(other) and "Plan convoyeur" not in repr(other)
        # Jalon ouvert passé en clôture et tag actif retiré : la phase ne lit pas le jalon.
        plan = db.get(MilestonePlan, "jalon-a")
        plan.code = "cloture"
        db.get(TaskPlan, "task-a").design = False
        db.commit()
    stores.clock.instant += 3600
    next_audit = launch_audit(stores, revision=state(stores)["revision"])
    tick(stores)
    with stores.erp() as db:
        detail = api.audit_detail("erp-a", next_audit["id"], db)
        assert detail["note"]["business_audit"]["phase"]["id"] == "unknown"
        assert any(item["object_id"] == "reserve-a" and item["state"] == "decision_required"
                   for item in detail["note"]["business_audit"]["checks"])
        historical = api.audit_detail("erp-a", initial["id"], db)
        assert historical["note"]["business_audit"]["phase"]["id"] == "studies"
        assert any(item["id"] == "audit-requirement" and item["status"] == "persistent"
                   for item in detail["summary"]["findings"])
        assert detail["note"]["business_audit"]["requirements"]["total"] == 1
        assert db.get(Task, "reserve-a").status == "todo"
    question = next(row for row in memory_items(stores) if row["id"] == "audit-document-conflict")
    assert question["status"] == "open" and question["detected"]
    assert not any(row["id"] == "audit-requirement" for row in memory_items(stores))
    assert not stores.calls


@pytest.mark.parametrize("text", ["Rendez-vous à 14 h.", "Ce n’est pas 12 h.", "12 h sur le lot câblage.",
                                  "12 heures consommées", "Il reste 12 h pour la tâche."])
def test_hours_require_project_scope(text):
    from backend.app.services.project_autonomy_question_sources import answer_values
    assert not answer_values({"id": "missing-remaining"}, text)


def test_cdc_choice_is_bound_to_the_versions_seen(stores):
    from backend.app.models import CdcSource
    from backend.app.services import project_audit_checks, project_autonomy_dialog, project_autonomy_memory
    with stores.erp() as db, stores.brain() as brain:
        for n in (1, 2):
            db.add(CdcSource(id=str(n), project_id="erp-a", filename="Plan", revision="R1", sha256=str(n)*64))
        db.flush()
        finding, = project_audit_checks._documents(db, "erp-a")
        row = ProjectAutonomyQuestion(project_id="erp-a", key="a"*64, revision=1, detected=True,
                                      data={**finding, "status": "open"})
        db.add(row)
        db.flush()
        now = datetime.now(timezone.utc)
        change, _ = project_autonomy_dialog.build_change(db, "erp-a", row, "2", now, {})
        scope = progress_evidence.project_scope(db, "erp-a")
        data = project_autonomy_memory.apply_change(db, brain, scope, row, change, now.timestamp())
        assert data["selected_version"] == {"source_id": "2", "sha256": "2"*64}
        db.add(CdcSource(id="3", project_id="erp-a", filename="Plan", revision="R1", sha256="3"*64))
        db.flush()
        change, clarification = project_autonomy_dialog.build_change(db, "erp-a", row, "2", now, {})
        assert change is None and clarification


def test_audit_uses_gantt_margins_and_never_treats_partial_hours_as_complete(stores):
    from backend.app.services.project_audit_checks import _hours, _planning, _task_rows

    with stores.erp() as db:
        db.add_all([Task(id="first", project_id="erp-a", title="Préparation"),
                    Task(id="second", project_id="erp-a", title="Montage", due_date="2026-12-15")])
        db.flush()
        for key, start, end in (("first", "2026-12-14", "2026-12-16"), ("second", "2026-12-15", "2026-12-15")):
            db.add(TaskPlan(task_id=key, project_id="erp-a", start_date=start, end_date=end))
            db.add(PlanningTaskDetail(task_id=key, project_id="erp-a"))
        db.flush()
        db.add(PlanningTaskEdge(project_id="erp-a", predecessor_task_id="first",
                                successor_task_id="second", link_type=2, hardness="forte"))
        db.commit()
        checks, planning = _planning(db, "erp-a", _task_rows(db, "erp-a"))
        second = next(row for row in planning["lines"] if row["task_id"] == "second")
        assert second["calculated_end"] == "2026-12-17" and second["total_margin_days"] == 0
        delay = next(row for row in checks if row["id"] == "audit-gantt-delay" and row["object_id"] == "second")
        assert delay["gap"] == 2 and delay["dates"] == {"calculated_end": "2026-12-17", "due_date": "2026-12-15"}
        assert delay["cause"] and "question" not in delay and delay["nature"] == "constat"
        assert "2026-12-17" in delay["text"] and "2026-12-15" in delay["text"] and "2 jours" in delay["text"]
        owner = next(row for row in checks if row["id"] == "audit-critical-owner")
        assert owner["priority"] == "critical" and "question" not in owner and owner["cause"]
    metrics = {"budget_hours": 100, "consumed_hours": 84, "remaining_hours": 32}
    complete = {"pointages": {"status": "current", "complete": True, "source_date": "2026-12-14"}}
    details, checks = _hours(metrics, complete)
    assert details["forecast"] == 116 and details["overrun"] == 16 and len(checks) == 1
    complete["pointages"]["complete"] = False
    details, checks = _hours(metrics, complete)
    assert details["forecast"] is None and details["overrun"] is None and not checks


def test_purchase_deadline_checks_explicit_open_lines_only_and_finance_remains_scoped(stores):
    from backend.app.services.project_audit_purchases import _late_lines

    def line(number, due, status, remaining=""):
        return {"payload": {"Numéro commande": number, "Statut ligne": status,
                            "Date rec. contractuelle": due, "Quantité restant à rec.": remaining}}

    rows = [line("CMD-100", "2026-12-13", "Ouverte"), line("CMD-101", "2026-12-12", "Soldée", "1"),
            line("CMD-102", "2026-12-12", "", ""), line("CMD-103", "2026-12-14", "Ouverte"),
            line("CMD-104", "2026-12-10", "Ouverte", "0")]
    assert list(_late_lines(rows, "2026-12-14")) == [("CMD-100", "", "2026-12-13")]
    sales = {"Numéro commande": "VENTE-123", "Statut ligne": "Ouverte", "Date liv. contractuelle": "2026-12-12",
             "Date liv. revisée": "2026-12-13", "Quantité restant à liv.": "1"}
    assert list(_late_lines([sales], "2026-12-14", client=True)) == [("VENTE-123", "", "2026-12-13")]
    with stores.erp() as db:
        assert api.business_finance("erp-a", db)["values"]["final_margin"] is None
        with operator_context(Operator("reader", "reader", frozenset({"erp-a"}))), pytest.raises(HTTPException) as denied:
            api.business_finance("erp-a", db)
        assert denied.value.status_code == 403
        with operator_context(Operator("owner-b", "owner", frozenset({"erp-b"}))), pytest.raises(HTTPException) as foreign:
            api.business_finance("erp-a", db)
        assert foreign.value.status_code == 404


def test_late_purchase_searches_only_attributed_mail_and_prepares_draft(stores, monkeypatch):
    from backend.app.services import project_audit_purchases as purchases
    from backend.app.services.project_audit_checks import rechecked

    stores.add_source("foreign-commitment", "erp-b", "Confirmation de la livraison CMD-500 lundi.")
    monkeypatch.setattr(purchases, "ProjectImports", lambda *_: SimpleNamespace(
        xproji_records=lambda *_: [{"payload": {"Numéro commande": "CMD-500", "Statut ligne": "Ouverte",
                                               "Date rec. contractuelle": "2026-12-11"}}]))
    health = {"achats": {"status": "current", "complete": True}}

    def observe():
        with stores.erp() as db, stores.brain() as brain:
            scope = progress_evidence.project_scope(db, "erp-a")
            proofs, _ = worker.inputs._bounded_proof_catalog(db, brain, scope)
            return purchases.observe_purchases(db, brain, scope, health, "2026-12-14", proofs, ("purchases",))

    flows, findings, _ = observe()
    assert flows["ventes"]["status"] is None
    finding = next(row for row in findings if row["id"] == "audit-supplier-delay")
    assert "Aucun échange" in finding["text"] and "CMD-500" in finding["text"]
    assert "2026-12-11" in finding["text"] and "3 jours" in finding["text"]
    assert finding["gap"] == 3 and finding["cause"] and "question" not in finding and "draft" not in finding
    phase = {"phase": {"id": "procurement"}, "families": ["operations"]}
    assert rechecked({**phase, "flows": flows}, {**finding, "phase": "procurement"})
    assert not rechecked({**phase, "flows": {"achats": {"status": "stale", "complete": True}}},
                         {**finding, "phase": "procurement"})
    stores.add_source("local-commitment", "erp-a", "La commande CMD-500 est mentionnée dans cet échange.")
    _, findings, _ = observe()
    assert any("Un échange attribué" in row["text"] for row in findings)


def test_phase_change_during_inference_reconciles_before_storing_proposals(stores, monkeypatch):
    from backend.app.project_planning_models import MilestonePlan

    stores.add_source()
    with stores.erp() as db:
        db.add(Task(id="task-a", project_id="erp-a", title="Étudier le convoyeur", status="in_progress"))
        db.flush()
        db.add(TaskPlan(task_id="task-a", project_id="erp-a", design=True))
        # Un jalon ouvert au code de clôture ne fixe plus la phase : seul le tag compte.
        db.add(MilestonePlan(project_id="erp-a", milestone_id="jalon-a", code="cloture", workflow_status="open"))
        db.commit()
    command(stores, "policy", 0, "propose")
    tick(stores)

    def change_phase(gateway, messages):
        assert json.loads(messages[1]["content"])["phase_estimee_d_apres_le_planning"] == "studies"
        with stores.erp() as db:
            db.get(TaskPlan, "task-a").design = False
            db.commit()
        return stores.default_fake(gateway, messages)

    monkeypatch.setattr(worker, "generate", change_phase)
    tick(stores)
    with stores.erp() as db:
        assert db.scalar(select(func.count(MilestoneCandidate.id))) == 0
        assert api.read_proposals("erp-a", limit=20, offset=0, db=db)["items"] == []
        assert db.get(ProjectAutonomyState, "erp-a").work["reconcile"] is True
    monkeypatch.setattr(worker, "generate", stores.default_fake)
    stores.clock.instant += 5
    tick(stores, 3)
    phase = state(stores)["note"]["business_audit"]["phase"]
    assert phase["id"] == "unknown" and phase["milestone_ids"] == []


def _scenario_planning(stores):
    from backend.app.project_planning_models import PlanningAllocation, PlanningResource

    with stores.erp() as db:
        db.add_all([Task(id="scenario-task", project_id="erp-a", title="Monter le convoyeur", due_date="2026-12-18"),
                    Task(id="scenario-next", project_id="erp-a", title="Vérifier le montage", due_date="2026-12-21")])
        db.flush()
        for key, start, end in (("scenario-task", "2026-12-16", "2026-12-17"),
                                ("scenario-next", "2026-12-18", "2026-12-18")):
            db.add(TaskPlan(task_id=key, project_id="erp-a", start_date=start, end_date=end))
            db.add(PlanningTaskDetail(task_id=key, project_id="erp-a"))
        db.add_all([PlanningResource(id="maker", project_id="erp-a", name="Équipe montage", role="Assemblage"),
                    PlanningResource(id="backup", project_id="erp-a", name="Renfort montage", role="Assemblage")])
        db.flush()
        db.add(PlanningTaskEdge(project_id="erp-a", predecessor_task_id="scenario-task",
                                successor_task_id="scenario-next", link_type=2, hardness="forte"))
        db.add(PlanningAllocation(project_id="erp-a", task_id="scenario-task", resource_id="maker",
                                  load_percent=100, responsible=True))
        db.commit()


def _scenario_option(stores, kind="delay", *, project="erp-a"):
    with stores.erp() as db:
        compared = api.compare_scenarios(project, db)
    return compared, next(option for option in compared["options"] if option["id"] == kind)


def _choose_scenario(stores, option, *, automatic=False, project="erp-a"):
    from backend.app.services.project_autonomy_anticipation import Choice

    with stores.erp() as db:
        return api.choose_scenario(project, Choice(option=option["id"], sha256=option["sha256"],
                                                    automatic=automatic), db)


def test_scenario_comparison_leaves_project_untouched_until_explicit_gantt_confirmation(stores, monkeypatch):
    from backend.app.services.gantt import legacy, simulation

    audit_clock(stores, monkeypatch)
    _scenario_planning(stores)
    compared, option = _scenario_option(stores)
    assert all(row["available"] and row["dependency_count"] == 1 for row in compared["options"])
    assert compared["baseline"]["task_end"] == "2026-12-17" and option["task_end"] == "2026-12-24"
    assert option["project_end"] == "2026-12-25"
    assert _scenario_option(stores)[0] == compared
    proposal = _choose_scenario(stores, option)
    assert proposal["status"] == "pending" and proposal["can_validate"]
    with stores.erp() as db:
        baseline = legacy.instantane_projet(db, "erp-a")
        simulated = simulation.simuler(baseline, proposal["change"]["operations"])
        assert simulated.plan.intervalles["scenario-task"].fin_affichee.isoformat() == option["task_end"]
        assert db.get(TaskPlan, "scenario-task").start_date == "2026-12-16"
    request = reviews.Decision(revision=proposal["revision"], preview_sha256=proposal["preview_sha256"], action="accept")
    with stores.erp() as db:
        applied = api.decide_proposal("erp-a", proposal["id"], request, db)
        assert applied["status"] == "accepted"
        assert db.get(TaskPlan, "scenario-task").start_date == "2026-12-23"
    with stores.erp() as db:
        assert api.decide_proposal("erp-a", proposal["id"], request, db)["status"] == "accepted"
    assert not stores.calls


def _trend_note(index, phase="manufacturing"):
    day = datetime(2026, 11, 23 + index * 7, tzinfo=timezone.utc) if index < 2 else datetime(
        2026, 12, 7 + (index - 2) * 7, tzinfo=timezone.utc)
    week = day.date().isoformat()
    return week, {"families": ["planning", "operations", "documents"], "business_audit": {
        "phase": {"id": phase}, "hours": {"budget": 100, "consumed": 58 + index, "remaining": 20 + 2 * index,
            "forecast": 78 + 3 * index, "source_status": "current", "source_date": week},
        "planning": {"available": True, "lines": [{"task_id": "scenario-task", "title": "Monter le convoyeur",
                       "total_margin_days": 4-index, "calculated_end": f"2026-12-{19+index:02}"}]},
        "checks": []}}


def test_four_weeks_warn_before_exceeding_budget_and_unknowns_remain_unknown():
    from backend.app.services.project_autonomy_trends import analyse

    points = [{"week": week, "revision": index + 1, "note": note}
              for index, (week, note) in enumerate(_trend_note(n) for n in range(4))]
    result = analyse(points)
    risks = {risk["id"]: risk for risk in result["risks"]}
    assert {"budget-overrun-projection", "remaining-hours-rise", "task-slip:scenario-task",
            "margin-drop:scenario-task"} <= risks.keys()
    risk = risks["budget-overrun-projection"]
    assert risk["points"][-1] == {"week": "2026-12-14", "revision": 4, "value": 87}
    assert risk["horizon_weeks"] == 5
    assert analyse(points[1:])["risks"] == []
    assert analyse([points[0], points[2], points[3]])["risks"] == []
    points[2]["note"]["business_audit"]["hours"]["source_status"] = "stale"
    assert all(row["id"] != "budget-overrun-projection" for row in analyse(points)["risks"])
    points[-1]["note"]["business_audit"]["phase"]["id"] = "closure"
    assert analyse(points)["risks"] == []


def test_automatic_scenarios_are_project_scoped_and_revocation_fences_effect(stores, monkeypatch):
    from backend.app.project_autonomy_models import ProjectAutonomyAudit, ProjectAutonomySchedule
    from backend.app.services import project_autonomy_anticipation as anticipation

    audit_clock(stores, monkeypatch)
    _scenario_planning(stores)
    command(stores, "policy", 0, "observe")
    with stores.erp() as db:
        granted = api.set_anticipation_settings("erp-a", anticipation.Settings(revision=0, automatic=True), db)
        assert granted["automatic"] and "grant" not in granted
    with stores.erp() as db:
        for revision in range(1, 4):
            week, data = _trend_note(revision - 1)
            stamp = datetime.fromisoformat(week + "T06:00:00+00:00").timestamp()
            db.add(ProjectAutonomyNote(project_id="erp-a", revision=revision, created_at=stamp, observed_at=stamp,
                                      digest=str(revision), input_fingerprint=str(revision), data=data))
            db.flush()
            db.add(ProjectAutonomyAudit(project_id="erp-a", id=f"week-{revision}", status="completed",
                          requested_at=stamp, finished_at=stamp, triggers=["weekly"], note_revision=revision))
        db.commit()
        _, note = _trend_note(3)
        summary = anticipation.evaluate(db, "erp-a", stores.clock.now(), note, 4, automatic_enabled=True)
        assert summary["automatic_comparison"]["baseline"]
        assert not anticipation.evaluate(db, "erp-b", stores.clock.now(), note, 4, automatic_enabled=True)["risks"]
        db.add(ProjectAutonomyAudit(project_id="erp-a", id="current-week", status="completed",
                       requested_at=stores.clock.now(), finished_at=stores.clock.now(), triggers=["weekly"],
                       summary={"anticipation": summary}))
        db.commit()
    with stores.erp() as db:
        assert api.read_anticipation("erp-b", db)["result"] is None
        assert "grant" not in api.read_anticipation("erp-a", db)["result"]
        assert "anticipation" not in api.read_schedule("erp-a", db)
        assert db.get(ProjectAutonomySchedule, "erp-b") is None
    option = next(row for row in summary["automatic_comparison"]["options"] if row["id"] == "delay")
    proposal = _choose_scenario(stores, option, automatic=True)
    with stores.erp() as db:
        api.set_anticipation_settings("erp-a", anticipation.Settings(revision=1, automatic=False), db)
    with pytest.raises(HTTPException) as unavailable:
        _choose_scenario(stores, option, automatic=True)
    assert unavailable.value.status_code == 409
    with stores.erp() as db, pytest.raises(HTTPException) as denied:
        api.decide_proposal("erp-a", proposal["id"], reviews.Decision(revision=proposal["revision"],
            preview_sha256=proposal["preview_sha256"], action="accept"), db)
    assert denied.value.status_code == 409
    with stores.erp() as db:
        assert db.get(TaskPlan, "scenario-task").start_date == "2026-12-16"
        assert "automatic_comparison" not in api.read_anticipation("erp-a", db)["result"]
    assert _choose_scenario(stores, option)["status"] == "pending"


def test_scenario_cannot_be_applied_after_closure_and_reopening_and_respects_write_roles(stores, monkeypatch):
    from backend.app.routers import projects

    audit_clock(stores, monkeypatch)
    _scenario_planning(stores)
    _, option = _scenario_option(stores)
    with operator_context(Operator("reader", "reader", frozenset({"erp-a"}))), pytest.raises(HTTPException) as reader:
        _choose_scenario(stores, option)
    assert reader.value.status_code == 403
    with operator_context(Operator("other", "editor", frozenset({"erp-b"}))), pytest.raises(HTTPException) as foreign:
        _choose_scenario(stores, option)
    assert foreign.value.status_code == 404
    proposal = _choose_scenario(stores, option)
    with stores.erp() as db:
        projects.patch_project("erp-a", projects.ProjectPatch(status="done"), db)
        assert api.read_anticipation("erp-a", db)["closure"]["decisions"] == {"pending": 1}
    with stores.erp() as db:
        projects.patch_project("erp-a", projects.ProjectPatch(status="active"), db)
        assert api.read_anticipation("erp-a", db)["previous_closure"]["decisions"] == {"pending": 1}
    request = reviews.Decision(revision=proposal["revision"], preview_sha256=proposal["preview_sha256"], action="accept")
    with stores.erp() as db, pytest.raises(HTTPException) as stale:
        api.decide_proposal("erp-a", proposal["id"], request, db)
    assert stale.value.status_code == 409
    assert _scenario_option(stores)[1]["sha256"] != option["sha256"]


def test_scenario_preferences_can_be_edited_and_suggestions_are_per_project(stores, monkeypatch):
    from backend.app.services.project_autonomy_anticipation import Settings

    audit_clock(stores, monkeypatch)
    _scenario_planning(stores)
    for day in ("2026-12-16", "2026-12-17"):
        with stores.erp() as db:
            db.get(TaskPlan, "scenario-task").start_date = day
            db.commit()
        _, option = _scenario_option(stores)
        proposal = _choose_scenario(stores, option)
        with stores.erp() as db:
            api.decide_proposal("erp-a", proposal["id"], reviews.Decision(revision=proposal["revision"],
                preview_sha256=proposal["preview_sha256"], action="reject", reason="Échéance contractuelle à tenir."), db)
    with stores.erp() as db:
        assert api.read_anticipation("erp-a", db)["settings"]["suggested_avoid"] == ["delay"]
        assert api.read_anticipation("erp-b", db)["settings"]["suggested_avoid"] == []
    with stores.erp() as db:
        api.set_anticipation_settings("erp-a", Settings(revision=0, automatic=False, avoid=["delay"]), db)
    assert _scenario_option(stores)[0]["options"][-1]["id"] == "delay"
    with stores.erp() as db:
        api.set_anticipation_settings("erp-a", Settings(revision=1, automatic=False, avoid=[]), db)
    assert _scenario_option(stores)[0]["options"][0]["id"] == "delay"


def test_crash_recovery_releases_reservation_and_does_not_repeat_committed_cursor(stores):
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
    tick(stores)
    assert len(stores.calls) == 2
    with stores.erp() as db:
        assert db.get(ProjectAutonomyState, "erp-a").cursor == 2
        assert db.get(ProjectAutonomyEngineSlice, interrupted.token).outcome == "abandoned"
    tick(stores)
    assert state(stores)["note"]["coverage"]["processed"] == 2
    assert len(stores.calls) == 2


def test_due_project_that_waited_longer_for_the_engine_goes_first(stores):
    now = stores.clock.now()
    with stores.erp() as db:
        db.add_all([ProjectAutonomyState(project_id=key, mode="observe", next_due=now)
                    for key in ("erp-a", "erp-b")])
        db.add_all([ProjectAutonomyEngineSlice(id="a"*32, project_id="erp-a", started_at=now-10,
                                                seconds=901, outcome="success"),
                    ProjectAutonomyEngineSlice(id="b"*32, project_id="erp-b", started_at=now-40,
                                                seconds=60, outcome="success")])
        db.commit()
    claim = worker.claim_due(now)
    assert claim.project_id == "erp-b"
    assert worker._reserve(claim, stores.clock.now)[0] == "reserved"


def test_delta_reset_leaves_an_archived_project_schedule_in_the_future(stores):
    later = stores.clock.now() + 3600
    with stores.erp() as db:
        db.add(Project(id="erp-archived", code="ARCH-1", title="Affaire archivée", status="archived"))
        db.add(ProjectAutonomyState(project_id="erp-archived", mode="observe", status="ready",
                                    next_due=later))
        db.commit()
    worker.notify_delta()
    assert not worker.process_next(stores.clock.now)
    with stores.erp() as db:
        row = db.get(ProjectAutonomyState, "erp-archived")
        assert row.next_due == later
        assert db.scalar(select(func.count(ProjectAutonomyEngineSlice.started_at))) == 0


def test_claim_still_never_selects_an_archived_project(stores):
    now = stores.clock.now()
    with stores.erp() as db:
        db.add(Project(id="erp-archived", code="ARCH-2", title="Affaire archivée", status="archived"))
        db.add(ProjectAutonomyState(project_id="erp-archived", mode="observe", status="ready",
                                    next_due=now))
        db.commit()
    assert worker.claim_due(now) is None
    assert not worker.process_next(stores.clock.now)
    with stores.erp() as db:
        assert db.get(ProjectAutonomyState, "erp-archived").lease_until == 0
        assert db.scalar(select(func.count(ProjectAutonomyNote.revision))) == 0


def test_unavailable_model_keeps_the_last_complete_note_and_reports_new_work(stores, monkeypatch):
    stores.add_source("original")
    command(stores, "policy", 0, "observe")
    tick(stores, 3)
    original = state(stores)["note"]
    stores.add_source("nouveau")
    worker.notify_delta()
    tick(stores)

    def unavailable(*args):
        raise OSError("isolated engine outage")

    monkeypatch.setattr(worker, "generate", unavailable)
    tick(stores)
    value = state(stores)
    assert value["status"] == "waiting_model"
    assert value["note"]["revision"] == original["revision"]
    assert value["note"]["brief"] == original["brief"]
    assert value["reading_progress"] == {"processed": 1, "total": 2, "remaining": 1, "failed": 0}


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
    note = state(stores)["note"]
    assert note["revision"] == 1
    assert QUOTE in str(note["sections"])
    with stores.erp() as db:
        assert db.get(Milestone, "jalon-a").forecast_date == ""
        assert db.scalar(select(func.count(MilestoneCandidate.id))) == 0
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


def test_recent_observation_pages_inventory_and_ignores_derived(stores, monkeypatch):
    stores.add_source("original")
    stores.add_source("new")
    with stores.brain() as db:
        db.get(brain_models.Source, "new").source_metadata = {"erp_project_id": "erp-a", "derived": True}
        db.commit()
    monkeypatch.setattr(worker.inputs, "INVENTORY_PAGE", 1)
    command(stores, "policy", 0, "observe")
    for _ in range(12):
        worker.process_next(stores.clock.now)
    note = state(stores)["note"]
    assert note["coverage"]["pieces"]["total"] == 1
    assert "excluded" not in note["coverage"]["pieces"]
    assert note["coverage"]["processed"] == note["coverage"]["total"]
    assert "Dérivé" not in str(note["sections"]) and "derived" not in str(note["sections"])


def test_project_projections_cannot_reenter_portable_archives(stores):
    from backend.app.services.project_archive import _validate_tables

    with pytest.raises(HTTPException) as denied:
        _validate_tables(erp_db.Base.metadata, {"projects": [{"id": "erp-a"}], "project_autonomy_states": []})
    assert denied.value.status_code == 400


def _obsolete_automatic_fixture(store):
    gantt = hashlib.sha256(b"gantt").hexdigest()
    phase = hashlib.sha256(b"phase").hexdigest()
    # La clé gantt vient en premier : c'est la seule qui porte une réponse.
    keys = [gantt, phase]
    with store.erp() as db:
        for index in range(3):
            key = hashlib.sha256(f"owner-{index}".encode()).hexdigest()
            keys.append(key)
            db.add(ProjectAutonomyQuestion(project_id="erp-a", key=key, detected=True, revision=1, data={
                "id": "audit-critical-owner", "text": f"La tâche {index} est sur le chemin critique sans responsable.",
                "question": f"Qui pilote la tâche « Tâche {index} » ?", "target": "pilotage",
                "status": "open", "priority": "critical", "object_id": f"task-{index}",
                "first_seen_at": index}))
        db.add(ProjectAutonomyQuestion(project_id="erp-a", key=phase,
            detected=True, revision=1, data={
                "id": "audit-phase-unknown", "text": "La phase actuelle n’est pas établie par le planning.",
                "question": "Quelle est la phase actuelle de cette affaire ?", "target": "pilotage",
                "status": "open", "priority": "important", "first_seen_at": 0}))
        db.add(ProjectAutonomyQuestion(project_id="erp-a", key=gantt,
            detected=True, revision=1, data={
                "id": "audit-gantt-delay", "text": "Fin calculée au 2026-12-17 pour une échéance au 2026-12-15.",
                "question": "Comment tenir l’échéance ?", "target": "pilotage",
                "status": "deferred", "priority": "critical", "object_id": "task-1",
                "remind_at": "2026-12-20T09:00:00+01:00", "answer": "Relance fournisseur",
                "kind": "declaration", "first_seen_at": 0}))
        db.add(ProjectAutonomyQuestion(project_id="erp-a", key=hashlib.sha256(b"manual").hexdigest(),
            detected=True, revision=1, data={
                "text": "Point manuel à confirmer avec le chef de projet.", "target": "pilotage",
                "status": "open", "priority": "important", "first_seen_at": 0}))
        db.commit()
    return keys


def test_obsolete_automatic_questions_are_archived_and_never_solicited(stores, monkeypatch):
    from backend.app.services import project_autonomy_memory as memory

    audit_clock(stores, monkeypatch, hour=8)
    command(stores, "policy", 0, "observe")
    keys = _obsolete_automatic_fixture(stores)
    with stores.erp() as db:
        memory.neutralize(db, "erp-a", stores.clock.now())
        db.commit()
    # Les anciens constats restent des constats : ni question, ni relance, ni proposition.
    assert worker.solicitation_tick(stores.clock.now()) == "erp-a"
    batch, = _solicitations(stores)["items"]
    assert [row["question"] for row in batch["questions"]] == ["Point manuel à confirmer avec le chef de projet."]
    assert not batch["alerts"]
    assert not set(keys) & {row["key"] for row in memory_items(stores)}
    with stores.erp() as db:
        rows = [db.get(ProjectAutonomyQuestion, ("erp-a", key)) for key in keys]
        assert all(row.data["status"] == "archived" for row in rows)
        assert all(row.detected for row in rows)
        assert rows[0].data["answer"] == "Relance fournisseur" and rows[0].data["remind_at"] is None
        history = api.question_history("erp-a", keys[0], before=None, limit=10, db=db)
        assert history["items"][0]["value"]["answer"] == "Relance fournisseur"


def test_brief_uses_verified_quotes_without_question_script_and_rechecks_access(stores, monkeypatch):
    from backend.app.services import project_brief

    calls = []

    def read(gateway, messages):
        calls.append(json.loads(messages[-1]["content"].splitlines()[1]))
        return "Les essais sont prévus lundi. Le banc sera-t-il libre ?"

    monkeypatch.setattr(worker, "generate_brief", read)
    stores.add_source()
    stores.add_source("private", "erp-b", "AUTRE AFFAIRE")
    command(stores, "policy", 0, "observe")
    tick(stores, 3)
    assert len(calls) == 1 and calls[0]["extraits"] == [QUOTE]
    assert "AUTRE AFFAIRE" not in repr(calls) and "question" not in calls[0]
    stores.clock.instant += 60
    tick(stores)
    assert len(calls) == 1
    with stores.erp() as db, stores.brain() as brain:
        reading = api.conversation_reading(db, brain, "erp-a")
        assert "banc" in reading["analyse_a_discuter"]
        assert reading["extraits"][0]["texte"] == QUOTE
        assert api.conversation_reading(db, brain, "erp-b") is None
        brain.get(brain_models.Source, "a").source_metadata = {"erp_project_id": "erp-b"}
        brain.commit()
        assert "banc" not in str(api.conversation_reading(db, brain, "erp-a"))
        assert state(stores)["note"]["brief"] is None
    for invalid in ("", '{"items":[]}', '<think>privé</think>', '```json\n{}\n```'):
        with pytest.raises(worker.inputs.InvalidResult):
            project_brief.clean(invalid)


def test_brief_uses_late_verified_evidence_and_allows_a_structured_explanation():
    from backend.app.services import project_brief

    extracts = [f"Observation vérifiée {index}" for index in range(12)]
    extracts.append("L’avenant reporte la livraison du 18 au 21.")
    note = {"metrics": {}, "coverage": {},
            "sections": [{"items": [{"quote": excerpt} for excerpt in extracts]}]}
    evidence = project_brief.prompt(note, "2026-12-16")[1]["content"]
    assert json.loads(evidence.splitlines()[1])["extraits"] == extracts
    answer = "## Livraison\n- L’avenant reporte la livraison au 21.\nL’atelier est-il prêt ? La réserve est-elle levée ?"
    assert project_brief.clean(answer, evidence) == answer
    ascii_quote = extracts[-1].replace("’", "'")
    assert project_brief.clean(f"« {ascii_quote} »", evidence) == f"« {extracts[-1]} »"
    with pytest.raises(worker.inputs.InvalidResult):
        project_brief.clean("La livraison est prévue le 22.", evidence)


def test_brief_asks_for_a_complete_brief_without_imposing_themes():
    from backend.app.services import project_brief

    note = {"metrics": {}, "coverage": {},
            "sections": [{"kind": "facts", "items": [
                {"kind": "facts", "quote": "Le lot M74 est conforme à la commande."}]}]}
    messages = project_brief.prompt(note, "2026-12-16")
    request = messages[-1]["content"]
    assert "bilan opérationnel complet" in request
    assert "sans en choisir un seul" in request
    assert "en premier" not in request
    rules = messages[0]["content"]
    # No theme, method or conclusion is prescribed: the reading stays free.
    for imposed in ("Rapproche-la ligne par ligne", "reprends le numéro de ligne",
                    "Vérifie la conformité par lot", "Appuie la livraison",
                    "Indique les éléments manquants", "Pour le cahier des charges",
                    "Pour les retards", "liste de contrôle"):
        assert imposed not in rules, imposed
    # Confidentiality and milestone policy are unchanged.
    for expected in ("aucune date de jalon", "politique 11", "preuves manquantes",
                     "avancement réel", "ni prix", "informations personnelles"):
        assert expected in rules


def test_brief_audits_autonomously_with_optional_examples_and_questions():
    from backend.app.services import project_brief

    note = {"metrics": {}, "coverage": {},
            "sections": [{"kind": "facts", "items": [
                {"kind": "facts", "quote": "Le lot M74 est conforme à la commande."}]}],
            "delivery_summary": {"livres": 2, "restant": 1}}
    messages = project_brief.prompt(note, "2026-12-16")
    rules = messages[0]["content"]
    # Free choice of axes, methods and conclusions: no imposed exhaustive list.
    assert "auditeur autonome" in rules
    assert "sans qu'aucune liste de sujets te soit imposée" in rules
    # The themes to audit are deduced from the evidence, never from examples.
    assert "contenu objectif" in rules and "critères de réussite" in rules
    assert "périmètre" in rules and "structure" in rules
    assert ("quels que soient le nom, l'ordre, la mise en page, les unités, le secteur "
            "et le vocabulaire") in rules
    assert "aucun domaine ne t'est imposé" in rules
    for example in ("LOP", "essais", "conformité"):
        assert example not in rules, example
    # Pre-computed aggregates are cues to verify, never an authority.
    assert "indices à vérifier, pas une autorité" in rules
    assert "les recalculer" in rules and "les contester" in rules
    assert "toutes les pièces disponibles" in rules
    # Neither required nor forbidden: a question stays a free choice.
    assert "sans y être tenu" in rules
    assert "Ne pose aucune question" not in rules
    # No phase is presupposed, and no other phase is deduced.
    assert "phase estimée" in rules and "phase fournie" not in rules
    # Confidentiality and milestone policy are unchanged.
    assert "aucune date de jalon" in rules and "politique 11" in rules
    assert "ni prix" in rules and "informations personnelles" in rules
    # One free answer: no delivery preamble and no imposed conclusion. Kiara can
    # contest the dossier, including its own previous reading, and go further.
    assert "préambule" not in rules
    assert "Conteste toute conclusion du dossier" in rules
    assert "diagnostic" in rules and "changer la décision" in rules
    assert "périmètre" in rules and "limites" in rules


def test_brief_without_excerpts_but_with_delivery_is_not_a_file_to_open():
    from backend.app.services import project_brief

    opening = "Je pilote ce projet et je n'ai pas encore renseigné le dossier."
    empty = {"metrics": {}, "coverage": {}, "sections": []}
    assert project_brief.prompt(empty, "2026-12-16")[-1]["content"].startswith(opening)
    # A delivery aggregate without any quotation still holds facts to audit.
    note = {**empty, "delivery_summary": {"livres": 3, "restant": 1, "lots": ["M74"]}}
    messages = project_brief.prompt(note, "2026-12-16")
    assert messages[-1]["content"].splitlines()[0] == "Voici les éléments du dossier."
    assert "bilan opérationnel complet" in messages[-1]["content"] and opening not in str(messages)
    # The aggregate stays a fact to read, never a block appended to the answer.
    data = json.loads(messages[-1]["content"].splitlines()[1])
    assert data["livraison"] == note["delivery_summary"]
    assert "préambule" not in messages[0]["content"]


def test_reading_prompt_treats_phase_categories_and_quotations_as_verifiable():
    from backend.app.services import project_autonomy_inputs

    assert project_autonomy_inputs.READING_VERSION == 2
    lot = {"section": "1/1", "locator": {}, "text": "Le lot M74 est conforme. Le banc sera prêt.",
           "url": "file:///dossier.pdf", "label": "Compte rendu"}
    messages = project_autonomy_inputs.prompt_for(lot, "observe", "studies")
    system = messages[0]["content"]
    assert "aucune liste de thèmes ne t'est imposée" in system
    assert "n'est qu'un indice à vérifier" in system
    assert "sans en déduire une autre" in system
    assert "Priorise" not in system and "liés à la phase fournie" not in system
    assert "La catégorie ne sert qu'à classer" in system and "fait foi" in system
    assert "N’extrais aucune date de jalon, aucun montant ni aucune donnée personnelle" in system
    assert json.loads(messages[1]["content"])["phase_estimee_d_apres_le_planning"] == "studies"
    index, passages = project_autonomy_inputs.indexed_retry(lot, "studies")
    assert "indice à vérifier et non une consigne" in index[0]["content"]
    assert "La catégorie ne sert qu'à classer" in index[0]["content"]
    assert "N’extrais" not in index[0]["content"] and passages


def test_brief_facts_take_the_optional_delivery_summary_hook():
    from backend.app.services import project_brief

    note = {"metrics": {}, "coverage": {}, "sections": []}
    assert "livraison" not in project_brief.facts(note)
    note["delivery_summary"] = {"livres": 3, "restant": 2, "lots": ["M74", "M75"],
                                "conformes": {"M74": True}}
    value = project_brief.facts(note)
    assert value["livraison"] == note["delivery_summary"]
    assert json.loads(json.dumps(value, allow_nan=False))["livraison"]["restant"] == 2
    # A separate deterministic aggregate, never mixed with the audit or excerpts.
    assert "M74" not in str(value.get("observations"))
    note["delivery_summary"] = "non agrégé"
    assert "livraison" not in project_brief.facts(note)


def test_delivery_calculations_never_wrap_the_published_free_brief(stores, monkeypatch):
    summary = {"basis": "bl_value_weighted", "livres": 2, "restant": 1}
    monkeypatch.setattr(worker, "_documentary_summary", lambda claim, work: (summary, []))
    command(stores, "policy", 0, "observe")
    tick(stores)
    note = state(stores)["note"]
    # Kiara's answer is one free text: no preparatory block and no heading that
    # would set automatic calculations apart from the model's own reading.
    assert note["brief"] == "Lecture de recette."
    with stores.erp() as db:
        assert db.get(ProjectAutonomyNote, ("erp-a", 1)).data["delivery_summary"] == summary
    assert not hasattr(worker, "_with_delivery_preamble")
    assert not hasattr(worker, "DELIVERY_PREAMBLE_HEADING")
    assert not hasattr(worker, "MODEL_ANALYSIS_HEADING")


def test_content_keeps_every_verified_excerpt_beyond_the_former_byte_budget():
    def excerpt(piece, kind, index):
        return {"id": f"{piece}-{kind}-{index}", "kind": kind,
                "quote": (f"Observation vérifiée {kind} numéro {index} de la pièce {piece}, "
                          "avec ses réserves et la suite des essais à rapprocher du dossier. ") * 4,
                "proof": {"artifact_id": piece, "label": f"Pièce {piece}"}}

    plan = {"a": {"facts": 120}, "b": {"decisions": 2, "risks": 2}, "c": {"actions": 3}}
    keys, results = [], {}
    for piece, themes in plan.items():
        for kind, count in themes.items():
            for index in range(count):
                key = f"{piece}-{kind}-{index}"
                keys.append(key)
                results[key] = {"valid": True, "items": [excerpt(piece, kind, index)]}
    observation = {
        "metrics": {"task_total": 0, "task_done": 0, "blocked": 0, "overdue": 0,
                    "consumed_hours": None, "budget_hours": None, "remaining_hours": None,
                    "current_milestone": None, "next_deadline": None, "source_health": {}},
        "refs": [], "targets": [],
        "inventory": {"pieces": {"total": 3, "complete": True, "pages": 1},
                      "targets": {"total": 0, "complete": True, "pages": 0}},
        "limited": False, "mode": "observe", "today": "2026-12-16",
        "families": ["planning", "operations", "documents"],
        "policy_version": worker.inputs.POLICY_VERSION,
        "business_audit": {"phase": {"id": "unknown", "label": "Inconnue"}, "checks": [],
                           "families": ["planning", "operations", "documents"], "limited": False},
    }
    content = worker._content({"observation": observation, "keys": keys, "results": results,
                               "gateway": True})
    included = [item for section in content["sections"] for item in section["items"]]
    # Nothing is dropped any more: no byte budget, no omitted count, no reordering
    # meant to evict an excerpt that was already verified against its proof.
    assert len(included) == len(keys)
    assert sum(len(json.dumps(item, ensure_ascii=False).encode()) + 2
               for item in included) > 48 * 1024
    assert "omitted_excerpts" not in content["coverage"]
    assert content["coverage"]["limited"] is False
    assert content["coverage"]["processed"] == len(keys)
    assert {item["proof"]["artifact_id"] for item in included} == {"a", "b", "c"}
    assert {"facts", "decisions", "risks", "actions"} <= {item["kind"] for item in included}
    assert not hasattr(worker, "NOTE_EXCERPT_BYTES") and not hasattr(worker, "_selection_order")


def test_followup_recalls_the_full_relevant_answer_from_before_the_last_six(stores):
    command(stores, "policy", 0, "observe")
    tick(stores)
    exception = "Seul le lot électrique reste livrable le 18."
    old_answer = "Notes de réunion. " * 40 + exception
    with stores.erp() as db:
        for index in range(8):
            db.add(ProjectAutonomyQuestion(
                project_id="erp-a", key=hashlib.sha256(str(index).encode()).hexdigest(), revision=1,
                detected=True,
                data={"status": "resolved", "kind": "declaration", "answered_at": index + 1,
                      "answer": old_answer if index == 0 else "Précision sur les essais.",
                      "text": "Exception de livraison" if index == 0 else "Essais"}))
        db.commit()
        with stores.brain() as brain:
            reading = api.conversation_reading(db, brain, "erp-a", query="Quelle exception pour le lot électrique ?")
    assert reading["reponses"][0]["reponse"] == old_answer
    assert exception in reading["reponses"][0]["reponse"][400:]


def test_answers_keep_a_first_reply_beyond_32_kib_and_the_following_ones(stores):
    command(stores, "policy", 0, "observe")
    tick(stores)
    long_answer = "Compte rendu de réunion. " * 2000
    assert len(long_answer.encode()) > 32 * 1024
    replies = [long_answer, "Précision sur les essais.",
               "Le lot électrique reste livrable le 18.",
               "La réserve de peinture est levée.",
               "Le planning de réception reste tenu."]
    with stores.erp() as db:
        for index, answer in enumerate(replies):
            db.add(ProjectAutonomyQuestion(
                project_id="erp-a", key=hashlib.sha256(f"reply-{index}".encode()).hexdigest(),
                revision=1, detected=True,
                data={"status": "resolved", "kind": "declaration", "answered_at": 100 - index,
                      "answer": answer, "text": f"Point {index}"}))
        db.commit()
        with stores.brain() as brain:
            reading = api.conversation_reading(db, brain, "erp-a")
    found = [item["reponse"] for item in reading["reponses"] if item["reponse"] in replies]
    # The verified first reply alone exceeds the former budget, yet nothing is
    # truncated nor hidden behind it: ranking and order are preserved.
    assert found[0] == long_answer
    assert found == replies


def test_brief_rechecks_project_before_commit(stores, monkeypatch):
    def interrupted(gateway, messages):
        with operator_context(Operator("local-editor", "editor", frozenset({"erp-a"}))):
            command(stores, "pause", 1)
        return "À ne pas publier."

    monkeypatch.setattr(worker, "generate_brief", interrupted)
    command(stores, "policy", 0, "observe")
    assert not worker.process_next(stores.clock.now)
    assert state(stores)["note"] is None and state(stores)["paused"]


def test_brief_retries_unsupported_date_without_publishing_a_guess(stores, monkeypatch):
    from backend.app.services import project_brief

    attempts = iter(["On décale au 22.", "Quand doit-on faire les essais ?"])

    def generate(gateway, messages):
        return project_brief.clean(next(attempts), messages[1]["content"])

    monkeypatch.setattr(worker, "generate_brief", generate)
    command(stores, "policy", 0, "observe")
    tick(stores)
    assert state(stores)["note"] is None
    stores.clock.instant += 3
    tick(stores)
    assert state(stores)["note"]["brief"] == "Quand doit-on faire les essais ?"


def test_long_analysis_stream_preserves_final_answer_and_requires_stop():
    from backend.app.services import project_brief

    def event(delta, finish=None):
        data = {"choices": [{"delta": delta, "finish_reason": finish}]}
        return b"data: " + json.dumps(data).encode() + b"\n"

    final = "La livraison est confirmée. " * 1200
    frames = [b": qwen-keepalive\n", event({"reasoning_content": "x" * 70000}),
              event({"content": final}), event({}, "stop"),
              b'data: {"choices":[],"usage":{"completion_tokens":12000}}\n', b"data: [DONE]\n"]
    receipts = []
    result = worker._read_brief_stream(frames, receipts.append)
    assert project_brief.clean(result, "document") == final.strip()
    assert receipts == [{"usage": {"completion_tokens": 12000}}]
    for partial in (frames[:-1], [event({"content": "incomplet"}, "length"), frames[-1]],
                    [event({"content": "incomplet"}), frames[-1]]):
        with pytest.raises(worker.inputs.InvalidResult):
            worker._read_brief_stream(partial, receipts.append)


def test_inventory_pages_pieces_and_milestones_without_fixed_caps(stores, monkeypatch):
    for index in range(5):
        stores.add_source(f"piece-{index}")
    with stores.erp() as db:
        db.add_all([Milestone(id=f"jalon-{index:02d}", title=f"Jalon {index}", project_id="erp-a",
                              forecast_date="2027-01-15") for index in range(30)])
        db.commit()
    monkeypatch.setattr(worker.inputs, "INVENTORY_PAGE", 2)
    command(stores, "policy", 0, "observe")
    for _ in range(20):
        stores.clock.instant += 1
        worker.process_next(stores.clock.now)
    note = state(stores)["note"]
    assert note["coverage"]["pieces"] == {"total": 5, "complete": True, "pages": 3}
    # Les 30 jalons sont historiques : aucun n’est inventorié comme cible.
    assert note["coverage"]["targets"] == {"total": 0, "complete": True, "pages": 0}
    assert note["coverage"]["processed"] == note["coverage"]["total"]
    assert not note["coverage"]["limited"]


def test_observation_includes_a_source_ranked_after_the_96th(stores):
    stores.add_source("ancien-avenant")
    for index in range(100):
        stores.add_source(f"piece-{index:03d}")
    with stores.brain() as db:
        db.get(brain_models.SourceArtifact, "att-ancien-avenant").created_at = datetime(2025, 1, 1, tzinfo=timezone.utc)
        db.commit()
    with progress_evidence.worker_context("erp-a"):
        observed = worker._observe("erp-a", "observe", stores.clock.now())
    assert len(observed["refs"]) == 101
    assert observed["refs"][-1]["artifact_id"] == "att-ancien-avenant"


def test_long_piece_is_read_in_resumable_lots_including_middle_avenant(stores, monkeypatch):
    order = "La commande confirme une livraison le 18."
    avenant = "L’avenant reporte la livraison au 21."
    unit = "Le compte rendu détaille les essais du lot menuiserie et les réserves mineures. "
    body = unit * 1400
    middle = len(body) // 2
    text = body[:middle] + "\n" + avenant + "\n" + body[middle:]
    assert len(text) >= 100_000
    stores.add_source("commande", value=order)
    stores.add_source("a", value=text)
    passages = []

    def read(gateway, messages):
        passage = json.loads(messages[1]["content"])["passages"][0]
        passages.append(passage)
        quote = next((excerpt for excerpt in (avenant, order) if excerpt in passage), "essais du lot menuiserie")
        return json.dumps({"items": [{"kind": "facts", "quote": quote.replace("’", "'")}]})

    def brief(gateway, messages):
        extracts = json.loads(messages[1]["content"].splitlines()[1])["extraits"]
        assert order in extracts and avenant in extracts
        return "La livraison est reportée au 21 selon l’avenant. La réserve reste à confirmer."

    monkeypatch.setattr(worker, "generate", read)
    monkeypatch.setattr(worker, "generate_brief", brief)
    command(stores, "policy", 0, "observe")
    for _ in range(40):
        worker.process_next(stores.clock.now)
    note = state(stores)["note"]
    expected = worker.inputs.lot_count(len(text)) + 1
    assert expected >= 8
    assert len(passages) == expected
    assert any(avenant in passage for passage in passages)
    assert note["coverage"]["total"] == expected
    assert note["coverage"]["processed"] == expected
    assert note["coverage"]["remaining"] == 0
    assert not note["coverage"]["limited"]
    assert avenant in str(note["sections"])
    assert "reportée au 21 selon l’avenant" in note["brief"]
    with stores.erp() as db:
        assert db.get(Milestone, "jalon-a").forecast_date == ""


def test_changed_revision_invalidates_previous_quotes(stores, monkeypatch):
    first = "Première version du compte rendu, essais validés le 12 décembre 2026."
    second = "Deuxième version du compte rendu, essais reportés sans date confirmée."

    def echo(gateway, messages):
        passage = json.loads(messages[1]["content"])["passages"][0]
        return json.dumps({"items": [{"kind": "facts", "quote": passage.strip()[:60]}]})

    monkeypatch.setattr(worker, "generate", echo)
    stores.add_source("a", value=first)
    command(stores, "policy", 0, "observe")
    tick(stores, 3)
    assert first[:60] in str(state(stores)["note"]["sections"])
    with stores.brain() as db:
        db.get(brain_models.SourceArtifact, "att-a").content_text = second
        db.commit()
    worker.notify_delta()
    for _ in range(10):
        worker.process_next(stores.clock.now)
    note = state(stores)["note"]
    assert first[:60] not in str(note)
    assert second[:60] in str(note["sections"])


def test_indexed_retry_uses_only_original_passages():
    text = "Le client demande la reprise du dossier.\nLe plan sera revu en atelier."
    messages, passages = worker.inputs.indexed_retry({"text": text}, "unknown")
    assert len(messages) == 2
    assert passages == ["Le client demande la reprise du dossier.", "Le plan sera revu en atelier."]
    # A long line is offered whole, never cut at an arbitrary length.
    row = "M74\tLivré\t" + "Observation détaillée du contrôle " * 12 + "Statut : clôturé."
    _, long_passages = worker.inputs.indexed_retry({"text": row}, "unknown")
    assert len(long_passages) == 1 and long_passages[0] == row and len(long_passages[0]) > 220
    proof = {"artifact_id": "a", "text": text}
    for index in (-1, 2, True, "1"):
        with pytest.raises(worker.inputs.InvalidResult):
            worker.inputs.checked_selection(json.dumps({"items": [{"kind": "facts", "index": index}]}),
                                            proof, text, passages=passages)
    result = worker.inputs.checked_selection('{"items":[{"kind":"actions","index":1}]}',
                                             proof, text, passages=passages)
    assert result[0]["quote"] == "Le plan sera revu en atelier."


def test_quote_is_verified_against_the_source_without_a_length_bound():
    text = "préambule " * 5000 + "Le lot électrique est reporté au 15 janvier 2027." + " suite " * 5000
    proof = {"artifact_id": "att-a", "text": text}
    quote = "Le lot électrique est reporté au 15 janvier 2027."
    raw = json.dumps({"items": [{"kind": "facts", "quote": quote}]})
    items = worker.inputs.checked_selection(raw, proof, text)
    assert items and items[0]["quote"] == quote
    # A long but informative sentence is kept whole: the former 220-character
    # ceiling is gone and the exact source text is returned.
    long_quote = ("La réunion du 15 janvier 2027 confirme que le lot électrique reste livrable "
                  "sous réserve de la levée des observations du contrôle, " * 4 + "et que les essais sont reportés.")
    assert len(long_quote) > 220
    long_text = "Compte rendu de réunion.\n" + long_quote + "\nFin du compte rendu."
    items = worker.inputs.checked_selection(
        json.dumps({"items": [{"kind": "facts", "quote": long_quote}]}),
        {**proof, "text": long_text}, long_text)
    assert items[0]["quote"] == long_quote
    # A short, informative excerpt is accepted without an arbitrary minimum.
    short_text = "Statut : bloqué."
    items = worker.inputs.checked_selection(
        json.dumps({"items": [{"kind": "risks", "quote": "Statut : bloqué."}]}),
        {**proof, "text": short_text}, short_text)
    assert items[0]["quote"] == "Statut : bloqué."
    stray = json.dumps({"items": [{"kind": "facts", "quote": "citation absente du passage"}]})
    with pytest.raises(worker.inputs.InvalidResult):
        worker.inputs.checked_selection(stray, proof, text)
    # One unverifiable excerpt refuses the reading instead of being dropped.
    mixed = json.dumps({"items": [{"kind": "facts", "quote": quote},
                                  {"kind": "facts", "quote": "citation absente du passage"}]})
    with pytest.raises(worker.inputs.InvalidResult):
        worker.inputs.checked_selection(mixed, proof, text)
    with_dates = json.dumps({"items": [{"kind": "facts", "quote": quote}],
                             "dates": [{"target": "1", "field": "forecast_date", "date": "2026-12-14",
                                        "quote": quote}]})
    with pytest.raises(worker.inputs.InvalidResult):
        worker.inputs.checked_selection(with_dates, proof, text)


def test_spreadsheet_excerpt_keeps_the_whole_row_with_observations_and_status():
    row = ("M74\tLivré\tConforme après réserves\t" + "Observation détaillée du contrôle " * 10
           + "Statut : clôturé.")
    other = "M75\tEn cours\tEssais à planifier\tRien à signaler\tStatut : ouvert."
    text = "Lot\tÉtat\tObservation\n" + row + "\n" + other
    proof = {"artifact_id": "att-lop", "text": text}
    items = worker.inputs.checked_selection(
        json.dumps({"items": [{"kind": "actions", "quote": "M74\tLivré"}]}), proof, text)
    assert items[0]["quote"] == row
    assert len(items[0]["quote"]) > 220
    assert "Observation détaillée" in items[0]["quote"] and "Statut : clôturé." in items[0]["quote"]
    # The second row is untouched by the expansion of the first one.
    items = worker.inputs.checked_selection(
        json.dumps({"items": [{"kind": "facts", "quote": "Statut : ouvert."}]}), proof, text)
    assert items[0]["quote"] == other


def test_quote_keeps_source_spacing_and_does_not_widen_an_ambiguous_row():
    text = "Compte rendu.\nLe lot M74 est conforme. \nSuite."
    proof = {"artifact_id": "att-a", "text": text}
    # The trailing space of an exact quotation belongs to the source: keep it.
    exact = "Le lot M74 est conforme. "
    items = worker.inputs.checked_selection(
        json.dumps({"items": [{"kind": "facts", "quote": exact}]}), proof, text)
    assert items[0]["quote"] == exact
    # Several identical occurrences: the verified quote is kept as it is rather
    # than widened to whichever full row came first.
    row = "M74\tLivré\tStatut : clôturé."
    repeated = row + "\nSection intermédiaire.\n" + row
    items = worker.inputs.checked_selection(
        json.dumps({"items": [{"kind": "actions", "quote": "M74\tLivré"}]}),
        {**proof, "text": repeated}, repeated)
    assert items[0]["quote"] == "M74\tLivré"


def test_lot_overlap_is_the_previous_line_or_sentence_within_transport_bounds():
    long_line = "Ligne de LOP avec ses observations et son statut : " + "réserve ouverte " * 30
    previous = "Section précédente du compte rendu.\n" + long_line
    overlap = worker.inputs.preceding_context(previous)
    # The whole preceding line is re-offered, beyond the old 220-character quote
    # size, because a verified quotation is not a transport boundary.
    assert overlap == long_line.rstrip() and len(overlap) > 220
    assert worker.inputs.preceding_context("Première phrase. Dernière phrase.") == "Dernière phrase."
    assert worker.inputs.preceding_context("") == ""
    assert worker.inputs.preceding_context("x" * (worker.inputs.OVERLAP_CHARS + 1)) == ""
    lots = worker.inputs.proof_lots({"text": ("Ligne complète du compte rendu.\n" * 900)})
    assert worker.inputs.preceding_context(lots[1]["text"]).endswith("Ligne complète du compte rendu.")


@pytest.mark.parametrize("count", [3072, 3073])
def test_inventory_reaches_the_last_authorized_piece(monkeypatch, count):
    from types import SimpleNamespace
    from backend.app.services import progress_evidence

    def page(brain, scope, *, limit, after_id, **kwargs):
        start = int(after_id or 0) + 1
        return [{"artifact_id": f"{index:06}"} for index in range(start, min(start + limit, count + 1))]

    monkeypatch.setattr(progress_evidence, "primary_proofs", page)
    state = {}
    scope = SimpleNamespace(active=True, brain_project_id="B")
    while True:
        refs, coverage = worker.inputs._inventory_proofs(None, None, scope, state)
        if coverage["complete"]:
            break
        assert coverage["pages"] - state.get("pages", 0) <= worker.inputs.INVENTORY_PAGES_PER_TURN
        state = json.loads(json.dumps({**coverage, "refs": refs}))
    assert refs[-1]["artifact_id"] == f"{count:06}"
    assert coverage["complete"] and coverage["total"] == count


def test_proof_lots_cover_the_whole_piece_without_gaps():
    text = "Section du compte rendu avec ses essais et ses réserves.\n" * 900
    lots = worker.inputs.proof_lots({"text": text, "locator": {"physical_page": 3}})
    assert "".join(lot["text"] for lot in lots) == text
    assert len(lots) == worker.inputs.lot_count(len(text))
    assert lots[0]["section"] == f"1/{len(lots)}" and lots[0]["locator"] == {"physical_page": 3}
    assert max(len(lot["text"]) for lot in lots) <= worker.inputs.LOT_CHARS * 1.5
    assert worker.inputs.lot_count(0) == 1 and worker.inputs.proof_lots({"text": ""})[0]["text"] == ""


def test_analysis_outlives_initial_claim_and_accounts_actual_time(stores, monkeypatch):
    def long_reading(gateway, messages):
        stores.clock.instant += 90
        worker._PROGRESS.get()()
        stores.clock.instant += 90
        return "Les essais sont prévus lundi."

    monkeypatch.setattr(worker, "generate_brief", long_reading)
    command(stores, "policy", 0, "observe")
    tick(stores)
    assert state(stores)["note"]["brief"] == "Les essais sont prévus lundi."
    with stores.erp() as db:
        assert db.scalar(select(ProjectAutonomyEngineSlice.seconds)) == 180


def _companion_state(db, *project_ids, level="balanced", paused=False, mode="observe"):
    for project_id in project_ids:
        db.add(ProjectAutonomyState(project_id=project_id, mode=mode, paused=paused))
        db.add(ProjectAutonomyPreferences(project_id=project_id,
                                          history=[{"revision": 0, "level": level}]))


def test_companion_lists_one_batch_per_affair_and_keeps_read_scope(stores):
    rows = _dialog_fixture(stores, 4)
    with stores.erp() as db:
        _companion_state(db, "erp-a", "erp-b")
        db.add_all([
            ProjectAutonomyQuestion(project_id="erp-b", key=f"b{index:063x}", detected=True, revision=1,
                                    data={"id": "missing-remaining", "text": f"Manque B {index}",
                                          "target": "pilotage", "status": "open", "priority": "important",
                                          "first_seen_at": index})
            for index in range(2)
        ])
        db.flush()
        for project_id, keys, created in (
            ("erp-a", [row["key"] for row in rows[:2]], 100.0),
            ("erp-b", [f"b{index:063x}" for index in range(2)], 200.0),
        ):
            db.add(ProjectAutonomySolicitation(project_id=project_id, id=("a" if project_id == "erp-a" else "b") * 32,
                created_at=created, data={"level": "balanced", "questions": keys, "alerts": [],
                                          "revisions": {key: 1 for key in keys}}))
        db.commit()
    with stores.erp() as db:
        owner = api.read_companion_solicitations(limit=20, db=db)
    assert [item["project_id"] for item in owner["items"]] == ["erp-b", "erp-a"]
    assert owner["items"][0]["project_title"] == "Affaire B"
    assert owner["unread"] == 4 and owner["can_control"] is True
    with operator_context(Operator("lecteur", "reader", frozenset({"erp-a"}))):
        with stores.erp() as db:
            scoped = api.read_companion_solicitations(limit=20, db=db)
            assert [item["project_id"] for item in scoped["items"]] == ["erp-a"]
            assert scoped["can_control"] is False
            assert api.mark_solicitation_read("erp-a", "a" * 32, db)["read_at"]
        with stores.erp() as db:
            read = api.read_companion_solicitations(limit=20, db=db)
            assert [(item["project_id"], item["unread"]) for item in read["items"]] == [("erp-a", 0)]
            assert read["items"][0]["solicitation"]["read_at"]
    with operator_context(Operator("autre", "reader", frozenset({"erp-a"}))):
        with stores.erp() as db:
            other = api.read_companion_solicitations(limit=20, db=db)
            assert [(item["project_id"], item["unread"]) for item in other["items"]] == [("erp-a", 2)]


def test_companion_returns_the_verified_brain_link_of_each_affair(stores):
    with stores.erp() as db:
        db.get(BrainLink, "erp-b").brain_project_id = "brain-own"
        _companion_state(db, "erp-a", "erp-b")
        for index, project_id in enumerate(("erp-a", "erp-b"), 1):
            key = f"lien-{project_id}"
            db.add(ProjectAutonomyQuestion(project_id=project_id, key=key, detected=True, revision=1,
                                           data={"id": "missing-remaining", "text": f"Point {project_id}",
                                                 "target": "pilotage", "status": "open", "priority": "important",
                                                 "first_seen_at": 0}))
            db.flush()
            db.add(ProjectAutonomySolicitation(project_id=project_id, id=str(index) * 32, created_at=float(index),
                data={"level": "balanced", "questions": [key], "alerts": [], "revisions": {key: 1}}))
        db.commit()
    with stores.erp() as db:
        items = {item["project_id"]: item for item in api.read_companion_solicitations(limit=20, db=db)["items"]}
    # Le panneau reçoit le Brain de chaque affaire, partagé ou distinct, sans le deviner.
    assert items["erp-a"]["brain_project_id"] == "brain-shared"
    assert items["erp-b"]["brain_project_id"] == "brain-own"


def test_companion_hides_ineligible_or_stale_points_and_isolates_accounts(stores, monkeypatch):
    with stores.erp() as db:
        db.add_all([Project(id="erp-c", code="DEMO-100", title="Affaire C",
                            created_at=datetime(2020, 1, 1, tzinfo=timezone.utc)),
                    Project(id="erp-d", code="DEMO-101", title="Affaire D"),
                    Project(id="erp-e", code="DEMO-102", title="Affaire E"),
                    Project(id="erp-f", code="DEMO-103", title="Affaire F"),
                    Project(id="erp-g", code="DEMO-104", title="Affaire G")])
        db.flush()
        _companion_state(db, "erp-a", "erp-c", "erp-d")
        _companion_state(db, "erp-b", paused=True)
        _companion_state(db, "erp-e", level="silent")
        _companion_state(db, "erp-f", mode="off")
        _companion_state(db, "erp-g")

        def question(project_id, key, revision=1):
            db.add(ProjectAutonomyQuestion(project_id=project_id, key=key, detected=True, revision=revision,
                data={"id": "missing-remaining", "text": f"Point {key}", "target": "pilotage",
                      "status": "open", "priority": "important", "first_seen_at": 0}))

        for project_id, key, revision in (("erp-a", "a1", 1), ("erp-a", "a2", 2), ("erp-b", "b1", 1),
                                          ("erp-c", "c1", 1), ("erp-d", "d1", 2), ("erp-e", "e1", 1),
                                          ("erp-f", "f1", 1), ("erp-g", "g1", 1)):
            question(project_id, key, revision)
        db.flush()

        def batch(project_id, ident, created, keys, revisions=None):
            db.add(ProjectAutonomySolicitation(project_id=project_id, id=ident, created_at=created,
                data={"level": "balanced", "questions": keys, "alerts": [],
                      "revisions": revisions or {key: 1 for key in keys}}))

        batch("erp-a", "1" * 32, 150.0, ["a1", "a2"], {"a1": 1, "a2": 1})
        batch("erp-a", "2" * 32, 50.0, ["a1", "a2"], {"a1": 1, "a2": 1})
        batch("erp-b", "b" * 32, 300.0, ["b1"])
        batch("erp-c", "c" * 32, 400.0, ["c1"])
        batch("erp-d", "d" * 32, 500.0, ["d1"], {"d1": 1})
        batch("erp-e", "e" * 32, 600.0, ["e1"])
        batch("erp-f", "f" * 32, 700.0, ["f1"])
        db.commit()

    calls = []
    original = companion.project_batches

    def tracked(db, project, actor_id, limit=5, *, brain=None):
        calls.append(project.id)
        return original(db, project, actor_id, limit, brain=brain)

    monkeypatch.setattr(companion, "project_batches", tracked)
    with stores.erp() as db:
        owner = api.read_companion_solicitations(limit=20, db=db)
    # erp-c is the oldest affair but holds the newest batch: it comes first.
    assert [item["project_id"] for item in owner["items"]] == ["erp-c", "erp-a"]
    assert owner["unread"] == 2 and owner["can_control"] is True
    assert "erp-g" not in calls
    assert [row["key"] for row in owner["items"][1]["solicitation"]["questions"]] == ["a1"]
    assert [row["key"] for row in owner["items"][1]["solicitation"]["alerts"]] == []
    with operator_context(Operator("lecteur-a", "reader", frozenset({"erp-a"}))):
        with stores.erp() as db:
            scoped = api.read_companion_solicitations(limit=20, db=db)
        assert [item["project_id"] for item in scoped["items"]] == ["erp-a"]
        assert scoped["can_control"] is False
    with operator_context(Operator("lecteur-c", "reader", frozenset({"erp-c"}))):
        with stores.erp() as db:
            other = api.read_companion_solicitations(limit=20, db=db)
        assert [item["project_id"] for item in other["items"]] == ["erp-c"]
