"""Tâches récapitulatives : enveloppes, agrégats et héritage (GAN-C06).

Un groupe n'a pas de dates propres : il couvre ses enfants. L'enveloppe prend le
plus tôt des débuts, le plus tardif des fins exclusives et la plus tardive des
fins affichées, à profondeur quelconque. Un groupe vide n'a pas d'intervalle :
aucune date n'est inventée, et l'écran doit l'afficher comme non planifié.

La progression d'un groupe est une moyenne pondérée par la durée ouvrée de ses
enfants datés ; à défaut de durée, la moyenne simple. Cette règle est une
spécification Kiara, pas une mesure de la référence : elle est écrite ici pour
être opposable aux écrans et aux exports.

Les enfants archivés sont exclus de l'agrégat mais restent dans le graphe. Le
contrat de calcul ne porte pas encore cet état : l'exclusion se fait par une
liste explicite, jamais par une supposition.
"""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass

from .calendar import CalendrierTravail, compter
from .domain import ContratInvalide
from .graph import Graphe, cycles_hierarchiques, rang
from .intervals import Intervalle


def combiner(valeurs, calendrier: CalendrierTravail) -> Intervalle | None:
    """Enveloppe d'un ensemble d'intervalles ; None si aucun n'est daté."""
    if not isinstance(calendrier, CalendrierTravail):
        raise ContratInvalide("groupe : calendrier de travail attendu")
    dates = [valeur for valeur in valeurs if valeur is not None]
    if not dates:
        return None
    for valeur in dates:
        if not isinstance(valeur, Intervalle):
            raise ContratInvalide("groupe : intervalle attendu")
    debut = min(valeur.debut for valeur in dates)
    fin_exclusive = max(valeur.fin_exclusive for valeur in dates)
    fin_affichee = max(valeur.fin_affichee for valeur in dates)
    return Intervalle(debut, debut, fin_exclusive, fin_affichee,
                      compter(calendrier, debut, fin_exclusive), False, False)


@dataclass(frozen=True)
class Enveloppe:
    cle: str
    niveau: int
    enfants: tuple[str, ...]
    retenus: tuple[str, ...]
    intervalle: Intervalle | None
    progression: int | None
    sans_date: bool

    def vers_dict(self) -> dict:
        return {"cle": self.cle, "niveau": self.niveau, "enfants": list(self.enfants),
                "retenus": list(self.retenus),
                "intervalle": self.intervalle.vers_dict() if self.intervalle else None,
                "progression": self.progression, "sans_date": self.sans_date}


def _groupes(graphe: Graphe, groupes) -> list[str]:
    if groupes is not None and not isinstance(groupes, (list, tuple, set, frozenset)):
        raise ContratInvalide("groupe : liste de clés attendue")
    connus = set(graphe.noeuds)
    declares = [cle for cle in (groupes if groupes is not None else ()) if cle not in connus]
    if declares:
        raise ContratInvalide(f"groupe inconnu : {declares[0]}")
    if groupes is None:
        return [cle for cle in graphe.cles() if graphe.noeuds[cle].enfants]
    return sorted(set(groupes) | {cle for cle in graphe.cles() if graphe.noeuds[cle].enfants}, key=rang)


def _niveaux(graphe: Graphe, groupes: list[str]) -> dict[str, int]:
    """Profondeur depuis la racine : 0 pour un groupe racine."""
    ensemble = set(groupes)
    enfants = {cle: [enfant for enfant in graphe.noeuds[cle].enfants if enfant in ensemble] for cle in groupes}
    parents = defaultdict(list)
    for cle, valeurs in enfants.items():
        for enfant in valeurs:
            parents[enfant].append(cle)
    restant = {cle: len(parents[cle]) for cle in groupes}
    file = sorted((cle for cle in groupes if not parents[cle]), key=rang)
    niveaux = {}
    while file:
        cle = file.pop(0)
        niveaux[cle] = 0 if not parents[cle] else 1 + max(niveaux[parent] for parent in parents[cle])
        for enfant in enfants[cle]:
            restant[enfant] -= 1
            if restant[enfant] == 0:
                file.append(enfant)
    if len(niveaux) != len(groupes):
        boucles = cycles_hierarchiques(graphe)
        chemin = boucles[0] if boucles else tuple(groupes)
        raise ContratInvalide("groupe/" + "/".join(chemin) + " : boucle de contenance")
    return niveaux


def _avancement(avancements, cle):
    if avancements is None:
        return None
    if cle not in avancements:
        raise ContratInvalide(f"avancement/{cle} : valeur absente")
    valeur = avancements[cle]
    if type(valeur) is not int or not 0 <= valeur <= 100:
        raise ContratInvalide(f"avancement/{cle} : entier de 0 à 100 attendu")
    return valeur


def enveloppes(graphe: Graphe, intervalles: dict, calendrier: CalendrierTravail, *,
               groupes=None, archivees=(), avancements=None) -> dict[str, Enveloppe]:
    """Enveloppe de chaque groupe, du plus profond au plus haut."""
    if not isinstance(graphe, Graphe):
        raise ContratInvalide("groupe : objet Graphe attendu")
    if not isinstance(calendrier, CalendrierTravail):
        raise ContratInvalide("groupe : calendrier de travail attendu")
    if not isinstance(intervalles, dict):
        raise ContratInvalide("groupe : index des intervalles attendu")
    if avancements is not None and not isinstance(avancements, dict):
        raise ContratInvalide("groupe : index des avancements attendu")
    for cle, valeur in intervalles.items():
        if cle not in graphe.noeuds:
            raise ContratInvalide(f"intervalle/{cle} : tâche inconnue du graphe")
        if not isinstance(valeur, Intervalle):
            raise ContratInvalide(f"intervalle/{cle} : intervalle attendu")
    exclus = set(archivees)
    liste = _groupes(graphe, groupes)
    niveaux = _niveaux(graphe, liste)
    resultat = {}
    for cle in sorted(liste, key=lambda valeur: (-niveaux[valeur], rang(valeur))):
        enfants = graphe.noeuds[cle].enfants
        retenus = tuple(enfant for enfant in enfants if enfant not in exclus)
        contributions = []
        for enfant in retenus:
            if enfant in niveaux:
                valeur = resultat[enfant]
                contributions.append((valeur.intervalle, valeur.progression))
            else:
                contributions.append((intervalles.get(enfant), _avancement(avancements, enfant)))
        intervalle = combiner([valeur for valeur, _ in contributions], calendrier)
        if intervalle is None:
            resultat[cle] = Enveloppe(cle, niveaux[cle], enfants, retenus, None, None, True)
            continue
        progression = None
        if avancements is not None:
            couples = [(valeur.duree, avancement) for (valeur, avancement) in contributions
                       if valeur is not None and avancement is not None]
            if couples:
                poids = sum(duree for duree, _ in couples if duree > 0)
                if poids:
                    progression = math.floor(sum(duree * avancement for duree, avancement in couples if duree > 0) / poids)
                else:
                    progression = math.floor(sum(avancement for _, avancement in couples) / len(couples))
        resultat[cle] = Enveloppe(cle, niveaux[cle], enfants, retenus, intervalle, progression, False)
    return {cle: resultat[cle] for cle in sorted(resultat, key=rang)}


def complet(graphe: Graphe, intervalles: dict, calendrier: CalendrierTravail, *,
            groupes=None, archivees=(), avancements=None) -> dict[str, Intervalle]:
    """Intervalles des tâches et des groupes datés, prêts pour les liens de C04."""
    valeurs = enveloppes(graphe, intervalles, calendrier, groupes=groupes,
                         archivees=archivees, avancements=avancements)
    resultat = {cle: intervalles[cle] for cle in graphe.cles() if cle in intervalles}
    for cle, enveloppe in valeurs.items():
        if enveloppe.intervalle is not None:
            resultat[cle] = enveloppe.intervalle
    return {cle: resultat[cle] for cle in sorted(resultat, key=rang)}
