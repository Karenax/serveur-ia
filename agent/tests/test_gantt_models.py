"""GAN-B03 : intégrité des tables Gantt et lisibilité des champs métier.

Chaque test manipule une base SQLite en mémoire, jamais la base utilisateur, et
vérifie ce que la base refuse réellement, pas ce qu'un service promet :

* une arête interprojet ;
* un parent pris dans un autre projet ;
* un doublon d'identité d'échange ;
* la suppression d'un calendrier ou d'une ressource encore référencés ;
* les valeurs hors vocabulaire (type de lien, fermeté, charge, absence).
"""
from sqlalchemy import create_engine, event, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
import pytest

from backend.app.db import Base
from backend.app.models import Milestone, Project, Task
from backend.app.project_planning_models import (
    GANTT_TABLES, PlanningAbsence, PlanningAllocation, PlanningCalendar,
    PlanningExchangeIdentity, PlanningResource, PlanningTaskDetail, PlanningTaskEdge,
)


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")

    @event.listens_for(engine, "connect")
    def _foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(
        engine, tables=[Project.__table__, Task.__table__, Milestone.__table__, *GANTT_TABLES])
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def deux_projets(db):
    projet_a = Project(id="prj-a", title="Projet A")
    projet_b = Project(id="prj-b", title="Projet B")
    tache_a = Task(id="t-a", project_id="prj-a", title="Tâche A", due_date="2026-11-30")
    tache_b = Task(id="t-b", project_id="prj-b", title="Tâche B")
    db.add_all([projet_a, projet_b, tache_a, tache_b])
    db.add_all([PlanningTaskDetail(task_id="t-a", project_id="prj-a"),
                PlanningTaskDetail(task_id="t-b", project_id="prj-b")])
    db.commit()
    return projet_a, projet_b


def test_champs_metier_lisibles_apres_ajout(db):
    deux_projets(db)
    tache = db.get(Task, "t-a")
    assert tache.title == "Tâche A"
    assert tache.due_date == "2026-11-30"
    assert db.get(Project, "prj-a").status == "active"
    assert db.get(PlanningTaskDetail, "t-a").order_index == 0


def test_arete_interprojet_refusee(db):
    deux_projets(db)
    db.add(PlanningTaskEdge(project_id="prj-a", predecessor_task_id="t-a",
                            successor_task_id="t-b"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_arete_intraprojet_acceptee(db):
    deux_projets(db)
    db.add(PlanningTaskEdge(project_id="prj-a", predecessor_task_id="t-a",
                            successor_task_id="t-b"))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
    db.add(Task(id="t-c", project_id="prj-a", title="Tâche C"))
    db.add(PlanningTaskDetail(task_id="t-c", project_id="prj-a"))
    db.commit()
    db.add(PlanningTaskEdge(project_id="prj-a", predecessor_task_id="t-a",
                            successor_task_id="t-c"))
    db.commit()
    assert db.scalar(select(PlanningTaskEdge)) is not None


def test_parent_d_un_autre_projet_refuse(db):
    deux_projets(db)
    db.add(Task(id="t-c", project_id="prj-a", title="Tâche C"))
    db.add(PlanningTaskDetail(task_id="t-c", project_id="prj-a", parent_task_id="t-b"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_parent_du_meme_projet_accepte(db):
    deux_projets(db)
    db.add(Task(id="t-enfant", project_id="prj-a", title="Enfant"))
    db.add(PlanningTaskDetail(task_id="t-enfant", project_id="prj-a",
                              parent_task_id="t-a"))
    db.commit()
    assert db.get(PlanningTaskDetail, "t-enfant").parent_task_id == "t-a"


def test_doublon_identite_externe_refuse(db):
    deux_projets(db)
    db.add(PlanningExchangeIdentity(project_id="prj-a", entity_kind="task",
                                    entity_id="t-a", scheme="ganttproject",
                                    external_id="uid-1"))
    db.commit()
    db.add(PlanningExchangeIdentity(project_id="prj-a", entity_kind="task",
                                    entity_id="t-c", scheme="ganttproject",
                                    external_id="uid-1"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_identite_externe_par_projet(db):
    deux_projets(db)
    db.add(PlanningExchangeIdentity(project_id="prj-a", entity_kind="task",
                                    entity_id="t-a", scheme="ganttproject",
                                    external_id="uid-1"))
    db.add(PlanningExchangeIdentity(project_id="prj-b", entity_kind="task",
                                    entity_id="t-b", scheme="ganttproject",
                                    external_id="uid-1"))
    db.commit()
    assert db.scalar(select(PlanningExchangeIdentity)) is not None


def test_calendrier_reference_protege(db):
    deux_projets(db)
    db.add(PlanningCalendar(id="cal-1", project_id="prj-a", week={"lundi": True}))
    db.commit()
    detail = db.get(PlanningTaskDetail, "t-a")
    detail.calendar_id = "cal-1"
    db.commit()
    db.delete(db.get(PlanningCalendar, "cal-1"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_ressource_affectee_non_supprimable(db):
    deux_projets(db)
    # Les contraintes protègent l'intégrité, elles n'ordonnent pas les écritures :
    # une affectation s'écrit après sa ressource.
    db.add(PlanningResource(id="res-1", project_id="prj-a", name="Camille"))
    db.commit()
    db.add(PlanningAllocation(project_id="prj-a", task_id="t-a", resource_id="res-1"))
    db.commit()
    db.delete(db.get(PlanningResource, "res-1"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_suppression_tache_emporte_le_graphe(db):
    deux_projets(db)
    db.add(PlanningResource(id="res-1", project_id="prj-a", name="Camille"))
    db.commit()
    db.add(PlanningAllocation(project_id="prj-a", task_id="t-a", resource_id="res-1"))
    db.add(PlanningAbsence(resource_id="res-1", start_date="2026-11-23",
                           end_date="2026-11-25"))
    db.commit()
    db.delete(db.get(Task, "t-a"))
    db.commit()
    assert db.get(PlanningTaskDetail, "t-a") is None
    assert db.scalar(select(PlanningAllocation)) is None
    assert db.scalar(select(PlanningAbsence)) is not None


def test_valeurs_hors_vocabulaire_refusees(db):
    deux_projets(db)
    db.add(PlanningTaskEdge(project_id="prj-a", predecessor_task_id="t-a",
                            successor_task_id="t-a"))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
    db.add(Task(id="t-c", project_id="prj-a", title="Tâche C"))
    db.add(PlanningTaskDetail(task_id="t-c", project_id="prj-a"))
    db.commit()
    db.add(PlanningTaskEdge(project_id="prj-a", predecessor_task_id="t-a",
                            successor_task_id="t-c", link_type=5))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
    db.add(PlanningTaskEdge(project_id="prj-a", predecessor_task_id="t-a",
                            successor_task_id="t-c", hardness="moyenne"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_charge_et_absence_verifiees(db):
    deux_projets(db)
    db.add(PlanningResource(id="res-1", project_id="prj-a", name="Camille"))
    db.add(PlanningAllocation(project_id="prj-a", task_id="t-a", resource_id="res-1",
                              load_percent=-5))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
    db.add(PlanningAbsence(resource_id="res-1", start_date="2026-11-30",
                           end_date="2026-11-27"))
    with pytest.raises(IntegrityError):
        db.commit()
