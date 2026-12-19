"""Explications : causes d'une date, écarts entre plans, alertes (GAN-C11)."""
import json

import pytest

from backend.app.services.gantt.critical_path import analyser
from backend.app.services.gantt.domain import (Calendrier, Contrainte, ContratInvalide,
                                               Instantane, Lien, Projet, Tache)
from backend.app.services.gantt.explain import Explication, causes_jalons, comparer, expliquer, reperes_jalons
from backend.app.services.gantt.scheduler import calculer


def plan(taches, liens=(), calendrier=None):
    return calculer(Instantane(projet=Projet('p', 'Projet'), taches=tuple(taches),
                               liens=tuple(liens), calendrier=calendrier or Calendrier()))


def tache(cle, debut=None, duree=1, type='tache', parent=None, contrainte=None):
    return Tache(cle, 'Tâche ' + cle, type=type, duree=duree, parent=parent, debut=debut,
                 contrainte=contrainte)


def causes(plan_, cle, analyse=None):
    return [(valeur.champ, valeur.cause) for valeur in expliquer(plan_, cle, analyse=analyse)]


def test_saisie_et_duree_expliquent_une_tache_isolee():
    resultat = expliquer(plan([tache('1', '2026-11-24', 2)]), '1')
    assert causes(plan([tache('1', '2026-11-24', 2)]), '1') == [('debut', 'SAISIE'),
                                                               ('fin', 'DUREE')]
    assert resultat[0].apres == '2026-11-24'
    assert resultat[1].reference == '2'
    assert '2 jours ouvrés' in resultat[1].message


def test_lien_fort_reference_le_predecesseur():
    resultat = expliquer(plan([tache('1', '2026-11-24', 2), tache('2', duree=2)],
                              [Lien('1', '2')]), '2')
    debut = resultat[0]
    assert (debut.champ, debut.cause, debut.reference) == ('debut', 'PREDECESSEUR', '1->2')
    assert debut.apres == '2026-11-26'
    assert 'fin-debut' in debut.message


def test_contrainte_code_1_explique_le_debut():
    resultat = expliquer(plan([tache('1', '2026-11-25', 2,
                                     contrainte=Contrainte('2026-11-25', 1))]), '1')
    assert resultat[0].cause == 'CONTRAINTE'
    assert resultat[0].reference == '2026-11-25'


def test_contrainte_sans_effet_n_est_pas_une_cause():
    resultat = expliquer(plan([tache('1', '2026-11-25', 2,
                                     contrainte=Contrainte('2026-11-25', 2))]), '1')
    assert resultat[0].cause == 'SAISIE'
    assert all(valeur.cause != 'CONTRAINTE' for valeur in resultat)


def test_calendrier_ramene_le_debut_au_jour_ouvre():
    resultat = expliquer(plan([tache('1', '2026-11-28', 1)]), '1')
    assert resultat[0].cause == 'CALENDRIER'
    assert resultat[0].apres == '2026-11-30'


def test_groupe_herite_de_l_enveloppe():
    resultat = expliquer(plan([tache('g', type='groupe', duree=0),
                               tache('1', '2026-11-24', 2, parent='g')]), 'g')
    assert resultat[0].cause == 'GROUPE'
    assert resultat[0].apres == '2026-11-24'
    assert resultat[1].reference == '2'


def test_tache_sans_date_n_a_qu_une_cause():
    resultat = expliquer(plan([tache('1')]), '1')
    assert [(valeur.champ, valeur.cause) for valeur in resultat] == [('debut', 'SANS_DATE')]
    assert resultat[0].apres is None


def test_criticite_et_marge_viennent_de_l_analyse():
    grille = plan([tache('1', '2026-11-24', 2), tache('2', duree=2), tache('3', duree=1),
                   tache('4', duree=1)],
                  [Lien('1', '2'), Lien('1', '3'), Lien('2', '4'), Lien('3', '4')])
    analyse = analyser(grille)
    critique = expliquer(grille, '1', analyse=analyse)
    marge = expliquer(grille, '3', analyse=analyse)
    assert critique[-1].cause == 'CRITIQUE'
    assert marge[-1].cause == 'MARGE' and marge[-1].apres == '1'
    assert '1 jour ouvré' in marge[-1].message


def test_comparer_relie_chaque_changement():
    avant = plan([tache('1', '2026-11-24', 2), tache('2', duree=2), tache('3', duree=1),
                  tache('4', duree=1)],
                 [Lien('1', '2'), Lien('1', '3'), Lien('2', '4'), Lien('3', '4')])
    apres = plan([tache('1', '2026-11-24', 3), tache('2', duree=2), tache('3', duree=1),
                  tache('4', duree=1)],
                 [Lien('1', '2'), Lien('1', '3'), Lien('2', '4'), Lien('3', '4')])
    ecarts = comparer(avant, apres)
    assert [(valeur.tache, valeur.champ, valeur.cause, valeur.reference)
            for valeur in ecarts] == [
        ('1', 'fin', 'DUREE', '3'),
        ('2', 'debut', 'PREDECESSEUR', '1->2'),
        ('2', 'fin', 'PREDECESSEUR', '1->2'),
        ('3', 'debut', 'PREDECESSEUR', '1->3'),
        ('3', 'fin', 'PREDECESSEUR', '1->3'),
        ('4', 'debut', 'PREDECESSEUR', '2->4'),
        ('4', 'fin', 'PREDECESSEUR', '2->4'),
    ]
    assert (ecarts[0].avant, ecarts[0].apres) == ('2026-11-26', '2026-11-27')
    assert (ecarts[1].avant, ecarts[1].apres) == ('2026-11-26', '2026-11-27')


def test_comparer_complet_marque_les_stables():
    reference = plan([tache('1', '2026-11-24', 2), tache('2', duree=1)], [Lien('1', '2')])
    stables = comparer(reference, reference, complet=True)
    assert len(stables) == 2
    assert {valeur.cause for valeur in stables} == {'STABLE'}
    assert comparer(reference, reference) == ()


def test_comparer_tache_sortie_du_planning():
    avant = plan([tache('1', '2026-11-24', 2), tache('2', duree=1)], [Lien('1', '2')])
    apres = plan([tache('1', '2026-11-24', 2)])
    ecarts = comparer(avant, apres)
    assert [(valeur.tache, valeur.cause, valeur.avant, valeur.apres) for valeur in ecarts] == [
        ('2', 'SANS_DATE', '2026-11-26', None)]


def test_entrees_invalides_sont_refusees():
    reference = plan([tache('1', '2026-11-24', 1)])
    with pytest.raises(ContratInvalide) as erreur:
        expliquer('plan', '1')
    assert 'objet Plan attendu' in str(erreur.value)
    with pytest.raises(ContratInvalide) as erreur:
        expliquer(reference, '')
    assert 'clé de tâche attendue' in str(erreur.value)
    with pytest.raises(ContratInvalide) as erreur:
        expliquer(reference, 'x')
    assert 'tâche x inconnue' in str(erreur.value)
    with pytest.raises(ContratInvalide) as erreur:
        expliquer(reference, '1', analyse='analyse')
    assert 'objet Analyse attendu' in str(erreur.value)
    with pytest.raises(ContratInvalide) as erreur:
        comparer(reference, None)
    assert "plan d'arrivée attendu" in str(erreur.value)


def test_causes_jalons_ne_rendent_que_les_jalons():
    grille = plan([tache('1', '2026-11-24', 2), tache('2', duree=0, type='jalon'),
                   tache('3', duree=1)],
                  [Lien('1', '2'), Lien('1', '3')])
    resultat = causes_jalons(grille)
    assert list(resultat) == ['2']
    assert resultat['2'] == [{
        'cause': 'PREDECESSEUR', 'reference': '1->2',
        'message': resultat['2'][0]['message']}]
    assert 'lien fin-debut depuis 1' in resultat['2'][0]['message']


def test_causes_jalons_sans_date_reste_absent():
    grille = plan([tache('1', duree=0, type='jalon')])
    assert causes_jalons(grille) == {}


def test_trace_jalon_remonte_les_liens_qui_imposent_sa_date():
    grille = plan([tache('1', '2026-11-24', 2), tache('2', duree=3),
                   tache('3', duree=0, type='jalon'), tache('4', '2026-11-20')],
                  [Lien('1', '2'), Lien('2', '3'), Lien('4', '3')])
    assert reperes_jalons(grille)['predecesseurs_determinants'] == {'3': ['2'], '2': ['1']}


def test_causes_jalons_explique_contrainte_et_saisie():
    grille = plan([tache('1', duree=0, type='jalon',
                         contrainte=Contrainte('2026-11-25', 1)),
                   tache('2', duree=0, type='jalon', debut='2026-11-26')])
    resultat = causes_jalons(grille)
    assert [valeur['cause'] for valeur in resultat['1']] == ['CONTRAINTE']
    assert resultat['1'][0]['reference'] == '2026-11-25'
    assert [valeur['cause'] for valeur in resultat['2']] == ['SAISIE']


def test_vers_dict_et_alerte():
    explication = expliquer(plan([tache('1', '2026-11-24', 2)]), '1')[0]
    donnees = json.loads(json.dumps(explication.vers_dict()))
    assert set(donnees) == {'tache', 'champ', 'cause', 'reference', 'avant', 'apres', 'message'}
    alerte = explication.vers_alerte()
    assert (alerte.code, alerte.gravite, alerte.chemin) == ('SAISIE', 'avertissement',
                                                            '1/debut')


def test_sortie_triee_et_unique():
    grille = plan([tache('1', '2026-11-24', 2),
                   tache('2', duree=2, contrainte=Contrainte('2026-11-26', 1))],
                  [Lien('1', '2')])
    resultat = expliquer(grille, '2', analyse=analyser(grille))
    assert [valeur.champ for valeur in resultat] == ['debut', 'debut', 'fin', 'criticite']
    assert [valeur.cause for valeur in resultat] == ['CONTRAINTE', 'PREDECESSEUR', 'DUREE',
                                                     'CRITIQUE']
    assert len(set(resultat)) == len(resultat)
    assert all(isinstance(valeur, Explication) for valeur in resultat)
