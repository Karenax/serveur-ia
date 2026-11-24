"""Chemin critique et marges : chaîne, branches, exclusions, types (GAN-C08)."""
import json

import pytest

from backend.app.services.gantt.critical_path import analyser
from backend.app.services.gantt.domain import Calendrier, ContratInvalide, Instantane, Lien, Projet, Tache
from backend.app.services.gantt.scheduler import calculer


def instantane(taches, liens=()):
    return Instantane(projet=Projet('p', 'Projet'), taches=tuple(taches), liens=tuple(liens),
                      calendrier=Calendrier())


def tache(cle, debut=None, duree=1, type='tache', parent=None):
    return Tache(cle, 'Tâche ' + cle, type=type, duree=duree, parent=parent, debut=debut)


def analyse(taches, liens=()):
    return analyser(calculer(instantane(taches, liens)))


def diamant(duree_b, duree_c):
    return ([tache('1', '2026-11-24', 2), tache('2', duree=duree_b),
             tache('3', duree=duree_c), tache('4', duree=1)],
            [Lien('1', '2'), Lien('1', '3'), Lien('2', '4'), Lien('3', '4')])


def test_chaine_entiere_est_critique():
    resultat = analyse([tache('1', '2026-11-24', 2), tache('2', duree=2), tache('3')],
                       [Lien('1', '2'), Lien('2', '3')])
    assert (resultat.debut_projet, resultat.fin_projet) == ('2026-11-24', '2026-12-01')
    assert resultat.critiques == ('1', '2', '3')
    assert [marge.marge_totale for marge in resultat.marges.values()] == [0, 0, 0]
    assert resultat.marges['2'].debut_tardif == '2026-11-26'
    assert resultat.marges['2'].fin_tardive == '2026-11-30'
    assert resultat.avertissements == ()


def test_branche_courte_garde_une_marge():
    taches, liens = diamant(2, 1)
    resultat = analyse(taches, liens)
    assert resultat.critiques == ('1', '2', '4')
    assert resultat.marges['3'].marge_totale == 1
    assert resultat.marges['3'].debut_tardif == '2026-11-27'
    assert resultat.marges['3'].fin_tardive == '2026-11-30'
    assert resultat.marges['3'].marge_libre == 1
    assert resultat.marges['3'].critique is False


def test_allonger_la_branche_change_la_criticite():
    courte = analyse(*diamant(2, 1))
    longue = analyse(*diamant(2, 4))
    assert '3' not in courte.critiques
    assert longue.critiques == ('1', '3', '4')
    assert longue.marges['2'].marge_totale == 2
    assert longue.marges['2'].critique is False
    assert courte.fin_projet == '2026-12-01' and longue.fin_projet == '2026-12-03'


def test_ex_aquo_conserve_les_branches():
    resultat = analyse(*diamant(2, 2))
    assert resultat.critiques == ('1', '2', '3', '4')
    assert [marge.marge_totale for marge in resultat.marges.values()] == [0, 0, 0, 0]


def test_jalon_terminal_est_critique():
    resultat = analyse([tache('1', '2026-11-24', 2), tache('2', type='jalon', duree=0)],
                       [Lien('1', '2')])
    assert resultat.critiques == ('1', '2')
    assert resultat.marges['2'].debut == resultat.marges['1'].fin_exclusive == '2026-11-26'
    assert resultat.marges['2'].marge_totale == 0


def test_tache_isolee_courte_garde_une_marge():
    resultat = analyse([tache('1', '2026-11-24', 5), tache('2', '2026-11-24', 1)])
    assert resultat.fin_projet == '2026-12-01'
    assert resultat.critiques == ('1',)
    assert resultat.marges['2'].marge_totale == 4


def test_marge_libre_bornee_par_le_successeur():
    resultat = analyse([tache('1', '2026-11-24', 2), tache('2'), tache('3', '2026-11-30', 1)],
                       [Lien('1', '2')])
    assert resultat.marges['1'].marge_totale == 2
    assert resultat.marges['1'].marge_libre == 0
    assert resultat.marges['2'].marge_libre == 2
    assert resultat.critiques == ('3',)


def test_groupes_exclus_et_lien_signale():
    resultat = analyse([tache('g', type='groupe', duree=0), tache('1', '2026-11-24', 2, parent='g'),
                        tache('2', parent='g'), tache('3', '2026-12-02', 1)],
                       [Lien('1', '2'), Lien('g', '3')])
    assert resultat.exclusions == ('g',)
    assert 'g' not in resultat.marges
    assert any('extrémité sans date ou groupe' in texte for texte in resultat.avertissements)
    assert resultat.critiques == ('3',)


def test_tache_sans_date_exclue():
    resultat = analyse([tache('1', '2026-11-24', 2), tache('2')])
    assert resultat.exclusions == ('2',)
    assert resultat.marges['1'].marge_totale == 0
    assert resultat.marges['1'].critique is True
    assert any("sans date, exclue de l'analyse" in texte for texte in resultat.avertissements)


def test_lien_souple_ne_transmet_aucune_borne():
    resultat = analyse([tache('1', '2026-11-24', 2), tache('2', '2026-11-30', 1)],
                       [Lien('1', '2', fermete='souple')])
    assert any('souple : sans effet sur les marges' in texte for texte in resultat.avertissements)
    assert resultat.marges['1'].marge_totale == 3
    assert resultat.critiques == ('2',)


def test_types_de_lien_transmettent_leur_borne():
    debut_debut = analyse([tache('1', '2026-11-24', 2), tache('2', duree=3)],
                          [Lien('1', '2', type=1)])
    fin_fin = analyse([tache('1', '2026-11-24', 2), tache('2', duree=3)],
                      [Lien('1', '2', type=3)])
    decale = analyse([tache('1', '2026-11-24', 2), tache('2', duree=3)],
                     [Lien('1', '2', type=1, decalage=1)])
    assert debut_debut.critiques == fin_fin.critiques == ('1', '2')
    assert [marge.marge_totale for marge in fin_fin.marges.values()] == [0, 0]
    assert decale.marges['2'].debut_tardif == '2026-11-25'
    assert decale.critiques == ('1', '2')


def test_plan_sans_date_renvoie_une_analyse_vide():
    resultat = analyse([tache('1')])
    assert resultat.fin_projet is None and resultat.debut_projet is None
    assert resultat.marges == {} and resultat.critiques == ()
    assert resultat.exclusions == ('1',)
    assert resultat.avertissements == ("1 : tâche sans date, exclue de l'analyse",)
    assert resultat.divergences == ("Aucune tâche datée : aucune marge calculable",)


def test_entree_invalide_est_refusee():
    for valeur in (None, 'plan', {}):
        with pytest.raises(ContratInvalide) as erreur:
            analyser(valeur)
        assert 'objet Plan attendu' in str(erreur.value)


def test_vers_dict_est_serialisable():
    resultat = analyse(*diamant(2, 1))
    donnees = json.loads(json.dumps(resultat.vers_dict()))
    assert set(donnees) == {'fin_projet', 'debut_projet', 'marges', 'critiques', 'exclusions',
                            'avertissements', 'divergences'}
    assert donnees['critiques'] == ['1', '2', '4']
    assert set(donnees['marges'][0]) == {'cle', 'debut', 'fin_exclusive', 'debut_tardif',
                                         'fin_tardive', 'marge_totale', 'marge_libre', 'critique'}
    assert donnees['marges'][2]['marge_totale'] == 1
