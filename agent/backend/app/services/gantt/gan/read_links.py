"""Résolution des liens d'un .gan (carte GAN-D06).

Dans le fichier, un `<depend>` est écrit dans la tâche **prédécesseur** et son
attribut `id` désigne la tâche **successeur** (mesure A05, manifeste des cas).
Le lecteur rend donc `source` = tâche qui porte l'élément, `cible` = tâche visée.

Les références sont résolues après lecture de toutes les tâches, ce qui autorise
une arête vers une tâche écrite plus loin. Un lien cassé, une relation d'une
tâche à elle-même, un doublon ou un cycle ne sont jamais corrigés ni supprimés :
ils restent dans la liste lue et sont isolés dans `ecarts`, avec la tâche et
l'identifiant concernés.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Iterable, Mapping

from .read_tasks import LienGan, Taches, lire_taches

#: Codes d'écart de résolution.
CODES: dict[str, str] = {
    "CIBLE_INCONNUE": "lien vers une tâche absente du fichier",
    "SOI_MEME": "une tâche ne peut pas dépendre d'elle-même",
    "DOUBLON": "deux liens relient les mêmes tâches",
    "CYCLE": "les liens forment une boucle de précédence",
}


@dataclass(frozen=True)
class Lien:
    """Lien résolu : source = porteur du `depend`, cible = tâche visée."""

    source: str
    cible: str
    type: int
    nature: str
    difference: int
    durete: str

    @property
    def souple(self) -> bool:
        return self.durete == "Rubber"

    def vers_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "cible": self.cible,
            "type": self.type,
            "nature": self.nature,
            "difference": self.difference,
            "durete": self.durete,
            "souple": self.souple,
        }


@dataclass(frozen=True)
class Ecart:
    """Écart de résolution, avec la tâche et l'identifiant en cause."""

    code: str
    tache: str | None
    cible: str | None
    message: str

    def vers_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "tache": self.tache,
            "cible": self.cible,
            "message": self.message,
        }


@dataclass(frozen=True)
class Liens:
    """Liens lus, résolus et isolés."""

    liens: tuple[Lien, ...]
    resolus: tuple[Lien, ...]
    ecarts: tuple[Ecart, ...]
    cycles: tuple[tuple[str, ...], ...]
    empreinte: str

    def par_tache(self) -> Mapping[str, tuple[Lien, ...]]:
        index: dict[str, list[Lien]] = {}
        for lien in self.resolus:
            index.setdefault(lien.source, []).append(lien)
        return MappingProxyType({cle: tuple(valeurs) for cle, valeurs in index.items()})

    def successeurs(self, tache: str) -> tuple[str, ...]:
        return tuple(lien.cible for lien in self.resolus if lien.source == tache)

    def predecesseurs(self, tache: str) -> tuple[str, ...]:
        return tuple(lien.source for lien in self.resolus if lien.cible == tache)

    def vers_dict(self) -> dict[str, Any]:
        return {
            "liens": [lien.vers_dict() for lien in self.liens],
            "ecarts": [ecart.vers_dict() for ecart in self.ecarts],
            "cycles": [list(cycle) for cycle in self.cycles],
            "empreinte": self.empreinte,
        }


def _cycles(aretes: Iterable[tuple[str, str]]) -> tuple[tuple[str, ...], ...]:
    """Cycles détectés sans récursion, chaque cycle rendu une seule fois."""
    suivants: dict[str, list[str]] = {}
    for source, cible in aretes:
        suivants.setdefault(source, []).append(cible)

    etat: dict[str, int] = {}
    trouves: list[tuple[str, ...]] = []
    vus: set[frozenset[str]] = set()
    for depart in sorted(suivants):
        if etat.get(depart, 0):
            continue
        pile: list[tuple[str, int]] = [(depart, 0)]
        chemin: list[str] = []
        while pile:
            noeud, position = pile[-1]
            if position == 0:
                etat[noeud] = 1
                chemin.append(noeud)
            voisins = suivants.get(noeud, [])
            if position < len(voisins):
                pile[-1] = (noeud, position + 1)
                voisin = voisins[position]
                if etat.get(voisin, 0) == 1:
                    debut = chemin.index(voisin)
                    cycle = tuple(chemin[debut:])
                    cle = frozenset(cycle)
                    if cle not in vus:
                        vus.add(cle)
                        trouves.append(cycle)
                elif etat.get(voisin, 0) == 0:
                    pile.append((voisin, 0))
            else:
                etat[noeud] = 2
                chemin.pop()
                pile.pop()
    return tuple(trouves)


def lire_liens(chemin: str | Path, *, taches: Taches | None = None) -> Liens:
    """Résoudre les liens d'un .gan déjà lu, sans corriger ni supprimer."""
    lues = taches if taches is not None else lire_taches(chemin)
    identifiants = {tache.id for tache in lues.taches}

    liens: list[Lien] = []
    ecarts: list[Ecart] = []
    vus: set[tuple[str, str]] = set()
    for tache in lues.taches:
        for brut in tache.liens:
            lien = Lien(
                source=tache.id,
                cible=brut.predecesseur,
                type=brut.type,
                nature=brut.nature,
                difference=brut.difference,
                durete=brut.durete,
            )
            liens.append(lien)
            if lien.cible not in identifiants:
                ecarts.append(
                    Ecart(
                        code="CIBLE_INCONNUE",
                        tache=tache.id,
                        cible=lien.cible,
                        message=f"{CODES['CIBLE_INCONNUE']}: {lien.cible}",
                    )
                )
            if lien.source == lien.cible:
                ecarts.append(
                    Ecart(
                        code="SOI_MEME",
                        tache=tache.id,
                        cible=lien.cible,
                        message=CODES["SOI_MEME"],
                    )
                )
            cle = (lien.source, lien.cible)
            if cle in vus:
                ecarts.append(
                    Ecart(
                        code="DOUBLON",
                        tache=tache.id,
                        cible=lien.cible,
                        message=CODES["DOUBLON"],
                    )
                )
            vus.add(cle)

    resolues = [
        lien
        for lien in liens
        if lien.cible in identifiants and lien.cible != lien.source
    ]
    cycles = _cycles([(lien.source, lien.cible) for lien in resolues])
    for cycle in cycles:
        ecarts.append(
            Ecart(
                code="CYCLE",
                tache=cycle[0],
                cible=cycle[-1],
                message=f"{CODES['CYCLE']}: {' -> '.join(cycle)}",
            )
        )

    return Liens(
        liens=tuple(liens),
        resolus=tuple(resolues),
        ecarts=tuple(ecarts),
        cycles=cycles,
        empreinte=lues.empreinte,
    )
