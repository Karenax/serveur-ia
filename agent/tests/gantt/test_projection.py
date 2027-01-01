"""GAN-B05 : projection de lecture, ordre stable, budget et isolation.

Chaque test manipule une base SQLite fichier temporaire, jamais la base
utilisateur. Les quatre clauses de la carte sont couvertes :

* un projet sans aucune ligne Gantt reste lisible ;
* l'ordre est stable d'une relecture à l'autre ;
* le nombre de requêtes ne dépend pas du nombre de lignes ;
* les données d'un autre projet n'apparaissent jamais dans la réponse.
"""
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
import pytest

from backend.app.db import Base
from backend.app.models import Milestone, Project, Task
from backend.app.project_identity_models import ProjectPerson
from backend.app.project_planning_models import (
    GANTT_TABLES, MilestonePlan, PlanningAbsence, PlanningAllocation, PlanningCalendar,
    PlanningMilestoneEdge, PlanningResource, PlanningTaskDetail, PlanningTaskEdge, PlanningTemplate,
    ProjectPlanningState, TaskPlan,
)
from backend.app.services.gantt import domain, legacy, projection


TABLES = [Project.__table__, Task.__table__, Milestone.__table__,
          ProjectPerson.__table__, PlanningTemplate.__table__,
          ProjectPlanningState.__table__, TaskPlan.__table__, MilestonePlan.__table__,
          *GANTT_TABLES]


@pytest.fixture()
def session(tmp_path):
    engine = create_engine(f"sqlite:///{Path(tmp_path) / 'projection.db'}")
    Base.metadata.create_all(engine, tables=TABLES)
    fabrique = sessionmaker(bind=engine)
    with fabrique() as base:
        yield base, engine
    engine.dispose()


def projet(session, cle="prj-a", titre="Projet A"):
    if session.get(Project, cle) is None:
        session.add(Project(id=cle, title=titre))
        session.commit()


def tache(session, cle, projet, titre=None, debut="", fin=""):
    session.add(Task(id=cle, project_id=projet, title=titre or cle))
    session.add(TaskPlan(task_id=cle, project_id=projet, start_date=debut, end_date=fin))
    session.commit()


def test_projet_sans_lignes_gantt(session):
    base, _ = session
    projet(base)
    tache(base, "t-1", "prj-a", "Tâche historique")
    resultat = projection.charger(base, "prj-a")
    assert resultat.instantane.taches[0].debut is None
    assert resultat.taches_sans_date == ("t-1",)
    assert resultat.pour_tableau()["taches"][0]["fin_affichee"] is None
    assert resultat.pour_assistant()["taches"][0]["raison"] == "non-planifiee"


def test_ordre_stable_apres_relecture(session):
    base, _ = session
    projet(base)
    for rang in ("t-3", "t-1", "t-2"):
        tache(base, rang, "prj-a", debut="2026-11-23", fin="2026-11-25")
    premier = projection.charger(base, "prj-a")
    second = projection.charger(base, "prj-a")
    assert premier.instantane.empreinte() == second.instantane.empreinte()
    assert [t.cle for t in premier.instantane.taches] == ["t-1", "t-2", "t-3"]


def test_budget_de_requetes_independant_du_volume(session):
    base, engine = session
    projet(base)
    tache(base, "t-1", "prj-a", debut="2026-11-23", fin="2026-11-25")
    for rang in range(30):
        tache(base, f"t-b{rang:02d}", "prj-a", debut="2026-11-24", fin="2026-11-26")

    compteur = {"requetes": 0}

    @event.listens_for(engine, "before_cursor_execute")
    def _compter(connection, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            compteur["requetes"] += 1

    projection.charger(base, "prj-a")
    nombreuses = compteur["requetes"]

    for rang in range(30):
        base.delete(base.get(Task, f"t-b{rang:02d}"))
    base.commit()

    compteur["requetes"] = 0
    projection.charger(base, "prj-a")
    assert compteur["requetes"] == nombreuses
    assert nombreuses <= projection.MAX_REQUETES


def test_autre_projet_absent_de_la_reponse(session):
    base, _ = session
    projet(base)
    projet(base, "prj-b", "Projet B")
    tache(base, "t-a", "prj-a", debut="2026-11-23", fin="2026-11-25")
    tache(base, "t-b", "prj-b", debut="2026-11-24", fin="2026-11-26")
    base.add(PlanningResource(id="res-b", project_id="prj-b", name="Ressource B"))
    base.add(PlanningTaskDetail(task_id="t-a", project_id="prj-a"))
    base.commit()

    resultat = projection.charger(base, "prj-a")
    texte = resultat.instantane.vers_json()
    assert "prj-b" not in texte
    assert "t-b" not in texte
    assert "res-b" not in texte
    assert resultat.instantane.projet.cle == "prj-a"


def test_jalon_metier_absent_du_planning(session):
    base, _ = session
    projet(base)
    base.add(Milestone(id="m-1", project_id="prj-a", title="Revue de jalon",
                       contractual_date="2026-12-15", due_date="", forecast_date=""))
    base.add(MilestonePlan(milestone_id="m-1", project_id="prj-a"))
    base.commit()

    resultat = projection.charger(base, "prj-a")
    assert resultat.jalons == ()
    assert resultat.instantane.taches == ()
    assert resultat.instantane.liens == ()
    assert resultat.pour_tableau()["taches"] == []
    assert resultat.pour_export()["taches"] == []


def test_jalon_autonome_du_gantt_conserve(session):
    base, _ = session
    projet(base)
    tache(base, "j-1", "prj-a", "Jalon du diagramme", "2026-12-01", "2026-12-01")
    base.add(PlanningTaskDetail(task_id="j-1", project_id="prj-a",
                                custom_properties={"gantt": {"type": "jalon"}}))
    base.commit()

    resultat = projection.charger(base, "prj-a")
    assert resultat.jalons == ("j-1",)
    jalon = resultat.instantane.taches[0]
    assert (jalon.type, jalon.duree) == ("jalon", 0)
    tableau = {ligne["cle"]: ligne for ligne in resultat.pour_tableau()["taches"]}
    export = {ligne["cle"]: ligne for ligne in resultat.pour_export()["taches"]}
    assert tableau["j-1"]["jalon"] is True
    assert "j-1" in export


def test_dates_et_duree_ouvree(session):
    base, _ = session
    projet(base)
    tache(base, "t-1", "prj-a", debut="2026-11-27", fin="2026-11-30")
    base.add(PlanningTaskDetail(task_id="t-1", project_id="prj-a",
                                constraint_date="2026-11-27", constraint_code=1))
    base.commit()

    resultat = projection.charger(base, "prj-a")
    tache_lue = resultat.instantane.taches[0]
    # 27 et 30 novembre : deux jours ouvrés, le week-end est chômé.
    assert tache_lue.duree == 2
    assert resultat.instantane.calendrier.fin_affichee(tache_lue.debut, tache_lue.duree) \
        == "2026-11-30"
    assert resultat.pour_assistant()["taches"][0]["raison"] == "contrainte"


def test_calendrier_du_projet_et_feries(session):
    base, _ = session
    projet(base)
    tache(base, "t-1", "prj-a", debut="2026-11-23", fin="2026-11-27")
    base.add(PlanningCalendar(id="cal-1", project_id="prj-a", name="Standard",
                              week={"lundi": True, "mardi": True, "mercredi": True,
                                    "jeudi": True, "vendredi": True, "samedi": False,
                                    "dimanche": False},
                              holidays=["2026-11-25"]))
    base.add(ProjectPlanningState(project_id="prj-a", revision=4,
                                  excluded_dates=["2026-12-24"]))
    base.commit()

    resultat = projection.charger(base, "prj-a")
    assert resultat.revision == 4
    assert resultat.instantane.calendrier.feries == ("2026-11-25", "2026-12-24")
    # 23, 24, 26, 27 : le 25 est férié.
    assert resultat.instantane.taches[0].duree == 4


def test_graphe_et_affectations(session):
    base, _ = session
    projet(base)
    tache(base, "t-1", "prj-a", debut="2026-11-24", fin="2026-11-26")
    tache(base, "t-2", "prj-a", debut="2026-11-27", fin="2026-11-30")
    base.add_all([PlanningTaskDetail(task_id="t-1", project_id="prj-a"),
                  PlanningTaskDetail(task_id="t-2", project_id="prj-a")])
    base.add(PlanningResource(id="res-1", project_id="prj-a", name="Camille",
                              role="Concepteur"))
    base.commit()
    base.add(PlanningTaskEdge(project_id="prj-a", predecessor_task_id="t-1",
                              successor_task_id="t-2", link_type=2, lag_days=-1,
                              hardness="souple"))
    base.add(PlanningAllocation(project_id="prj-a", task_id="t-1", resource_id="res-1",
                                load_percent=50.0, responsible=True))
    base.add(PlanningAbsence(resource_id="res-1", start_date="2026-11-23",
                             end_date="2026-11-25"))
    base.commit()

    resultat = projection.charger(base, "prj-a")
    lien = resultat.instantane.liens[0]
    assert (lien.predecesseur, lien.successeur, lien.decalage, lien.fermete) == \
        ("t-1", "t-2", -1, "souple")
    assert resultat.instantane.affectations[0].charge == 50.0
    assert resultat.instantane.absences[0].debut == "2026-11-23"
    assert resultat.instantane.valider() == ()


def test_projection_ciblee_sans_donnees_financieres(session):
    base, _ = session
    projet(base)
    tache(base, "t-1", "prj-a", debut="2026-11-24", fin="2026-11-26")
    resultat = projection.charger(base, "prj-a")
    tableau = resultat.pour_tableau()
    assert set(tableau) == {"revision", "taches", "alertes_bloquantes"}
    assert set(tableau["taches"][0]) == {"cle", "nom", "debut", "fin_affichee", "duree",
                                         "jalon", "parent", "avancement", "priorite"}
    export = resultat.pour_export()
    assert export["format"] == domain.PROJECTION
    assert export["origine"] == "kiara"


def test_etat_commun_sur_un_projet_mixte(session):
    base, _ = session
    projet(base)
    tache(base, "groupe", "prj-a", "Phase")
    tache(base, "lot", "prj-a", "Lot de travaux", "2026-11-23", "2026-11-27")
    tache(base, "archivee", "prj-a", "Ancienne tâche", "2026-11-23", "2026-11-27")
    base.get(TaskPlan, "lot").priority = "urgent"
    base.get(TaskPlan, "lot").parent_task_id = "groupe"
    base.get(TaskPlan, "archivee").active = False
    base.add_all([
        PlanningTaskDetail(task_id="groupe", project_id="prj-a",
                           custom_properties={"gantt": {"type": "groupe"}}),
        PlanningTaskDetail(task_id="lot", project_id="prj-a", start_date="2026-12-01",
                           custom_properties={"gantt": {"cout_manuel": "54.00"}}),
        Milestone(id="jalon", project_id="prj-a", title="Revue",
                  contractual_date="2026-12-04", forecast_date="2026-11-27"),
        Milestone(id="historique", project_id="prj-a", title="Échéance historique",
                  due_date="2026-12-18"),
        PlanningResource(id="res-1", project_id="prj-a", name="Camille",
                         role="Concepteur", rates={"standard": 40.5}, active=False),
        PlanningCalendar(id="cal-1", project_id="prj-a", name="Annexe",
                         week={"samedi": True}),
        PlanningCalendar(id="cal-2", project_id="prj-a", name="Standard",
                         week={"samedi": False}),
        ProjectPlanningState(project_id="prj-a", revision=8,
                             excluded_dates=["2026-11-25"]),
    ])
    base.flush()
    base.add_all([
        PlanningAllocation(project_id="prj-a", task_id="lot", resource_id="res-1",
                           load_percent=50.0, responsible=True),
        PlanningAbsence(resource_id="res-1", start_date="2026-11-24", end_date="2026-11-24"),
        PlanningMilestoneEdge(project_id="prj-a", predecessor_id="lot", successor_id="jalon",
                              link_type=2, lag_days=0, hardness="forte"),
    ])
    base.commit()

    lecture = projection.charger(base, "prj-a")
    assert lecture.instantane.vers_dict() == legacy.instantane_projet(base, "prj-a").vers_dict()
    assert lecture.revision == 8
    taches = {tache.cle: tache for tache in lecture.instantane.taches}
    assert set(taches) == {"groupe", "lot"}
    assert (taches["lot"].parent, taches["lot"].debut, taches["lot"].duree) == (
        "groupe", "2026-11-23", 4)
    assert taches["lot"].priorite == "urgente" and taches["lot"].cout_manuel == "54.00"
    assert lecture.instantane.liens == ()
    assert lecture.instantane.ressources[0].active is False
    assert dict(lecture.instantane.ressources[0].taux) == {"standard": 40.5}
    assert len(lecture.instantane.affectations) == len(lecture.instantane.absences) == 1
    assert lecture.instantane.calendrier.feries == ("2026-11-25",)
    assert not lecture.instantane.calendrier.semaine[5]
    export = {ligne["cle"]: ligne for ligne in lecture.pour_export()["taches"]}
    tableau = {ligne["cle"]: ligne for ligne in lecture.pour_tableau()["taches"]}
    assert set(export) == set(tableau) == {"groupe", "lot"}
    assert "jalon" not in export and "historique" not in export
    assert "jalon" not in tableau and "historique" not in tableau
    assert "cout_manuel" not in tableau["lot"]


def test_projet_inconnu(session):
    base, _ = session
    with pytest.raises(LookupError):
        projection.charger(base, "prj-absent")
