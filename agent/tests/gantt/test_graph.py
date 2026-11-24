"""Graphe des tâches : index, ordre stable et chemins d'erreur (GAN-C03)."""
from types import MappingProxyType

import pytest

from backend.app.services.gantt.domain import ContratInvalide, Instantane, Lien, Projet, Tache
from backend.app.services.gantt.graph import (
    MAX_LIENS, MAX_NOEUDS, Graphe, cycles, cycles_hierarchiques, depuis_instantane, diagnostics, index, ordre,
)


def tache(cle, parent=None):
    return Tache(cle=cle, nom='Tâche ' + cle, parent=parent)


def lien(predecesseur, successeur, type=2, decalage=0, fermete='forte'):
    return Lien(predecesseur, successeur, type, decalage, fermete)


def test_index_simple_et_immutable():
    graphe = index([tache('2'), tache('1'), tache('3', parent='1')], [lien('1', '2')])
    assert graphe.cles() == ['1', '2', '3']
    assert graphe.noeuds['1'].enfants == ('3',)
    assert graphe.noeuds['3'].parent == '1'
    assert graphe.successeurs['1'] == ('2',)
    assert graphe.predecesseurs['2'] == ('1',)
    assert graphe.liens == (lien('1', '2'),)
    assert graphe.anomalies == ()
    assert isinstance(graphe.noeuds, MappingProxyType)
    with pytest.raises(TypeError):
        graphe.noeuds['4'] = None


def test_ordre_respecte_les_predecesseurs():
    graphe = index([tache(str(rang)) for rang in range(1, 6)],
                   [lien('4', '5'), lien('1', '4'), lien('1', '2'), lien('2', '3')])
    assert ordre(graphe) == ['1', '2', '3', '4', '5']


def test_ordre_constant_sur_donnees_permutees():
    taches = [tache(str(rang), parent='1' if rang in (2, 3) else None) for rang in range(1, 8)]
    liens = [lien('1', '4'), lien('4', '6'), lien('6', '7'), lien('2', '5'), lien('3', '5')]
    reference = ordre(index(taches, liens))
    permutations = [list(reversed(taches)), taches[3:] + taches[:3], taches[::2] + taches[1::2]]
    for taches_permutees in permutations:
        for liens_permutes in (liens, list(reversed(liens))):
            assert ordre(index(taches_permutees, liens_permutes)) == reference


def test_ordre_departage_par_la_contenance():
    graphe = index([tache('10'), tache('2', parent='10')], [])
    assert ordre(graphe) == ['10', '2']
    assert ordre(index([tache('10'), tache('2', parent='10'), tache('3')], [lien('3', '2')])) == ['3', '10', '2']


def test_noeud_manquant_reste_un_diagnostic():
    graphe = index([tache('1')], [lien('1', '9')])
    assert ordre(graphe) == ['1']
    erreur, = graphe.anomalies
    assert (erreur.code, erreur.chemin) == ('NOEUD_MANQUANT', ('1', '9'))
    assert '9' in erreur.message and erreur.message == erreur.affichage().split(' : ', 1)[1]
    graphe = index([tache('1'), tache('2', parent='8')], [])
    assert [erreur.code for erreur in diagnostics(graphe)] == ['NOEUD_MANQUANT']
    assert diagnostics(graphe)[0].chemin == ('8', '2')


def test_arete_dupliquee_et_relation_soi_meme():
    graphe = index([tache('1'), tache('2')], [lien('1', '2'), lien('1', '2', type=2), lien('2', '2')])
    codes = [erreur.code for erreur in diagnostics(graphe)]
    assert codes == ['ARETE_DUPLIQUEE', 'RELATION_SOI_MEME']
    assert len(graphe.liens) == 1
    graphe = index([tache('1', parent='1')], [])
    assert [erreur.code for erreur in diagnostics(graphe)] == ['RELATION_SOI_MEME']


def test_cycle_direct_refuse_avec_chemin():
    graphe = index([tache('1'), tache('2')], [lien('1', '2'), lien('2', '1')])
    assert cycles(graphe) == [('1', '2', '1')]
    erreur, = diagnostics(graphe)
    assert (erreur.code, erreur.chemin) == ('CYCLE_LIEN', ('1', '2', '1'))
    assert erreur.affichage() == '1 → 2 → 1 : Les liens forment une boucle de précédence'
    with pytest.raises(ContratInvalide) as refus:
        ordre(graphe)
    assert 'graphe/1/2/1' in str(refus.value)


def test_cycle_indirect_et_cycles_multiples():
    graphe = index([tache(str(rang)) for rang in range(1, 5)],
                   [lien('1', '2'), lien('2', '3'), lien('3', '1'), lien('1', '4'), lien('4', '1')])
    assert cycles(graphe) == [('1', '2', '3', '1'), ('1', '4', '1')]
    assert len(diagnostics(graphe)) == 2


def test_boucle_de_groupes():
    graphe = index([tache('1', parent='2'), tache('2', parent='1')], [])
    assert cycles_hierarchiques(graphe) == [('1', '2', '1')]
    assert [erreur.code for erreur in diagnostics(graphe)] == ['CYCLE_GROUPE']
    assert ordre(graphe) == ['1', '2']


def test_cycle_herite_entre_contenance_et_lien():
    graphe = index([tache('1'), tache('2', parent='1')], [lien('2', '1')])
    assert cycles(graphe) == [('1', '2', '1')]
    assert cycles_hierarchiques(graphe) == []
    assert [erreur.code for erreur in diagnostics(graphe)] == ['CYCLE_LIEN']
    with pytest.raises(ContratInvalide):
        ordre(graphe)


def test_graphe_profond_sans_epuiser_la_pile():
    taches = [tache(str(rang)) for rang in range(1, MAX_NOEUDS + 1)]
    liens = [lien(str(rang), str(rang + 1)) for rang in range(1, MAX_NOEUDS)]
    graphe = index(taches, liens)
    resultat = ordre(graphe)
    assert len(resultat) == MAX_NOEUDS
    assert (resultat[0], resultat[-1]) == ('1', str(MAX_NOEUDS))
    hierarchie = index([tache(str(rang), parent=str(rang - 1) if rang > 1 else None)
                        for rang in range(1, MAX_NOEUDS + 1)], [])
    assert len(ordre(hierarchie)) == MAX_NOEUDS


def test_bornes_et_entrees_invalides():
    with pytest.raises(ContratInvalide) as refus:
        index([tache(str(rang)) for rang in range(MAX_NOEUDS + 1)], [])
    assert str(MAX_NOEUDS) in str(refus.value)
    with pytest.raises(ContratInvalide):
        index([tache('1'), tache('2')], [lien('1', '2')] * (MAX_LIENS + 1))
    with pytest.raises(ContratInvalide):
        index([tache('1'), tache('1')], [])
    with pytest.raises(ContratInvalide):
        index([{'cle': '1'}], [])
    with pytest.raises(ContratInvalide):
        index([tache('1')], [('1', '2')])
    with pytest.raises(ContratInvalide):
        ordre({'noeuds': {}})


def test_depuis_instantane_et_affichage():
    instantane = Instantane(projet=Projet('p', 'Projet'),
                            taches=(tache('2', parent='1'), tache('1')),
                            liens=(lien('1', '2'),))
    assert ordre(depuis_instantane(instantane)) == ['1', '2']
    with pytest.raises(ContratInvalide):
        depuis_instantane({'taches': []})
    erreur = diagnostics(index([tache('1')], [lien('1', '1')]))[0]
    assert erreur.vers_dict() == {'code': 'RELATION_SOI_MEME', 'chemin': ['1'],
                                  'message': "Une tâche ne peut pas dépendre d'elle-même"}
    assert isinstance(index([], []), Graphe)
    assert ordre(index([], [])) == []
