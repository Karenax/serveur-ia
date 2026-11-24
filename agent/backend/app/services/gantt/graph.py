"""Graphe des tâches (GAN-C03).

Le graphe réunit deux relations distinctes : la contenance (un groupe contient
des tâches) et la précédence (un lien oriente une tâche vers une autre). Il
donne un index immuable, un ordre de calcul stable et des chemins d'erreur
affichables, sans jamais lever d'exception pour une anomalie de donnée : une
donnée douteuse produit un diagnostic, un ordre impossible produit un refus
nommé.

L'ordre est calculé sans récursion : une chaîne de deux mille tâches ne peut pas
épuiser la pile. Les itérations sont bornées par le nombre de nœuds et d'arêtes.
"""
from __future__ import annotations

import heapq
from collections import defaultdict
from dataclasses import dataclass
from types import MappingProxyType

from .domain import LIMITES, ContratInvalide, Instantane, Lien, Tache

MAX_NOEUDS = LIMITES["taches"]
MAX_LIENS = LIMITES["liens"]

CODES = {
    "NOEUD_MANQUANT": "Référence à une tâche absente du projet",
    "ARETE_DUPLIQUEE": "Deux liens relient les mêmes tâches",
    "RELATION_SOI_MEME": "Une tâche ne peut pas dépendre d'elle-même",
    "CYCLE_GROUPE": "Les groupes forment une boucle de contenance",
    "CYCLE_LIEN": "Les liens forment une boucle de précédence",
}


def _rang(cle: str) -> tuple:
    """Ordre stable : numérique quand la clé l'est, alphabétique sinon."""
    texte = str(cle)
    if texte.isdigit():
        return (0, int(texte), "")
    return (1, 0, texte)


@dataclass(frozen=True)
class CheminErreur:
    code: str
    chemin: tuple[str, ...]
    message: str

    def affichage(self) -> str:
        return " → ".join(self.chemin) + f" : {self.message}"

    def vers_dict(self) -> dict:
        return {"code": self.code, "chemin": list(self.chemin), "message": self.message}


@dataclass(frozen=True)
class Noeud:
    cle: str
    parent: str | None
    enfants: tuple[str, ...]


@dataclass(frozen=True)
class Graphe:
    noeuds: MappingProxyType
    successeurs: MappingProxyType
    predecesseurs: MappingProxyType
    liens: tuple[Lien, ...]
    anomalies: tuple[CheminErreur, ...]

    def cles(self) -> list[str]:
        return sorted(self.noeuds, key=_rang)


def _erreur(code: str, chemin, message: str | None = None) -> CheminErreur:
    return CheminErreur(code, tuple(chemin), message or CODES[code])


def index(taches, liens) -> Graphe:
    """Indexe les tâches et les liens, et rassemble les anomalies sans lever."""
    taches, liens = tuple(taches), tuple(liens)
    if len(taches) > MAX_NOEUDS:
        raise ContratInvalide(f"taches : {MAX_NOEUDS} tâches au plus")
    if len(liens) > MAX_LIENS:
        raise ContratInvalide(f"liens : {MAX_LIENS} liens au plus")
    parents, anomalies = {}, []
    for tache in taches:
        if not isinstance(tache, Tache):
            raise ContratInvalide("taches : objet Tache attendu")
        if tache.cle in parents:
            raise ContratInvalide(f"taches/{tache.cle} : clé de tâche répétée")
        parents[tache.cle] = tache.parent
    cles = set(parents)
    for cle, parent in parents.items():
        if parent is None:
            continue
        if parent == cle:
            anomalies.append(_erreur("RELATION_SOI_MEME", (cle,)))
        elif parent not in cles:
            anomalies.append(_erreur("NOEUD_MANQUANT", (parent, cle),
                                     f"Le groupe {parent!r} de la tâche {cle!r} est absent"))
    enfants = defaultdict(list)
    for cle, parent in parents.items():
        if parent in cles and parent != cle:
            enfants[parent].append(cle)
    successeurs, predecesseurs, vus, retenus = defaultdict(set), defaultdict(set), set(), []
    for lien in liens:
        if not isinstance(lien, Lien):
            raise ContratInvalide("liens : objet Lien attendu")
        couple = (lien.predecesseur, lien.successeur)
        absents = [cle for cle in couple if cle not in cles]
        if absents:
            anomalies.append(_erreur("NOEUD_MANQUANT", couple,
                                     f"Lien vers une tâche absente : {', '.join(sorted(absents))}"))
            continue
        if lien.predecesseur == lien.successeur:
            anomalies.append(_erreur("RELATION_SOI_MEME", (lien.predecesseur,)))
            continue
        if couple in vus:
            anomalies.append(_erreur("ARETE_DUPLIQUEE", couple,
                                     f"Lien {lien.predecesseur} → {lien.successeur} répété"))
            continue
        vus.add(couple)
        retenus.append(lien)
        successeurs[lien.predecesseur].add(lien.successeur)
        predecesseurs[lien.successeur].add(lien.predecesseur)
    noeuds = {cle: Noeud(cle, parents[cle], tuple(sorted(enfants.get(cle, ()), key=_rang)))
              for cle in sorted(cles, key=_rang)}
    anomalies.sort(key=lambda erreur: (erreur.code, [_rang(cle) for cle in erreur.chemin]))
    return Graphe(MappingProxyType(noeuds),
                  MappingProxyType({cle: tuple(sorted(valeurs, key=_rang)) for cle, valeurs in successeurs.items()}),
                  MappingProxyType({cle: tuple(sorted(valeurs, key=_rang)) for cle, valeurs in predecesseurs.items()}),
                  tuple(retenus), tuple(anomalies))


def depuis_instantane(instantane: Instantane) -> Graphe:
    if not isinstance(instantane, Instantane):
        raise ContratInvalide("graphe : objet Instantane attendu")
    return index(instantane.taches, instantane.liens)


def _adjacences(graphe: Graphe, *, liens: bool, hierarchie: bool):
    sortie = defaultdict(set)
    if liens:
        for cle, valeurs in graphe.successeurs.items():
            sortie[cle].update(valeurs)
    if hierarchie:
        for cle, noeud in graphe.noeuds.items():
            if noeud.parent in graphe.noeuds and noeud.parent != cle:
                sortie[noeud.parent].add(cle)
    return {cle: tuple(sorted(valeurs, key=_rang)) for cle, valeurs in sortie.items()}


def _cycles(adjacence, cles) -> list[tuple[str, ...]]:
    """Détecte les cycles sans récursion, un chemin lisible par cycle."""
    visite, trouves, connus = set(), [], set()
    for depart in sorted(cles, key=_rang):
        if depart in visite:
            continue
        pile = [(depart, iter(adjacence.get(depart, ())))]
        chemin = [depart]
        position = {depart: 0}
        while pile:
            noeud, iterateur = pile[-1]
            suivant = next(iterateur, None)
            if suivant is None:
                pile.pop()
                position.pop(chemin.pop(), None)
                visite.add(noeud)
                continue
            if suivant in position:
                cycle = tuple(chemin[position[suivant]:] + [suivant])
                pivoter = min(range(len(cycle) - 1), key=lambda rang: _rang(cycle[rang]))
                canonique = cycle[pivoter:-1] + cycle[:pivoter + 1]
                if canonique not in connus:
                    connus.add(canonique)
                    trouves.append(canonique)
                continue
            if suivant in visite:
                continue
            chemin.append(suivant)
            position[suivant] = len(chemin) - 1
            pile.append((suivant, iter(adjacence.get(suivant, ()))))
    return sorted(trouves, key=lambda cycle: [_rang(cle) for cle in cycle])


def cycles_hierarchiques(graphe: Graphe) -> list[tuple[str, ...]]:
    """Boucles de contenance seules : un groupe qui se contient lui-même."""
    return _cycles(_adjacences(graphe, liens=False, hierarchie=True), graphe.noeuds)


def cycles(graphe: Graphe) -> list[tuple[str, ...]]:
    """Boucles combinant liens et contenance, y compris les cycles hérités."""
    return _cycles(_adjacences(graphe, liens=True, hierarchie=True), graphe.noeuds)


def diagnostics(graphe: Graphe) -> list[CheminErreur]:
    """Toutes les anomalies, triées, sans doublon entre contenance et précédence."""
    trouvees = list(graphe.anomalies)
    hierarchiques = set(cycles_hierarchiques(graphe))
    for cycle in hierarchiques:
        trouvees.append(_erreur("CYCLE_GROUPE", cycle))
    for cycle in cycles(graphe):
        if cycle in hierarchiques:
            continue
        trouvees.append(_erreur("CYCLE_LIEN", cycle))
    uniques, vus = [], set()
    for erreur in trouvees:
        marque = (erreur.code, erreur.chemin)
        if marque not in vus:
            vus.add(marque)
            uniques.append(erreur)
    return sorted(uniques, key=lambda erreur: (erreur.code, [_rang(cle) for cle in erreur.chemin]))


def _rangs_hierarchiques(graphe: Graphe) -> dict:
    """Rang d'affichage : parent avant enfants, frères par clé, racines d'abord."""
    enfants = defaultdict(list)
    racines = []
    for cle in graphe.cles():
        parent = graphe.noeuds[cle].parent
        if parent in graphe.noeuds and parent != cle:
            enfants[parent].append(cle)
        else:
            racines.append(cle)
    rang = {}
    pile = list(reversed(racines))
    while pile and len(rang) < len(graphe.noeuds):
        cle = pile.pop()
        if cle in rang:
            continue
        rang[cle] = len(rang)
        for enfant in reversed(enfants.get(cle, ())):
            pile.append(enfant)
    for cle in graphe.cles():
        if cle not in rang:
            rang[cle] = len(rang)
    return rang


def ordre(graphe: Graphe) -> list[str]:
    """Ordre de calcul stable : prédécesseurs d'abord, groupes et clés en départage.

    Un cycle qui mêle liens et contenance rend l'ordre impossible : le refus
    porte le chemin fautif. Une boucle de groupes seule ne bloque pas l'ordre de
    précédence : elle reste un diagnostic. Les anomalies de donnée (nœud absent,
    arête répétée) ne bloquent pas l'ordre : elles sont déjà dans les diagnostics.
    """
    if not isinstance(graphe, Graphe):
        raise ContratInvalide("graphe : objet Graphe attendu")
    hierarchiques = set(cycles_hierarchiques(graphe))
    bloquantes = [boucle for boucle in cycles(graphe) if boucle not in hierarchiques]
    if bloquantes:
        raise ContratInvalide("graphe/" + "/".join(bloquantes[0]) + " : " + CODES["CYCLE_LIEN"])
    rangs = _rangs_hierarchiques(graphe)
    indegre = {cle: 0 for cle in graphe.noeuds}
    for cle, valeurs in graphe.successeurs.items():
        for suivant in valeurs:
            indegre[suivant] += 1
    prets = [(rangs[cle], _rang(cle), cle) for cle, compte in indegre.items() if compte == 0]
    heapq.heapify(prets)
    resultat = []
    while prets:
        _, _, cle = heapq.heappop(prets)
        resultat.append(cle)
        for suivant in graphe.successeurs.get(cle, ()):
            indegre[suivant] -= 1
            if indegre[suivant] == 0:
                heapq.heappush(prets, (rangs[suivant], _rang(suivant), suivant))
        if len(resultat) > len(graphe.noeuds):
            raise ContratInvalide("graphe : ordre incohérent")
    if len(resultat) != len(graphe.noeuds):
        boucles = cycles(graphe)
        if not boucles:
            raise ContratInvalide("graphe : ordre incomplet sans cycle identifié")
        premier = boucles[0]
        raise ContratInvalide("graphe/" + "/".join(premier) + " : " + CODES["CYCLE_LIEN"])
    return resultat
