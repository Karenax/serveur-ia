"""Application d'un lot simulé : transaction, rejeu, jalons (GAN-C13)."""
from concurrent.futures import ThreadPoolExecutor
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
from backend.app.project_planning_models import (MilestonePlan, PlanningAbsence,
                                                 PlanningAllocation, PlanningCalendar,
                                                 PlanningChange, PlanningResource,
                                                 PlanningTaskDetail, PlanningMilestoneEdge, PlanningTaskEdge,
                                                 PlanningTemplate, PlanningTemplateVersion,
                                                 ProjectPlanningState, TaskPlan)
from backend.app.services.gantt import apply as gantt_apply
from backend.app.services.gantt import simulation
from backend.app.services.gantt.apply import Demande
from backend.app.services.gantt.domain import Calendrier, Instantane, Projet, Tache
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
    chemin = tmp_path / 'gantt-apply.db'
    engine = create_engine(f'sqlite:///{chemin}', connect_args={'check_same_thread': False})
    configure_sqlite(engine)
    Base.metadata.create_all(engine, tables=[
        Project.__table__, Task.__table__, Milestone.__table__, MilestoneChange.__table__,
        PlanningTemplate.__table__, PlanningTemplateVersion.__table__, TaskPlan.__table__,
        ProjectPlanningState.__table__,
        PlanningChange.__table__, PlanningTaskDetail.__table__, PlanningCalendar.__table__,
        PlanningTaskEdge.__table__, PlanningMilestoneEdge.__table__, PlanningResource.__table__, PlanningAllocation.__table__,
        PlanningAbsence.__table__, MilestonePlan.__table__, *IDENTITY_TABLES])
    factory = sessionmaker(bind=engine, autoflush=False)
    with transaction(factory) as db:
        projet = Project(code='GANTT-1', title='Projet fictif')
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


def instantane(tache_id):
    return Instantane(projet=Projet('p', 'Projet'),
                      taches=(Tache(tache_id, 'Étude', debut='2026-11-24', duree=2),),
                      calendrier=Calendrier(), revision=0)


def demande(tache_id, request_id='demande-0001', operations=None, revision=0):
    operations = operations or [{'type': 'tache_modifier',
                                 'valeurs': {'cle': tache_id, 'duree': 3}}]
    simulation_ = simulation.simuler(instantane(tache_id), operations)
    return Demande(request_id, revision, simulation_.condensat, simulation_.version_moteur,
                   instantane(tache_id), tuple(operations))


def appliquer(factory, projet, demande_):
    with transaction(factory) as db:
        with operator_context(Operator('test-gantt', 'editor')):
            return gantt_apply.appliquer(db, projet, demande_)


def test_application_ecrit_dates_journal_et_preuve(store):
    factory, ids = store
    resultat = appliquer(factory, ids['projet'], demande(ids['tache']))
    assert resultat['revision'] == 1
    assert resultat['changes']['condensat'] == demande(ids['tache']).expected_preview_sha256
    with factory() as db:
        plan = db.get(TaskPlan, ids['tache'])
        detail = db.get(PlanningTaskDetail, ids['tache'])
        jalon = db.get(Milestone, ids['jalon'])
        assert (plan.start_date, plan.end_date) == ('2026-11-24', '2026-11-26')
        assert (detail.start_date, detail.end_date) == ('2026-11-24', '2026-11-26')
        # Le jalon n'est plus daté par l'application : ses dates se gèrent
        # depuis les échéances du projet.
        assert jalon.forecast_date == '2026-11-25'
        assert db.query(MilestoneChange).count() == 0
        journal = db.query(PlanningChange).filter_by(action='gantt_applied').one()
        assert journal.revision == 1
        assert journal.value['request_id'] == 'demande-0001'
        assert journal.previous['dates'][ids['tache']]['fin'] == '2026-11-25'
        assert journal.value['dates'][ids['tache']]['fin'] == '2026-11-26'


def test_index_du_journal_couvre_le_projet_et_la_cle_de_rejeu():
    from backend.app.db import engine

    with engine.connect() as db:
        rows = db.exec_driver_sql(
            "EXPLAIN QUERY PLAN SELECT id FROM project_planning_changes "
            "WHERE project_id=? AND action=? AND json_extract(value, '$.request_id')=?",
            ("projet-fictif", "gantt_applied", "commande-fictive"))
        assert any("gantt_change_request" in row[3] and "<expr>=?" in row[3] for row in rows)


def test_rejeu_du_meme_identifiant_ne_reecrit_rien(store):
    factory, ids = store
    premier = appliquer(factory, ids['projet'], demande(ids['tache']))
    second = appliquer(factory, ids['projet'], demande(ids['tache']))
    assert second['rejoue'] is True
    assert second['revision'] == premier['revision'] == 1
    with factory() as db:
        assert db.query(PlanningChange).count() == 1
        assert db.query(MilestoneChange).count() == 0


def test_identifiant_reutilise_avec_un_autre_lot_est_refuse(store):
    factory, ids = store
    appliquer(factory, ids['projet'], demande(ids['tache']))
    autre = demande(ids['tache'], operations=[{'type': 'tache_modifier',
                                               'valeurs': {'cle': ids['tache'], 'duree': 5}}])
    with pytest.raises(HTTPException) as erreur:
        appliquer(factory, ids['projet'], autre)
    assert erreur.value.status_code == 409
    assert 'déjà utilisé' in erreur.value.detail


def test_apercu_different_est_refuse_sans_ecriture(store):
    factory, ids = store
    simulation_ = simulation.simuler(instantane(ids['tache']), [
        {'type': 'tache_modifier', 'valeurs': {'cle': ids['tache'], 'duree': 3}}])
    fausse = Demande('demande-0002', 0, 'a' * 64, simulation_.version_moteur,
                     instantane(ids['tache']),
                     ({'type': 'tache_modifier', 'valeurs': {'cle': ids['tache'], 'duree': 3}},))
    with pytest.raises(HTTPException) as erreur:
        appliquer(factory, ids['projet'], fausse)
    assert erreur.value.status_code == 409
    assert 'Aperçu différent' in erreur.value.detail
    with factory() as db:
        assert db.get(TaskPlan, ids['tache']).end_date == '2026-11-25'
        assert db.query(PlanningChange).count() == 0


def test_revision_depassee_est_refusee(store):
    factory, ids = store
    with pytest.raises(HTTPException) as erreur:
        appliquer(factory, ids['projet'], demande(ids['tache'], revision=7))
    assert erreur.value.status_code == 409
    with factory() as db:
        assert db.get(ProjectPlanningState, ids['projet']) is None


def test_lecture_seule_refusee(store):
    factory, ids = store
    with pytest.raises(HTTPException) as erreur:
        with transaction(factory) as db:
            with operator_context(Operator('lecteur', 'reader')):
                gantt_apply.appliquer(db, ids['projet'], demande(ids['tache']))
    assert erreur.value.status_code == 403
    with factory() as db:
        assert db.get(TaskPlan, ids['tache']).end_date == '2026-11-25'


def test_echec_au_milieu_du_lot_ne_laisse_aucune_ecriture(store, monkeypatch):
    factory, ids = store

    def echouer(*args, **kwargs):
        raise RuntimeError('échec simulé')

    monkeypatch.setattr('backend.app.services.gantt.apply_structure.enregistrer_calendrier',
                        echouer)
    with pytest.raises(RuntimeError):
        appliquer(factory, ids['projet'], demande(ids['tache'], request_id='demande-0003'))
    with factory() as db:
        assert db.get(TaskPlan, ids['tache']).end_date == '2026-11-25'
        assert db.get(ProjectPlanningState, ids['projet']) is None
        assert db.query(PlanningChange).count() == 0


def test_deux_editeurs_concurrents_un_seul_gagne(store):
    factory, ids = store

    def ecrire(request_id):
        try:
            appliquer(factory, ids['projet'], demande(ids['tache'], request_id=request_id))
            return 200
        except HTTPException as erreur:
            return erreur.status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        assert sorted(executor.map(ecrire, ['demande-0004', 'demande-0005'])) == [200, 409]
    with factory() as db:
        assert db.get(TaskPlan, ids['tache']).end_date == '2026-11-26'
        assert db.query(PlanningChange).count() == 1


def test_creation_avec_parent_inconnu_est_refusee(store):
    """Un parent qui n'existe pas dans le projet fait refuser le lot entier."""
    factory, ids = store
    operations = [{'type': 'tache_creer', 'valeurs': {'cle': 'gan-enfant',
                                                      'nom': 'Enfant',
                                                      'debut': '2026-11-24', 'duree': 1,
                                                      'parent': 'gan-parent-absent'}}]
    simulation_ = simulation.simuler(instantane(ids['tache']), operations)
    demande_ = Demande('demande-parent', 0, simulation_.condensat,
                       simulation_.version_moteur, instantane(ids['tache']),
                       tuple(operations))
    with pytest.raises(HTTPException) as erreur:
        appliquer(factory, ids['projet'], demande_)
    assert erreur.value.status_code == 422
    assert 'parent' in erreur.value.detail
    with factory() as db:
        assert db.query(PlanningChange).count() == 0
        assert db.get(Task, 'gan-enfant') is None


def test_import_gan_applique_cree_taches_ressources_et_affectations(store):
    """Un aperçu d'import `.gan` s'applique et écrit sa structure (D11, I04-6 levé)."""
    from pathlib import Path as _Path
    from backend.app.services.gantt.gan.import_service import apercu_import

    factory, ids = store
    fixtures = _Path(__file__).parent / 'fixtures' / 'gantt' / 'resources'
    apercu = apercu_import((fixtures / 'r1-ressources-entree.gan').read_bytes(),
                           mode='nouveau')
    operations = tuple(apercu.operations)
    simulation_ = simulation.simuler(instantane(ids['tache']), operations)
    demande_ = Demande('demande-import', 0, simulation_.condensat,
                       simulation_.version_moteur, instantane(ids['tache']), operations)
    cles_taches = [operation['valeurs']['cle'] for operation in operations
                   if operation['type'] == 'tache_creer']
    cles_ressources = [operation['valeurs']['cle'] for operation in operations
                       if operation['type'] == 'ressource']
    resultat = appliquer(factory, ids['projet'], demande_)
    assert resultat['revision'] == 1
    with factory() as db:
        assert all(db.get(Task, cle) is not None for cle in cles_taches)
        assert all(db.get(PlanningTaskDetail, cle) is not None for cle in cles_taches)
        assert all(db.get(PlanningResource, cle) is not None for cle in cles_ressources)
        assert db.query(PlanningAllocation).count() == 2
        journal = db.query(PlanningChange).filter_by(action='gantt_applied').one()
        assert journal.value['structure']['taches'] == 2
        assert journal.value['structure']['ressources'] == 2
        assert journal.value['structure']['affectations'] == 2


def test_import_gan_aligne_le_statut_metier_sur_l_avancement(store):
    """Un .gan importé laisse le cockpit cohérent : 100 terminé, 1..99 en cours, 0 à faire."""
    from backend.app.services import project_cockpit
    from backend.app.services.gantt.gan.import_service import apercu_import

    factory, ids = store
    contenu = (b'<project version="3.3.3330" locale="fr_FR"><tasks>'
               b'<task id="1" name="Terminee" start="2026-11-24" duration="2" complete="100"/>'
               b'<task id="2" name="En cours" start="2026-11-24" duration="2" complete="40"/>'
               b'<task id="3" name="A faire" start="2026-11-25" duration="2" complete="0"/>'
               b'</tasks></project>')
    operations = tuple(apercu_import(contenu, mode='nouveau').operations)
    appliquer(factory, ids['projet'], demande_lot(ids, operations, 'import-statuts'))
    with factory() as db:
        statuts = {row.title: row.status for row in
                   db.query(Task).filter(Task.title.in_(['Terminee', 'En cours', 'A faire']))}
        assert statuts == {'Terminee': 'done', 'En cours': 'in_progress', 'A faire': 'todo'}
        # Le cockpit ne relance pas une tâche terminale dans ses échéances.
        echeances = {ligne['title']: ligne['status']
                     for ligne in project_cockpit._deadlines(db, ids['projet'])}
        assert 'Terminee' not in echeances
        assert echeances['En cours'] == 'in_progress' and echeances['A faire'] == 'todo'


def test_avancement_modifie_synchronise_le_statut_metier(client, store):
    """Une modification d'avancement dans le diagramme met le statut métier à jour."""
    http, ids = client
    factory, _ = store
    chemin = f"/api/v1/projects/{ids['projet']}/gantt"
    with operator_context(Operator('test-gantt', 'owner')):
        _appliquer_depuis_etat(http, chemin, [
            {'type': 'tache_modifier', 'valeurs': {'cle': ids['tache'], 'avancement': 30}},
        ], 'avancement-en-cours')
    with factory() as db:
        assert db.get(Task, ids['tache']).status == 'in_progress'
    with operator_context(Operator('test-gantt', 'owner')):
        etat = _appliquer_depuis_etat(http, chemin, [
            {'type': 'tache_modifier', 'valeurs': {'cle': ids['tache'], 'avancement': 100}},
        ], 'avancement-termine')
    with factory() as db:
        assert db.get(Task, ids['tache']).status == 'done'
    assert next(t['avancement'] for t in etat['instantane']['taches']
                if t['cle'] == ids['tache']) == 100


@pytest.mark.parametrize('etat_humain', ['blocked', 'cancelled'])
def test_avancement_ne_reveille_pas_un_etat_humain(store, etat_humain):
    """Bloqué ou annulé dans le cockpit reste tel quel malgré l'avancement du fichier."""
    factory, ids = store
    with transaction(factory) as db:
        db.get(Task, ids['tache']).status = etat_humain
    operations = [{'type': 'tache_modifier',
                   'valeurs': {'cle': ids['tache'], 'avancement': 100}}]
    appliquer(factory, ids['projet'], demande_lot(ids, operations, 'avancement-etat-humain'))
    with factory() as db:
        assert db.get(Task, ids['tache']).status == etat_humain


def test_edition_sans_avancement_ne_change_pas_le_statut(store):
    """Une édition de titre ou de durée ne défait pas un statut posé par une personne."""
    factory, ids = store
    with transaction(factory) as db:
        db.get(Task, ids['tache']).status = 'done'
    operations = [{'type': 'tache_modifier',
                   'valeurs': {'cle': ids['tache'], 'nom': 'Revue', 'duree': 3}}]
    appliquer(factory, ids['projet'], demande_lot(ids, operations, 'edition-sans-avancement'))
    with factory() as db:
        tache = db.get(Task, ids['tache'])
        assert (tache.status, tache.title) == ('done', 'Revue')


def test_import_gan_ignore_les_jalons_sans_perdre_les_taches():
    """Le jalon d'un fichier reste dans le format mais n'entre pas dans le projet."""
    from pathlib import Path as _Path
    from backend.app.services.gantt.gan.import_service import apercu_import

    fixture = _Path(__file__).parent / 'fixtures/gantt/scheduling/m6-fs-jalon-sortie.gan'
    apercu = apercu_import(fixture.read_bytes(), mode='nouveau')
    creees = [operation['valeurs'] for operation in apercu.operations
              if operation['type'] == 'tache_creer']
    assert [valeurs['nom'] for valeurs in creees] == ['t0']
    assert all(valeurs.get('type') != 'jalon' for valeurs in creees)
    assert any('jalon' in ligne for ligne in apercu.rapport)


def test_lot_importe_avec_jalon_refuse_a_l_application(store):
    """Un format d'échange peut proposer un jalon : le serveur refuse le lot entier."""
    from backend.app.services.gantt.exchange import format_imports

    factory, ids = store
    contenu = ('cle;nom;type;debut;duree\n'
               '1;Cadrage;tache;2027-02-15;5\n'
               '2;Jalon;jalon;2027-02-20;0\n')
    operations = tuple(format_imports.proposer(contenu, 'csv').operations)
    demande_ = demande_lot(ids, operations, 'demande-jalon-format')
    with pytest.raises(HTTPException) as refus:
        appliquer(factory, ids['projet'], demande_)
    assert refus.value.status_code == 422
    assert 'échéances du projet' in refus.value.detail
    with factory() as db:
        assert db.get(Task, 'csv-1') is None
        assert db.get(Milestone, 'csv-2') is None
        assert db.query(PlanningChange).count() == 0


def test_calendrier_applique_ecrit_semaine_et_feries(store):
    """Une opération calendrier écrit la semaine type et les fériés (F09, I04-4)."""
    factory, ids = store
    operations = [{'type': 'calendrier',
                   'valeurs': {'semaine': [True, True, True, True, True, True, False],
                               'feries': ['2026-12-25']}}]
    resultat = appliquer(factory, ids['projet'], demande_lot(ids, operations,
                                                             'demande-calendrier'))
    assert resultat['revision'] == 1
    with factory() as db:
        row = db.query(PlanningCalendar).filter_by(project_id=ids['projet']).one()
        assert row.name == 'Standard'
        assert row.week['samedi'] is True
        assert row.holidays == ['2026-12-25']
        assert row.revision == 1
        journal = db.query(PlanningChange).filter_by(action='gantt_applied').one()
        assert journal.value['structure']['calendrier'] is True


def test_calendrier_inchange_n_ecrit_rien(store):
    """Un lot qui ne touche pas au calendrier ne crée pas de ligne."""
    factory, ids = store
    appliquer(factory, ids['projet'], demande(ids['tache']))
    with factory() as db:
        assert db.query(PlanningCalendar).count() == 0


def test_demande_invalide_est_refusee(store):
    factory, ids = store
    with pytest.raises(Exception):
        with transaction(factory) as db:
            with operator_context(Operator('test-gantt', 'editor')):
                gantt_apply.appliquer(db, ids['projet'], {'request_id': 'x'})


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


def charge_http(demande_):
    return {'instantane': demande_.instantane.vers_dict(),
            'operations': [dict(valeur) for valeur in demande_.operations],
            'request_id': demande_.request_id,
            'expected_revision': demande_.expected_revision,
            'expected_preview_sha256': demande_.expected_preview_sha256,
            'engine_version': demande_.engine_version}


def _appliquer_depuis_etat(client, chemin, operations, identifiant, **options):
    etat = client.get(f"{chemin}/state").json()
    corps = {"instantane": etat["instantane"], "operations": operations,
             "expected_revision": etat["revision"]}
    simulation_http = client.post(f"{chemin}/simulate", json=corps)
    assert simulation_http.status_code == 200, simulation_http.text
    resultat = simulation_http.json()
    corps.update(request_id=identifiant, expected_preview_sha256=resultat["preview_sha256"],
                 engine_version=resultat["engine_version"], **options)
    application = client.post(f"{chemin}/apply", json=corps)
    assert application.status_code == 200, application.text
    return client.get(f"{chemin}/state").json()


def test_jalons_metier_masques_du_diagramme_projet(client, store):
    """Un jalon métier historique n'appartient plus aux commandes du diagramme."""
    http, _ = client
    factory, _ = store
    with operator_context(Operator("test-gantt", "owner")):
        with transaction(factory) as db:
            projet = Project(code="JALON-MASQUE", title="Projet fictif")
            db.add(projet)
            db.flush()
            identifiant = projet.id
            tache = Task(project_id=identifiant, title="Lot de travaux")
            jalon = Milestone(project_id=identifiant, title="Revue",
                              forecast_date="2026-12-01")
            db.add_all([tache, jalon])
            db.flush()
            tache_id, jalon_id = tache.id, jalon.id
        chemin = f"/api/v1/projects/{identifiant}/gantt"
        etat = http.get(f"{chemin}/state").json()
        cles = {tache["cle"] for tache in etat["instantane"]["taches"]}
        assert tache_id in cles and jalon_id not in cles
        assert all(tache["type"] != "jalon" for tache in etat["instantane"]["taches"])
        assert "jalons_metier" not in etat
        # Une commande sur ce jalon est refusée : il n'est plus une cible connue.
        refuse = http.post(f"{chemin}/simulate", json={
            "instantane": etat["instantane"], "expected_revision": etat["revision"],
            "operations": [{"type": "tache_modifier",
                            "valeurs": {"cle": jalon_id, "debut": "2026-12-02"}}],
        })
        assert refuse.status_code == 422
        assert "inconnue" in refuse.json()["detail"]


def test_jalons_projet_refuses_par_les_commandes_du_diagramme(client, store):
    """Un jalon projet ne se crée, ne se convertit ni ne se date plus depuis le diagramme."""
    http, ids = client
    factory, _ = store
    chemin = f"/api/v1/projects/{ids['projet']}/gantt"
    with operator_context(Operator("test-gantt", "owner")):
        etat = http.get(f"{chemin}/state").json()
        jalon = ids["jalon"]
        # Le jalon métier n'est plus une cible : l'aperçu le dit avant l'écriture.
        apercu_refuse = http.post(f"{chemin}/simulate", json={
            "instantane": etat["instantane"], "expected_revision": etat["revision"],
            "operations": [{"type": "tache_modifier",
                            "valeurs": {"cle": jalon, "priorite": "haute"}}],
        })
        assert apercu_refuse.status_code == 422
        assert "inconnue" in apercu_refuse.json()["detail"]

        # Création et conversion en jalon : l'aperçu passe, l'écriture refuse.
        tentatives = (
            {"type": "tache_creer", "valeurs": {
                "cle": "jalon-libre-test", "nom": "Livraison libre", "type": "jalon",
                "duree": 0, "debut": "2026-12-01"}},
            {"type": "tache_modifier", "valeurs": {"cle": ids["tache"], "type": "jalon"}},
        )
        for index, operation in enumerate(tentatives):
            operations = [operation]
            apercu = http.post(f"{chemin}/simulate", json={
                "instantane": etat["instantane"], "expected_revision": etat["revision"],
                "operations": operations,
            })
            assert apercu.status_code == 200, apercu.text
            resultat = apercu.json()
            refuse = http.post(f"{chemin}/apply", json={
                "instantane": etat["instantane"], "operations": operations,
                "expected_revision": etat["revision"],
                "request_id": f"refus-jalon-00{index}",
                "expected_preview_sha256": resultat["preview_sha256"],
                "engine_version": resultat["engine_version"],
            })
            assert refuse.status_code == 422, refuse.text
            assert "échéances du projet" in refuse.json()["detail"]
        with factory() as db:
            assert db.query(MilestoneChange).count() == 0
            assert db.get(Milestone, jalon).forecast_date == "2026-11-25"
            assert db.get(Milestone, "jalon-libre-test") is None
        # Une édition de tâche ordinaire reste appliquée et n'écrit aucune date de jalon.
        _appliquer_depuis_etat(http, chemin, [
            {"type": "tache_modifier", "valeurs": {"cle": ids["tache"], "duree": 3}},
        ], "edition-tache-sans-jalon")
        with factory() as db:
            assert db.query(MilestoneChange).count() == 0
            journal = (db.query(PlanningChange).filter_by(action="gantt_applied")
                       .order_by(PlanningChange.revision.desc()).first())
            assert journal.value["request_id"] == "edition-tache-sans-jalon"
            assert journal.previous["dates"][ids["tache"]]["fin"] == "2026-11-25"
            assert journal.value["dates"][ids["tache"]]["fin"] == "2026-11-26"


def test_titre_et_avancement_survivent_a_une_nouvelle_lecture(client):
    http, ids = client
    chemin = f"/api/v1/projects/{ids['projet']}/gantt"
    with operator_context(Operator("test-gantt", "owner")):
        etat = _appliquer_depuis_etat(http, chemin, [
            {"type": "tache_modifier", "valeurs": {"cle": ids["tache"], "nom": "Revue",
                                                  "avancement": 55, "priorite": "haute"}},
        ], "persistance-metier")
    tache = next(t for t in etat["instantane"]["taches"] if t["cle"] == ids["tache"])
    assert etat["revision"] == 1
    assert (tache["nom"], tache["avancement"], tache["priorite"]) == ("Revue", 55, "haute")


def test_annulation_publiee_est_reversible_et_tracee(client):
    http, ids = client
    chemin = f"/api/v1/projects/{ids['projet']}/gantt"
    with operator_context(Operator("test-gantt", "owner")):
        etat = _appliquer_depuis_etat(http, chemin, [
            {"type": "tache_modifier", "valeurs": {"cle": ids["tache"], "nom": "Revue"}},
        ], "modification-avant-annulation")
        assert etat["annulation_disponible"]
        annulation = http.get(f"{chemin}/undo").json()
        etat = _appliquer_depuis_etat(http, chemin, annulation["operations"],
                                     "annulation-publiee", annulation_de=annulation["id"])
        assert etat["revision"] == 2
        assert next(t["nom"] for t in etat["instantane"]["taches"] if t["cle"] == ids["tache"]) == "Étude"
        journal = http.get(f"/api/v1/projects/{ids['projet']}/planning/history").json()["items"]
        assert journal[0]["action"] == "gantt_applied"
        detail = http.get(f"/api/v1/projects/{ids['projet']}/planning/history/{journal[0]['id']}").json()
        assert detail["value"]["annulation_de"] == annulation["id"]


def test_import_jalon_lie_et_reimport_modifie_depuis_http(client):
    from pathlib import Path
    fixture = Path(__file__).parent / "fixtures/gantt/scheduling/m6-fs-jalon-sortie.gan"
    http, ids = client
    chemin = f"/api/v1/projects/{ids['projet']}/gantt"

    def import_preview(contenu, mode):
        reponse = http.post(f"{chemin}/imports/preview", data={"mode": mode},
                            files={"fichier": ("planning.gan", contenu)})
        assert reponse.status_code == 200, reponse.text
        return reponse.json()["operations"]

    contenu = fixture.read_bytes()
    with operator_context(Operator("test-gantt", "owner")):
        operations = import_preview(contenu, "fusion")
        # Le jalon du fichier n'est plus importé, mais la tâche qui le précède
        # reste créée : un import ne perd aucune tâche.
        assert any(op["type"] == "tache_creer" and op["valeurs"]["nom"] == "t0"
                   for op in operations)
        assert all(op["valeurs"].get("type") != "jalon" for op in operations)
        etat = _appliquer_depuis_etat(http, chemin, operations, "import-jalon-ignore")
        assert any(t["nom"] == "t0" for t in etat["instantane"]["taches"])
        assert etat["instantane"]["liens"] == []
        assert all(op["type"] != "tache_creer" for op in import_preview(contenu, "fusion"))
        modifie = contenu.replace(b'start="2026-11-24"', b'start="2026-12-07"')
        dates = import_preview(modifie, "dates_seules")
        assert dates and all(op["type"] == "tache_modifier" for op in dates)
        etat = _appliquer_depuis_etat(http, chemin, dates, "reimport-jalon-ignore")
    importee = next(t for t in etat["instantane"]["taches"] if t["nom"] == "t0")
    assert importee["debut"] == "2026-12-07"
    assert etat["instantane"]["liens"] == []


def test_import_gan_conserve_ordre_et_duree_du_groupe_au_reexport(client):
    from xml.etree import ElementTree

    http, ids = client
    chemin = f"/api/v1/projects/{ids['projet']}/gantt"
    contenu = b"""<project version="3.3.3330" locale="fr_FR"><tasks>
        <task id="8" uid="racine-z" name="Z" start="2026-11-24" duration="1"/>
        <task id="2" uid="racine-a" name="A" start="2026-11-25" duration="3">
            <task id="7" uid="enfant-z" name="Enfant Z" start="2026-11-25" duration="1"/>
            <task id="3" uid="enfant-a" name="Enfant A" start="2026-11-27" duration="1"/>
        </task>
    </tasks></project>"""

    def apercu(mode):
        resultat = http.post(f"{chemin}/imports/preview", data={"mode": mode},
                             files={"fichier": ("planning.gan", contenu)})
        assert resultat.status_code == 200, resultat.text
        return resultat.json()["operations"]

    with operator_context(Operator("test-gantt", "owner")):
        etat = _appliquer_depuis_etat(http, chemin, apercu("fusion"), "import-groupe-ordre")
        assert apercu("fusion") == apercu("dates_seules") == []
        export = http.post(f"{chemin}/exports/gan", json={
            "instantane": etat["instantane"], "expected_revision": etat["revision"],
        })
    assert export.status_code == 200, export.text
    taches = ElementTree.fromstring(export.content).findall("./tasks/task")
    assert [t.attrib["name"] for t in taches] == ["Étude", "Z", "A"]
    groupe = taches[2]
    assert groupe.attrib["start"] == "2026-11-25" and groupe.attrib["duration"] == "3"
    assert [t.attrib["name"] for t in groupe.findall("task")] == ["Enfant Z", "Enfant A"]


def test_csv_importe_dans_l_erp_sans_doublon(client):
    http, ids = client
    chemin = f"/api/v1/projects/{ids['projet']}/gantt"
    fichier = b"cle;nom;debut;duree\n12345678-1234-1234-1234-123456789abc;Cadrage;2027-02-15;5\n"

    def apercu():
        reponse = http.post(f"{chemin}/imports/format/preview", data={"format": "csv"},
                            files={"fichier": ("planning.csv", fichier)})
        assert reponse.status_code == 200, reponse.text
        return reponse.json()["operations"]

    with operator_context(Operator("test-gantt", "owner")):
        etat = _appliquer_depuis_etat(http, chemin, apercu(), "import-csv-0001")
        assert apercu() == []
    assert any(t["nom"] == "Cadrage" for t in etat["instantane"]["taches"])


def test_archiver_retire_la_tache_du_diagramme(client, store):
    http, ids = client
    chemin = f"/api/v1/projects/{ids['projet']}/gantt"
    with operator_context(Operator("test-gantt", "owner")):
        etat = _appliquer_depuis_etat(http, chemin, [
            {"type": "tache_archiver", "valeurs": {"cles": [ids["tache"]]}},
        ], "archiver-tache-0001")
    assert all(t["cle"] != ids["tache"] for t in etat["instantane"]["taches"])
    factory, _ = store
    with factory() as db:
        assert db.get(Task, ids["tache"]).title == "Étude"
        assert db.get(TaskPlan, ids["tache"]).active is False


def test_route_apply_applique_puis_rejoue(client):
    client, ids = client
    chemin = f"/api/v1/projects/{ids['projet']}/gantt"
    with operator_context(Operator('test-gantt', 'editor')):
        avant = Instantane.depuis_dict(client.get(f"{chemin}/state").json()["instantane"])
    operations = ({"type": "tache_modifier", "valeurs": {"cle": ids["tache"], "duree": 3}},)
    apercu = simulation.simuler(avant, operations)
    corps = charge_http(Demande("demande-0100", avant.revision, apercu.condensat,
                                apercu.version_moteur, avant, operations))
    with operator_context(Operator('test-gantt', 'editor')):
        reponse = client.post(f"/api/v1/projects/{ids['projet']}/gantt/apply", json=corps)
        assert reponse.status_code == 200, reponse.text
        assert reponse.json()['revision'] == 1
        rejeu = client.post(f"/api/v1/projects/{ids['projet']}/gantt/apply", json=corps)
    assert rejeu.status_code == 200
    assert rejeu.json()['rejoue'] is True


def test_webdav_relit_la_version_et_refuse_un_remplacement_perime(client, monkeypatch):
    from backend.app.routers import project_gantt_remote as routes

    http, ids = client
    chemin = f"/api/v1/projects/{ids['projet']}/gantt/remote"
    racine = "https://webdav.example/plans"
    dossier = f"{racine}/{ids['projet']}/"
    appels = []

    class Transport:
        def demander(self, methode, url, *, contenu=None, entetes=None):
            appels.append((methode, url, entetes))
            if methode == "PROPFIND":
                return 207, {}, (
                    f"<multistatus><href>{dossier}planning.gan</href>"
                    "<href>https://autre.example/document.gan</href></multistatus>"
                ).encode()
            if methode == "GET":
                return 200, {"ETag": '"version-1"'}, b"<project/>"
            if entetes.get("If-Match") == '"version-1"':
                return 412, {}, b""
            assert entetes["If-None-Match"] == "*"
            assert contenu.startswith(b"<?xml")
            return 201, {"ETag": '"copie-1"'}, b""

    monkeypatch.setenv("KIARA_GANTT_WEBDAV_URL", racine)
    monkeypatch.setattr(routes.remote_files, "TransportHttp", lambda _: Transport())
    with operator_context(Operator("test-gantt", "owner")):
        liste = http.get(chemin)
        assert liste.json()["fichiers"] == [
            {"nom": "planning.gan", "url": "planning.gan", "etag": None},
        ]
        lecture = http.get(f"{chemin}/file", params={"nom": "planning.gan"})
        assert lecture.status_code == 200 and lecture.headers["etag"] == '"version-1"'
        retour = http.post(chemin, json={
            "nom": "planning.gan", "etag": lecture.headers["etag"], "expected_revision": 0,
        })
        assert retour.status_code == 409 and retour.json()["detail"]["code"] == "conflit"
        copie = http.post(chemin, json={"copie": True, "expected_revision": 0})
        assert copie.status_code == 200 and copie.json()["nom"].endswith(".gan")
    assert all(url.startswith(dossier) for _, url, _ in appels)


def test_route_apply_refuse_un_apercu_perime(client):
    client, ids = client
    corps = charge_http(demande(ids['tache'], request_id='demande-0101'))
    corps['expected_preview_sha256'] = 'b' * 64
    with operator_context(Operator('test-gantt', 'editor')):
        reponse = client.post(f"/api/v1/projects/{ids['projet']}/gantt/apply", json=corps)
    assert reponse.status_code == 409
    assert 'Aperçu différent' in reponse.json()['detail']
def demande_lot(ids, operations, request_id='demande-creation', revision=0):
    simulation_ = simulation.simuler(instantane(ids['tache']), operations)
    return Demande(request_id, revision, simulation_.condensat, simulation_.version_moteur,
                   instantane(ids['tache']), tuple(operations))


def test_creation_de_tache_appliquee_et_persistee(store):
    """Un lot qui crée une tâche l'écrit : tâche, plan, détail et journal (D11)."""
    factory, ids = store
    operations = [{'type': 'tache_creer', 'valeurs': {'cle': 'gan-nouvelle',
                                                      'nom': 'Nouvelle tâche',
                                                      'debut': '2026-11-24', 'duree': 2}}]
    resultat = appliquer(factory, ids['projet'], demande_lot(ids, operations))
    assert resultat['revision'] == 1
    with factory() as db:
        tache = db.get(Task, 'gan-nouvelle')
        assert tache is not None and tache.title == 'Nouvelle tâche'
        plan = db.get(TaskPlan, 'gan-nouvelle')
        detail = db.get(PlanningTaskDetail, 'gan-nouvelle')
        assert (plan.start_date, plan.end_date) == ('2026-11-24', '2026-11-25')
        assert (detail.start_date, detail.end_date) == ('2026-11-24', '2026-11-25')
        journal = db.query(PlanningChange).filter_by(action='gantt_applied').one()
        assert journal.value['structure']['taches'] == 1
    assert appliquer(factory, ids['projet'], demande_lot(ids, operations))['rejoue'] is True
    with factory() as db:
        assert db.query(Task).filter_by(title='Nouvelle tâche').count() == 1


def test_creation_de_groupe_et_de_lien_sans_jalon(store):
    """Groupe, enfant et lien se créent dans le même lot, parents avant enfants."""
    factory, ids = store
    operations = [
        {'type': 'tache_creer', 'valeurs': {'cle': 'gan-lot', 'nom': 'Lot',
                                            'type': 'groupe', 'duree': 0}},
        {'type': 'tache_creer', 'valeurs': {'cle': 'gan-enfant', 'nom': 'Enfant',
                                            'debut': '2026-11-24', 'duree': 2,
                                            'parent': 'gan-lot'}},
        {'type': 'lien', 'valeurs': {'action': 'creer', 'predecesseur': 'gan-enfant',
                                     'successeur': ids['tache'], 'type': 2}},
    ]
    appliquer(factory, ids['projet'], demande_lot(ids, operations))
    with factory() as db:
        lot = db.get(PlanningTaskDetail, 'gan-lot')
        enfant = db.get(PlanningTaskDetail, 'gan-enfant')
        assert lot is not None and enfant.parent_task_id == 'gan-lot'
        assert db.get(Milestone, 'gan-jalon') is None
        arete = db.query(PlanningTaskEdge).filter_by(predecessor_task_id='gan-enfant').one()
        assert arete.successor_task_id == ids['tache']
        journal = db.query(PlanningChange).filter_by(action='gantt_applied').one()
        assert journal.value['structure']['liens'] == 1
        assert 'jalons' not in journal.value['structure']


def test_creation_de_jalon_projet_refusee_a_l_application(store):
    """Une création de jalon projet est refusée à l'écriture, sans laisser de trace."""
    factory, ids = store
    operations = [{'type': 'tache_creer', 'valeurs': {'cle': 'gan-jalon', 'nom': 'Revue',
                                                      'type': 'jalon', 'duree': 0,
                                                      'debut': '2026-11-27'}}]
    with pytest.raises(HTTPException) as refus:
        appliquer(factory, ids['projet'], demande_lot(ids, operations, 'demande-jalon'))
    assert refus.value.status_code == 422
    assert 'échéances du projet' in refus.value.detail
    with factory() as db:
        assert db.get(Milestone, 'gan-jalon') is None
        assert db.query(PlanningChange).count() == 0


def test_persister_refuse_un_jalon_projet_meme_hors_simulation(store):
    """La persistance refuse elle aussi un jalon, sans écrire de ligne métier."""
    from backend.app.services.gantt import apply_structure

    factory, ids = store
    avant = instantane(ids['tache'])
    apres = Instantane(projet=avant.projet, calendrier=avant.calendrier,
                       taches=avant.taches + (Tache('gan-jalon', 'Revue', type='jalon',
                                                    duree=0, debut='2026-11-27'),),
                       revision=avant.revision)
    with factory() as db:
        with pytest.raises(HTTPException) as refus:
            apply_structure.persister(db, ids['projet'], avant, apres)
        assert refus.value.status_code == 422
        assert 'échéances du projet' in refus.value.detail
        assert db.get(Milestone, 'gan-jalon') is None
        assert db.query(MilestonePlan).filter_by(milestone_id='gan-jalon').count() == 0


def test_creation_de_ressource_affectation_et_absence(store):
    """Une ressource nouvelle arrive avec son affectation et son absence."""
    factory, ids = store
    operations = [
        {'type': 'ressource', 'valeurs': {'action': 'creer', 'cle': 'gan-res-0',
                                          'nom': 'Camille Roy', 'role': 'Concepteur',
                                          'absences': [{'debut': '2026-11-25',
                                                        'fin': '2026-11-26'}]}},
        {'type': 'affectation', 'valeurs': {'action': 'creer', 'tache': ids['tache'],
                                            'ressource': 'gan-res-0', 'charge': 50.0}},
    ]
    appliquer(factory, ids['projet'], demande_lot(ids, operations))
    with factory() as db:
        ressource = db.get(PlanningResource, 'gan-res-0')
        assert ressource is not None and ressource.name == 'Camille Roy'
        affectation = db.query(PlanningAllocation).filter_by(resource_id='gan-res-0').one()
        assert affectation.load_percent == 50.0
        absence = db.query(PlanningAbsence).filter_by(resource_id='gan-res-0').one()
        assert (absence.start_date, absence.end_date) == ('2026-11-25', '2026-11-26')


def test_lien_vers_une_tache_hors_projet_reste_refuse(store):
    """Une tâche que le lot ne crée pas et que le projet ignore est refusée."""
    factory, ids = store
    operations = [{'type': 'lien', 'valeurs': {'action': 'creer',
                                               'predecesseur': 'gan-fantome',
                                               'successeur': ids['tache'], 'type': 2}}]
    with pytest.raises(Exception) as erreur:
        appliquer(factory, ids['projet'], demande_lot(ids, operations))
    assert 'inconnue' in str(erreur.value) or '422' in str(erreur.value)
    with factory() as db:
        assert db.query(PlanningChange).count() == 0
