"""The business audit keeps every observed line and constat.

The former fixed ceilings (16 planning and purchase lines, 80 findings) hid
real observations. These tests check that nothing is dropped and that the
``limited`` flag only reports a real remaining limit.
"""
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db_support import configure_sqlite
from backend.app import db as erp_db
from backend.app.models import Project, Task
from backend.app.project_planning_models import PlanningTaskDetail, TaskPlan


@pytest.fixture()
def erp(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'audit-lines.db').as_posix()}",
                           connect_args={"check_same_thread": False})
    configure_sqlite(engine)
    erp_db.Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False)


def _project(db, count=45, due="2026-12-16"):
    db.add(Project(id="erp-a", code="DEMO-1", title="Affaire"))
    db.flush()
    for index in range(count):
        task_id = f"t{index:02d}"
        db.add(Task(id=task_id, project_id="erp-a", title=f"Tâche {index}", due_date=due))
    db.flush()
    for index in range(count):
        task_id = f"t{index:02d}"
        db.add(TaskPlan(task_id=task_id, project_id="erp-a",
                        start_date="2026-12-14", end_date="2026-12-18"))
        db.add(PlanningTaskDetail(task_id=task_id, project_id="erp-a"))
    db.commit()


def test_planning_keeps_every_line_and_every_finding(erp):
    from backend.app.services.project_audit_checks import _planning, _task_rows, observe

    with erp() as db:
        _project(db)
        checks, planning = _planning(db, "erp-a", _task_rows(db, "erp-a"))
        delays = [row for row in checks if row["id"] == "audit-gantt-delay"]
        assert len(planning["lines"]) == 45
        assert planning["limited"] is False
        assert len(delays) == 45
        assert {row["object_id"] for row in delays} == {row["task_id"] for row in planning["lines"]}

        audit = observe(db, None, SimpleNamespace(project_id="erp-a"), ["planning"],
                        {}, {}, "2026-12-16", [])
        assert len(audit["checks"]) == len(checks)
        assert len(audit["checks"]) > 80
        assert audit["limited"] is False


def test_purchase_deadlines_keep_every_late_line(monkeypatch):
    from backend.app.services import project_audit_purchases as purchases

    rows = [{"payload": {"Numéro commande": f"CMD-{index:03d}", "Statut ligne": "Ouverte",
                         "Date rec. contractuelle": f"2026-12-{index + 1:02d}"}}
            for index in range(25)]
    monkeypatch.setattr(purchases, "ProjectImports", lambda *_: SimpleNamespace(
        xproji_records=lambda *_: rows))
    health = {"achats": {"status": "current", "complete": True}}

    flows, findings, limited = purchases.observe_purchases(
        None, None, SimpleNamespace(project_id="erp-a"), health, "2026-12-26", [], ("purchases",))
    # The health only covers "achats": the other flows are not confirmed, so a
    # single coverage constat is expected next to the late purchase lines.
    coverage = [row for row in findings if row["id"] == "audit-finance-coverage"]
    assert len(coverage) == 1
    constat = coverage[0]
    assert constat["priority"] == "watch"
    assert constat["state"] == "incomplete_sources"
    assert constat["object_id"] is None
    for title in ("ventes", "budget", "prévision"):
        assert title in constat["text"]

    delays = [row for row in findings if row["id"] == "audit-supplier-delay"]
    assert len(findings) == len(coverage) + len(delays)
    assert len(delays) == 25

    # Order: chronological, then stream, reference and line.
    expected_due = [f"2026-12-{index + 1:02d}" for index in range(25)]
    assert [row["due_date"] for row in delays] == expected_due
    assert [row["dates"]["due_date"] for row in delays] == expected_due
    assert [row["search_reference"] for row in delays] == [f"CMD-{index:03d}" for index in range(25)]

    # Identity: one stable, distinct identifier per line, never the coverage constat's.
    identities = [row["object_id"] for row in delays]
    assert all(identities)
    assert len(set(identities)) == 25
    assert constat["object_id"] not in set(identities)
    assert all(row["priority"] == "important" and row["state"] == "overdue" for row in delays)
    assert all(row["gap"] == 25 - index for index, row in enumerate(delays))

    # Exhaustiveness: no late line is dropped and no customer line leaks in.
    assert {(row["search_reference"], row["dates"]["due_date"]) for row in delays} == {
        (f"CMD-{index:03d}", f"2026-12-{index + 1:02d}") for index in range(25)}
    assert not any(row["id"] == "audit-customer-delay" for row in findings)
    assert limited is False
    assert flows["ventes"]["status"] is None
