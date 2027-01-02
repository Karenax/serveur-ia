"""Tests synthétiques de la synthèse automatique du dossier (aucune donnée réelle).

Le scan n'est jamais relancé : chaque test fabrique le manifeste complet et les
textes mis en cache par le corpus, puis vérifie le déclenchement, la reprise,
les verrous et le retrait du rapport quand un droit change.
"""
import hashlib
import json
import logging
from datetime import timedelta
from pathlib import Path
import sys
import types
import uuid

import pytest

from app.config import settings
from backend.app.db import SessionLocal as ERP
from backend.app.models import BrainLink, NetworkLink, Project, ProjectOwnership
from backend.app.services import project_folder_corpus as corpus
from backend.app.services import project_folder_schedule as schedule
from backend.app.services import project_folder_summary_worker as worker

T0 = schedule._parse("2026-01-05T08:00:00Z")


@pytest.fixture(autouse=True)
def layout(tmp_path, monkeypatch):
    shared = tmp_path / "partage"
    shared.mkdir()
    monkeypatch.setenv("AGENT_DOCUMENT_ROOTS", json.dumps([str(shared)]))
    monkeypatch.setenv("AGENT_DOCUMENT_PROJECT_ROOT", '""')
    monkeypatch.delenv("AGENT_PROJECT_FILES_ON_CLIENT", raising=False)
    monkeypatch.delenv("AGENT_FOLDER_SCAN_ROOTS", raising=False)
    monkeypatch.delenv("AGENT_TEST_FOLDER_LLM", raising=False)
    monkeypatch.setattr(settings, "storage_dir", str(tmp_path / "storage"))
    return shared


@pytest.fixture(autouse=True)
def scoped_candidates(monkeypatch):
    """Garder la vraie sélection, mais ignorer les affaires d'autres tests."""
    allowed = set()
    original = schedule._candidates

    def candidates():
        return [row for row in original() if row[0] in allowed]

    monkeypatch.setattr(schedule, "_candidates", candidates)
    return allowed


@pytest.fixture(autouse=True)
def no_real_knowledge(monkeypatch):
    """Isoler les tests du module voisin réel : chaque test installe le sien."""
    monkeypatch.setattr(worker, "_knowledge_module", lambda: None)


@pytest.fixture
def make_project(scoped_candidates):
    created = []

    def make(*, shared=None, folder=None, code="A100", status="active", owner="ownerA",
             brain_id=None, link=True, ownership=True):
        path = folder
        if path is None:
            path = shared / code
            path.mkdir(exist_ok=True)
        with ERP() as db:
            project = Project(code=code, title="Affaire " + code, status=status)
            db.add(project)
            db.flush()
            if ownership:
                db.add(ProjectOwnership(project_id=project.id, owner_id=owner))
            db.add(BrainLink(project_id=project.id,
                             brain_project_id=brain_id or str(uuid.uuid4())))
            if link:
                db.add(NetworkLink(project_id=project.id, code="affaire",
                                   libelle="Dossier d'affaire", chemin=str(path)))
            db.commit()
            created.append(project.id)
            scoped_candidates.add(project.id)
            return project.id

    yield make
    with ERP() as db:
        for project_id in created:
            db.query(NetworkLink).filter_by(project_id=project_id).delete()
            db.query(BrainLink).filter_by(project_id=project_id).delete()
            db.query(ProjectOwnership).filter_by(project_id=project_id).delete()
            db.query(Project).filter_by(id=project_id).delete()
        db.commit()


class Model:
    """Réponse déterministe, pour compter les appels réels de synthèse."""

    def __init__(self, fail=False):
        self.fail = fail
        self.calls = 0

    def __call__(self, messages):
        self.calls += 1
        if self.fail:
            raise RuntimeError("panne simulée")
        return "S-" + hashlib.sha256(
            messages[-1]["content"].encode("utf-8")).hexdigest()[:16]


def _cache(project_id, owner="ownerA"):
    return (Path(settings.storage_dir) / "project-folder-schedule" / "cache"
            / owner / project_id)


def _write_scan(project_id, folder, documents, *, generation="2026-01-05T08:00:00+00:00",
                phase="complete", owner="ownerA"):
    """Fabriquer un scan : manifeste complet et textes du cache privé.

    ``documents`` est une suite de ``(chemin relatif, texte, statut)``.
    """
    cache = _cache(project_id, owner)
    cache.mkdir(parents=True, exist_ok=True)
    entries, counts = [], {}
    for path, text, status in documents:
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        suffix = Path(path).suffix
        entries.append({"path": path, "size": len(text.encode("utf-8")), "kind": "document",
                        "sha256": digest, "duplicate_of": "", "reason": "", "mtime_ns": 1,
                        "status": status, "pages": 1})
        counts[status] = counts.get(status, 0) + 1
        if status in worker.CONTENT_STATUSES:
            corpus._write_json(
                corpus._cache_path(cache, digest, suffix),
                corpus._cache_payload(digest, suffix,
                                      {"status": status, "text": text, "reason": "", "pages": 1}))
    manifest = {"version": corpus.CACHE_VERSION, "root": str(Path(folder).resolve()),
                "phase": phase, "generated_at": generation, "total": len(entries),
                "counts": counts, "entries": entries}
    (cache / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False),
                                         encoding="utf-8")
    return cache


def _install(monkeypatch, model, *, batch=400000, workers=1):
    monkeypatch.setattr(worker, "_provider",
                        lambda: (model, "m1", batch, workers))
    return model


def _install_knowledge(monkeypatch, rows):
    """Module voisin synthétique : ``rows`` peut être une liste mutable ou un appelable."""
    module = types.ModuleType(worker.KNOWLEDGE_MODULE)

    def source(project_id, brain_id, owner_id, manifest):
        return list(rows() if callable(rows) else rows)

    module.rows = source
    monkeypatch.setattr(worker, "_knowledge_module", lambda: module)
    return module


def _published(cache):
    return json.loads((cache / "summary.json").read_text(encoding="utf-8"))


def _state(project_id):
    path = (Path(settings.storage_dir) / "project-folder-schedule" / "syntheses"
            / f"{project_id}.json")
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def test_new_complete_scan_is_summarised_once(make_project, layout, monkeypatch):
    project = make_project(shared=layout, code="A100")
    cache = _write_scan(project, layout / "A100",
                        [("a.txt", "Alpha", "read"), ("b.txt", "Bêta", "read")])
    model = _install(monkeypatch, Model())

    results = worker.run_due(T0)
    assert [(row["project_id"], row["status"]) for row in results] == [(project, "ready")]
    assert results[0]["summary"]["status"] == "refreshed"
    assert model.calls > 0
    published = _published(cache)
    assert published["status"] == "ready" and published["report"]
    view = worker.report(project, T0)
    assert view["status"] == "ready"
    assert view["report"] == published["report"]
    assert view["last_scan_at"] and view["next_due_at"]
    assert view["cadence"] == "daily"
    assert _state(project)["generation"]

    assert worker.run_due(T0 + timedelta(hours=1)) == []
    assert worker.report(project, T0 + timedelta(hours=1))["status"] == "ready"


def test_new_generation_is_processed_and_old_report_hidden(make_project, layout, monkeypatch):
    project = make_project(shared=layout, code="A100")
    cache = _write_scan(project, layout / "A100", [("a.txt", "Alpha", "read")])
    model = _install(monkeypatch, Model())
    assert [row["status"] for row in worker.run_due(T0)] == ["ready"]
    first_calls = model.calls

    _write_scan(project, layout / "A100", [("a.txt", "Alpha corrigé", "read")],
                generation="2026-01-06T08:00:00+00:00")
    view = worker.report(project, T0 + timedelta(days=1))
    assert view["status"] == "pending" and view["report"] is None

    results = worker.run_due(T0 + timedelta(days=1))
    assert [row["status"] for row in results] == ["ready"]
    assert model.calls > first_calls
    assert worker.report(project, T0 + timedelta(days=1))["status"] == "ready"


def test_partial_or_absent_manifest_is_never_summarised(make_project, layout, monkeypatch):
    project = make_project(shared=layout, code="A100")
    model = _install(monkeypatch, Model())
    assert worker.run_due(T0) == []
    assert worker.report(project, T0)["status"] == "pending"

    cache = _write_scan(project, layout / "A100", [("a.txt", "Alpha", "read")],
                        phase="partial")
    assert worker.run_due(T0 + timedelta(minutes=30)) == []
    assert model.calls == 0
    assert worker.report(project, T0)["report"] is None
    assert not (cache / "summary.json").exists()


def test_missing_cached_text_fails_without_model_call_or_rescan(
        make_project, layout, monkeypatch):
    project = make_project(shared=layout, code="A100")
    cache = _write_scan(project, layout / "A100", [("a.txt", "Alpha", "read")])
    for document in (cache / "documents").rglob("*.json"):
        document.unlink()
    model = _install(monkeypatch, Model())

    def rescan(*_args, **_kwargs):
        raise AssertionError("le dossier ne doit jamais être relu")

    monkeypatch.setattr(corpus, "read_folder", rescan)

    results = worker.run_due(T0)
    assert [(row["status"], row["reason"]) for row in results] == [
        ("failed", "MissingText")]
    assert model.calls == 0
    view = worker.report(project, T0)
    assert view["status"] == "failed" and view["report"] is None and view["retry_at"]
    assert worker.run_due(T0 + timedelta(minutes=14)) == []

    _write_scan(project, layout / "A100", [("a.txt", "Alpha", "read")])
    results = worker.run_due(T0 + schedule.RETRY_DELAY + timedelta(seconds=1))
    assert [row["status"] for row in results] == ["ready"]
    assert worker.report(project, T0)["status"] == "ready"


def test_failure_is_retried_after_fifteen_minutes_without_rescanning(
        make_project, layout, monkeypatch):
    project = make_project(shared=layout, code="A100")
    _write_scan(project, layout / "A100", [("a.txt", "Alpha", "read")])
    broken = _install(monkeypatch, Model(fail=True))

    def rescan(*_args, **_kwargs):
        raise AssertionError("le dossier ne doit jamais être relu")

    monkeypatch.setattr(corpus, "read_folder", rescan)
    results = worker.run_due(T0)
    assert [(row["status"], row["reason"]) for row in results] == [("failed", "RuntimeError")]
    attempts = broken.calls
    assert attempts > 0
    assert worker.run_due(T0 + timedelta(minutes=14)) == []
    assert broken.calls == attempts
    assert (schedule._parse(_state(project)["retry_after"]) - T0) == schedule.RETRY_DELAY

    retry = _install(monkeypatch, Model())
    results = worker.run_due(T0 + schedule.RETRY_DELAY)
    assert [row["status"] for row in results] == ["ready"]
    assert retry.calls > 0
    assert _state(project)["failures"] == 0


def test_real_clock_is_read_per_project_and_failure_retry_starts_at_the_failure(
        make_project, layout, monkeypatch):
    """Sans horloge injectée, chaque affaire relit l'heure et l'échec fait foi."""
    first = make_project(shared=layout, code="A100", owner="ownerA")
    second = make_project(shared=layout, code="B200", owner="ownerA")
    _write_scan(first, layout / "A100", [("a.txt", "Alpha", "read")])
    _write_scan(second, layout / "B200", [("b.txt", "Bêta", "read")])
    clock = {"value": T0}
    monkeypatch.setattr(schedule, "_real_now", lambda: clock["value"])

    class Slow(Model):
        def __call__(self, messages):
            self.calls += 1
            clock["value"] += timedelta(hours=1)
            raise RuntimeError("panne réelle")

    _install(monkeypatch, Slow())
    results = worker.run_due()
    assert {row["status"] for row in results} == {"failed"}
    states = [_state(project) for project in (first, second)]
    assert {schedule._parse(state["retry_after"]) for state in states} == {
        T0 + timedelta(hours=1) + schedule.RETRY_DELAY,
        T0 + timedelta(hours=2) + schedule.RETRY_DELAY}
    assert {schedule._parse(state["last_attempt"]) for state in states} == {
        T0 + timedelta(hours=1), T0 + timedelta(hours=2)}

    clock["value"] = T0 + timedelta(hours=1) + timedelta(minutes=14)
    assert worker.run_due() == []


def test_changed_rights_hide_the_published_report(make_project, layout):
    project = make_project(shared=layout, code="A100")
    cache = _write_scan(project, layout / "A100", [("a.txt", "Alpha", "read")])
    _refresh_once(project)
    assert worker.report(project, T0)["status"] == "ready"
    assert _published(cache)["report"]

    other = layout / "B200"
    other.mkdir()
    with ERP() as db:
        db.query(NetworkLink).filter_by(project_id=project).update({"chemin": str(other)})
        db.commit()
    view = worker.report(project, T0)
    assert view["status"] == "unavailable" and view["report"] is None
    # Aucune rescan ni nouvelle synthèse : la génération est déjà traitée.
    assert worker.run_due(T0 + timedelta(minutes=1)) == []

    with ERP() as db:
        db.query(NetworkLink).filter_by(project_id=project).update(
            {"chemin": str(layout / "A100")})
        db.query(ProjectOwnership).filter_by(project_id=project).update({"owner_id": "ownerB"})
        db.commit()
    view = worker.report(project, T0)
    assert view["status"] != "ready" and view["report"] is None


def _refresh_once(project, now=T0):
    """Publier une synthèse avec un modèle synthétique, sans passerelle locale."""
    import backend.app.services.project_folder_summary_worker as module

    original = module._provider
    module._provider = lambda: (Model(), "m1", 400000, 1)
    try:
        results = module.run_due(now)
    finally:
        module._provider = original
    assert [row["status"] for row in results] == ["ready"]


def test_synthesis_lock_excludes_a_concurrent_run(make_project, layout, monkeypatch):
    project = make_project(shared=layout, code="A100")
    _write_scan(project, layout / "A100", [("a.txt", "Alpha", "read")])
    model = _install(monkeypatch, Model())
    with schedule._named_lock("synthese-" + project):
        assert worker.run_due(T0) == []
    assert model.calls == 0
    assert [row["status"] for row in worker.run_due(T0)] == ["ready"]
    assert model.calls > 0


def test_unchanged_rights_still_expose_start_and_end_of_scan(
        make_project, layout, monkeypatch, caplog):
    project = make_project(shared=layout, code="A100")
    calls = []

    def sync(**kwargs):
        calls.append(kwargs)
        kwargs["validate"]()
        return {"erp_project_id": kwargs["erp_id"], "brain_project_id": kwargs["brain_id"],
                "owner_id": kwargs["owner_id"], "complete": True, "skipped_error": 0,
                "projections": {"indexed": 1, "failed": 0, "forgotten": 0}}

    module = types.ModuleType("backend.app.services.project_folder_index")
    module.sync_folder = sync
    monkeypatch.setitem(sys.modules, "backend.app.services.project_folder_index", module)
    import app.services.memory_factory as factory

    monkeypatch.setattr(factory, "get_memory_adapter", lambda _brain=None: object())
    caplog.set_level(logging.INFO, logger="backend.app.services.project_folder_schedule")
    results = schedule.run_due(T0)
    row = next(item for item in results if item["project_id"] == project)
    assert row["status"] == "synced"
    scan_state = schedule._load_state(project)
    started = schedule._parse(scan_state["scan_started_at"])
    finished = schedule._parse(scan_state["scan_finished_at"])
    assert started <= finished
    assert started == T0  # horloge virtuelle : le début du scan est l'instant injecté
    assert finished == T0
    assert schedule._parse(row["scan_started_at"]) == started

    messages = [record.getMessage() for record in caplog.records
                if record.name == "backend.app.services.project_folder_schedule"]
    assert any(project in message for message in messages)
    assert not any(str(layout) in message for message in messages)
    assert not any(settings.storage_dir in message for message in messages)

    view = worker.report(project, T0)
    assert view["scan_started_at"] == schedule._iso(started)
    assert view["scan_finished_at"] == schedule._iso(finished)
    assert view["next_due_at"] == schedule._iso(T0 + schedule.ACTIVE_INTERVAL)


def test_idle_project_uses_three_days(make_project, layout):
    project = make_project(shared=layout, code="B200", status="paused")
    _write_scan(project, layout / "B200", [("a.txt", "Alpha", "read")])
    _refresh_once(project)
    assert worker.report(project, T0)["cadence"] == "every_3_days"


def test_normal_provider_stays_on_the_local_gateway(monkeypatch):
    from kiara_shared.agent_http import PROJECT_PROGRESS_MAX_BYTES

    monkeypatch.delenv("AGENT_TESTING", raising=False)
    monkeypatch.delenv("AGENT_TEST_FOLDER_LLM", raising=False)
    monkeypatch.setenv("AGENT_KIARA_INFERENCE_URL", "http://127.0.0.1:8080")
    monkeypatch.setenv("PB_API_KEY", "cle-de-test")
    from backend.app.services import project_autonomy

    seen = []

    def completion(gateway, messages, *, deep):
        seen.append((gateway, messages, deep))
        return "réponse locale"

    monkeypatch.setattr(project_autonomy, "_completion", completion)
    complete, model, batch_bytes, workers = worker._provider()
    assert (model, workers) == ("fred-qwen", 1)
    assert 0 < batch_bytes < PROJECT_PROGRESS_MAX_BYTES
    assert complete([{"role": "user", "content": "x"}]) == "réponse locale"
    assert seen and seen[0][0] == "http://127.0.0.1:8080" and seen[0][2] is True
    with pytest.raises(ValueError):
        complete([{"role": "user", "content": "x" * (PROJECT_PROGRESS_MAX_BYTES + 1)}])


def test_recette_provider_uses_the_local_script_with_three_workers(monkeypatch):
    from scripts import audit_project_folder as script

    monkeypatch.setenv("AGENT_TESTING", "1")
    monkeypatch.delenv("AGENT_TEST_FOLDER_LLM", raising=False)
    monkeypatch.setattr(worker, "_service_provider", lambda: ("service", "s", 1, 1))
    assert worker._provider() == ("service", "s", 1, 1)
    assert worker._recette() is False

    monkeypatch.setenv("AGENT_TEST_FOLDER_LLM", "1")
    monkeypatch.setattr(script, "_client", lambda: "client-local")
    monkeypatch.setattr(script, "_models", lambda client: {"data": [{"id": "local"}]})
    monkeypatch.setattr(script, "_model_choice", lambda payload: ("local", 4096))
    monkeypatch.setattr(script, "local_complete",
                        lambda client, model: (lambda messages: f"{client}:{model}"))
    complete, model, batch_bytes, workers = worker._provider()
    assert (model, batch_bytes, workers) == ("local", 2048, 3)
    assert complete([]) == "client-local:local"


def test_report_never_exposes_an_absolute_path(make_project, layout):
    project = make_project(shared=layout, code="A100")
    cache = _write_scan(project, layout / "A100", [("a.txt", "Alpha", "read")])
    _refresh_once(project)
    view = worker.report(project, T0)
    text = json.dumps(view, ensure_ascii=False)
    assert view["status"] == "ready"
    assert str(layout) not in text
    assert str(cache) not in text
    assert settings.storage_dir not in text


def _brain_id(project_id):
    with ERP() as db:
        return db.get(BrainLink, project_id).brain_project_id


def test_route_refuses_any_other_owner_even_without_scope(make_project, layout, monkeypatch):
    """La propriété est vérifiée, portée absente ou obsolète comprise."""
    from fastapi import HTTPException

    from backend.app.routers import project_autonomy as autonomy_router
    from backend.app.services.project_operator import Operator, operator_context

    project = make_project(shared=layout, code="A100")
    _write_scan(project, layout / "A100", [("a.txt", "Alpha", "read")])
    _refresh_once(project)

    for actor in (Operator("ownerB", "owner", None),
                  Operator("ownerB", "owner", frozenset({project}))):
        with operator_context(actor):
            with ERP() as db:
                with pytest.raises(HTTPException) as raised:
                    autonomy_router.folder_summary(project, db)
        assert raised.value.status_code == 404

    with operator_context(Operator("ownerA", "owner", None)):
        with ERP() as db:
            view = autonomy_router.folder_summary(project, db)
    assert view["status"] == "ready" and view["report"]


def test_report_rechecks_the_expected_owner(make_project, layout):
    project = make_project(shared=layout, code="A100")
    _write_scan(project, layout / "A100", [("a.txt", "Alpha", "read")])
    _refresh_once(project)
    other = worker.report(project, T0, expected_owner="ownerB")
    assert other["status"] == "unavailable" and other["report"] is None
    assert worker.report(project, T0, expected_owner="ownerA")["status"] == "ready"


def test_generation_detects_a_replacement_at_the_same_scan_date(make_project, layout,
                                                                  monkeypatch):
    project = make_project(shared=layout, code="A100")
    first = _write_scan(project, layout / "A100", [("a.txt", "Alpha", "read")])
    before = json.loads((first / "manifest.json").read_text(encoding="utf-8"))
    _write_scan(project, layout / "A100", [("b.txt", "Bêta", "read")])
    after = json.loads((first / "manifest.json").read_text(encoding="utf-8"))
    assert after["generated_at"] == before["generated_at"]
    assert worker._generation(before) != worker._generation(after)
    # Un simple remplacement à l'identique, à la même date, sans changement
    # d'empreinte, reste une nouvelle génération si l'horodatage change.
    same = dict(after)
    same["entries"] = [dict(entry, mtime_ns=2) for entry in after["entries"]]
    assert worker._generation(same) != worker._generation(after)

    model = _install(monkeypatch, Model())
    assert [row["status"] for row in worker.run_due(T0)] == ["ready"]
    assert worker.report(project, T0)["status"] == "ready"


def test_lost_or_corrupt_summary_is_rebuilt_from_the_cache(make_project, layout,
                                                           monkeypatch):
    project = make_project(shared=layout, code="A100")
    cache = _write_scan(project, layout / "A100", [("a.txt", "Alpha", "read")])
    model = _install(monkeypatch, Model())
    assert [row["status"] for row in worker.run_due(T0)] == ["ready"]
    calls = model.calls
    assert calls > 0

    (cache / "summary.json").unlink()
    view = worker.report(project, T0 + timedelta(minutes=1))
    assert view["status"] == "pending" and view["report"] is None
    assert [row["status"] for row in worker.run_due(T0 + timedelta(minutes=1))] == ["ready"]
    assert model.calls == calls  # le cache de synthèse est réutilisé
    assert worker.report(project, T0 + timedelta(minutes=1))["status"] == "ready"

    (cache / "summary.json").write_text("{corrompu", encoding="utf-8")
    assert worker.report(project, T0 + timedelta(minutes=2))["status"] == "pending"
    assert [row["status"] for row in worker.run_due(T0 + timedelta(minutes=2))] == ["ready"]
    assert model.calls == calls
    assert _published(cache)["report"]


def test_report_is_never_served_for_another_brain(make_project, layout, monkeypatch):
    project = make_project(shared=layout, code="A100")
    _write_scan(project, layout / "A100", [("a.txt", "Alpha", "read")])
    model = _install(monkeypatch, Model())
    assert [row["status"] for row in worker.run_due(T0)] == ["ready"]
    calls = model.calls

    with ERP() as db:
        db.query(BrainLink).filter_by(project_id=project).update(
            {"brain_project_id": str(uuid.uuid4())})
        db.commit()
    view = worker.report(project, T0 + timedelta(minutes=1))
    assert view["status"] == "pending" and view["report"] is None

    assert [row["status"] for row in worker.run_due(T0 + timedelta(minutes=1))] == ["ready"]
    assert model.calls == calls
    assert worker.report(project, T0 + timedelta(minutes=1))["status"] == "ready"
    assert _state(project)["brain_project_id"] == _brain_id(project)


def test_expired_retry_sets_a_consistent_due_date(make_project, layout):
    project = make_project(shared=layout, code="A100")
    _write_scan(project, layout / "A100", [("a.txt", "Alpha", "read")])
    schedule._save_state(project, "ownerA", _brain_id(project), "daily", "failed", T0)
    view = worker.report(project, T0 + timedelta(hours=1))
    assert view["next_due_at"] == schedule._iso(T0 + timedelta(hours=1))


def test_scan_dates_of_a_former_owner_are_not_exposed(make_project, layout):
    project = make_project(shared=layout, code="A100")
    _write_scan(project, layout / "A100", [("a.txt", "Alpha", "read")])
    started = T0 - timedelta(minutes=5)
    schedule._save_state(project, "ownerB", _brain_id(project), "daily", "synced",
                         started, started=started, finished=T0)
    view = worker.report(project, T0)
    assert view["scan_started_at"] is None and view["scan_finished_at"] is None
    assert view["next_due_at"] == schedule._iso(T0)


def test_start_and_stop_link_the_summary_thread(monkeypatch):
    monkeypatch.delenv("AGENT_TESTING", raising=False)
    from backend.app.services import project_autonomy

    monkeypatch.setattr(project_autonomy, "available", lambda: True)
    events = []
    monkeypatch.setattr(worker, "start_worker", lambda: events.append("start") or True)
    monkeypatch.setattr(worker, "stop_worker", lambda: events.append("stop"))
    try:
        assert schedule.start_worker() is True
        assert events == ["start"]
    finally:
        schedule.stop_worker()
    assert events == ["start", "stop"]


def test_summary_worker_is_refused_in_test_mode():
    before = worker._thread
    assert worker.start_worker() is False
    assert worker._thread is before


def _knowledge_row(path, text):
    return {"path": path, "kind": "document", "status": "read", "text": text}


def test_knowledge_text_change_without_new_scan_invalidates_and_refreshes(
        make_project, layout, monkeypatch):
    project = make_project(shared=layout, code="A100")
    cache = _write_scan(project, layout / "A100", [("a.txt", "Alpha", "read")])
    knowledge = {"rows": [_knowledge_row("mail/msg-1", "Bonjour")]}
    _install_knowledge(monkeypatch, lambda: knowledge["rows"])
    model = _install(monkeypatch, Model())

    assert [row["status"] for row in worker.run_due(T0)] == ["ready"]
    first = _published(cache)
    assert "mail/msg-1" in [item["path"] for item in first["sources"]]

    # Aucun nouveau scan : seul le texte complémentaire change. Le rapport en
    # cours n'est plus servi et la synthèse redevient due.
    knowledge["rows"] = [_knowledge_row("mail/msg-1", "Bonjour corrigé")]
    view = worker.report(project, T0 + timedelta(minutes=1))
    assert view["status"] == "pending" and view["report"] is None

    calls = model.calls
    results = worker.run_due(T0 + timedelta(minutes=1))
    assert [row["status"] for row in results] == ["ready"]
    assert model.calls > calls
    published = _published(cache)
    assert published["fingerprint"] != first["fingerprint"]
    assert "mail/msg-1" in [item["path"] for item in published["sources"]]
    assert worker.report(project, T0 + timedelta(minutes=1))["status"] == "ready"
    assert worker.run_due(T0 + timedelta(minutes=2)) == []


def test_revoked_knowledge_rights_hide_the_report(make_project, layout, monkeypatch):
    project = make_project(shared=layout, code="A100")
    cache = _write_scan(project, layout / "A100", [("a.txt", "Alpha", "read")])
    knowledge = {"rows": [_knowledge_row("mail/msg-1", "Bonjour")]}
    module = _install_knowledge(monkeypatch, lambda: knowledge["rows"])
    _install(monkeypatch, Model())
    assert [row["status"] for row in worker.run_due(T0)] == ["ready"]
    assert "mail/msg-1" in [item["path"] for item in _published(cache)["sources"]]

    # Retrait du droit : le module ne rend plus la source, sans nouveau scan.
    knowledge["rows"] = []
    view = worker.report(project, T0 + timedelta(minutes=1))
    assert view["status"] == "pending" and view["report"] is None
    assert [row["status"] for row in worker.run_due(T0 + timedelta(minutes=1))] == ["ready"]
    assert [item["path"] for item in _published(cache)["sources"]] == ["a.txt"]

    # Retrait complet : la lecture lève, aucun rapport n'est exposé.
    def refused(*_args, **_kwargs):
        raise PermissionError("droits révoqués")

    module.rows = refused
    view = worker.report(project, T0 + timedelta(minutes=2))
    assert view["status"] == "unavailable" and view["report"] is None
    results = worker.run_due(T0 + timedelta(minutes=2))
    assert [(row["status"], row["reason"]) for row in results] == [
        ("skipped", "connaissances_indisponibles")]
    assert _published(cache)["status"] == "stale"


def test_failed_knowledge_refresh_resumes_without_rescan(make_project, layout, monkeypatch):
    project = make_project(shared=layout, code="A100")
    cache = _write_scan(project, layout / "A100", [("a.txt", "Alpha", "read")])
    knowledge = {"rows": [_knowledge_row("mail/msg-1", "Bonjour")]}
    _install_knowledge(monkeypatch, lambda: knowledge["rows"])
    _install(monkeypatch, Model())
    assert [row["status"] for row in worker.run_due(T0)] == ["ready"]

    knowledge["rows"] = [_knowledge_row("mail/msg-1", "Bonjour corrigé")]
    _install(monkeypatch, Model(fail=True))
    results = worker.run_due(T0 + timedelta(minutes=1))
    assert [(row["status"], row["reason"]) for row in results] == [
        ("failed", "RuntimeError")]
    assert worker.report(project, T0 + timedelta(minutes=1))["report"] is None

    _install(monkeypatch, Model())
    results = worker.run_due(T0 + timedelta(minutes=1) + schedule.RETRY_DELAY)
    assert [row["status"] for row in results] == ["ready"]
    assert worker.report(project, T0 + timedelta(minutes=1) + schedule.RETRY_DELAY)[
        "status"] == "ready"


def test_knowledge_is_cached_and_reused_across_refreshes(make_project, layout, monkeypatch):
    project = make_project(shared=layout, code="A100")
    _write_scan(project, layout / "A100", [("a.txt", "Alpha", "read")])
    knowledge = {"rows": [_knowledge_row("mail/msg-1", "Bonjour")]}
    _install_knowledge(monkeypatch, lambda: knowledge["rows"])
    model = _install(monkeypatch, Model())
    first = worker.run_due(T0)
    assert [row["status"] for row in first] == ["ready"]
    # Le scan et le complément sont deux lots distincts dès le premier passage.
    assert first[0]["summary"]["groups"] == 2
    calls = model.calls

    # Même scan et mêmes connaissances : rien n'est rappelé.
    assert worker.run_due(T0 + timedelta(hours=1)) == []
    assert model.calls == calls

    # Un scan nouveau ne rappelle que la finale : le texte complémentaire
    # inchangé reste servi par le cache de son groupe.
    _write_scan(project, layout / "A100", [("a.txt", "Alpha", "read"),
                                           ("b.txt", "Bêta", "read")],
                generation="2026-01-06T08:00:00+00:00")
    results = worker.run_due(T0 + timedelta(days=1))
    assert [row["status"] for row in results] == ["ready"]
    assert model.calls - calls == 2  # le nouveau lot du scan et la finale
    assert results[0]["summary"]["groups"] == 3
    assert results[0]["summary"]["reused"] == 2  # les deux groupes intacts


def _set_status(project_id, status):
    with ERP() as db:
        db.query(Project).filter_by(id=project_id).update({"status": status})
        db.commit()


def test_archived_project_is_never_summarised_even_with_a_due_retry(
        make_project, layout, monkeypatch):
    """Une affaire archivée n'est ni synthétisée, ni reprise, ni même lue."""
    project = make_project(shared=layout, code="A100", status="archived")
    _write_scan(project, layout / "A100", [("a.txt", "Alpha", "read")])
    worker._save_state(project, "ownerA", _brain_id(project), "generation",
                       "failed", T0)
    model = _install(monkeypatch, Model())

    assert worker.run_due(T0 + schedule.RETRY_DELAY + timedelta(hours=1)) == []
    assert model.calls == 0
    assert _state(project)["status"] == "failed"  # état inchangé, aucune reprise


def test_archived_stale_candidate_is_rechecked_without_blocking_others(
        make_project, layout, monkeypatch):
    """Un candidat listé avant l'archivage est recontrôlé sous verrou."""
    archived = make_project(shared=layout, code="A100", status="archived")
    other = make_project(shared=layout, code="B200", status="active")
    _write_scan(archived, layout / "A100", [("a.txt", "Alpha", "read")])
    _write_scan(other, layout / "B200", [("b.txt", "Bêta", "read")])
    model = _install(monkeypatch, Model())
    monkeypatch.setattr(schedule, "_candidates",
                        lambda: [(archived, "ownerA"), (other, "ownerA")])

    results = worker.run_due(T0)
    assert [(row["project_id"], row["status"]) for row in results] == [(other, "ready")]
    assert _state(archived) is None
    assert worker.report(archived, T0)["report"] is None
    assert worker.report(other, T0)["status"] == "ready"
    assert model.calls > 0


def test_archiving_during_synthesis_stops_before_the_next_model_call(
        make_project, layout, monkeypatch):
    """L'archivage interrompt la synthèse sans publication ni reprise."""
    changing = make_project(shared=layout, code="A100", status="active")
    other = make_project(shared=layout, code="B200", status="active")
    changing_cache = _write_scan(changing, layout / "A100",
                                 [("a.txt", "Marqueur-A", "read")])
    _write_scan(other, layout / "B200", [("b.txt", "Marqueur-B", "read")])
    archived_once = {"done": False}

    class Archiving(Model):
        def __call__(self, messages):
            body = json.dumps(messages, ensure_ascii=False)
            if "Marqueur-A" in body and not archived_once["done"]:
                archived_once["done"] = True
                _set_status(changing, "archived")
            return super().__call__(messages)

    _install(monkeypatch, Archiving())
    results = worker.run_due(T0)
    statuses = {row["project_id"]: row["status"] for row in results}
    assert statuses == {changing: "skipped", other: "ready"}
    assert _state(changing) is None
    assert worker._published(changing_cache) is None
    assert worker.report(changing, T0)["report"] is None
    assert worker.report(other, T0)["status"] == "ready"


def test_reactivated_project_is_summarised_again(make_project, layout, monkeypatch):
    """Une réactivation rend l'affaire de nouveau synthétisable."""
    project = make_project(shared=layout, code="A100", status="archived")
    _write_scan(project, layout / "A100", [("a.txt", "Alpha", "read")])
    model = _install(monkeypatch, Model())
    assert worker.run_due(T0) == []
    assert model.calls == 0

    _set_status(project, "active")
    results = worker.run_due(T0)
    assert [(row["project_id"], row["status"]) for row in results] == [(project, "ready")]
    assert worker.report(project, T0)["status"] == "ready"


def test_archived_report_has_no_due_date_or_retry_but_stays_readable(
        make_project, layout, monkeypatch):
    """La vue d'une affaire archivée reste une lecture manuelle autorisée."""
    project = make_project(shared=layout, code="A100", status="active")
    _write_scan(project, layout / "A100", [("a.txt", "Alpha", "read")])
    _refresh_once(project)
    active_view = worker.report(project, T0)
    assert active_view["cadence"] == "daily" and active_view["next_due_at"]

    _set_status(project, "archived")
    view = worker.report(project, T0 + timedelta(hours=1))
    assert view["status"] == "ready" and view["report"]
    assert view["cadence"] is None
    assert view["next_due_at"] is None
    assert view["retry_at"] is None

    # Un ancien état d'échec ne réintroduit ni échéance ni reprise.
    generation = worker._generation(worker._complete_manifest(
        _cache(project, "ownerA")))
    worker._save_state(project, "ownerA", _brain_id(project), generation,
                       "failed", T0)
    failed = worker.report(project, T0 + timedelta(hours=1))
    assert failed["status"] == "failed"
    assert failed["next_due_at"] is None and failed["retry_at"] is None
