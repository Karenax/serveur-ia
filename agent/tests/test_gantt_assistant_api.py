"""Routes de l'assistant : lecture, recherche, simulation, proposition (GAN-H02 à H04).

Ces tests tiennent la porte par laquelle un assistant réel atteint le planning :
le planning vient de la base, les droits sont ceux du Gantt, une proposition porte
un reçu signé et son approbation passe par la transaction commune.
"""
from __future__ import annotations

import base64
import json
import time
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db_support import configure_sqlite
from backend.app.db import Base
from backend.app.models import Milestone, MilestoneChange, Project, Task
from backend.app.project_identity_models import IDENTITY_TABLES
from backend.app.project_planning_models import (MilestonePlan, PlanningAbsence,
                                                 PlanningAllocation, PlanningCalendar,
                                                 PlanningChange, PlanningResource,
                                                 PlanningTaskDetail, PlanningMilestoneEdge, PlanningMilestoneParent, PlanningTaskEdge,
                                                 PlanningTemplate, PlanningTemplateVersion,
                                                 ProjectPlanningState, TaskPlan)
from backend.app.services.gantt import assistant_proposals
from backend.app.services.project_operator import Operator, operator_context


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
    chemin = tmp_path / 'gantt-assistant.db'
    engine = create_engine(f'sqlite:///{chemin}', connect_args={'check_same_thread': False})
    configure_sqlite(engine)
    Base.metadata.create_all(engine, tables=[
        Project.__table__, Task.__table__, Milestone.__table__, MilestoneChange.__table__,
        PlanningTemplate.__table__, PlanningTemplateVersion.__table__, TaskPlan.__table__,
        ProjectPlanningState.__table__,
        PlanningChange.__table__, PlanningTaskDetail.__table__, PlanningCalendar.__table__,
        PlanningTaskEdge.__table__, PlanningMilestoneEdge.__table__, PlanningMilestoneParent.__table__, PlanningResource.__table__, PlanningAllocation.__table__,
        PlanningAbsence.__table__, MilestonePlan.__table__, *IDENTITY_TABLES])
    factory = sessionmaker(bind=engine, autoflush=False)
    with transaction(factory) as db:
        projet = Project(code='GANTT-H', title='Projet fictif')
        db.add(projet)
        db.flush()
        tache = Task(project_id=projet.id, title='Étude')
        jalon = Milestone(project_id=projet.id, title='Livraison', forecast_date='2026-11-25')
        db.add_all([tache, jalon])
        db.flush()
        db.add(TaskPlan(task_id=tache.id, project_id=projet.id, milestone_id=jalon.id,
                        start_date='2026-11-24', end_date='2026-11-25'))
        db.add(PlanningTaskDetail(task_id=tache.id, project_id=projet.id,
                                  start_date='2026-11-24', end_date='2026-11-25'))
        identifiants = {'projet': projet.id, 'tache': tache.id, 'jalon': jalon.id}
    yield factory, identifiants
    engine.dispose()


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


def operations(ids, duree=5):
    return [{'type': 'tache_modifier', 'valeurs': {'cle': ids['tache'], 'duree': duree}}]


def route(ids, nom):
    return f"/api/v1/projects/{ids['projet']}/gantt/assistant/{nom}"


def editeur():
    return operator_context(Operator('test-assistant', 'editor'))


def lecteur():
    return operator_context(Operator('test-lecteur', 'reader'))


def test_lecture_rend_les_taches_du_planning(client):
    api, ids = client
    with editeur():
        reponse = api.post(route(ids, 'read'), json={'sections': ['taches', 'jalons']})
    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps['outil'] == 'planning_lire'
    assert corps['refus'] is None
    cles = {ligne['cle']: ligne for ligne in corps['donnees']['taches']}
    assert set(cles) == {ids['tache'], ids['jalon']}
    assert cles[ids['tache']]['nom'] == 'Étude'
    assert cles[ids['jalon']]['type'] == 'jalon'
    assert corps['revision'] == 0


def test_lecture_des_couts_sans_droit_est_refusee(client):
    api, ids = client
    with lecteur():
        reponse = api.post(route(ids, 'read'), json={'sections': ['taches'], 'avec_couts': True})
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps['refus']['code'] == 'permission'
    assert corps['donnees'] == {}


def test_lecture_d_une_section_inconnue_est_refusee(client):
    api, ids = client
    with editeur():
        reponse = api.post(route(ids, 'read'), json={'sections': ['budget']})
    assert reponse.status_code == 422
    assert 'sections inconnues' in reponse.json()['detail']


def test_recherche_retrouve_une_tache_par_terme(client):
    api, ids = client
    with editeur():
        reponse = api.post(route(ids, 'search'), json={'terme': 'étude'})
    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps['refus'] is None
    assert [candidat['cle'] for candidat in corps['donnees']['candidats']] == [ids['tache']]


def test_simulation_ne_change_pas_la_revision_du_planning(client, store):
    api, ids = client
    factory, _ = store
    with editeur():
        reponse = api.post(route(ids, 'simulate'),
                           json={'operations': operations(ids), 'libelle': 'décalage'})
    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps['refus'] is None
    assert corps['revision'] == 0
    assert corps['variantes'][0]['echeances'][0]['apres'] != corps['variantes'][0]['echeances'][0]['avant']
    with factory() as db:
        assert db.get(TaskPlan, ids['tache']).end_date == '2026-11-25'


def test_proposition_puis_approbation_ecrit_le_planning(client, store):
    api, ids = client
    factory, _ = store
    with editeur():
        proposition = api.post(route(ids, 'propose'),
                               json={'operations': operations(ids), 'intention': 'allonger',
                                     'conversation': 'conv-1'}).json()
    assert proposition['operateur'] == 'test-assistant'
    assert proposition['revision'] == 0
    assert proposition['nombre_operations'] == 1
    with editeur():
        approbation = api.post(route(ids, 'approve'),
                               json={'recu': proposition['recu'], 'conversation': 'conv-1'})
    assert approbation.status_code == 200, approbation.text
    corps = approbation.json()
    assert corps['etat'] == 'approuvee'
    assert corps['rejoue'] is False
    with factory() as db:
        assert db.get(TaskPlan, ids['tache']).end_date != '2026-11-25'
        journal = db.query(PlanningChange).filter_by(action='gantt_applied').one()
        assert journal.value['request_id'].startswith('prop-')


def test_proposition_rejouee_ne_double_pas_l_ecriture(client, store):
    api, ids = client
    factory, _ = store
    with editeur():
        proposition = api.post(route(ids, 'propose'),
                               json={'operations': operations(ids), 'intention': 'allonger'}).json()
        premier = api.post(route(ids, 'approve'), json={'recu': proposition['recu']}).json()
        second = api.post(route(ids, 'approve'), json={'recu': proposition['recu']}).json()
    assert premier['rejoue'] is False
    assert second['rejoue'] is True
    with factory() as db:
        assert db.query(PlanningChange).count() == 1


def test_recu_falsifie_est_refuse_sans_ecriture(client, store):
    api, ids = client
    factory, _ = store
    with editeur():
        proposition = api.post(route(ids, 'propose'),
                               json={'operations': operations(ids), 'intention': 'allonger'}).json()
        contenu = json.loads(base64.urlsafe_b64decode(
            proposition['recu'] + '=' * (-len(proposition['recu']) % 4)))
        contenu['charge'] = contenu['charge'].replace('allonger', 'raccourcir')
        falsifie = base64.urlsafe_b64encode(json.dumps(contenu).encode()).decode().rstrip('=')
        reponse = api.post(route(ids, 'approve'), json={'recu': falsifie})
    assert reponse.status_code == 422
    assert 'signature' in reponse.json()['detail']
    with factory() as db:
        assert db.query(PlanningChange).count() == 0
        assert db.get(TaskPlan, ids['tache']).end_date == '2026-11-25'


def test_recu_expire_est_refuse_avec_son_motif(client, store):
    api, ids = client
    factory, _ = store
    with editeur():
        proposition = api.post(route(ids, 'propose'),
                               json={'operations': operations(ids), 'intention': 'allonger'}).json()
    expiree = assistant_proposals.creer(
        projet=ids['projet'], operateur='test-assistant', conversation='',
        revision=proposition['revision'], condensat=proposition['condensat'],
        operations=operations(ids), intention='allonger',
        maintenant=time.time() - 2 * assistant_proposals.DUREE_VIE)
    with editeur():
        reponse = api.post(route(ids, 'approve'), json={'recu': expiree.recu})
    assert reponse.status_code == 410
    assert 'expiré' in reponse.json()['detail']
    with factory() as db:
        assert db.query(PlanningChange).count() == 0


def test_approbation_sans_droit_d_ecriture_est_refusee(client, store):
    api, ids = client
    factory, _ = store
    with editeur():
        proposition = api.post(route(ids, 'propose'),
                               json={'operations': operations(ids), 'intention': 'allonger'}).json()
    with lecteur():
        reponse = api.post(route(ids, 'approve'), json={'recu': proposition['recu']})
    assert reponse.status_code == 403
    with factory() as db:
        assert db.query(PlanningChange).count() == 0


def test_proposition_porte_les_lignes_et_dates_affectees(client):
    api, ids = client
    with editeur():
        proposition = api.post(route(ids, 'propose'),
                               json={'operations': operations(ids), 'intention': 'allonger'}).json()
    lignes = proposition['revue']['lignes']
    assert [ligne['cle'] for ligne in lignes] == [ids['tache']]
    ligne = lignes[0]
    assert ligne['nom'] == 'Étude'
    assert ligne['avant'] == '2026-11-25'
    assert ligne['apres'] != ligne['avant']
    assert ligne['raison'] == 'durée modifiée'
    assert proposition['revue']['tronquee'] is False
    assert proposition['revue']['refus'] is None


def test_revue_relit_un_recu_sans_rien_appliquer(client, store):
    api, ids = client
    factory, _ = store
    with editeur():
        proposition = api.post(route(ids, 'propose'),
                               json={'operations': operations(ids), 'intention': 'allonger'}).json()
        revue = api.post(route(ids, 'revue'), json={'recu': proposition['recu']})
    assert revue.status_code == 200
    corps = revue.json()
    assert corps['perimee'] is False
    assert corps['intention'] == 'allonger'
    assert [(ligne['cle'], ligne['avant'], ligne['apres']) for ligne in corps['lignes']] == [
        (ligne['cle'], ligne['avant'], ligne['apres']) for ligne in proposition['revue']['lignes']]
    with factory() as db:
        assert db.get(TaskPlan, ids['tache']).end_date == '2026-11-25'
        assert db.query(PlanningChange).count() == 0


def test_revue_d_un_recu_d_un_autre_operateur_est_refusee(client):
    api, ids = client
    with editeur():
        proposition = api.post(route(ids, 'propose'),
                               json={'operations': operations(ids), 'intention': 'allonger'}).json()
    with operator_context(Operator('test-voisin', 'editor')):
        revue = api.post(route(ids, 'revue'), json={'recu': proposition['recu']})
    assert revue.status_code == 403
    assert 'autre opérateur' in revue.json()['detail']


def test_refus_porte_son_motif_sans_rien_ecrire(client, store):
    api, ids = client
    factory, _ = store
    with editeur():
        proposition = api.post(route(ids, 'propose'),
                               json={'operations': operations(ids), 'intention': 'allonger'}).json()
        reponse = api.post(route(ids, 'refuse'),
                           json={'recu': proposition['recu'], 'motif': 'trop tard'})
    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps['etat'] == 'refusee'
    assert corps['motif'] == 'trop tard'
    with factory() as db:
        assert db.query(PlanningChange).count() == 0
        assert db.get(TaskPlan, ids['tache']).end_date == '2026-11-25'
