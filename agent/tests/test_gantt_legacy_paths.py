"""Raccords historiques : état relu, révision partagée, route (GAN-C14)."""
from contextlib import contextmanager

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db_support import configure_sqlite
from backend.app.db import Base
from backend.app.models import Milestone, MilestoneChange, Project, Task
from backend.app.project_identity_models import IDENTITY_TABLES
from backend.app.project_planning_models import (PlanningAbsence, PlanningAllocation,
                                                 PlanningCalendar, PlanningChange,
                                                 MilestonePlan, PlanningResource, PlanningTaskDetail,
                                                 PlanningMilestoneEdge, PlanningTaskEdge, PlanningTemplate,
                                                 PlanningTemplateVersion, ProjectPlanningState,
                                                 TaskPlan)
from backend.app.project_planning_schemas import TaskPlanningPatch
from backend.app.services import project_planning as planning
from backend.app.services.gantt import access, legacy, simulation
from backend.app.services.project_operator import Operator, operator_context


JOURS = ('lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche')


@contextmanager
def transaction(factory):
    with factory() as db:
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise


@pytest.fixture
def store(tmp_path):
    chemin = tmp_path / 'gantt-legacy.db'
    engine = create_engine(f'sqlite:///{chemin}', connect_args={'check_same_thread': False})
    configure_sqlite(engine)
    Base.metadata.create_all(engine, tables=[
        Project.__table__, Task.__table__, Milestone.__table__, MilestoneChange.__table__,
        PlanningTemplate.__table__, PlanningTemplateVersion.__table__, TaskPlan.__table__,
        ProjectPlanningState.__table__, PlanningChange.__table__, PlanningTaskDetail.__table__,
        MilestonePlan.__table__, PlanningCalendar.__table__, PlanningTaskEdge.__table__, PlanningMilestoneEdge.__table__,
        PlanningResource.__table__,

        PlanningAllocation.__table__, PlanningAbsence.__table__, *IDENTITY_TABLES])
    factory = sessionmaker(bind=engine, autoflush=False)
    with transaction(factory) as db:
        projet = Project(code='LEG-1', title='Projet historique')
        db.add(projet)
        db.flush()
        premiere = Task(project_id=projet.id, title='Études')
        seconde = Task(project_id=projet.id, title='Contrôle')
        cloture = Task(project_id=projet.id, title='Clôture')
        jalon = Milestone(project_id=projet.id, title='Livraison', forecast_date='2026-11-27')
        db.add_all([premiere, seconde, cloture, jalon])
        db.flush()
        calendrier = PlanningCalendar(
            project_id=projet.id, name='Standard',
            week={jour: jour not in {'samedi', 'dimanche'} for jour in JOURS},
            holidays=['2026-11-11'])
        ressource = PlanningResource(project_id=projet.id, name='Camille', role='Concepteur',
                                     phone='0600000001')
        db.add_all([calendrier, ressource])
        db.flush()
        db.add_all([
            TaskPlan(task_id=premiere.id, project_id=projet.id, start_date='2026-11-24',
                     end_date='2026-11-25', priority='high'),
            TaskPlan(task_id=seconde.id, project_id=projet.id, parent_task_id=premiere.id,
                     start_date='2026-11-26', end_date='2026-11-26'),
            TaskPlan(task_id=cloture.id, project_id=projet.id, start_date='2026-11-27',
                     end_date='2026-11-27'),
            PlanningTaskDetail(task_id=premiere.id, project_id=projet.id,
                               calendar_id=calendrier.id, start_date='2026-11-24',
                               end_date='2026-11-25', constraint_code=1,
                               constraint_date='2026-11-24'),
            PlanningTaskDetail(task_id=seconde.id, project_id=projet.id,
                               calendar_id=calendrier.id, start_date='2026-11-26',
                               end_date='2026-11-26'),
            PlanningTaskDetail(task_id=cloture.id, project_id=projet.id,
                               calendar_id=calendrier.id, start_date='2026-11-27',
                               end_date='2026-11-27'),
            PlanningTaskEdge(project_id=projet.id, predecessor_task_id=seconde.id,
                             successor_task_id=cloture.id, link_type=2, lag_days=0,
                             hardness='forte'),
        ])
        db.flush()
        db.add_all([
            PlanningAllocation(project_id=projet.id, task_id=premiere.id,
                               resource_id=ressource.id, load_percent=50.0, responsible=True),
            PlanningAbsence(resource_id=ressource.id,
                            start_date='2026-11-30', end_date='2026-12-01'),
        ])
        identifiants = {'projet': projet.id, 'premiere': premiere.id,
                        'seconde': seconde.id, 'cloture': cloture.id, 'jalon': jalon.id,
                        'ressource': ressource.id}
    yield factory, identifiants
    engine.dispose()


def test_lecture_projette_les_tables_existantes(store):
    factory, ids = store
    with factory() as db:
        instantane = legacy.instantane_projet(db, ids['projet'])
    taches = {tache.cle: tache for tache in instantane.taches}
    # Les jalons métier ne sont plus projetés : seules les tâches le sont.
    assert set(taches) == {ids['premiere'], ids['seconde'], ids['cloture']}
    assert ids['jalon'] not in taches
    assert taches[ids['premiere']].duree == 2
    assert taches[ids['premiere']].priorite == 'haute'
    assert taches[ids['premiere']].contrainte.code == 1
    assert taches[ids['seconde']].parent == ids['premiere']
    assert taches[ids['seconde']].duree == 1
    assert instantane.calendrier.feries == ('2026-11-11',)
    assert [(lien.predecesseur, lien.successeur) for lien in instantane.liens] == [
        (ids['seconde'], ids['cloture'])]
    assert instantane.affectations[0].charge == 50.0
    assert instantane.absences[0].debut == '2026-11-30'


def test_une_tache_creee_ailleurs_apparait(store):
    factory, ids = store
    with transaction(factory) as db:
        nouvelle = Task(project_id=ids['projet'], title='Action de réunion')
        db.add(nouvelle)
        db.flush()
        db.add(TaskPlan(task_id=nouvelle.id, project_id=ids['projet'],
                        start_date='2026-12-02', end_date='2026-12-03'))
        nouvelle_id = nouvelle.id
    with factory() as db:
        instantane = legacy.instantane_projet(db, ids['projet'])
    assert nouvelle_id in [tache.cle for tache in instantane.taches]


def test_une_commande_historique_perime_l_apercu(store):
    factory, ids = store
    with factory() as db:
        instantane = legacy.instantane_projet(db, ids['projet'])
    resultat = simulation.simuler(instantane, [
        {'type': 'tache_modifier', 'valeurs': {'cle': ids['premiere'], 'duree': 3}}])
    with operator_context(Operator('test-gantt', 'editor')):
        jeton = access.emettre_jeton_apercu(ids['projet'], revision=instantane.revision,
                                            condensat=resultat.condensat,
                                            engine_version=resultat.version_moteur)
    with transaction(factory) as db:
        with operator_context(Operator('test-gantt', 'editor')):
            planning.patch_task(db, ids['projet'], ids['premiere'],
                                TaskPlanningPatch(expected_revision=0, title='Études revues'))
    with factory() as db:
        assert legacy.revision_courante(db, ids['projet']) == 1
        with operator_context(Operator('test-gantt', 'editor')):
            with pytest.raises(HTTPException) as erreur:
                access.verifier_jeton_apercu(jeton, project_id=ids['projet'], revision=1,
                                             condensat=resultat.condensat)
    assert erreur.value.status_code == 409
    assert 'planning a changé' in erreur.value.detail


def test_table_des_effets_est_explicite():
    assert legacy.effet('gantt.apply') == 'calcule'
    assert legacy.effet('planning.patch_task') == 'invalide'
    assert legacy.effet('meetings.promote_action') == 'invalide'
    with pytest.raises(KeyError):
        legacy.effet('commande.inconnue')


def test_projet_inconnu_est_introuvable(store):
    factory, ids = store
    with factory() as db:
        with pytest.raises(HTTPException) as erreur:
            legacy.instantane_projet(db, 'projet-absent')
    assert erreur.value.status_code == 404


@pytest.fixture
def client(store):
    from app.main import app
    from backend.app.db import get_db
    factory, ids = store

    def isolated_db():
        with factory() as db:
            yield db

    previous = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = isolated_db
    try:
        yield TestClient(app, base_url='http://127.0.0.1:8001'), ids
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous


def test_route_state_expose_le_meme_etat(client):
    api, ids = client
    with operator_context(Operator('test-gantt', 'editor')):
        reponse = api.get(f"/api/v1/projects/{ids['projet']}/gantt/state")
    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps['revision'] == 0
    assert corps['instantane']['format'] == 'kiara.contrat-calcul/1'
    # La route ne sert que les tâches : ni jalon métier ni bloc de jalons.
    assert {tache['nom'] for tache in corps['projection']['taches']} == {
        'Études', 'Contrôle', 'Clôture'}
    assert 'Livraison' not in {tache['nom'] for tache in corps['projection']['taches']}
    assert 'jalons_metier' not in corps
    assert corps['diagnostics'] == []
