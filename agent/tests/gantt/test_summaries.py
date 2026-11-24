"""Tâches récapitulatives : enveloppes, progressions et héritage (GAN-C06)."""
from datetime import date

import pytest

from backend.app.services.gantt.calendar import CalendrierTravail
from backend.app.services.gantt.dependencies import borne
from backend.app.services.gantt.domain import ContratInvalide, Lien, Tache
from backend.app.services.gantt.graph import index
from backend.app.services.gantt.intervals import intervalle
from backend.app.services.gantt.summaries import Enveloppe, complet, enveloppes

CALENDRIER = CalendrierTravail()


def refuse(callable_, motif):
    with pytest.raises(ContratInvalide) as error:
        callable_()
    assert motif in str(error.value)
    return error.value


def graphe_arbre():
    taches = [Tache('1', 'Racine', type='groupe'),
              Tache('2', 'Sous', parent='1', type='groupe'),
              Tache('3', 'A', parent='2'),
              Tache('4', 'B', parent='2'),
              Tache('5', 'Jalon', parent='1', type='jalon'),
              Tache('6', 'Vide', type='groupe')]
    return index(taches, [])


def intervalles(cases):
    return {cle: intervalle(debut, duree, CALENDRIER, jalon=jalon) for cle, (debut, duree, jalon) in cases.items()}


def test_deux_niveaux_de_groupes():
    valeurs = enveloppes(graphe_arbre(), intervalles({'3': ('2026-11-24', 2, False),
                                                      '4': ('2026-11-30', 3, False),
                                                      '5': ('2026-11-27', 0, True)}), CALENDRIER)
    sous, racine = valeurs['2'], valeurs['1']
    assert (sous.niveau, racine.niveau) == (1, 0)
    assert sous.enfants == ('3', '4') and racine.enfants == ('2', '5')
    assert (sous.intervalle.debut, sous.intervalle.fin_exclusive) == (date(2026, 11, 24), date(2026, 12, 3))
    assert (sous.intervalle.fin_affichee, sous.intervalle.duree) == (date(2026, 12, 2), 7)
    assert (racine.intervalle.debut, racine.intervalle.fin_exclusive) == (date(2026, 11, 24), date(2026, 12, 3))


def test_groupe_vide_sans_date_inventee():
    valeurs = enveloppes(graphe_arbre(), intervalles({'3': ('2026-11-24', 2, False)}), CALENDRIER, groupes=['6'])
    vide = valeurs['6']
    assert (vide.intervalle, vide.progression, vide.sans_date, vide.retenus) == (None, None, True, ())
    assert vide.vers_dict()['intervalle'] is None


def test_melange_tache_et_jalon():
    valeurs = enveloppes(graphe_arbre(), intervalles({'3': ('2026-11-24', 2, False),
                                                      '5': ('2026-11-20', 0, True)}), CALENDRIER)
    racine = valeurs['1']
    assert racine.intervalle.debut == date(2026, 11, 20)
    assert racine.intervalle.fin_affichee == date(2026, 11, 25)


def test_groupe_de_jalons():
    graphe = index([Tache('1', 'Jalons', type='groupe'), Tache('2', 'Début', parent='1', type='jalon'),
                    Tache('3', 'Fin', parent='1', type='jalon')], [])
    valeurs = enveloppes(graphe, intervalles({'2': ('2026-11-24', 0, True), '3': ('2026-11-30', 0, True)}), CALENDRIER)
    groupe = valeurs['1']
    assert (groupe.intervalle.debut, groupe.intervalle.fin_exclusive) == (date(2026, 11, 24), date(2026, 11, 30))
    assert (groupe.intervalle.duree, groupe.intervalle.fin_affichee) == (4, date(2026, 11, 30))


def test_progression_ponderee_par_la_duree():
    avancements = {'3': 0, '4': 100, '5': 100}
    valeurs = enveloppes(graphe_arbre(), intervalles({'3': ('2026-11-24', 2, False),
                                                      '4': ('2026-11-30', 3, False),
                                                      '5': ('2026-11-27', 0, True)}), CALENDRIER,
                         avancements=avancements)
    assert valeurs['2'].progression == 60
    assert valeurs['1'].progression == 60
    jalons = index([Tache('1', 'Jalons', type='groupe'), Tache('2', 'A', parent='1', type='jalon'),
                    Tache('3', 'B', parent='1', type='jalon')], [])
    valeurs = enveloppes(jalons, intervalles({'2': ('2026-11-24', 0, True), '3': ('2026-11-30', 0, True)}),
                         CALENDRIER, avancements={'2': 0, '3': 100})
    assert valeurs['1'].progression == 50
    assert enveloppes(graphe_arbre(), intervalles({'3': ('2026-11-24', 2, False)}), CALENDRIER)['1'].progression is None


def test_enfant_archive_exclu_de_l_agregat():
    valeurs = enveloppes(graphe_arbre(), intervalles({'3': ('2026-11-24', 2, False),
                                                      '4': ('2026-12-15', 3, False)}), CALENDRIER,
                         archivees=['4'], avancements={'3': 0, '5': 100})
    racine = valeurs['1']
    assert racine.retenus == ('2', '5')
    assert racine.intervalle.fin_exclusive == date(2026, 11, 26)
    assert valeurs['2'].progression == 0


def test_deplacement_d_un_enfant_change_l_enveloppe():
    graphe = index([Tache('1', 'Racine', type='groupe'), Tache('2', 'Mobile', parent='1')], [])
    avant = enveloppes(graphe, {'2': intervalle('2026-11-24', 2, CALENDRIER)}, CALENDRIER)['1']
    apres = enveloppes(graphe, {'2': intervalle('2026-12-03', 2, CALENDRIER)}, CALENDRIER)['1']
    assert avant.intervalle.fin_exclusive == date(2026, 11, 26)
    assert apres.intervalle.fin_exclusive == date(2026, 12, 7)
    assert apres.intervalle.debut > avant.intervalle.debut


def test_lien_de_groupe_herite_de_la_fin_la_plus_tardive():
    graphe = index([Tache('1', 'Groupe', type='groupe'), Tache('2', 'A', parent='1'),
                    Tache('3', 'B', parent='1'), Tache('9', 'Suite')], [])
    valeurs = enveloppes(graphe, {'2': intervalle('2026-11-24', 3, CALENDRIER),
                                  '3': intervalle('2026-11-26', 3, CALENDRIER)}, CALENDRIER)
    groupe = valeurs['1'].intervalle
    assert groupe.fin_exclusive == date(2026, 12, 1)
    assert borne(Lien('1', '9', type=2), groupe, 2, CALENDRIER).date == date(2026, 12, 1)
    assert borne(Lien('1', '9', type=1), groupe, 2, CALENDRIER).date == date(2026, 11, 24)


def test_profondeur_arbitraire_sans_recursion():
    taches = [Tache('g0', 'Racine', type='groupe')]
    for rang in range(1, 300):
        taches.append(Tache(f'g{rang}', f'Groupe {rang}', parent=f'g{rang - 1}', type='groupe'))
    taches.append(Tache('tache', 'Tâche', parent='g299'))
    graphe = index(taches, [])
    valeurs = enveloppes(graphe, {'tache': intervalle('2026-11-24', 2, CALENDRIER)}, CALENDRIER)
    assert len(valeurs) == 300
    assert valeurs['g0'].intervalle == valeurs['g299'].intervalle
    assert valeurs['g0'].niveau == 0 and valeurs['g299'].niveau == 299


def test_boucle_de_groupes_refusee_avec_chemin():
    graphe = index([Tache('1', 'A', parent='2', type='groupe'), Tache('2', 'B', parent='1', type='groupe')], [])
    message = refuse(lambda: enveloppes(graphe, {}, CALENDRIER), 'groupe/1/2/1')
    assert 'boucle de contenance' in str(message)


def test_avancements_invalides():
    graphe = graphe_arbre()
    valeurs = intervalles({'3': ('2026-11-24', 2, False)})
    refuse(lambda: enveloppes(graphe, valeurs, CALENDRIER, avancements={'3': 40}), 'valeur absente')
    refuse(lambda: enveloppes(graphe, valeurs, CALENDRIER, avancements={'3': 101}), 'entier de 0 à 100 attendu')
    refuse(lambda: enveloppes(graphe, valeurs, CALENDRIER, avancements={'3': True}), 'entier de 0 à 100 attendu')
    refuse(lambda: enveloppes(graphe, valeurs, CALENDRIER, avancements=['3']), 'index des avancements attendu')


def test_entrees_invalides():
    graphe = graphe_arbre()
    refuse(lambda: enveloppes({'noeuds': {}}, {}, CALENDRIER), 'objet Graphe attendu')
    refuse(lambda: enveloppes(graphe, {}, None), 'calendrier de travail attendu')
    refuse(lambda: enveloppes(graphe, [], CALENDRIER), 'index des intervalles attendu')
    refuse(lambda: enveloppes(graphe, {'99': intervalle('2026-11-24', 1, CALENDRIER)}, CALENDRIER), 'tâche inconnue')
    refuse(lambda: enveloppes(graphe, {'3': {'debut': '2026-11-24'}}, CALENDRIER), 'intervalle attendu')
    refuse(lambda: enveloppes(graphe, {}, CALENDRIER, groupes=['99']), 'groupe inconnu')
    refuse(lambda: enveloppes(graphe, {}, CALENDRIER, groupes='6'), 'liste de clés attendue')


def test_complet_fusionne_taches_et_groupes():
    graphe = graphe_arbre()
    valeurs = complet(graphe, intervalles({'3': ('2026-11-24', 2, False),
                                           '4': ('2026-11-30', 1, False)}), CALENDRIER)
    assert sorted(valeurs) == ['1', '2', '3', '4']
    assert valeurs['1'] == valeurs['2']
    assert isinstance(valeurs['3'], type(valeurs['1']))
    assert valeurs['1'].duree == 5
