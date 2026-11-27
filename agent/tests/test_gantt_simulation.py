"""Simulation Gantt sans mutation : opérations, diff, jeton et route (GAN-C12)."""
import copy
import json
import time

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest

from backend.app.services.gantt import access, simulation
from backend.app.services.gantt.domain import (Absence, Affectation, Calendrier, ContratInvalide, Instantane,
                                               Lien, Projet, Ressource, Tache)
from backend.app.services.project_operator import Operator, operator_context


def instantane(operations_revision=4):
    return Instantane(projet=Projet('p', 'Projet'),
                      taches=(Tache('1', 'A', debut='2026-11-24', duree=2),
                              Tache('2', 'B', duree=1)),
                      liens=(Lien('1', '2'),), calendrier=Calendrier(),
                      revision=operations_revision)


def consequences(resultat):
    return [(valeur.tache, valeur.champ, valeur.cause, valeur.reference, valeur.avant,
             valeur.apres) for valeur in resultat.diff.changements]


def test_modifier_la_duree_propage_et_documente():
    resultat = simulation.simuler(instantane(),
                                  [{'type': 'tache_modifier', 'valeurs': {'cle': '1', 'duree': 3}}])
    assert consequences(resultat) == [
        ('1', 'fin', 'DUREE', '3', '2026-11-26', '2026-11-27'),
        ('2', 'debut', 'PREDECESSEUR', '1->2', '2026-11-26', '2026-11-27'),
        ('2', 'fin', 'PREDECESSEUR', '1->2', '2026-11-27', '2026-11-30'),
    ]
    assert (resultat.diff.ajoutees, resultat.diff.retirees) == ((), ())
    assert (resultat.revision, resultat.version_moteur) == (4, simulation.MOTEUR)
    assert len(resultat.condensat) == 64
    assert resultat.diff.tronque is False


def test_creer_une_tache_puis_un_lien():
    resultat = simulation.simuler(instantane(), [
        {'type': 'tache_creer', 'valeurs': {'cle': '3', 'nom': 'C', 'debut': '2026-12-01',
                                           'duree': 1}},
        {'type': 'lien', 'valeurs': {'action': 'creer', 'predecesseur': '2', 'successeur': '3'}},
    ])
    assert resultat.diff.ajoutees == ('3',)
    assert consequences(resultat)[0][:4] == ('3', 'debut', 'PREDECESSEUR', '2->3')


def test_ressource_et_affectation_ne_deplacent_aucune_date():
    resultat = simulation.simuler(instantane(), [
        {'type': 'ressource', 'valeurs': {'action': 'creer', 'cle': 'r1', 'nom': 'Camille',
                                          'taux': {'standard': 40.0}}},
        {'type': 'affectation', 'valeurs': {'action': 'creer', 'tache': '1', 'ressource': 'r1',
                                            'charge': 50.0}},
    ])
    assert resultat.diff.changements == ()
    assert [valeur['cle'] for valeur in resultat.projection['ressources']] == ['r1']
    assert resultat.projection['affectations'][0]['charge'] == 50.0


def test_supprimer_une_ressource_retire_ses_affectations():
    depart = Instantane(projet=Projet('p', 'Projet'), taches=(Tache('1', 'A', debut='2026-11-24'),),
                        ressources=(Ressource('r1', 'Camille'),),
                        affectations=(Affectation('1', 'r1'),), calendrier=Calendrier())
    resultat = simulation.simuler(depart, [
        {'type': 'ressource', 'valeurs': {'action': 'supprimer', 'cle': 'r1'}}])
    assert resultat.projection['ressources'] == []
    assert resultat.projection['affectations'] == []


def test_modifier_une_affectation_change_charge_role_et_responsable():
    depart = Instantane(projet=Projet('p', 'Projet'), taches=(Tache('1', 'A', debut='2026-11-24'),),
                        ressources=(Ressource('r1', 'Camille'), Ressource('r2', 'Dominique')),
                        affectations=(Affectation('1', 'r1', role='appui', charge=50.0),
                                      Affectation('1', 'r2', charge=25.0)),
                        calendrier=Calendrier())
    resultat = simulation.simuler(depart, [
        {'type': 'affectation', 'valeurs': {'action': 'modifier', 'tache': '1', 'ressource': 'r1',
                                            'charge': 80.0, 'role': 'coordination',
                                            'responsable': True}}])
    valeurs = {(ligne['tache'], ligne['ressource']): ligne for ligne in resultat.projection['affectations']}
    assert valeurs[('1', 'r1')]['charge'] == 80.0
    assert valeurs[('1', 'r1')]['role'] == 'coordination'
    assert valeurs[('1', 'r1')]['responsable'] is True
    assert valeurs[('1', 'r2')]['charge'] == 25.0
    assert resultat.diff.changements == ()


def test_modifier_une_affectation_absente_est_refusee():
    depart = Instantane(projet=Projet('p', 'Projet'), taches=(Tache('1', 'A', debut='2026-11-24'),),
                        ressources=(Ressource('r1', 'Camille'),), calendrier=Calendrier())
    with pytest.raises(ContratInvalide) as refus:
        simulation.simuler(depart, [
            {'type': 'affectation', 'valeurs': {'action': 'modifier', 'tache': '1', 'ressource': 'r1',
                                                'charge': 40.0}}])
    assert 'inexistante' in str(refus.value)


def test_modifier_les_taux_et_les_absences_d_une_ressource():
    depart = Instantane(projet=Projet('p', 'Projet'), taches=(Tache('1', 'A', debut='2026-11-24'),),
                        ressources=(Ressource('r1', 'Camille', taux=(('standard', 40.0),)),),
                        calendrier=Calendrier())
    resultat = simulation.simuler(depart, [
        {'type': 'ressource', 'valeurs': {'action': 'modifier', 'cle': 'r1',
                                          'taux': {'standard': 55.0, 'soir': 70.0},
                                          'absences': [{'debut': '2026-12-01', 'fin': '2026-12-05'}]}}])
    assert resultat.projection['ressources'][0]['taux'] == {'soir': 70.0, 'standard': 55.0}
    assert resultat.projection['absences'] == [
        {'ressource': 'r1', 'debut': '2026-12-01', 'fin': '2026-12-05'}]


def test_une_liste_d_absences_vide_les_retire_toutes():
    depart = Instantane(projet=Projet('p', 'Projet'), taches=(Tache('1', 'A', debut='2026-11-24'),),
                        ressources=(Ressource('r1', 'Camille'),),
                        absences=(Absence('r1', '2026-12-01', '2026-12-05'),), calendrier=Calendrier())
    resultat = simulation.simuler(depart, [
        {'type': 'ressource', 'valeurs': {'action': 'modifier', 'cle': 'r1', 'absences': []}}])
    assert resultat.projection['absences'] == []


def test_un_ferie_decale_la_fin():
    resultat = simulation.simuler(instantane(), [
        {'type': 'calendrier', 'valeurs': {'feries': ['2026-11-25']}}])
    assert consequences(resultat)[0] == ('1', 'fin', 'DUREE', '2', '2026-11-26',
                                         '2026-11-27')


def test_l_instantane_d_entree_reste_intact():
    depart = instantane()
    empreinte = depart.empreinte()
    avant = copy.deepcopy(depart.vers_dict())
    simulation.simuler(depart, [{'type': 'tache_modifier',
                                 'valeurs': {'cle': '1', 'debut': '2026-12-01'}}])
    assert depart.empreinte() == empreinte
    assert depart.vers_dict() == avant


def test_condensat_stable_et_sensible():
    operations = [{'type': 'tache_modifier', 'valeurs': {'cle': '1', 'duree': 3}}]
    premier = simulation.simuler(instantane(), operations)
    second = simulation.simuler(instantane(), operations)
    autre = simulation.simuler(instantane(), [{'type': 'tache_modifier',
                                               'valeurs': {'cle': '1', 'duree': 4}}])
    assert premier.condensat == second.condensat
    assert premier.condensat != autre.condensat


def test_operations_invalides_sont_prefixees_par_leur_index():
    with pytest.raises(ContratInvalide) as erreur:
        simulation.simuler(instantane(), [{'type': 'tache_modifier',
                                           'valeurs': {'cle': '1', 'titre': 'X'}}])
    assert str(erreur.value).startswith('opération 0 (tache_modifier)')
    assert 'champs inconnus' in str(erreur.value)
    with pytest.raises(ContratInvalide) as erreur:
        simulation.simuler(instantane(), [{'type': 'inconnue', 'valeurs': {}}])
    assert 'type inconnu' in str(erreur.value)
    with pytest.raises(ContratInvalide) as erreur:
        simulation.simuler(instantane(), [{'type': 'tache_creer',
                                           'valeurs': {'cle': '1', 'nom': 'Doublon'}}])
    assert 'doublon' in str(erreur.value)


def test_annulation_et_bornes_sont_refusees():
    with pytest.raises(ContratInvalide) as erreur:
        simulation.simuler(instantane(), [{'type': 'annulation', 'valeurs': {}}])
    assert "commande d'application" in str(erreur.value)
    with pytest.raises(ContratInvalide) as erreur:
        simulation.simuler(instantane(), [{'type': 'tache_deplacer', 'valeurs': {}}]
                           * (simulation.MAX_OPERATIONS + 1))
    assert 'opérations au plus' in str(erreur.value)
    with pytest.raises(ContratInvalide) as erreur:
        simulation.simuler('instantané', [])
    assert 'instantané du contrat attendu' in str(erreur.value)


def test_vers_dict_est_serialisable():
    resultat = simulation.simuler(instantane(), [
        {'type': 'tache_creer', 'valeurs': {'cle': 'g', 'nom': 'G', 'type': 'groupe',
                                           'duree': 0}},
        {'type': 'tache_deplacer', 'valeurs': {'cle': '2', 'parent': 'g'}},
    ])
    donnees = json.loads(json.dumps(resultat.vers_dict()))
    assert set(donnees) == {'revision', 'engine_version', 'preview_sha256', 'projection',
                            'diff', 'diagnostics', 'alertes'}
    assert 'g' in [valeur['cle'] for valeur in donnees['projection']['taches']]
    assert donnees['diff']['ajoutees'] == ['g']
    assert all(valeur['cause'] for valeur in donnees['diff']['changements'])


@pytest.fixture
def client():
    from app.main import app
    return TestClient(app, base_url='http://127.0.0.1:8001')


def charge_client():
    document = instantane().vers_dict()
    return {'instantane': document,
            'operations': [{'type': 'tache_modifier', 'valeurs': {'cle': '1', 'duree': 3}}],
            'expected_revision': 4}


def test_route_simulate_rend_un_apercu_signe(client):
    with operator_context(Operator('test-gantt', 'editor')):
        reponse = client.post('/api/v1/projects/prj-alpha/gantt/simulate',
                              json=charge_client())
    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps['revision'] == 4 and corps['engine_version'] == simulation.MOTEUR
    assert len(corps['preview_sha256']) == 64
    assert corps['taches_impactees'] == ['1', '2']
    assert {tache['cle'] for tache in corps['taches']} == {tache['cle'] for tache in corps['projection']['taches']}
    assert corps['chemin_critique']['marges']
    assert corps['alertes'] == []
    with operator_context(Operator('test-gantt', 'editor')):
        jeton = access.verifier_jeton_apercu(
            corps['preview_token'], project_id='prj-alpha', revision=4,
            condensat=corps['preview_sha256'], moteur=simulation.MOTEUR)
    assert jeton.operateur == 'test-gantt' and jeton.projet == 'prj-alpha'


def test_route_simulate_refuse_une_revision_depassee(client):
    charge = charge_client()
    charge['expected_revision'] = 3
    with operator_context(Operator('test-gantt', 'editor')):
        reponse = client.post('/api/v1/projects/prj-alpha/gantt/simulate', json=charge)
    assert reponse.status_code == 409
    assert 'Révision' in reponse.json()['detail']


def test_route_simulate_refuse_un_instantané_invalide(client):
    charge = charge_client()
    charge['instantane'] = {'format': 'autre'}
    with operator_context(Operator('test-gantt', 'editor')):
        reponse = client.post('/api/v1/projects/prj-alpha/gantt/simulate', json=charge)
    assert reponse.status_code == 422
    assert 'Instantané invalide' in reponse.json()['detail']


def test_route_simulate_refuse_une_operation_inconnue(client):
    charge = charge_client()
    charge['operations'] = [{'type': 'inconnue', 'valeurs': {}}]
    with operator_context(Operator('test-gantt', 'editor')):
        reponse = client.post('/api/v1/projects/prj-alpha/gantt/simulate', json=charge)
    assert reponse.status_code == 422
    assert 'type inconnu' in reponse.json()['detail']


def test_route_simulate_hors_portee_est_introuvable(client):
    with operator_context(Operator('test-gantt', 'editor', frozenset({'prj-beta'}))):
        reponse = client.post('/api/v1/projects/prj-alpha/gantt/simulate',
                              json=charge_client())
    assert reponse.status_code == 404


def test_apercu_expire_et_ne_change_rien(client):
    charge = charge_client()
    empreinte = json.dumps(charge['instantane'], sort_keys=True)
    with operator_context(Operator('test-gantt', 'editor')):
        reponse = client.post('/api/v1/projects/prj-alpha/gantt/simulate', json=charge)
        jeton = reponse.json()['preview_token']
        with pytest.raises(HTTPException) as erreur:
            access.verifier_jeton_apercu(jeton, project_id='prj-alpha', revision=4,
                                         maintenant=time.time() + 3600)
    assert erreur.value.status_code == 410
    assert json.dumps(charge['instantane'], sort_keys=True) == empreinte
