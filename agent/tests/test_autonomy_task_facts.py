"""The planning-leaf list behind the counters, on synthetic fixtures."""
import json
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db_support import configure_sqlite
from backend.app import db as erp_db
from backend.app.models import Project, Task
from backend.app.project_identity_models import ProjectPerson
from backend.app.project_planning_models import TaskPlan
from backend.app.services import project_autonomy as worker
from backend.app.services import project_autonomy_inputs as inputs, project_brief, project_dashboard


SCOPE = SimpleNamespace(project_id="erp-a", brain_project_id=None, active=True, stamp="s")


@pytest.fixture()
def store(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{(tmp_path / 'tasks-erp.db').as_posix()}",
                           connect_args={"check_same_thread": False})
    configure_sqlite(engine)
    erp_db.Base.metadata.create_all(engine)
    erp = sessionmaker(bind=engine, autoflush=False)
    monkeypatch.delenv("AGENT_OPERATOR_PROJECT_IDS", raising=False)
    monkeypatch.delenv("AGENT_OPERATOR_ROLE", raising=False)
    with erp() as db:
        db.add_all([Project(id="erp-a", code="DEMO-1", title="Affaire A"),
                    Project(id="erp-b", code="DEMO-2", title="Affaire B")])
        db.flush()
        # The task plan's responsible must be a real person row: the plan only
        # flags that a responsibility is filled in, never who carries it.
        db.add(ProjectPerson(id="person-1", first_name="Camille", last_name="Martin",
                             function="Responsable d'affaire"))
        db.flush()
        # Leaves of the current project: two done, then open ones in every other
        # admissible status, so the list covers the whole plan and not only finished tasks.
        db.add_all([
            Task(id="t-done-1", project_id="erp-a", title="Livrer le dossier", status="done",
                 due_date="2026-12-20"),
            Task(id="t-done-2", project_id="erp-a", title="Former l'atelier", status="done",
                 due_date="20/12/2026"),
            Task(id="t-open", project_id="erp-a", title="Reprendre les essais", status="todo",
                 due_date="2027-01-15"),
            Task(id="t-late", project_id="erp-a", title="Relancer le fournisseur", status="in_progress",
                 due_date="2026-12-05"),
            Task(id="t-blocked", project_id="erp-a", title="Valider la conformité", status="blocked",
                 due_date="2027-02-01"),
            # A group and its child: the group never counts as a leaf.
            Task(id="t-group", project_id="erp-a", title="Lot mécanique", status="done"),
            Task(id="t-child", project_id="erp-a", title="Usiner le bâti", status="done",
                 due_date="2026-12-10"),
            # Cancelled: outside the published totals.
            Task(id="t-cancelled", project_id="erp-a", title="Abandonnée", status="cancelled"),
            # Deactivated in the plan: outside the published totals.
            Task(id="t-off", project_id="erp-a", title="Hors plan", status="done"),
            # Another project's task: never in this scope.
            Task(id="t-other", project_id="erp-b", title="Autre affaire", status="done"),
            # Attached to this project's task by another project's plan row: never counted.
            Task(id="t-foreign", project_id="erp-a", title="Rattachement étranger", status="done"),
        ])
        db.flush()
        db.add_all([
            TaskPlan(task_id="t-done-1", project_id="erp-a", responsible_id="person-1"),
            TaskPlan(task_id="t-done-2", project_id="erp-a"),
            TaskPlan(task_id="t-open", project_id="erp-a"),
            TaskPlan(task_id="t-late", project_id="erp-a"),
            TaskPlan(task_id="t-blocked", project_id="erp-a"),
            TaskPlan(task_id="t-group", project_id="erp-a"),
            TaskPlan(task_id="t-child", project_id="erp-a", parent_task_id="t-group"),
            TaskPlan(task_id="t-cancelled", project_id="erp-a"),
            TaskPlan(task_id="t-off", project_id="erp-a", active=False),
            TaskPlan(task_id="t-other", project_id="erp-b"),
            TaskPlan(task_id="t-foreign", project_id="erp-b"),
        ])
        db.commit()
    yield SimpleNamespace(erp=erp)
    engine.dispose()


def _rows(db, project_id):
    rows = db.query(Task.id, Task.status, Task.due_date, TaskPlan.active, TaskPlan.parent_task_id,
                    TaskPlan.project_id.label("plan_project_id")
                    ).outerjoin(TaskPlan, TaskPlan.task_id == Task.id
                                ).filter(Task.project_id == project_id).all()
    # A plan row attached to another project is refused by the dashboard reader;
    # such a row is simply outside its published totals here.
    return [row for row in rows if row.plan_project_id in (None, project_id)]


def test_terminal_list_keeps_exactly_the_dashboard_perimeter(store):
    with store.erp() as db:
        tasks = inputs._terminal_tasks(db, "erp-a")
        dashboard, _ = project_dashboard._task_counts(_rows(db, "erp-a"), "2027-01-01")
    names = [task["tache"] for task in tasks]
    # Groups, cancelled tasks, deactivated tasks, another project's task and a
    # task attached by another project's plan row stay out.
    assert names == ["Relancer le fournisseur", "Usiner le bâti", "Livrer le dossier",
                     "Reprendre les essais", "Valider la conformité", "Former l'atelier"]
    assert "Rattachement étranger" not in names and "Autre affaire" not in names
    # Every admissible status is present, open and in-progress ones included.
    assert {task["statut"] for task in tasks} == {"done", "todo", "in_progress", "blocked"}
    assert [task["statut"] for task in tasks] == ["in_progress", "done", "done", "todo", "blocked", "done"]
    # The list is exactly the leaves behind the counters instead of adding to them.
    assert len(tasks) == dashboard["total"] == 6
    assert {task["tache"] for task in tasks if task["statut"] == "done"} == {
        "Usiner le bâti", "Livrer le dossier", "Former l'atelier"}
    assert sum(task["statut"] == "done" for task in tasks) == dashboard["done"] == 3
    assert dashboard["blocked"] == 1 and dashboard["overdue"] == 1
    # Open tasks are kept, with their own deadline: nothing is filtered as finished.
    open_tasks = {task["tache"]: task["echeance"] for task in tasks if task["statut"] != "done"}
    assert open_tasks == {"Relancer le fournisseur": "2026-12-05",
                          "Reprendre les essais": "2027-01-15",
                          "Valider la conformité": "2027-02-01"}
    # The overdue one is the open task whose deadline is before the reading day.
    assert [task["tache"] for task in tasks
            if task["statut"] != "done" and (task["echeance"] or "9999-12-31") < "2027-01-01"] == [
                "Relancer le fournisseur"]


def test_terminal_list_carries_no_identity_and_no_milestone(store):
    with store.erp() as db:
        tasks = inputs._terminal_tasks(db, "erp-a")
    assert all(set(task) == {"tache", "statut", "echeance", "responsable_renseigne"} for task in tasks)
    assert {task["tache"]: (task["echeance"], task["responsable_renseigne"]) for task in tasks} == {
        "Livrer le dossier": ("2026-12-20", True),
        "Former l'atelier": (None, False),
        "Usiner le bâti": ("2026-12-10", False),
        "Reprendre les essais": ("2027-01-15", False),
        "Relancer le fournisseur": ("2026-12-05", False),
        "Valider la conformité": ("2027-02-01", False),
    }
    # No identifier, responsible name or milestone ever leaves the list.
    text = json.dumps(tasks, ensure_ascii=False)
    for absent in ("t-done", "person-1", "jalon", "responsible_id"):
        assert absent not in text


def test_observation_keeps_the_list_private_and_only_for_planning(store, monkeypatch):
    from backend.app.services import project_audit_checks, xproji

    monkeypatch.setattr(project_dashboard, "read_dashboard",
                        lambda *args, **kwargs: {"tasks": {}, "hours": {}, "planning_revision": None})
    monkeypatch.setattr(xproji, "project_source_health",
                        lambda *args, **kwargs: {"source_health": {}, "forecast_revision": None})
    monkeypatch.setattr(project_audit_checks, "observe",
                        lambda *args, **kwargs: {"phase": {"id": "unknown"}, "checks": []})
    with store.erp() as db:
        documents = inputs.observation(db, None, SCOPE, "observe", today="2027-01-01",
                                       families=["documents"])
        planning = inputs.observation(db, None, SCOPE, "observe", today="2027-01-01",
                                      families=["planning"])
    assert "terminal_tasks" not in documents
    # Aggregates are unchanged: the list is a private observation, not a counter.
    assert planning["metrics"]["task_done"] == 0 and "terminal_tasks" not in planning["metrics"]
    assert [task["tache"] for task in planning["terminal_tasks"]] == [
        "Relancer le fournisseur", "Usiner le bâti", "Livrer le dossier",
        "Reprendre les essais", "Valider la conformité", "Former l'atelier"]
    # The whole plan is kept, open tasks included: "terminal" is a leaf, not a status.
    assert {"Reprendre les essais", "Relancer le fournisseur"} <= {
        task["tache"] for task in planning["terminal_tasks"]}
    assert "terminal_tasks" not in worker._content({
        "observation": planning, "keys": (), "results": {}, "gateway": None})


def _note(**extra):
    return {"metrics": {"task_total": 2, "task_done": 1, "overdue": 0, "blocked": 0,
                        "unassigned_tasks": 0, "current_milestone": None, "next_deadline": None},
            "families": ["planning"], "sections": [], "questions": [], "findings": [],
            "coverage": {"processed": 0, "total": 0, "failed": 0,
                         "limited": False, "remaining": 0},
            "business_audit": {"phase": {"id": "unknown", "label": "Inconnue"}, "checks": [],
                               "planning": {"lines": [
                                   {"title": "Usiner le bâti", "due_date": "2026-12-10",
                                    "calculated_end": "2026-12-08", "critical": True}]}},
            **extra}


def test_facts_transmit_the_list_apart_from_the_critical_path():
    tasks = [{"tache": "Livrer le dossier", "statut": "done", "echeance": "2026-12-20",
              "responsable_renseigne": False}]
    reading = project_brief.facts(_note(terminal_tasks=tasks))
    assert reading["taches_terminales"] == tasks
    # The critical-path lines keep their own key and their own content.
    assert [row["tache"] for row in reading["echeances_de_taches"]] == ["Usiner le bâti"]
    assert "Livrer le dossier" not in json.dumps(reading["echeances_de_taches"], ensure_ascii=False)
    # Counters overlap with the list; no conclusion is imposed.
    assert "recoupent" in reading["planning"]["recoupement"]
    assert "conclusion" in reading["planning"]["recoupement"]
    # The perimeter names the real scope: every leaf, whatever its status.
    assert "tout statut" in reading["planning"]["perimetre"]
    assert "ouvert" in reading["planning"]["perimetre"]


def test_a_published_note_without_the_private_list_stays_without_it():
    reading = project_brief.facts(_note())
    assert "taches_terminales" not in reading
    assert "recoupement" not in reading["planning"]
    assert "taches_terminales" not in project_brief.prompt(_note(), "2027-01-01")[1]["content"]


def test_the_private_list_reaches_the_synthesis_prompt_only():
    tasks = [{"tache": "Livrer le dossier", "statut": "done", "echeance": None,
              "responsable_renseigne": True}]
    observation = {"metrics": {"task_total": 1, "task_done": 1, "blocked": 0, "overdue": 0,
                               "consumed_hours": None, "budget_hours": None,
                               "remaining_hours": None, "current_milestone": None,
                               "next_deadline": None, "source_health": {}, "unassigned_tasks": 0},
                   "refs": [], "targets": [], "today": "2027-01-01", "limited": False,
                   "inventory": {"pieces": {}, "targets": {}},
                   "families": ["planning"], "business_audit": {"phase": {"id": "unknown"}},
                   "terminal_tasks": tasks}
    work = {"observation": observation, "keys": (), "results": {}, "gateway": None}
    content = worker._content(work)
    assert "terminal_tasks" not in content and "taches_terminales" not in content
    # Exactly what _interpret does just before building the brief prompt.
    content["terminal_tasks"] = work["observation"]["terminal_tasks"]
    messages = project_brief.prompt(content, "2027-01-01")
    assert "taches_terminales" in messages[1]["content"]
    # The stored note is untouched: the list never enters the published data.
    assert "terminal_tasks" not in worker._content(work)
