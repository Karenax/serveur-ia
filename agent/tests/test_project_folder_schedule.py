"""Tests synthétiques du planificateur des dossiers de projet (aucune donnée réelle)."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time
import types
import uuid
from datetime import timedelta

import pytest
from fastapi import HTTPException

from app.config import settings
from backend.app.db import SessionLocal as ERP
from backend.app.models import BrainLink, NetworkLink, Project, ProjectOwnership
from backend.app.services import project_folder_schedule as schedule
from backend.app.services.project_operator import current_operator

T0 = schedule._parse("2026-01-05T08:00:00Z")


@pytest.fixture(autouse=True)
def layout(tmp_path, monkeypatch):
    shared = tmp_path / "partage"
    shared.mkdir()
    monkeypatch.setenv("AGENT_DOCUMENT_ROOTS", json.dumps([str(shared)]))
    monkeypatch.setenv("AGENT_DOCUMENT_PROJECT_ROOT", '""')
    monkeypatch.delenv("AGENT_PROJECT_FILES_ON_CLIENT", raising=False)
    monkeypatch.delenv("AGENT_FOLDER_SCAN_ROOTS", raising=False)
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


@pytest.fixture
def sync_module(monkeypatch):
    calls = []

    def install(handler):
        module = types.ModuleType("backend.app.services.project_folder_index")
        module.sync_folder = handler
        monkeypatch.setitem(sys.modules, "backend.app.services.project_folder_index", module)
        return calls

    return install, calls


def _state(project_id):
    path = Path(settings.storage_dir) / "project-folder-schedule" / "affaires" / f"{project_id}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _report(**kwargs):
    """Rapport complet équivalent à celui de ``sync_folder``."""
    return {"erp_project_id": kwargs["erp_id"], "brain_project_id": kwargs["brain_id"],
            "owner_id": kwargs["owner_id"], "complete": True, "skipped_error": 0,
            "projections": {"indexed": 1, "failed": 0, "forgotten": 0}}


def test_first_tick_immediate_then_daily_for_active_and_every_three_days(sync_module, make_project, layout):
    install, calls = sync_module
    operators = []

    def handler(**kwargs):
        calls.append(kwargs)
        operators.append(current_operator())
        kwargs["validate"]()
        assert isinstance(kwargs["root"], Path)
        assert kwargs["root"].is_dir()
        return _report(**kwargs)

    install(handler)
    active = make_project(shared=layout, code="A100", status="active", owner="ownerA")
    idle = make_project(shared=layout, code="B200", status="paused", owner="ownerA")

    first = schedule.run_due(T0)
    assert {row["project_id"] for row in first} == {active, idle}
    assert {row["status"] for row in first} == {"synced"}
    assert {row["cadence"] for row in first} == {"daily", "every_3_days"}
    assert len(calls) == 2
    assert {op.id for op in operators} == {"ownerA"}
    assert all(op.role == "owner" for op in operators)
    assert {op.project_ids for op in operators} == {frozenset({active}), frozenset({idle})}

    caches = {call["erp_id"]: call["cache"] for call in calls}
    assert caches[active] != caches[idle]
    assert caches[active] == Path(settings.storage_dir) / "project-folder-schedule" / "cache" / "ownerA" / active
    assert calls[0]["brain_factory"] is not None and callable(calls[0]["brain_factory"])
    assert calls[0]["memory"] is not None

    assert schedule.run_due(T0 + timedelta(hours=6)) == []
    assert len(calls) == 2

    day = schedule.run_due(T0 + schedule.ACTIVE_INTERVAL + timedelta(minutes=1))
    assert [row["project_id"] for row in day] == [active]
    assert len(calls) == 3

    later = schedule.run_due(T0 + schedule.IDLE_INTERVAL + timedelta(minutes=1))
    assert {row["project_id"] for row in later} == {active, idle}
    assert all(call["cache"] == caches[call["erp_id"]] for call in calls)
    assert _state(active)["last_success"] is not None
    assert _state(idle)["last_success"] is not None


def test_common_root_and_client_only_root_are_refused(sync_module, make_project, layout, monkeypatch):
    install, calls = sync_module
    install(lambda **kwargs: calls.append(kwargs))
    common = make_project(shared=layout, folder=layout, code="ARACINE")
    assert [row["status"] for row in schedule.run_due(T0)] == ["skipped"]
    assert calls == []
    assert _state(common)["reason"] == "racine_non_autorisee"

    clients = layout / "clients"
    clients.mkdir()
    monkeypatch.setenv("AGENT_DOCUMENT_ROOTS", "[]")
    monkeypatch.setenv("AGENT_DOCUMENT_PROJECT_ROOT", json.dumps(str(clients)))
    private = make_project(shared=layout, folder=clients / "affaire", code="CLIENT")
    results = schedule.run_due(T0)
    assert [row["status"] for row in results if row["project_id"] == private] == ["skipped"]
    assert _state(private)["reason"] == "racine_serveur_absente"
    assert calls == []


def test_dedicated_project_root_is_accepted(sync_module, make_project, layout, monkeypatch):
    install, calls = sync_module
    install(lambda **kwargs: calls.append(kwargs))
    dedicated = layout / "A100"
    dedicated.mkdir()
    monkeypatch.setenv("AGENT_DOCUMENT_ROOTS", json.dumps([str(dedicated)]))
    project = make_project(shared=layout, folder=dedicated, code="A100")
    results = schedule.run_due(T0)
    assert [row["status"] for row in results if row["project_id"] == project] == ["synced"]
    assert calls[0]["root"] == dedicated.resolve()
    assert calls[0]["cache"].is_dir()


def test_link_shared_between_accounts_is_refused(sync_module, make_project, layout):
    install, calls = sync_module
    install(lambda **kwargs: calls.append(kwargs))
    folder = layout / "A100"
    folder.mkdir()
    first = make_project(shared=layout, folder=folder, code="A100", owner="ownerA")
    second = make_project(shared=layout, folder=folder, code="A101", owner="ownerB")
    results = schedule.run_due(T0)
    assert {row["project_id"] for row in results} == {first, second}
    assert {row["status"] for row in results} == {"skipped"}
    assert {row["reason"] for row in results} == {"lien_partage_entre_comptes"}
    assert calls == []


def test_missing_or_shared_brain_mapping_is_refused(sync_module, make_project, layout):
    install, calls = sync_module
    install(lambda **kwargs: calls.append(kwargs))
    shared_brain = str(uuid.uuid4())
    first = make_project(shared=layout, code="A100", owner="ownerA", brain_id=shared_brain)
    second = make_project(shared=layout, code="B200", owner="ownerB", brain_id=shared_brain)
    results = schedule.run_due(T0)
    assert {row["project_id"] for row in results} == {first, second}
    assert {row["status"] for row in results} == {"skipped"}
    assert {row["reason"] for row in results} == {"mapping_brain_partage"}
    assert calls == []

    orphan = make_project(shared=layout, code="C300", owner="ownerA", ownership=False)
    assert orphan not in {row["project_id"] for row in schedule.run_due(T0 + timedelta(minutes=30))}


def test_validate_rejects_changed_link_owner_mapping_and_removed_root(sync_module, make_project, layout):
    install, calls = sync_module
    captured = {}

    def handler(**kwargs):
        captured.update(kwargs)
        kwargs["validate"]()
        calls.append(kwargs)

    install(handler)
    folder = layout / "A100"
    folder.mkdir()
    project = make_project(shared=layout, folder=folder, code="A100")
    assert [row["status"] for row in schedule.run_due(T0)] == ["synced"]
    validate = captured["validate"]

    other = layout / "B200"
    other.mkdir()
    with ERP() as db:
        db.query(NetworkLink).filter_by(project_id=project).update({"chemin": str(other)})
        db.commit()
    with pytest.raises(RuntimeError):
        validate()

    with ERP() as db:
        db.query(NetworkLink).filter_by(project_id=project).update({"chemin": str(folder)})
        db.query(ProjectOwnership).filter_by(project_id=project).update({"owner_id": "ownerB"})
        db.commit()
    with pytest.raises(RuntimeError):
        validate()

    with ERP() as db:
        db.query(ProjectOwnership).filter_by(project_id=project).update({"owner_id": "ownerA"})
        db.query(BrainLink).filter_by(project_id=project).update({"brain_project_id": str(uuid.uuid4())})
        db.commit()
    with pytest.raises(RuntimeError):
        validate()

    with ERP() as db:
        db.query(BrainLink).filter_by(project_id=project).update(
            {"brain_project_id": captured["brain_id"]})
        db.commit()
    shutil.rmtree(folder)
    with pytest.raises(Exception):
        validate()


def test_sync_failure_is_resumed_without_losing_last_success(sync_module, make_project, layout):
    install, calls = sync_module
    attempts = []

    def handler(**kwargs):
        attempts.append(kwargs["erp_id"])
        if len(attempts) == 1:
            raise ValueError("source indisponible")

    install(handler)
    project = make_project(shared=layout, code="A100", status="active")
    failed = schedule.run_due(T0)
    assert [(row["project_id"], row["status"], row["reason"]) for row in failed] == [
        (project, "failed", "ValueError")]
    assert _state(project)["failures"] == 1
    assert _state(project)["last_success"] is None
    assert (schedule._parse(_state(project)["retry_after"]) - T0) == schedule.RETRY_DELAY

    assert schedule.run_due(T0 + timedelta(minutes=1)) == []
    assert len(attempts) == 1

    resumed = schedule.run_due(T0 + schedule.RETRY_DELAY + timedelta(seconds=1))
    assert [row["status"] for row in resumed] == ["synced"]
    assert _state(project)["failures"] == 0
    assert _state(project)["retry_after"] is None
    assert schedule.run_due(T0 + schedule.RETRY_DELAY + timedelta(hours=2)) == []


def test_real_clock_is_read_per_project_after_its_lock(sync_module, make_project, layout,
                                                       monkeypatch):
    """Sans horloge injectée, un gros scan ne fige pas l'heure des affaires suivantes."""
    install, calls = sync_module
    clock = {"value": T0}
    monkeypatch.setattr(schedule, "_real_now", lambda: clock["value"])

    def handler(**kwargs):
        calls.append(kwargs)
        clock["value"] += timedelta(hours=2)  # simule une analyse de deux heures
        return _report(**kwargs)

    install(handler)
    first = make_project(shared=layout, code="A100", owner="ownerA")
    second = make_project(shared=layout, code="B200", owner="ownerA")

    results = schedule.run_due()
    assert {row["status"] for row in results} == {"synced"}
    assert {schedule._parse(_state(project)["last_success"]) for project in (first, second)} == {
        T0, T0 + timedelta(hours=2)}
    early = first if schedule._parse(_state(first)["last_success"]) == T0 else second
    install(lambda **kwargs: _report(**kwargs))
    # La cadence repart du début du scan réussi, pas de sa fin.
    clock["value"] = T0 + schedule.ACTIVE_INTERVAL - timedelta(minutes=1)
    assert schedule.run_due() == []
    clock["value"] = T0 + schedule.ACTIVE_INTERVAL
    assert [row["project_id"] for row in schedule.run_due()] == [early]


def test_real_failure_retry_waits_from_the_actual_failure(sync_module, make_project, layout,
                                                          monkeypatch):
    """Une reprise réelle patiente 15 minutes depuis l'échec, pas depuis le début."""
    install, calls = sync_module
    clock = {"value": T0}
    monkeypatch.setattr(schedule, "_real_now", lambda: clock["value"])

    def failing(**kwargs):
        calls.append(kwargs)
        clock["value"] += timedelta(hours=3)
        raise RuntimeError("panne réelle")

    install(failing)
    project = make_project(shared=layout, code="A100", status="active")
    assert [row["status"] for row in schedule.run_due()] == ["failed"]

    state = _state(project)
    assert schedule._parse(state["scan_started_at"]) == T0
    assert schedule._parse(state["scan_finished_at"]) == T0 + timedelta(hours=3)
    assert schedule._parse(state["retry_after"]) == (
        T0 + timedelta(hours=3) + schedule.RETRY_DELAY)

    clock["value"] = T0 + timedelta(hours=3) + timedelta(minutes=14)
    assert schedule.run_due() == []
    assert len(calls) == 1

    install(lambda **kwargs: _report(**kwargs))
    clock["value"] = T0 + timedelta(hours=3) + schedule.RETRY_DELAY
    assert [row["status"] for row in schedule.run_due()] == ["synced"]
    assert _state(project)["failures"] == 0


def test_missing_sync_module_is_reported_as_failure(make_project, layout, monkeypatch):
    def missing():
        # Deleting the cached module would only re-import it from disk, so the
        # deferred import itself fails here, exactly as when it is unavailable.
        raise ImportError("project_folder_index indisponible",
                          name="backend.app.services.project_folder_index")

    monkeypatch.setattr(schedule, "_sync_folder", missing)
    project = make_project(shared=layout, code="A100")
    results = schedule.run_due(T0)
    assert [row["project_id"] for row in results] == [project]
    assert results[0]["status"] == "failed"
    assert results[0]["reason"] in {"ImportError", "ModuleNotFoundError"}


def test_affair_lock_excludes_concurrent_run(sync_module, make_project, layout):
    install, calls = sync_module
    install(lambda **kwargs: calls.append(kwargs))
    project = make_project(shared=layout, code="A100")
    with schedule._affair_lock(project):
        assert schedule.run_due(T0) == []
        assert calls == []
    results = schedule.run_due(T0)
    assert [row["status"] for row in results] == ["synced"]
    assert len(calls) == 1


def test_affair_lock_is_interprocess(sync_module, make_project, layout, tmp_path):
    install, calls = sync_module
    install(lambda **kwargs: calls.append(kwargs))
    project = make_project(shared=layout, code="A100")
    storage = Path(settings.storage_dir)
    sentinel = tmp_path / "locked"
    release = tmp_path / "release"
    agent_dir = Path(schedule.__file__).resolve().parents[3]
    code = (
        "import pathlib, sys, time\n"
        f"sys.path.insert(0, {str(agent_dir)!r})\n"
        "from backend.app.services import project_folder_schedule as schedule\n"
        f"with schedule._affair_lock({project!r}):\n"
        f"    pathlib.Path({str(sentinel)!r}).write_text('locked', encoding='utf-8')\n"
        f"    stop = pathlib.Path({str(release)!r})\n"
        "    deadline = time.monotonic() + 30\n"
        "    while not stop.exists() and time.monotonic() < deadline:\n"
        "        time.sleep(0.02)\n"
    )
    environment = {**os.environ, "PB_STORAGE_DIR": str(storage)}
    child = subprocess.Popen([sys.executable, "-c", code], env=environment)
    try:
        deadline = time.monotonic() + 30
        while not sentinel.exists() and time.monotonic() < deadline and child.poll() is None:
            time.sleep(0.02)
        assert sentinel.exists(), "le processus enfant n'a pas pris le verrou"
        assert schedule.run_due(T0) == []
        assert calls == []
    finally:
        release.write_text("stop", encoding="utf-8")
        child.wait(timeout=30)
    assert child.returncode == 0
    assert [row["status"] for row in schedule.run_due(T0)] == ["synced"]
    assert len(calls) == 1


def test_worker_thread_runs_immediately_without_blocking(sync_module, make_project, layout, monkeypatch):
    install, calls = sync_module
    entered = threading.Event()
    unblock = threading.Event()

    def handler(**kwargs):
        calls.append(kwargs)
        entered.set()
        unblock.wait(10)

    install(handler)
    make_project(shared=layout, code="A100")
    monkeypatch.delenv("AGENT_TESTING", raising=False)
    import app.services.memory_factory as factory

    monkeypatch.setattr(factory, "get_memory_adapter", lambda _brain=None: object())
    started = time.monotonic()
    assert schedule.start_worker() is True
    assert time.monotonic() - started < 5
    assert entered.wait(10)
    unblock.set()
    try:
        assert schedule.start_worker() is False
    finally:
        schedule.stop_worker()
    assert calls


def test_worker_is_refused_in_test_mode(sync_module, make_project, layout):
    make_project(shared=layout, code="A100")
    before = schedule._thread
    assert schedule.start_worker() is False
    assert schedule._thread is before


@pytest.mark.parametrize("blocked", [
    {"AGENT_START_WORKERS": "0"},
    {"AGENT_PROJECT_AUTONOMY_ENABLED": "0"},
    {"AGENT_WORKER_GROUPS": json.dumps(["documents"])},
])
def test_worker_requires_the_project_autonomy_to_be_available(
        blocked, sync_module, make_project, layout, monkeypatch):
    install, calls = sync_module
    install(lambda **kwargs: calls.append(kwargs))
    make_project(shared=layout, code="A100")
    monkeypatch.delenv("AGENT_TESTING", raising=False)
    for variable in ("AGENT_START_WORKERS", "AGENT_PROJECT_AUTONOMY_ENABLED", "AGENT_WORKER_GROUPS"):
        monkeypatch.delenv(variable, raising=False)
    for variable, value in blocked.items():
        monkeypatch.setenv(variable, value)
    before = schedule._thread
    try:
        assert schedule.start_worker() is False
        assert schedule._thread is before
    finally:
        schedule.stop_worker()
    assert calls == []


def test_worker_starts_with_the_knowledge_group_only(
        sync_module, make_project, layout, monkeypatch):
    install, calls = sync_module
    entered = threading.Event()
    unblock = threading.Event()

    def handler(**kwargs):
        calls.append(kwargs)
        entered.set()
        unblock.wait(10)

    install(handler)
    make_project(shared=layout, code="A100")
    monkeypatch.delenv("AGENT_TESTING", raising=False)
    monkeypatch.delenv("AGENT_START_WORKERS", raising=False)
    monkeypatch.delenv("AGENT_PROJECT_AUTONOMY_ENABLED", raising=False)
    monkeypatch.setenv("AGENT_WORKER_GROUPS", json.dumps(["knowledge"]))
    import app.services.memory_factory as factory

    monkeypatch.setattr(factory, "get_memory_adapter", lambda _brain=None: object())
    try:
        assert schedule.start_worker() is True
        assert entered.wait(10)
    finally:
        unblock.set()
        schedule.stop_worker()
    assert calls


def test_stopping_during_an_affair_does_not_start_the_next_one(
        sync_module, make_project, layout):
    install, calls = sync_module

    def handler(**kwargs):
        calls.append(kwargs["erp_id"])
        schedule.stop_worker()

    install(handler)
    first = make_project(shared=layout, code="A100")
    second = make_project(shared=layout, code="B200")
    schedule._stop.clear()
    try:
        results = schedule.run_due(T0, stop=schedule._stop)
    finally:
        schedule._stop.clear()
    assert len(calls) == 1
    assert [row["project_id"] for row in results] == calls
    untouched = ({first, second} - set(calls)).pop()
    assert _state(untouched) is None


def _junction(link, target):
    """Créer une jonction Windows, ou ignorer le test si elle est indisponible."""
    if os.name != "nt":
        pytest.skip("jonction Windows uniquement")
    created = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)],
                             capture_output=True)
    if created.returncode != 0:
        pytest.skip("jonction indisponible")
    return link


@pytest.mark.parametrize("target", ["private", "base", "parent"])
def test_client_scan_policy_refuses_a_junction_into_the_protected_root(
        target, layout, monkeypatch):
    container = layout / "conteneur"
    clients = container / "clients"
    private = clients / "A100"
    private.mkdir(parents=True)
    redirected = {"private": private, "base": clients, "parent": container}[target]
    alias = layout / "alias-client"
    _junction(alias, redirected)
    try:
        _client_scan(monkeypatch, [str(alias)], base=clients)
        with pytest.raises(HTTPException) as refused:
            schedule._client_scan_policy()
        assert refused.value.status_code == 409
    finally:
        os.rmdir(alias)


def test_client_scan_policy_keeps_a_junction_outside_the_protected_root(
        layout, monkeypatch):
    folder = layout / "A100"
    folder.mkdir()
    alias = layout / "alias-affaire"
    _junction(alias, folder)
    try:
        _client_scan(monkeypatch, [str(alias)], base=layout / "clients")
        policy = schedule._client_scan_policy()
        assert policy is not None
        assert policy.roots == (str(alias),)
    finally:
        os.rmdir(alias)


def test_explicit_scan_roots_refuse_a_junction_into_the_protected_client_root(
        sync_module, make_project, layout, monkeypatch):
    install, calls = sync_module
    install(lambda **kwargs: calls.append(kwargs))
    clients = layout / "clients"
    private = clients / "A100"
    private.mkdir(parents=True)
    alias = layout / "alias-client"
    _junction(alias, private)
    try:
        _client_scan(monkeypatch, [str(alias)], base=clients)
        project = make_project(shared=layout, folder=private, code="A100")
        results = schedule.run_due(T0)
        assert _status(results, project) == ["skipped"]
        assert _state(project)["reason"] == "politique_indisponible"
        assert calls == []
    finally:
        os.rmdir(alias)


def _project(code, title=None, identifier="projet"):
    return types.SimpleNamespace(id=identifier, code=code, title=title or "Affaire " + code)


def test_dedicated_accepts_code_identifier_and_standard_names_only():
    project = _project("A100")
    link = types.SimpleNamespace(libelle="Dossier d'affaire")

    assert schedule._dedicated(Path("A100"), project, link)
    assert schedule._dedicated(Path("projet"), project, link)
    assert schedule._dedicated(Path("A100 - Affaire A100"), project, link)
    assert schedule._dedicated(Path("A100 - Dossier d'affaire"), project, link)
    assert schedule._dedicated(Path("a100 - affaire a100"), project, link)

    assert not schedule._dedicated(Path("A1000"), project, link)
    assert not schedule._dedicated(Path("A1000 - Affaire A100"), project, link)
    assert not schedule._dedicated(Path("A100 - Autre libellé"), project, link)
    assert not schedule._dedicated(Path("A100 - Dossier d'affaire bis"), project, link)
    assert not schedule._dedicated(Path("Dossier A100"), project, link)
    assert not schedule._dedicated(Path(""), project, link)
    assert not schedule._dedicated(Path("A100"), _project(""), link)


def test_standard_folder_named_code_and_label_is_accepted(sync_module, make_project, layout, monkeypatch):
    install, calls = sync_module
    install(lambda **kwargs: calls.append(kwargs) or _report(**kwargs))
    folder = layout / "A100 - Affaire A100"
    folder.mkdir()
    monkeypatch.setenv("AGENT_DOCUMENT_ROOTS", json.dumps([str(folder)]))
    project = make_project(shared=layout, folder=folder, code="A100")
    results = schedule.run_due(T0)
    assert [row["status"] for row in results if row["project_id"] == project] == ["synced"]
    assert calls[0]["root"] == folder.resolve()


@pytest.mark.parametrize("name", ["A1000", "A1000 - Affaire A100", "A100 - Affaire A101",
                                  "A100 - Affaire A100 bis"])
def test_code_prefix_looking_folder_is_refused(sync_module, make_project, layout, monkeypatch, name):
    install, calls = sync_module
    install(lambda **kwargs: calls.append(kwargs))
    folder = layout / name
    folder.mkdir()
    monkeypatch.setenv("AGENT_DOCUMENT_ROOTS", json.dumps([str(folder)]))
    project = make_project(shared=layout, folder=folder, code="A100")
    results = schedule.run_due(T0)
    assert [row["status"] for row in results if row["project_id"] == project] == ["skipped"]
    assert _state(project)["reason"] == "racine_non_autorisee"
    assert calls == []


def test_skip_from_authorized_location_is_not_hidden_by_runtime_error(
        make_project, layout, monkeypatch):
    project = make_project(shared=layout, code="A100")

    def refuse(*args, **kwargs):
        raise schedule.Skip("racine_non_autorisee")

    monkeypatch.setattr(schedule, "_authorized_location", refuse)
    results = schedule.run_due(T0)
    assert [row["reason"] for row in results if row["project_id"] == project] == [
        "racine_non_autorisee"]
    assert _state(project)["reason"] == "racine_non_autorisee"


def test_ambiguous_affair_link_is_reported_as_skip(sync_module, make_project, layout):
    install, calls = sync_module
    install(lambda **kwargs: calls.append(kwargs))
    project = make_project(shared=layout, code="A100")
    with ERP() as db:
        db.add(NetworkLink(project_id=project, code="affaire", libelle="Dossier bis",
                           chemin=str(layout / "A100")))
        db.commit()
    results = schedule.run_due(T0)
    assert [row["status"] for row in results if row["project_id"] == project] == ["skipped"]
    assert _state(project)["reason"] == "lien_affaire_ambigu"
    assert calls == []


def test_overlapping_parent_and_child_folders_are_refused(sync_module, make_project, layout):
    install, calls = sync_module
    install(lambda **kwargs: calls.append(kwargs))
    parent = layout / "A100"
    parent.mkdir()
    child = parent / "sous-dossier"
    child.mkdir()
    first = make_project(shared=layout, folder=parent, code="A100")
    second = make_project(shared=layout, folder=child, code="B200")
    results = schedule.run_due(T0)
    assert {row["project_id"] for row in results} == {first, second}
    assert {row["status"] for row in results} == {"skipped"}
    assert {row["reason"] for row in results} == {"lien_chevauchant_entre_projets"}
    assert calls == []


def test_overlapping_through_drive_mapping_is_refused(
        sync_module, make_project, layout, monkeypatch):
    install, calls = sync_module
    install(lambda **kwargs: calls.append(kwargs))
    folder = layout / "A100"
    folder.mkdir()
    monkeypatch.setenv("AGENT_DOCUMENT_DRIVE_MAPPINGS", json.dumps({"Z:": str(layout)}))
    first = make_project(shared=layout, folder=folder, code="A100", owner="ownerA")
    second = make_project(shared=layout, folder="Z:\\A100\\sous-dossier", code="B200",
                          owner="ownerB")
    (folder / "sous-dossier").mkdir()
    results = schedule.run_due(T0)
    assert {row["project_id"] for row in results} == {first, second}
    assert {row["reason"] for row in results} == {"lien_chevauchant_entre_projets"}
    assert calls == []


def test_junction_alias_overlapping_folder_is_refused(sync_module, make_project, layout):
    if os.name != "nt":
        pytest.skip("jonction Windows uniquement")
    install, calls = sync_module
    install(lambda **kwargs: calls.append(kwargs))
    target = layout / "A100"
    target.mkdir()
    alias = layout / "alias"
    created = subprocess.run(["cmd", "/c", "mklink", "/J", str(alias), str(target)],
                             capture_output=True)
    if created.returncode != 0:
        pytest.skip("jonction indisponible")
    try:
        first = make_project(shared=layout, folder=target, code="A100", owner="ownerA")
        second = make_project(shared=layout, folder=alias, code="A101", owner="ownerB")
        results = schedule.run_due(T0)
        assert {row["project_id"] for row in results} == {first, second}
        assert {row["reason"] for row in results} == {"lien_chevauchant_entre_projets"}
        assert calls == []
    finally:
        os.rmdir(alias)


@pytest.mark.parametrize("overrides,reason", [
    ({"complete": False}, "lecture_incomplete"),
    ({"skipped_error": 2}, "fichiers_en_echec"),
    ({"projections": {"indexed": 1, "failed": 3, "forgotten": 0}}, "projections_en_echec"),
])
def test_incomplete_sync_report_fails_without_recording_success(
        sync_module, make_project, layout, overrides, reason):
    install, calls = sync_module
    attempts = []

    def handler(**kwargs):
        attempts.append(kwargs["erp_id"])
        report = _report(**kwargs)
        if len(attempts) == 1:
            report.update(overrides)
        return report

    install(handler)
    project = make_project(shared=layout, code="A100", status="active")
    results = schedule.run_due(T0)
    row = next(item for item in results if item["project_id"] == project)
    assert (row["status"], row["reason"]) == ("failed", reason)
    assert isinstance(row["sync"], dict) and row["sync"]["erp_project_id"] == project

    state = _state(project)
    assert state["last_success"] is None
    assert state["failures"] == 1
    assert state["reason"] == reason
    assert schedule._parse(state["retry_after"]) == T0 + schedule.RETRY_DELAY

    assert schedule.run_due(T0 + timedelta(minutes=1)) == []
    assert len(attempts) == 1

    resumed = schedule.run_due(T0 + schedule.RETRY_DELAY)
    assert [item["status"] for item in resumed if item["project_id"] == project] == ["synced"]
    assert _state(project)["failures"] == 0
    assert _state(project)["last_success"] is not None


def test_sync_report_with_another_mapping_fails(sync_module, make_project, layout):
    install, calls = sync_module

    def handler(**kwargs):
        report = _report(**kwargs)
        report["brain_project_id"] = str(uuid.uuid4())
        return report

    install(handler)
    project = make_project(shared=layout, code="A100")
    results = schedule.run_due(T0)
    row = next(item for item in results if item["project_id"] == project)
    assert (row["status"], row["reason"]) == ("failed", "mapping_modifie")
    assert _state(project)["last_success"] is None
    assert _state(project)["failures"] == 1


def test_sync_report_is_exposed_only_when_it_is_a_dictionary(sync_module, make_project, layout):
    install, calls = sync_module
    install(lambda **kwargs: _report(**kwargs))
    first = make_project(shared=layout, code="A100")
    results = schedule.run_due(T0)
    row = next(item for item in results if item["project_id"] == first)
    assert row["status"] == "synced"
    assert row["sync"] == _report(erp_id=first, brain_id=row["brain_project_id"],
                                  owner_id="ownerA")

    install(lambda **kwargs: None)
    second = make_project(shared=layout, code="B200")
    results = schedule.run_due(T0)
    row = next(item for item in results if item["project_id"] == second)
    assert row["status"] == "synced"
    assert "sync" not in row


def _client_scan(monkeypatch, roots, *, base=None):
    """Activer le mode client et, au besoin, l'autorisation de scan explicite."""
    monkeypatch.setenv("AGENT_PROJECT_FILES_ON_CLIENT", "1")
    if roots is None:
        monkeypatch.delenv("AGENT_FOLDER_SCAN_ROOTS", raising=False)
    else:
        monkeypatch.setenv("AGENT_FOLDER_SCAN_ROOTS", json.dumps(roots))
    if base is not None:
        monkeypatch.setenv("AGENT_DOCUMENT_PROJECT_ROOT", json.dumps(str(base)))


def _status(results, project):
    return [row["status"] for row in results if row["project_id"] == project]


def test_client_only_mode_keeps_reading_nothing_without_explicit_scan_roots(
        sync_module, make_project, layout, monkeypatch):
    install, calls = sync_module
    install(lambda **kwargs: calls.append(kwargs))
    _client_scan(monkeypatch, None)
    project = make_project(shared=layout, code="A100")
    results = schedule.run_due(T0)
    assert _status(results, project) == ["skipped"]
    assert _state(project)["reason"] == "racine_serveur_absente"
    assert calls == []


def test_explicit_scan_roots_authorize_only_the_dedicated_folder_in_client_mode(
        sync_module, make_project, layout, monkeypatch):
    install, calls = sync_module
    install(lambda **kwargs: calls.append(kwargs) or _report(**kwargs))
    folder = layout / "A100 - Affaire A100"
    folder.mkdir()
    _client_scan(monkeypatch, [str(folder)])
    project = make_project(shared=layout, folder=folder, code="A100")
    results = schedule.run_due(T0)
    assert _status(results, project) == ["synced"]
    assert len(calls) == 1
    assert calls[0]["root"] == folder.resolve()
    assert calls[0]["cache"].is_dir()


def test_explicit_scan_roots_refuse_a_shared_root_and_a_foreign_path(
        sync_module, make_project, layout, monkeypatch):
    install, calls = sync_module
    install(lambda **kwargs: calls.append(kwargs))
    _client_scan(monkeypatch, [str(layout)])
    nested = layout / "A100"
    nested.mkdir()
    project = make_project(shared=layout, folder=nested, code="A100")
    results = schedule.run_due(T0)
    assert _status(results, project) == ["skipped"]
    assert _state(project)["reason"] == "racine_non_autorisee"
    assert calls == []

    allowed = layout / "B200"
    allowed.mkdir()
    _client_scan(monkeypatch, [str(allowed)])
    foreign = layout / "C300"
    foreign.mkdir()
    other = make_project(shared=layout, folder=foreign, code="C300", owner="ownerB")
    results = schedule.run_due(T0 + timedelta(minutes=30))
    assert _status(results, other) == ["skipped"]
    assert _state(other)["reason"] == "lien_non_autorise"
    assert calls == []


def test_explicit_scan_roots_refuse_another_account_folder(
        sync_module, make_project, layout, monkeypatch):
    install, calls = sync_module
    install(lambda **kwargs: calls.append(kwargs) or _report(**kwargs))
    folder = layout / "A100"
    folder.mkdir()
    _client_scan(monkeypatch, [str(folder)])
    first = make_project(shared=layout, folder=folder, code="A100", owner="ownerA")
    assert _status(schedule.run_due(T0), first) == ["synced"]
    second = make_project(shared=layout, folder=folder, code="B200", owner="ownerB")
    results = schedule.run_due(T0 + timedelta(hours=1))
    assert _status(results, second) == ["skipped"]
    assert _state(second)["reason"] == "racine_non_autorisee"
    assert {call["erp_id"] for call in calls} == {first}


def test_explicit_scan_roots_refuse_the_protected_client_root(
        sync_module, make_project, layout, monkeypatch):
    install, calls = sync_module
    install(lambda **kwargs: calls.append(kwargs))
    clients = layout / "clients"
    private = clients / "A100"
    private.mkdir(parents=True)
    project = make_project(shared=layout, folder=private, code="A100")
    for index, roots in enumerate(([str(private)], [str(clients)], [str(layout)])):
        _client_scan(monkeypatch, roots, base=clients)
        results = schedule.run_due(T0 + timedelta(hours=index))
        assert _status(results, project) == ["skipped"]
        assert _state(project)["reason"] == "politique_indisponible"
    assert calls == []


def test_explicit_scan_roots_refuse_relative_or_malformed_entries(
        sync_module, make_project, layout, monkeypatch):
    install, calls = sync_module
    install(lambda **kwargs: calls.append(kwargs))
    project = make_project(shared=layout, code="A100")
    for index, roots in enumerate((["partage/A100"], [""], ["\\\\?\\C:\\A100"])):
        _client_scan(monkeypatch, roots)
        results = schedule.run_due(T0 + timedelta(hours=index))
        assert _status(results, project) == ["skipped"]
        assert _state(project)["reason"] == "politique_indisponible"
    assert calls == []


def test_explicit_scan_roots_apply_to_later_validations(
        sync_module, make_project, layout, monkeypatch):
    install, calls = sync_module
    captured = {}

    def handler(**kwargs):
        captured.update(kwargs)
        kwargs["validate"]()

    install(handler)
    folder = layout / "A100"
    folder.mkdir()
    _client_scan(monkeypatch, [str(folder)])
    project = make_project(shared=layout, folder=folder, code="A100")
    assert _status(schedule.run_due(T0), project) == ["synced"]
    validate = captured["validate"]
    validate()
    monkeypatch.delenv("AGENT_FOLDER_SCAN_ROOTS")
    with pytest.raises(RuntimeError):
        validate()


def test_explicit_scan_roots_accept_a_controlled_drive_mapping(
        sync_module, make_project, layout, monkeypatch):
    install, calls = sync_module
    install(lambda **kwargs: calls.append(kwargs) or _report(**kwargs))
    folder = layout / "A100"
    folder.mkdir()
    monkeypatch.setenv("AGENT_DOCUMENT_DRIVE_MAPPINGS", json.dumps({"Z:": str(layout)}))
    _client_scan(monkeypatch, [str(folder)])
    project = make_project(shared=layout, folder="Z:\\A100", code="A100")
    results = schedule.run_due(T0)
    assert _status(results, project) == ["synced"]
    assert calls[0]["root"] == folder.resolve()


def test_explicit_scan_roots_never_widen_the_interactive_routes(layout, monkeypatch):
    from backend.app.routers import scan as scan_router

    folder = layout / "A100"
    folder.mkdir()
    _client_scan(monkeypatch, [str(folder)])
    with pytest.raises(HTTPException) as refused:
        scan_router.scan_folder(str(folder))
    assert refused.value.status_code == 409


def _brain_id(project_id):
    with ERP() as db:
        return db.get(BrainLink, project_id).brain_project_id


def _set_status(project_id, status):
    with ERP() as db:
        db.query(Project).filter_by(id=project_id).update({"status": status})
        db.commit()


def test_archived_project_is_never_scheduled_even_with_a_pending_retry(
        sync_module, make_project, layout):
    """Une affaire archivée est exclue dès la sélection, reprise comprise."""
    install, calls = sync_module
    install(lambda **kwargs: calls.append(kwargs))
    project = make_project(shared=layout, code="A100", status="archived")
    schedule._save_state(project, "ownerA", _brain_id(project), "daily", "failed", T0)

    assert schedule.run_due(T0 + schedule.RETRY_DELAY + timedelta(hours=1)) == []
    assert calls == []
    assert schedule._load_state(project)["last_success"] is None


def test_archived_stale_candidate_is_rechecked_without_blocking_others(
        sync_module, make_project, layout, monkeypatch):
    """Un candidat listé avant l'archivage est recontrôlé sous verrou."""
    install, calls = sync_module
    install(lambda **kwargs: calls.append(kwargs) or _report(**kwargs))
    archived = make_project(shared=layout, code="A100", status="archived")
    active = make_project(shared=layout, code="B200", status="active")
    monkeypatch.setattr(schedule, "_candidates",
                        lambda: [(archived, "ownerA"), (active, "ownerA")])

    results = schedule.run_due(T0)
    assert [row["project_id"] for row in results] == [active]
    assert [row["status"] for row in results] == ["synced"]
    assert schedule._load_state(archived) is None
    assert {call["erp_id"] for call in calls} == {active}


def test_archiving_during_a_scan_stops_it_without_retry_or_blocking_others(
        sync_module, make_project, layout):
    """L'archivage en cours de scan interrompt le travail et la reprise."""
    install, calls = sync_module
    attempts = []
    changing = None

    def handler(**kwargs):
        attempts.append(kwargs["erp_id"])
        if kwargs["erp_id"] == changing:
            _set_status(changing, "archived")
            kwargs["validate"]()
        return _report(**kwargs)

    install(handler)
    changing = make_project(shared=layout, code="A100", status="active")
    other = make_project(shared=layout, code="B200", status="active")

    results = schedule.run_due(T0)
    statuses = {row["project_id"]: row["status"] for row in results}
    assert statuses == {changing: "skipped", other: "synced"}
    assert {row["reason"] for row in results if row["project_id"] == changing} == {
        "projet_archive"}
    # Aucun état d'échec ni de reprise n'est écrit pour l'affaire archivée.
    assert schedule._load_state(changing) is None
    assert schedule._load_state(other)["last_success"] is not None
    assert schedule.run_due(T0 + schedule.RETRY_DELAY + timedelta(hours=1)) == []
    assert set(attempts) == {changing, other}


def test_reactivated_project_resumes_normally(sync_module, make_project, layout):
    """Une réactivation rend l'affaire de nouveau planifiable."""
    install, calls = sync_module
    install(lambda **kwargs: calls.append(kwargs) or _report(**kwargs))
    project = make_project(shared=layout, code="A100", status="archived")
    assert schedule.run_due(T0) == []
    assert calls == []

    _set_status(project, "active")
    results = schedule.run_due(T0)
    assert [row["project_id"] for row in results] == [project]
    assert [row["status"] for row in results] == ["synced"]
    assert schedule._load_state(project)["last_success"] is not None
    assert len(calls) == 1
