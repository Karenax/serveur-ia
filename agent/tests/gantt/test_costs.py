"""Coûts : taux, quotités, coût saisi, groupes, arrondis et droits (GAN-C10)."""
import json
from decimal import Decimal

import pytest

from backend.app.services.gantt.costs import couts
from backend.app.services.gantt.domain import (Affectation, Calendrier, ContratInvalide,
                                               Instantane, Projet, Ressource, Tache)
from backend.app.services.gantt.scheduler import calculer


def instantane(taches, ressources, affectations, liens=()):
    return Instantane(projet=Projet('p', 'Projet'), taches=tuple(taches), liens=tuple(liens),
                      ressources=tuple(ressources), affectations=tuple(affectations),
                      calendrier=Calendrier())


def cout(taches, ressources, affectations, manuels=None, liens=(), heures=8.0):
    return couts(calculer(instantane(taches, ressources, affectations, liens)),
                 couts_manuels=manuels, heures_par_jour=heures)


def tache(cle, debut=None, duree=1, type='tache', parent=None):
    return Tache(cle, 'Tâche ' + cle, type=type, duree=duree, parent=parent, debut=debut)


def ressource(cle, taux=None, role='Concepteur'):
    return Ressource(cle, 'Ressource ' + cle, role=role,
                     taux=() if taux is None else (('standard', taux),))


def test_deux_taux_et_deux_allocations():
    resultat = cout([tache('1', '2026-11-24', 2)],
                    [ressource('r1', 40.0), ressource('r2', 60.0)],
                    [Affectation('1', 'r1'), Affectation('1', 'r2')])
    assert resultat.par_tache['1'].calcule == Decimal('1600.00')
    assert resultat.par_tache['1'].jours == 4.0
    assert (resultat.total, resultat.total_calcule, resultat.total_manuel) == (
        Decimal('1600.00'), Decimal('1600.00'), Decimal('0.00'))
    assert resultat.devise == 'EUR'


def test_pourcentage_d_affectation():
    resultat = cout([tache('1', '2026-11-24', 2)], [ressource('r1', 40.0)],
                    [Affectation('1', 'r1', charge=50.0)])
    assert resultat.par_tache['1'].jours == 1.0
    assert resultat.par_tache['1'].retenu == Decimal('320.00')


def test_taux_manquant_compte_zero_et_signale():
    resultat = cout([tache('1', '2026-11-24', 2)], [ressource('r3')],
                    [Affectation('1', 'r3')])
    assert resultat.total == Decimal('0.00')
    assert resultat.avertissements == (
        'Ressource r3 : aucun taux, coût calculé nul pour 1',)


def test_plusieurs_taux_sans_standard_rendent_le_calcul_indetermine():
    ressource_multiple = Ressource('r4', 'Ressource r4', taux=(('jour', 100.0), ('nuit', 120.0)))
    resultat = cout([tache('1', '2026-11-24', 2)], [ressource_multiple],
                    [Affectation('1', 'r4')])
    assert resultat.total == Decimal('0.00')
    assert len(resultat.avertissements) == 1
    assert 'plusieurs taux' in resultat.avertissements[0]


def test_le_taux_standard_prime_sur_les_autres():
    ressource_multiple = Ressource('r4', 'Ressource r4', taux=(('jour', 100.0),
                                                              ('standard', 40.0)))
    resultat = cout([tache('1', '2026-11-24', 1)], [ressource_multiple],
                    [Affectation('1', 'r4')])
    assert resultat.total == Decimal('320.00')
    assert resultat.avertissements == ()


def test_cout_manuel_du_contrat_est_lu_puis_corrige_par_le_dictionnaire():
    tache_avec_cout = Tache('1', 'Tâche 1', duree=2, debut='2026-11-24', cout_manuel='500')
    resultat = couts(calculer(instantane([tache_avec_cout], [ressource('r1', 40.0)],
                                         [Affectation('1', 'r1')])))
    assert resultat.par_tache['1'].manuel == Decimal('500.00')
    assert resultat.total == Decimal('500.00')
    corrige = couts(calculer(instantane([tache_avec_cout], [ressource('r1', 40.0)],
                                        [Affectation('1', 'r1')])), couts_manuels={'1': 600})
    assert corrige.total == Decimal('600.00')


def test_cout_manuel_illisible_est_refuse():
    tache_invalide = Tache('1', 'Tâche 1', duree=2, debut='2026-11-24', cout_manuel='abc')
    with pytest.raises(ContratInvalide) as erreur:
        couts(calculer(instantane([tache_invalide], [ressource('r1', 40.0)],
                                  [Affectation('1', 'r1')])))
    assert 'montant illisible' in str(erreur.value)


def test_cout_saisi_remplace_le_calcule():
    resultat = cout([tache('1', '2026-11-24', 2)], [ressource('r1', 40.0)],
                    [Affectation('1', 'r1')], manuels={'1': 500})
    assert resultat.par_tache['1'].calcule == Decimal('640.00')
    assert resultat.par_tache['1'].manuel == Decimal('500.00')
    assert resultat.total == Decimal('500.00')
    assert resultat.total_calcule == Decimal('640.00')
    assert resultat.total_manuel == Decimal('500.00')


def groupe_a_deux_enfants(saisis=None):
    return cout([tache('g', type='groupe', duree=0), tache('1', '2026-11-24', 2, parent='g'),
                 tache('2', '2026-11-26', 1, parent='g')], [ressource('r1', 40.0)],
                [Affectation('1', 'r1'), Affectation('2', 'r1')], manuels=saisis)


def test_groupe_non_saisi_vaut_la_somme_de_ses_enfants():
    resultat = groupe_a_deux_enfants()
    assert resultat.par_tache['1'].retenu == Decimal('640.00')
    assert resultat.par_tache['2'].retenu == Decimal('320.00')
    assert resultat.par_tache['g'].calcule == Decimal('960.00')
    assert resultat.total == Decimal('960.00')


def test_cout_manuel_de_groupe_evite_le_double_comptage():
    resultat = groupe_a_deux_enfants({'g': 1234})
    assert resultat.par_tache['g'].calcule == Decimal('960.00')
    assert resultat.par_tache['g'].retenu == Decimal('1234.00')
    assert resultat.total == Decimal('1234.00')
    assert resultat.total_manuel == Decimal('1234.00')


def test_groupe_a_deux_niveaux_remonte_la_meme_somme():
    resultat = cout([tache('g', type='groupe', duree=0),
                     tache('h', type='groupe', duree=0, parent='g'),
                     tache('1', '2026-11-24', 2, parent='h')], [ressource('r1', 40.0)],
                    [Affectation('1', 'r1')])
    assert resultat.par_tache['g'].retenu == Decimal('640.00')
    assert resultat.par_tache['h'].retenu == Decimal('640.00')
    assert resultat.total == Decimal('640.00')
    assert resultat.par_tache['g'].enfants == ('h',)


def test_allocation_sur_jalon_ignoree():
    resultat = cout([tache('1', '2026-11-24', 2), tache('j', type='jalon', duree=0)],
                    [ressource('r1', 40.0)], [Affectation('1', 'r1'), Affectation('j', 'r1')])
    assert resultat.par_tache['j'].retenu == Decimal('0.00')
    assert resultat.total == Decimal('640.00')


def test_heures_par_jour_est_un_parametre():
    resultat = cout([tache('1', '2026-11-24', 2)], [ressource('r1', 40.0)],
                    [Affectation('1', 'r1')], heures=7.5)
    assert resultat.heures_par_jour == 7.5
    assert resultat.total == Decimal('600.00')


def test_arrondi_au_centime():
    resultat = cout([tache('1', '2026-11-24', 1)], [ressource('r4', 33.33)],
                    [Affectation('1', 'r4')])
    assert resultat.total == Decimal('266.64')


def test_charge_nulle_et_tache_sans_affectation():
    resultat = cout([tache('1', '2026-11-24', 2), tache('2', '2026-11-24', 1)],
                    [ressource('r1', 40.0)], [Affectation('1', 'r1', charge=0.0)])
    assert resultat.par_tache['1'].retenu == Decimal('0.00')
    assert resultat.par_tache['2'].retenu == Decimal('0.00')
    assert resultat.total == Decimal('0.00')


def test_plan_sans_date_ne_produit_aucun_cout():
    resultat = cout([tache('1')], [ressource('r1', 40.0)], [Affectation('1', 'r1')])
    assert resultat.total == Decimal('0.00')
    assert resultat.par_tache['1'].jours == 0.0


def test_entrees_invalides_sont_refusees():
    plan = calculer(instantane([tache('1', '2026-11-24', 1)], [ressource('r1', 40.0)],
                               [Affectation('1', 'r1')]))
    for valeur in (None, 'plan', {}):
        with pytest.raises(ContratInvalide) as erreur:
            couts(valeur)
        assert 'objet Plan attendu' in str(erreur.value)
    with pytest.raises(ContratInvalide) as erreur:
        couts(plan, couts_manuels={'x': 10})
    assert 'tâche inconnue' in str(erreur.value)
    with pytest.raises(ContratInvalide) as erreur:
        couts(plan, couts_manuels={'1': -1})
    assert 'montant positif attendu' in str(erreur.value)
    with pytest.raises(ContratInvalide) as erreur:
        couts(plan, heures_par_jour=0)
    assert 'heures par jour' in str(erreur.value)


def test_vers_dict_respecte_les_droits():
    resultat = groupe_a_deux_enfants()
    complet = json.loads(json.dumps(resultat.vers_dict()))
    assert set(complet) == {'devise', 'heures_par_jour', 'par_tache', 'total',
                            'total_calcule', 'total_manuel', 'avertissements', 'divergences'}
    assert complet['total'] == '960.00'
    assert set(complet['par_tache'][0]) == {'cle', 'type', 'jours', 'enfants',
                                            'calcule', 'manuel', 'retenu'}
    masque = resultat.vers_dict(False)
    assert 'total' not in masque and 'devise' not in masque
    assert set(masque['par_tache'][0]) == {'cle', 'type', 'jours', 'enfants'}
