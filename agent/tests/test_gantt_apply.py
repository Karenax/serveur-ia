"""Application d'un lot simulé : transaction, rejeu, jalons (GAN-C13)."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
from threading import Barrier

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
                                                 PlanningTaskDetail, PlanningMilestoneEdge, PlanningMilestoneParent, PlanningTaskEdge,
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
        PlanningTaskEdge.__table__, PlanningMilestoneEdge.__table__, PlanningMilestoneParent.__table__, PlanningResource.__table__, PlanningAllocation.__table__,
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
        assert jalon.forecast_date == '2026-11-26'
        assert jalon.date_sources['forecast_date']['kind'] == 'gantt-simulation'
        assert db.query(MilestoneChange).count() == 1
        journal = db.query(PlanningChange).filter_by(action='gantt_applied').one()
        assert journal.revision == 1
        assert journal.value['request_id'] == 'demande-0001'
        assert journal.previous['dates'][ids['tache']]['fin'] == '2026-11-25'
        assert journal.value['dates'][ids['tache']]['fin'] == '2026-11-26'


def test_rejeu_du_meme_identifiant_ne_reecrit_rien(store):
    factory, ids = store
    premier = appliquer(factory, ids['projet'], demande(ids['tache']))
    second = appliquer(factory, ids['projet'], demande(ids['tache']))
    assert second['rejoue'] is True
    assert second['revision'] == premier['revision'] == 1
    with factory() as db:
        assert db.query(PlanningChange).count() == 1
        assert db.query(MilestoneChange).count() == 1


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

    monkeypatch.setattr('backend.app.services.milestones.apply_dates', echouer)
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


def test_deux_envois_identiques_concurrents_rejouent_le_meme_recu(store, monkeypatch):
    factory, ids = store
    demande_ = demande(ids['tache'])
    rendez_vous = Barrier(2, timeout=5)
    simuler = simulation.simuler

    def simuler_en_parallele(*args, **kwargs):
        rendez_vous.wait()
        return simuler(*args, **kwargs)

    monkeypatch.setattr(simulation, 'simuler', simuler_en_parallele)

    def ecrire():
        return appliquer(factory, ids['projet'], demande_)

    with ThreadPoolExecutor(max_workers=2) as executor:
        envois = [executor.submit(ecrire) for _ in range(2)]
        resultats = sorted((envoi.result() for envoi in envois), key=lambda resultat: resultat.get('rejoue', False))
    assert [resultat.get('rejoue', False) for resultat in resultats] == [False, True]
    assert resultats[1] == {**resultats[0], 'rejoue': True}
    with factory() as db:
        assert db.query(PlanningChange).count() == 1
        assert db.get(ProjectPlanningState, ids['projet']).revision == 1


def test_index_reconnait_un_recu_anterieur_sans_modifier_le_journal(store):
    from backend.app.services.project_planning_migration import GANTT_RECEIPT_INDEX, install_planning_schema

    factory, ids = store
    demande_ = demande(ids['tache'])
    resultat = appliquer(factory, ids['projet'], demande_)
    engine = factory.kw['bind']
    with engine.connect() as conn:
        avant = conn.exec_driver_sql("SELECT id, value FROM project_planning_changes").one()

    sauvegardes = []
    install_planning_schema(engine, backup=lambda: sauvegardes.append('sauvegarde'))
    install_planning_schema(engine, backup=lambda: pytest.fail('index déjà installé'))
    assert sauvegardes == ['sauvegarde']
    with engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT id, value FROM project_planning_changes").one() == avant
        plan = conn.exec_driver_sql(
            "EXPLAIN QUERY PLAN SELECT id FROM project_planning_changes "
            "WHERE project_id=? AND action=? AND json_extract(value, '$.request_id')=?",
            (ids['projet'], 'gantt_applied', demande_.request_id),
        ).all()
        assert any(GANTT_RECEIPT_INDEX in ligne[-1] for ligne in plan)
    assert appliquer(factory, ids['projet'], demande_) == {**resultat, 'rejoue': True}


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


def test_edition_du_calendrier_ne_retablit_pas_une_date_exclue_supprimee(client, store):
    http, ids = client
    factory, _ = store
    projet = ids["projet"]
    chemin = f"/api/v1/projects/{projet}/gantt"
    with transaction(factory) as db:
        db.add(ProjectPlanningState(project_id=projet, revision=0,
                                    excluded_dates=["2026-12-24", "2026-12-26"]))
    with operator_context(Operator("test-gantt", "owner")):
        etat = http.get(f"{chemin}/state").json()
        calendrier = etat["instantane"]["calendrier"]
        assert calendrier["feries"] == ["2026-12-24", "2026-12-26"]
        etat = _appliquer_depuis_etat(http, chemin, [{
            "type": "calendrier",
            "valeurs": {"semaine": calendrier["semaine"], "feries": ["2026-12-25", "2026-12-26"]},
        }], "calendrier-jour-exclu")
        assert etat["instantane"]["calendrier"]["feries"] == ["2026-12-25", "2026-12-26"]
    with factory() as db:
        assert db.get(ProjectPlanningState, projet).excluded_dates == ["2026-12-26"]
        assert db.query(PlanningCalendar).filter_by(project_id=projet).one().holidays == ["2026-12-25"]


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


def test_rapport_versionne_reprend_les_dates_et_protege_les_couts(client, tmp_path, monkeypatch):
    http, ids = client
    projet = ids["projet"]
    chemin = f"/api/v1/projects/{projet}/gantt"
    reports = f"{chemin}/reports"
    monkeypatch.setenv("PB_STORAGE_DIR", str(tmp_path))

    with operator_context(Operator("rapport-proprietaire", "owner")):
        etat = _appliquer_depuis_etat(http, chemin, [{
            "type": "tache_modifier", "valeurs": {"cle": ids["tache"], "cout_manuel": "123.45"},
        }], "rapport-parite-1")
        tache = next(ligne for ligne in etat["projection"]["taches"] if ligne["cle"] == ids["tache"])
        corps = {
            "instantane": etat["instantane"], "expected_revision": etat["revision"], "format": "html",
            "selection": {"taches": [ids["tache"]], "colonnes": ["nom", "debut", "fin", "cout", "cout_saisi"]},
            "options": {"html": {"sections": ["taches"]}}, "cout_visible": True,
        }
        creation = http.post(reports, json=corps)
        assert creation.status_code == 201, creation.text
        travail = f"{reports}/{creation.json()['id']}"
        document = http.get(f"{travail}/fichier")
        assert document.status_code == 200
        assert document.headers["X-Travail-Revision"] == str(etat["revision"])
        assert f"<td>{tache['debut']}</td>" in document.text
        assert f"<td>{tache['fin_affichee']}</td>" in document.text
        assert "<td>123.45</td><td>123.45</td>" in document.text

    with operator_context(Operator("rapport-editeur", "editor")):
        assert http.get(reports).json()["travaux"] == []
        assert http.get(travail).status_code == 404
        assert http.get(f"{travail}/fichier").status_code == 404
        assert http.post(f"{travail}/reprendre").status_code == 404
        creation = http.post(reports, json=corps)
        assert creation.status_code == 201, creation.text
        propre = http.get(f"{reports}/{creation.json()['id']}/fichier")
        assert propre.status_code == 200
        assert "<td>123.45</td>" not in propre.text
        assert '<th scope="col">Coût</th>' not in propre.text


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
        etat = _appliquer_depuis_etat(http, chemin, operations, "import-jalon-lie")
        assert len(etat["instantane"]["liens"]) == 1
        assert all(op["type"] != "tache_creer" for op in import_preview(contenu, "fusion"))
        modifie = contenu.replace(b'start="2026-11-24"', b'start="2026-12-07"')
        dates = import_preview(modifie, "dates_seules")
        assert dates and all(op["type"] == "tache_modifier" for op in dates)
        etat = _appliquer_depuis_etat(http, chemin, dates, "reimport-jalon-lie")
    importee = next(t for t in etat["instantane"]["taches"] if t["nom"] == "t0")
    assert importee["debut"] == "2026-12-07"
    assert len(etat["instantane"]["liens"]) == 1


def test_import_gan_conserve_ordre_et_duree_du_groupe_au_reexport(client):
    from xml.etree import ElementTree

    http, ids = client
    chemin = f"/api/v1/projects/{ids['projet']}/gantt"
    contenu = b"""<project version="3.3.3330" locale="fr_FR"><tasks>
        <task id="8" uid="racine-z" name="Z" start="2026-11-24" duration="1"/>
        <task id="2" uid="racine-a" name="A" start="2026-11-25" duration="3">
            <task id="7" uid="enfant-z" name="Enfant Z" start="2026-11-25" duration="1"/>
            <task id="3" uid="enfant-a" name="Enfant A" start="2026-11-27" duration="1">
                <depend id="5" type="2" difference="0" hardness="Strong"/>
            </task>
            <task id="5" uid="jalon-a" name="Revue" start="2026-11-30" duration="0" meeting="true"/>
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
        jalon = next(t for t in etat["instantane"]["taches"] if t["cle"] == "jalon-a")
        assert jalon["parent"] == "racine-a"
        groupe_relu = next(t for t in etat["projection"]["taches"] if t["cle"] == "racine-a")
        assert groupe_relu["fin_affichee"] == "2026-11-30"

        # Reproduit la donnée persistée par l’ancien import, qui perdait le parent.
        _appliquer_depuis_etat(http, chemin, [{
            "type": "tache_deplacer", "valeurs": {"cle": "jalon-a", "parent": None},
        }], "rattachement-perdu")
        fusion = apercu("fusion")
        assert any(op["type"] == "tache_modifier" and op["valeurs"] == {
            "cle": "jalon-a", "parent": "racine-a",
        } for op in fusion)
        etat = _appliquer_depuis_etat(http, chemin, fusion, "rattachement-repare")
        assert apercu("fusion") == []
        export = http.post(f"{chemin}/exports/gan", json={
            "instantane": etat["instantane"], "expected_revision": etat["revision"],
        })
    assert export.status_code == 200, export.text
    taches = ElementTree.fromstring(export.content).findall("./tasks/task")
    assert [t.attrib["name"] for t in taches] == ["Étude", "Z", "A", "Livraison"]
    groupe = taches[2]
    assert groupe.attrib["start"] == "2026-11-25" and groupe.attrib["duration"] == "3"
    assert [t.attrib["name"] for t in groupe.findall("task")] == ["Enfant Z", "Enfant A", "Revue"]
    assert groupe.find('task[@uid="jalon-a"]').attrib["meeting"] == "true"


def test_jalon_change_de_groupe_puis_revient_apres_annulation(client, store):
    http, ids = client
    factory, _ = store
    chemin = f"/api/v1/projects/{ids['projet']}/gantt"
    with operator_context(Operator("test-gantt", "owner")):
        _appliquer_depuis_etat(http, chemin, [{
            "type": "tache_creer",
            "valeurs": {"cle": "groupe-revue", "nom": "Groupe revue", "type": "groupe", "duree": 0},
        }], "groupe-pour-jalon")
        etat = _appliquer_depuis_etat(http, chemin, [{
            "type": "tache_deplacer", "valeurs": {"cle": ids["jalon"], "parent": "groupe-revue"},
        }], "rattachement-jalon")
        jalon = next(t for t in etat["instantane"]["taches"] if t["cle"] == ids["jalon"])
        assert jalon["parent"] == "groupe-revue"
        undo = http.get(f"{chemin}/undo")
        assert undo.status_code == 200, undo.text
        inversion = undo.json()
        etat = _appliquer_depuis_etat(http, chemin, inversion["operations"], "annuler-rattachement",
                                     annulation_de=inversion["id"])
    jalon = next(t for t in etat["instantane"]["taches"] if t["cle"] == ids["jalon"])
    assert jalon["parent"] is None
    with factory() as db:
        assert db.get(PlanningMilestoneParent, ids["jalon"]) is None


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
def demande_lot(ids, operations, request_id='demande-creation'):
    simulation_ = simulation.simuler(instantane(ids['tache']), operations)
    return Demande(request_id, 0, simulation_.condensat, simulation_.version_moteur,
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


def test_creation_de_groupe_de_jalon_et_de_lien(store):
    """Groupe, jalon et lien se créent dans le même lot, parents avant enfants."""
    factory, ids = store
    operations = [
        {'type': 'tache_creer', 'valeurs': {'cle': 'gan-lot', 'nom': 'Lot',
                                            'type': 'groupe', 'duree': 0}},
        {'type': 'tache_creer', 'valeurs': {'cle': 'gan-enfant', 'nom': 'Enfant',
                                            'debut': '2026-11-24', 'duree': 2,
                                            'parent': 'gan-lot'}},
        {'type': 'tache_creer', 'valeurs': {'cle': 'gan-jalon', 'nom': 'Revue',
                                            'type': 'jalon', 'duree': 0,
                                            'debut': '2026-11-27'}},
        {'type': 'lien', 'valeurs': {'action': 'creer', 'predecesseur': 'gan-enfant',
                                     'successeur': ids['tache'], 'type': 2}},
    ]
    appliquer(factory, ids['projet'], demande_lot(ids, operations))
    with factory() as db:
        lot = db.get(PlanningTaskDetail, 'gan-lot')
        enfant = db.get(PlanningTaskDetail, 'gan-enfant')
        assert lot is not None and enfant.parent_task_id == 'gan-lot'
        assert db.get(Milestone, 'gan-jalon') is not None
        assert db.get(MilestonePlan, 'gan-jalon') is not None
        arete = db.query(PlanningTaskEdge).filter_by(predecessor_task_id='gan-enfant').one()
        assert arete.successor_task_id == ids['tache']
        journal = db.query(PlanningChange).filter_by(action='gantt_applied').one()
        assert journal.value['structure']['liens'] == 1
        assert journal.value['structure']['jalons'] == 1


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
