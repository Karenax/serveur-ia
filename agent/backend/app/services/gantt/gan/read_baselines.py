"""Lecture des baselines d'un .gan (carte GAN-D08).

Une baseline est un instantané daté d'un planning. Le corpus 3.3.3330 n'en
contient aucune : la structure acceptée est donc déclarée ici, et tout élément
qui s'en écarte est signalé au lieu d'être deviné.

Une baseline importée garde ses propres dates : elle est reliée aux tâches
courantes par leur identifiant, mais sa valeur ne change pas quand le planning
courant est édité.

Les attributs retenus sont ceux de la structure déclarée, un par un. Un attribut
en plus est nommé et compté : le writer refuse alors de réécrire la baseline
plutôt que de perdre en silence ce qu'il n'a pas su lire.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping

from .xml_input import Document, lire_document

#: Codes d'écart de lecture des baselines.
CODES: dict[str, str] = {
    "AUCUNE_BASELINE": "le fichier ne contient aucune baseline",
    "TACHE_INCONNUE": "la baseline référence une tâche absente du planning courant",
    "TACHE_SANS_DATE": "la tâche de baseline n'a ni début ni durée",
    "STRUCTURE_INCONNUE": "la baseline ne suit pas la structure déclarée",
    "ATTRIBUT_HORS_SCHEMA": "la baseline porte un attribut absent de la structure déclarée",
}

#: Attributs déclarés par la structure acceptée.
ATTRIBUTS_BASELINE: frozenset[str] = frozenset({"id", "name", "date"})
ATTRIBUTS_TACHE: frozenset[str] = frozenset({"id", "start", "duration", "complete"})


def _hors_schema(attributs: Any, declares: frozenset[str]) -> tuple[str, ...]:
    """Attributs lus qui ne sont pas déclarés, triés pour un rapport stable."""
    return tuple(sorted(nom for nom in attributs if nom not in declares))


class BaselineInvalide(ValueError):
    """Baseline invalide, avec le chemin fautif."""

    def __init__(self, chemin: str, message: str) -> None:
        super().__init__(f"{chemin}: {message}")
        self.chemin = chemin
        self.message = message


@dataclass(frozen=True)
class TacheBaseline:
    """État d'une tâche au moment de la baseline."""

    id: str
    debut: date | None
    duree: int | None
    avancement: int | None
    attributs_hors_schema: tuple[str, ...] = ()

    def vers_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "debut": self.debut.isoformat() if self.debut else None,
            "duree": self.duree,
            "avancement": self.avancement,
            "attributs_hors_schema": list(self.attributs_hors_schema),
        }


@dataclass(frozen=True)
class Baseline:
    """Instantané daté, relié aux tâches courantes par identifiant."""

    id: str
    nom: str
    date: date | None
    taches: tuple[TacheBaseline, ...]
    taches_connues: tuple[str, ...]
    taches_inconnues: tuple[str, ...]
    attributs_hors_schema: tuple[str, ...] = ()

    def par_id(self) -> dict[str, TacheBaseline]:
        return {tache.id: tache for tache in self.taches}

    def vers_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "nom": self.nom,
            "date": self.date.isoformat() if self.date else None,
            "taches": [tache.vers_dict() for tache in self.taches],
            "taches_connues": list(self.taches_connues),
            "taches_inconnues": list(self.taches_inconnues),
            "attributs_hors_schema": list(self.attributs_hors_schema),
        }


@dataclass(frozen=True)
class Baselines:
    """Baselines lues, avec leurs écarts."""

    baselines: tuple[Baseline, ...]
    ecarts: tuple[str, ...]
    empreinte: str

    def vers_dict(self) -> dict[str, Any]:
        return {
            "baselines": [baseline.vers_dict() for baseline in self.baselines],
            "ecarts": list(self.ecarts),
            "empreinte": self.empreinte,
        }


def _entier(valeur: str | None, chemin: str) -> int | None:
    if valeur is None:
        return None
    try:
        return int(valeur)
    except ValueError as erreur:
        raise BaselineInvalide(chemin, f"entier attendu, reçu {valeur!r}") from erreur


def _date(valeur: str | None, chemin: str) -> date | None:
    if valeur is None:
        return None
    try:
        return date.fromisoformat(valeur)
    except ValueError as erreur:
        raise BaselineInvalide(chemin, f"date ISO attendue, reçu {valeur!r}") from erreur


def _tache(noeud: Any, chemin: str) -> TacheBaseline:
    identifiant = noeud.get("id")
    if identifiant is None:
        raise BaselineInvalide(chemin, "tâche de baseline sans identifiant")
    return TacheBaseline(
        id=identifiant,
        debut=_date(noeud.get("start"), f"{chemin}/start"),
        duree=_entier(noeud.get("duration"), f"{chemin}/duration"),
        avancement=_entier(noeud.get("complete"), f"{chemin}/complete"),
        attributs_hors_schema=_hors_schema(noeud.attrib, ATTRIBUTS_TACHE),
    )


def lire_baselines(
    chemin: str | Path,
    *,
    document: Document | None = None,
    taches_connues: set[str] | None = None,
) -> Baselines:
    """Lire les baselines d'un .gan déjà borné, sans toucher au planning courant."""
    lu = document if document is not None else lire_document(chemin)
    section = lu.racine.find("baselines")
    if section is None:
        return Baselines(baselines=(), ecarts=(CODES["AUCUNE_BASELINE"],), empreinte=lu.empreinte)

    connues = set(taches_connues or ())
    baselines: list[Baseline] = []
    ecarts: list[str] = []
    for index, noeud in enumerate(section.findall("baseline")):
        chemin_base = f"baselines/baseline[{index}]"
        identifiant = noeud.get("id") or str(index)
        hors_schema = _hors_schema(noeud.attrib, ATTRIBUTS_BASELINE)
        if hors_schema:
            ecarts.append(f"{CODES['ATTRIBUT_HORS_SCHEMA']}: {identifiant} ({', '.join(hors_schema)})")
        taches = []
        inconnues = []
        for position, enfant in enumerate(noeud.findall("task")):
            tache = _tache(enfant, f"{chemin_base}/task[{position}]")
            taches.append(tache)
            if tache.attributs_hors_schema:
                ecarts.append(
                    f"{CODES['ATTRIBUT_HORS_SCHEMA']}: {identifiant}/{tache.id} "
                    f"({', '.join(tache.attributs_hors_schema)})"
                )
            if tache.debut is None and tache.duree is None:
                ecarts.append(f"{CODES['TACHE_SANS_DATE']}: {tache.id}")
            if connues and tache.id not in connues:
                inconnues.append(tache.id)
        if connues and inconnues:
            ecarts.append(f"{CODES['TACHE_INCONNUE']}: {', '.join(inconnues)}")
        baselines.append(
            Baseline(
                id=identifiant,
                nom=noeud.get("name", ""),
                date=_date(noeud.get("date"), f"{chemin_base}/date"),
                taches=tuple(taches),
                taches_connues=tuple(tache.id for tache in taches if not connues or tache.id in connues),
                taches_inconnues=tuple(inconnues),
                attributs_hors_schema=hors_schema,
            )
        )
    if not baselines:
        ecarts.append(CODES["AUCUNE_BASELINE"])
    return Baselines(baselines=tuple(baselines), ecarts=tuple(ecarts), empreinte=lu.empreinte)
