"""Propriétés du moteur : déterminisme, graines, bornes et isolement (GAN-C15)."""
import json
import random
import time

import pytest

from backend.app.services.gantt.domain import (Calendrier, ContratInvalide, Instantane, LIMITES,
                                               Lien, Projet, Tache)
from backend.app.services.gantt.scheduler import calculer


def graphe(taille: int, graine: int = 7, feries=('2026-12-25', '2027-01-01')) -> Instantane:
    """Graphe déterministe : mêmes paramètres, mêmes tâches et mêmes liens."""
    rnd = random.Random(graine)
    taches = []
    for index in range(taille):
        duree = 0 if rnd.random() < 0.05 else rnd.randint(1, 5)
        taches.append(Tache(f't{index:04d}', f'T{index}', duree=duree,
                            type='jalon' if duree == 0 else 'tache',
                            debut='2026-11-24' if index < 3 else None))
    liens = []
    for index in range(1, taille):
        for _ in range(rnd.randint(0, 2)):
            precedent = rnd.randrange(index)
            liens.append(Lien(f't{precedent:04d}', f't{index:04d}',
                              type=rnd.choice([1, 2, 3, 4]),
                              decalage=rnd.randint(-2, 2),
                              fermete='souple' if rnd.random() < 0.1 else 'forte'))
    return Instantane(projet=Projet('p', 'Projet'), taches=tuple(taches), liens=tuple(liens),
                      calendrier=Calendrier(feries=tuple(feries)))


def projection(instantane: Instantane) -> dict:
    return calculer(instantane).vers_projection('kiara')


def test_meme_graine_donne_le_meme_graphe_et_les_memes_dates():
    premier = graphe(60, graine=11)
    second = graphe(60, graine=11)
    autre = graphe(60, graine=12)
    assert premier.vers_json() == second.vers_json()
    assert projection(premier) == projection(second)
    assert premier.vers_json() != autre.vers_json()


def test_idempotence_sur_un_graphe_genere():
    plan = calculer(graphe(100))
    assert calculer(plan.instantane).vers_projection('kiara') == plan.vers_projection('kiara')


def test_bornes_de_taille_et_de_temps():
    instantane = graphe(LIMITES['taches'])
    depart = time.perf_counter()
    plan = calculer(instantane)
    duree = time.perf_counter() - depart
    taille = len(json.dumps(plan.vers_projection('kiara'), ensure_ascii=False))
    assert len(plan.ordre) == LIMITES["taches"]
    assert duree < 5.0, duree
    assert taille < LIMITES['caracteres_json'], taille


def test_un_cycle_est_refuse_sans_plan_partiel():
    taches = (Tache('a', 'A', debut='2026-11-24', duree=2), Tache('b', 'B', duree=1),
              Tache('c', 'C', duree=1))
    liens = (Lien('a', 'b'), Lien('b', 'c'), Lien('c', 'a'))
    with pytest.raises(ContratInvalide) as erreur:
        calculer(Instantane(projet=Projet('p', 'P'), taches=taches, liens=liens))
    assert 'cycle' in str(erreur.value)


def test_isolement_de_deux_projets():
    premier = graphe(40, graine=21)
    second = graphe(40, graine=22)
    avant = projection(premier)
    projection(second)
    assert projection(premier) == avant


def test_les_feries_deplacent_sans_contredire():
    ordinaire = calculer(graphe(40, graine=5, feries=()))
    ferie = calculer(graphe(40, graine=5, feries=('2026-11-26',)))
    assert not any(diagnostic.code in ('CONTRADICTION', 'DATE_DECALEE')
                   for diagnostic in ferie.diagnostics)
    assert ferie.vers_projection('kiara') != ordinaire.vers_projection('kiara')


def test_le_calcul_ne_modifie_pas_l_instantane():
    instantane = graphe(30, graine=8)
    empreinte = instantane.empreinte()
    calculer(instantane)
    assert instantane.empreinte() == empreinte
