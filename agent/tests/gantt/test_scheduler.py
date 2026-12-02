"""Ordonnancement : chaîne, diamant, groupes, arrêt et idempotence (GAN-C07)."""
from datetime import date

import pytest

from backend.app.services.gantt.calendar import CalendrierTravail
from backend.app.services.gantt.domain import Calendrier, Contrainte, ContratInvalide, Instantane, Lien, Projet, Tache
from backend.app.services.gantt.scheduler import Plan, calculer


def instantane(taches, liens=(), calendrier=None):
    return Instantane(projet=Projet('p', 'Projet'), taches=tuple(taches), liens=tuple(liens),
                      calendrier=calendrier or Calendrier())


def tache(cle, debut=None, duree=1, type='tache', parent=None, avancement=0, priorite='normale'):
    return Tache(cle, 'Tâche ' + cle, type=type, duree=duree, parent=parent, debut=debut,
                 avancement=avancement, priorite=priorite)


def codes(plan):
    return [diagnostic.code for diagnostic in plan.diagnostics]


def refuse(callable_, motif):
    with pytest.raises(ContratInvalide) as error:
        callable_()
    assert motif in str(error.value)
    return error.value


def test_chaine_propage_les_dates():
    plan = calculer(instantane([tache('1', '2026-11-24', 2), tache('2', duree=2), tache('3')],
                               [Lien('1', '2'), Lien('2', '3')]))
    assert {cle: valeur.debut for cle, valeur in plan.intervalles.items()} == {
        '1': date(2026, 11, 24), '2': date(2026, 11, 26), '3': date(2026, 11, 30)}
    assert plan.diagnostics == ()
    assert plan.ordre == ('1', '2', '3')


def test_diamant_prend_la_borne_la_plus_tardive():
    plan = calculer(instantane(
        [tache('1', '2026-11-24', 2), tache('2', duree=2), tache('3', duree=3), tache('4')],
        [Lien('1', '2'), Lien('1', '3'), Lien('2', '4'), Lien('3', '4')]))
    assert plan.intervalles['2'].debut == date(2026, 11, 26)
    assert plan.intervalles['3'].debut == date(2026, 11, 26)
    assert plan.intervalles['4'].debut == date(2026, 12, 1)


def test_branches_independantes_preservees():
    plan = calculer(instantane([tache('1', '2026-11-24', 2), tache('2', '2026-12-10', 1)]))
    assert plan.intervalles['1'].debut == date(2026, 11, 24)
    assert plan.intervalles['2'].debut == date(2026, 12, 10)
    assert plan.diagnostics == ()
    assert plan.instantane.taches[1].debut == '2026-12-10'


def test_tache_sans_date_reste_visible_sans_date():
    plan = calculer(instantane([tache('1')]))
    assert '1' not in plan.intervalles
    assert plan.instantane.taches[0].debut is None
    assert codes(plan) == ['SANS_DATE']


def test_predecesseur_sans_date_ne_place_rien():
    plan = calculer(instantane([tache('1'), tache('2'), tache('3', '2026-12-01', 1)],
                               [Lien('1', '2'), Lien('1', '3')]))
    assert '2' not in plan.intervalles
    assert plan.intervalles['3'].debut == date(2026, 12, 1)
    assert codes(plan) == ['PREDECESSEUR_SANS_DATE', 'PREDECESSEUR_SANS_DATE', 'SANS_DATE', 'SANS_DATE']
    assert all(diagnostic.tache == '3' or diagnostic.tache == '2' or diagnostic.tache == '1'
               for diagnostic in plan.diagnostics)


def test_jalons_des_deux_cotes():
    plan = calculer(instantane([tache('1', '2026-11-24', 3), tache('2', type='jalon', duree=0)],
                               [Lien('1', '2')]))
    assert plan.intervalles['2'].debut == date(2026, 11, 27)
    plan = calculer(instantane([tache('1', '2026-11-24', 0, type='jalon'), tache('2', duree=2)],
                               [Lien('1', '2')]))
    assert plan.intervalles['2'].debut == date(2026, 11, 24)


def test_contrainte_dure_gagne_et_conflit_signale():
    plan = calculer(instantane([tache('1', '2026-11-24', 3),
                                Tache('2', 'Suite', contrainte=Contrainte('2026-12-15', 1))],
                               [Lien('1', '2')]))
    assert plan.intervalles['2'].debut == date(2026, 12, 15)
    plan = calculer(instantane([tache('1', '2026-11-24', 3),
                                Tache('2', 'Suite', contrainte=Contrainte('2026-11-02', 1))],
                               [Lien('1', '2')]))
    assert plan.intervalles['2'].debut == date(2026, 11, 2)
    assert codes(plan) == ['IMPOSE_AVANT_BORNE']
    assert 'borne des liens' in plan.diagnostics[0].message


def test_lien_souple_ne_deplace_pas_et_propose():
    plan = calculer(instantane([tache('1', '2026-11-24', 3), tache('2', '2026-12-01', 1)],
                               [Lien('1', '2', fermete='souple')]))
    assert plan.intervalles['2'].debut == date(2026, 12, 1)
    assert codes(plan) == ['PROPOSITION_SOUPLE']
    assert 'propose 2026-11-27' in plan.diagnostics[0].message


def test_groupe_calcule_apres_ses_enfants_et_transmet_sa_fin():
    plan = calculer(instantane(
        [tache('g', type='groupe'), tache('2', '2026-11-24', 2, parent='g'),
         tache('3', '2026-11-30', 3, parent='g'), tache('9', duree=1)],
        [Lien('g', '9')]))
    groupe = plan.groupes['g']
    assert groupe.intervalle.fin_exclusive == date(2026, 12, 3)
    assert plan.intervalles['9'].debut == date(2026, 12, 3)
    assert plan.instantane.taches[0].duree == groupe.intervalle.duree
    assert plan.instantane.taches[0].debut == '2026-11-24'


def test_projection_et_rapport_incluent_le_jalon_final_d_un_groupe():
    from backend.app.services.gantt.reports.jobs import _lignes

    entree = instantane(
        [tache('g', type='groupe'), tache('lot', '2026-11-23', 4, parent='g'),
         tache('jalon', '2026-12-04', 0, type='jalon', parent='g')],
        [Lien('lot', 'jalon', type=2)], Calendrier(feries=('2026-11-25',)))
    plan = calculer(entree)
    projection = {ligne['cle']: ligne for ligne in plan.vers_projection()['taches']}
    rapport = {ligne['cle']: ligne for ligne in _lignes(entree, avec_couts=False)}
    assert projection['g']['duree'] == rapport['g']['duree'] == 4
    assert projection['g']['fin_affichee'] == rapport['g']['fin'] == '2026-11-30'
    assert projection['lot']['fin_affichee'] == rapport['lot']['fin'] == '2026-11-27'


def test_deplacement_d_un_enfant_deplace_le_groupe_et_le_successeur():
    def construire(debut):
        return calculer(instantane(
            [tache('g', type='groupe'), tache('2', debut, 2, parent='g'), tache('9', duree=1)],
            [Lien('g', '9')]))
    avant, apres = construire('2026-11-24'), construire('2026-12-03')
    assert avant.intervalles['9'].debut == date(2026, 11, 26)
    assert apres.intervalles['9'].debut == date(2026, 12, 7)
    assert apres.groupes['g'].intervalle.debut > avant.groupes['g'].intervalle.debut


def test_progression_du_groupe():
    plan = calculer(instantane(
        [tache('g', type='groupe'), tache('2', '2026-11-24', 1, parent='g', avancement=0),
         tache('3', '2026-11-25', 3, parent='g', avancement=100)]))
    assert plan.groupes['g'].progression == 75


def test_cycle_refuse_sans_plan_partiel():
    message = refuse(lambda: calculer(instantane([tache('1', '2026-11-24', 1), tache('2', duree=1)],
                                                 [Lien('1', '2'), Lien('2', '1')])), 'graphe/1/2/1')
    assert 'cycle dans le calcul' in str(message)


def test_boucle_de_groupes_refusee():
    refuse(lambda: calculer(instantane([tache('1', type='groupe', parent='2'),
                                        tache('2', type='groupe', parent='1')])), 'graphe/1/2/1')


def test_permutation_des_entrees_donne_la_meme_projection():
    taches = [tache('1', '2026-11-24', 2), tache('2', duree=2), tache('3', duree=1),
              tache('4', '2026-12-10', 1)]
    liens = [Lien('1', '2'), Lien('2', '3')]
    reference = calculer(instantane(taches, liens)).vers_projection()
    for taches_permutees in (list(reversed(taches)), taches[2:] + taches[:2]):
        for liens_permutes in (liens, list(reversed(liens))):
            assert calculer(instantane(taches_permutees, liens_permutes)).vers_projection() == reference


def test_second_calcul_identique_et_plan_complet():
    plan = calculer(instantane(
        [tache('g', type='groupe'), tache('1', '2026-11-24', 2, parent='g'),
         Tache('2', 'Suite', type='jalon', duree=3, contrainte=Contrainte('2026-12-15', 1))],
        [Lien('g', '2')]))
    second = calculer(plan.instantane)
    assert isinstance(plan, Plan)
    assert second.vers_projection() == plan.vers_projection()
    assert second.instantane.taches[2].duree == 0
    assert second.ordre == plan.ordre
    assert dict(second.intervalles) == dict(plan.intervalles)


def test_anomalie_du_graphe_devient_un_diagnostic():
    plan = calculer(instantane([tache('1', '2026-11-24', 1)], [Lien('1', '9')]))
    assert codes(plan) == ['NOEUD_MANQUANT']
    assert '9' in plan.diagnostics[0].message


def test_valeurs_invalides_arretent_le_calcul():
    refuse(lambda: calculer({'taches': []}), 'objet Instantane attendu')
    refuse(lambda: calculer(instantane([tache('1', '2026-11-24', -1)])), 'borne de 0 à')
    refuse(lambda: calculer(instantane([tache('1', '2026-11-24', 1, priorite='critique')])), 'priorité inconnue')
    refuse(lambda: calculer(instantane([tache('1', '2026-13-01', 1)])), 'date ISO attendue')
    refuse(lambda: calculer(instantane([tache('1', '2026-11-24', 1), tache('2')],
                                       [Lien('1', '2', decalage=4000)])), 'entier de')
    assert CalendrierTravail().travaille('2026-11-24') is True
