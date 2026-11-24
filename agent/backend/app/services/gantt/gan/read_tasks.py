"""Lecture des tâches, groupes, jalons et liens d'un .gan (carte GAN-D04).

Les valeurs sont typées et validées : une date ISO, une durée entière positive,
un avancement de 0 à 100, un type de lien de 1 à 4. Un champ invalide rend un
`TacheInvalide` qui nomme le chemin fautif (`tasks/task[2]/duration`), jamais une
valeur silencieusement corrigée. Les définitions de champs personnalisés lues
dans `<taskproperties>` servent à nommer les valeurs portées par les tâches.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping

from .xml_input import Document, lire_document

#: Types de lien admis par GanttProject.
TYPES_LIEN: dict[int, str] = {
    1: "fin-debut",
    2: "debut-debut",
    3: "fin-fin",
    4: "debut-fin",
}

#: Duretés de lien admises.
DURETES: frozenset[str] = frozenset({"Strong", "Rubber"})


class TacheInvalide(ValueError):
    """Valeur de tâche invalide, avec le chemin fautif."""

    def __init__(self, chemin: str, message: str) -> None:
        super().__init__(f"{chemin}: {message}")
        self.chemin = chemin
        self.message = message


@dataclass(frozen=True)
class Definition:
    """Définition d'un champ personnalisé de tâche."""

    id: str
    nom: str
    type: str
    valuetype: str

    def vers_dict(self) -> dict[str, Any]:
        return {"id": self.id, "nom": self.nom, "type": self.type, "valuetype": self.valuetype}


@dataclass(frozen=True)
class LienGan:
    """Lien tel qu'écrit dans le fichier, avant toute résolution."""

    predecesseur: str
    type: int
    difference: int
    durete: str
    brut: Mapping[str, str]

    @property
    def nature(self) -> str:
        return TYPES_LIEN[self.type]

    def vers_dict(self) -> dict[str, Any]:
        return {
            "predecesseur": self.predecesseur,
            "type": self.type,
            "nature": self.nature,
            "difference": self.difference,
            "durete": self.durete,
        }


@dataclass(frozen=True)
class TacheGan:
    """Tâche lue, typée et rattachée à sa définition."""

    id: str
    uid: str | None
    nom: str
    niveau: int
    parent: str | None
    debut: date | None
    duree: int | None
    jalon: bool
    avancement: int
    deplie: bool
    reunion: bool
    contrainte: int | None
    troisieme_date: date | None
    priorite: str | None
    couleur: str | None
    notes: str
    champs: Mapping[str, str]
    liens: tuple[LienGan, ...]
    brut: Mapping[str, str]

    def vers_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "uid": self.uid,
            "nom": self.nom,
            "niveau": self.niveau,
            "parent": self.parent,
            "debut": self.debut.isoformat() if self.debut else None,
            "duree": self.duree,
            "jalon": self.jalon,
            "avancement": self.avancement,
            "deplie": self.deplie,
            "reunion": self.reunion,
            "contrainte": self.contrainte,
            "troisieme_date": self.troisieme_date.isoformat() if self.troisieme_date else None,
            "priorite": self.priorite,
            "couleur": self.couleur,
            "notes": self.notes,
            "champs": dict(self.champs),
            "liens": [lien.vers_dict() for lien in self.liens],
        }


@dataclass(frozen=True)
class Taches:
    """Ensemble des tâches d'un projet, dans l'ordre du fichier."""

    definitions: tuple[Definition, ...]
    taches: tuple[TacheGan, ...]
    empreinte: str

    def par_id(self) -> dict[str, TacheGan]:
        return {tache.id: tache for tache in self.taches}

    def jalons(self) -> tuple[TacheGan, ...]:
        return tuple(tache for tache in self.taches if tache.jalon)

    def liens(self) -> tuple[LienGan, ...]:
        return tuple(lien for tache in self.taches for lien in tache.liens)

    def vers_dict(self) -> dict[str, Any]:
        return {
            "definitions": [definition.vers_dict() for definition in self.definitions],
            "taches": [tache.vers_dict() for tache in self.taches],
            "empreinte": self.empreinte,
        }


def _entier(valeur: str | None, chemin: str, defaut: int | None = None) -> int | None:
    if valeur is None:
        return defaut
    try:
        return int(valeur)
    except ValueError as erreur:
        raise TacheInvalide(chemin, f"entier attendu, reçu {valeur!r}") from erreur


def _date(valeur: str | None, chemin: str) -> date | None:
    if valeur is None:
        return None
    try:
        return date.fromisoformat(valeur)
    except ValueError as erreur:
        raise TacheInvalide(chemin, f"date ISO attendue, reçu {valeur!r}") from erreur


def _booleen(valeur: str | None) -> bool:
    return valeur == "true"


def _lien(noeud: Any, chemin: str) -> LienGan:
    brute = dict(noeud.attrib)
    identifiant = brute.get("id")
    if identifiant is None:
        raise TacheInvalide(chemin, "lien sans identifiant de prédécesseur")
    type_lien = _entier(brute.get("type"), f"{chemin}/type")
    if type_lien not in TYPES_LIEN:
        raise TacheInvalide(f"{chemin}/type", f"type de lien inconnu: {brute.get('type')!r}")
    difference = _entier(brute.get("difference"), f"{chemin}/difference", 0) or 0
    durete = brute.get("hardness", "Strong")
    if durete not in DURETES:
        raise TacheInvalide(f"{chemin}/hardness", f"dureté inconnue: {durete!r}")
    return LienGan(
        predecesseur=identifiant,
        type=type_lien,
        difference=difference,
        durete=durete,
        brut=MappingProxyType(brute),
    )


def _tache(
    noeud: Any,
    chemin: str,
    niveau: int,
    parent: str | None,
    definitions: Mapping[str, Definition],
) -> TacheGan:
    brute = dict(noeud.attrib)
    identifiant = brute.get("id")
    if identifiant is None:
        raise TacheInvalide(chemin, "tâche sans identifiant")

    duree = _entier(brute.get("duration"), f"{chemin}/duration")
    if duree is not None and duree < 0:
        raise TacheInvalide(f"{chemin}/duration", f"durée négative: {duree}")

    avancement = _entier(brute.get("complete"), f"{chemin}/complete", 0) or 0
    if not 0 <= avancement <= 100:
        raise TacheInvalide(f"{chemin}/complete", f"avancement hors bornes: {avancement}")

    contrainte = _entier(brute.get("thirdDate-constraint"), f"{chemin}/thirdDate-constraint")
    if contrainte is not None and not 0 <= contrainte <= 3:
        raise TacheInvalide(f"{chemin}/thirdDate-constraint", f"code de contrainte inconnu: {contrainte}")

    champs: dict[str, str] = {}
    for propriete in noeud.findall("taskproperty"):
        identifiant_champ = propriete.get("id")
        definition = definitions.get(identifiant_champ or "")
        if definition is None:
            raise TacheInvalide(f"{chemin}/taskproperty", f"champ sans définition: {identifiant_champ!r}")
        champs[definition.nom] = propriete.get("value", "")

    liens = tuple(
        _lien(lien, f"{chemin}/depend[{index}]") for index, lien in enumerate(noeud.findall("depend"))
    )
    notes = noeud.findtext("notes") or ""
    return TacheGan(
        id=identifiant,
        uid=brute.get("uid"),
        nom=brute.get("name", ""),
        niveau=niveau,
        parent=parent,
        debut=_date(brute.get("start"), f"{chemin}/start"),
        duree=duree,
        jalon=duree == 0,
        avancement=avancement,
        deplie=_booleen(brute.get("expand")),
        reunion=_booleen(brute.get("meeting")),
        contrainte=contrainte,
        troisieme_date=_date(brute.get("thirdDate"), f"{chemin}/thirdDate"),
        priorite=brute.get("priority") or champs.get("priority"),
        couleur=brute.get("color"),
        notes=notes,
        champs=MappingProxyType(champs),
        liens=liens,
        brut=MappingProxyType(brute),
    )


def _definitions(noeud: Any | None) -> dict[str, Definition]:
    if noeud is None:
        return {}
    definitions: dict[str, Definition] = {}
    for propriete in noeud.findall("taskproperty"):
        identifiant = propriete.get("id")
        if not identifiant:
            continue
        definitions[identifiant] = Definition(
            id=identifiant,
            nom=propriete.get("name", ""),
            type=propriete.get("type", ""),
            valuetype=propriete.get("valuetype", ""),
        )
    return definitions


def _parcourir(noeud: Any, chemin: str, definitions: Mapping[str, Definition], taches: list[TacheGan], niveau: int, parent: str | None) -> None:
    for index, enfant in enumerate(noeud.findall("task")):
        tache = _tache(enfant, f"{chemin}[{index}]", niveau, parent, definitions)
        taches.append(tache)
        _parcourir(enfant, f"{chemin}[{index}]/task", definitions, taches, niveau + 1, tache.id)


def lire_taches(chemin: str | Path, *, document: Document | None = None) -> Taches:
    """Lire les définitions et les tâches d'un .gan déjà borné."""
    lu = document if document is not None else lire_document(chemin)
    section = lu.racine.find("tasks")
    if section is None:
        raise TacheInvalide("tasks", "section tasks absente")

    definitions = _definitions(section.find("taskproperties"))
    taches: list[TacheGan] = []
    _parcourir(section, "tasks/task", definitions, taches, 1, None)

    identifiants: set[str] = set()
    for tache in taches:
        if tache.id in identifiants:
            raise TacheInvalide("tasks", f"identifiant de tâche en double: {tache.id}")
        identifiants.add(tache.id)

    return Taches(
        definitions=tuple(definitions.values()),
        taches=tuple(taches),
        empreinte=lu.empreinte,
    )
