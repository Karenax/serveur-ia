"""Lecture du calendrier de projet d'un .gan (carte GAN-D05).

Deux emplacements de jours fériés coexistent dans les fichiers observés :

- `<calendars><date year month date type="HOLIDAY"/>` — appliqué, mois lu en
  base un (mesure A05, cas `m16` et `m17`) ;
- `<calendars><day-types><days><date …/></days>` — **non appliqué** par la
  référence (cas `m11`) : il est conservé, signalé et jamais fondu dans les
  fériés actifs.

Le temps de travail passe par `CalendrierTravail` (C01) pour que les jours
ouvrés relus soient ceux du moteur. Un calendrier absent ou incomplet reste
lisible, mais il est signalé : un recalcul ne doit pas être confirmé avant que
l'appelant ait vu l'avertissement.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping

from ..calendar import CalendrierTravail, compter, liste
from .xml_input import Document, lire_document

#: Jours de la semaine tel que le fichier les nomme, lundi d'abord.
ATTRIBUTS_JOURS: tuple[str, ...] = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")

#: Types de jour admis sous `<calendars>`.
TYPES_JOUR: frozenset[str] = frozenset({"HOLIDAY", "WORKING_DAY"})

#: Emplacement appliqué et emplacement ignoré.
EMPLACEMENT_APPLIQUE = "calendars"
EMPLACEMENT_IGNORE = "day-types/days"


class CalendrierInvalide(ValueError):
    """Calendrier invalide, avec le chemin fautif."""

    def __init__(self, chemin: str, message: str) -> None:
        super().__init__(f"{chemin}: {message}")
        self.chemin = chemin
        self.message = message


@dataclass(frozen=True)
class SemaineType:
    """Semaine type, lundi d'abord, `True` pour un jour travaillé."""

    jours: tuple[bool, ...]
    id: str
    nom: str
    brut: Mapping[str, str]

    def vers_dict(self) -> dict[str, Any]:
        return {
            "jours": list(self.jours),
            "id": self.id,
            "nom": self.nom,
            "brut": dict(self.brut),
        }


@dataclass(frozen=True)
class JourSpecial:
    """Jour férié, ajouté ou neutre, avec l'emplacement où il a été trouvé."""

    jour: date
    type: str
    emplacement: str
    brut: Mapping[str, str]

    @property
    def applique(self) -> bool:
        return self.emplacement == EMPLACEMENT_APPLIQUE

    def vers_dict(self) -> dict[str, Any]:
        return {
            "jour": self.jour.isoformat(),
            "type": self.type,
            "emplacement": self.emplacement,
            "applique": self.applique,
        }


@dataclass(frozen=True)
class CalendrierGan:
    """Calendrier de projet relu, avec ses avertissements."""

    semaine: SemaineType
    jours: tuple[JourSpecial, ...]
    seulement_weekends: bool
    base_absente: bool
    avertissements: tuple[str, ...]
    travail: CalendrierTravail

    @property
    def feries(self) -> tuple[date, ...]:
        return tuple(jour.jour for jour in self.jours if jour.applique and jour.type == "HOLIDAY")

    @property
    def ajoutes(self) -> tuple[date, ...]:
        return tuple(jour.jour for jour in self.jours if jour.applique and jour.type == "WORKING_DAY")

    @property
    def ignores(self) -> tuple[JourSpecial, ...]:
        return tuple(jour for jour in self.jours if not jour.applique)

    @property
    def pret_pour_recalcul(self) -> bool:
        """Faux dès qu'un avertissement empêche de confirmer un recalcul."""
        return not self.avertissements

    def jours_ouvres(self, debut: date, fin_exclue: date) -> list[date]:
        return liste(self.travail, debut, fin_exclue)

    def compter(self, debut: date, fin_exclue: date) -> int:
        return compter(self.travail, debut, fin_exclue)

    def travaille(self, jour: date) -> bool:
        return self.travail.travaille(jour)

    def vers_dict(self) -> dict[str, Any]:
        return {
            "semaine": self.semaine.vers_dict(),
            "jours": [jour.vers_dict() for jour in self.jours],
            "seulement_weekends": self.seulement_weekends,
            "base_absente": self.base_absente,
            "avertissements": list(self.avertissements),
            "pret_pour_recalcul": self.pret_pour_recalcul,
            "contraintes_de_calcul": ["semaine", "feries", "ajoutes", "neutres"],
        }


def _entier(valeur: str | None, chemin: str) -> int:
    if valeur is None:
        raise CalendrierInvalide(chemin, "attribut entier attendu")
    try:
        return int(valeur)
    except ValueError as erreur:
        raise CalendrierInvalide(chemin, f"entier attendu, reçu {valeur!r}") from erreur


def _semaine(noeud: Any, avertissements: list[str]) -> SemaineType:
    brut = dict(noeud.attrib)
    jours: list[bool] = []
    for attribut in ATTRIBUTS_JOURS:
        valeur = brut.get(attribut)
        if valeur is None:
            raise CalendrierInvalide(f"calendars/day-types/default-week/{attribut}", "jour absent de la semaine type")
        if valeur not in {"0", "1"}:
            raise CalendrierInvalide(
                f"calendars/day-types/default-week/{attribut}",
                f"code de jour inconnu: {valeur!r}",
            )
        jours.append(valeur == "0")
    if not any(jours):
        raise CalendrierInvalide(
            "calendars/day-types/default-week",
            "aucun jour travaillé: le planning serait incalculable",
        )
    return SemaineType(
        jours=tuple(jours),
        id=brut.get("id", ""),
        nom=brut.get("name", ""),
        brut=MappingProxyType(brut),
    )


def _jour(noeud: Any, chemin: str, emplacement: str) -> JourSpecial:
    brut = dict(noeud.attrib)
    annee = _entier(brut.get("year"), f"{chemin}/year")
    mois = _entier(brut.get("month"), f"{chemin}/month")
    jour = _entier(brut.get("date"), f"{chemin}/date")
    if not 1 <= mois <= 12:
        raise CalendrierInvalide(f"{chemin}/month", f"mois hors 1..12: {mois}")
    try:
        valeur = date(annee, mois, jour)
    except ValueError as erreur:
        raise CalendrierInvalide(chemin, f"date impossible: {erreur}") from erreur
    type_jour = brut.get("type", "HOLIDAY")
    if type_jour not in TYPES_JOUR:
        raise CalendrierInvalide(f"{chemin}/type", f"type de jour inconnu: {type_jour!r}")
    return JourSpecial(
        jour=valeur,
        type=type_jour,
        emplacement=emplacement,
        brut=MappingProxyType(brut),
    )


def lire_calendrier(chemin: str | Path, *, document: Document | None = None) -> CalendrierGan:
    """Lire le calendrier de projet d'un .gan déjà borné."""
    lu = document if document is not None else lire_document(chemin)
    avertissements: list[str] = []
    section = lu.racine.find("calendars")

    if section is None:
        avertissements.append("calendrier de base absent: semaine du lundi au vendredi retenue")
        semaine = SemaineType(
            jours=(True, True, True, True, True, False, False),
            id="",
            nom="defaut",
            brut=MappingProxyType({}),
        )
        travail = CalendrierTravail(semaine=semaine.jours)
        return CalendrierGan(
            semaine=semaine,
            jours=(),
            seulement_weekends=False,
            base_absente=True,
            avertissements=tuple(avertissements),
            travail=travail,
        )

    jour_types = section.find("day-types")
    if jour_types is None:
        raise CalendrierInvalide("calendars/day-types", "section day-types absente")
    semaine_noeud = jour_types.find("default-week")
    if semaine_noeud is None:
        raise CalendrierInvalide("calendars/day-types/default-week", "semaine type absente")
    if len(jour_types.findall("default-week")) > 1:
        avertissements.append("plusieurs semaines types: la première retenue")
    semaine = _semaine(semaine_noeud, avertissements)

    seulement = jour_types.find("only-show-weekends")
    seulement_weekends = bool(seulement is not None and seulement.get("value") == "true")

    jours: list[JourSpecial] = []
    for index, noeud in enumerate(section.findall("date")):
        jours.append(_jour(noeud, f"calendars/date[{index}]", EMPLACEMENT_APPLIQUE))
    ignore = jour_types.find("days")
    if ignore is not None:
        for index, noeud in enumerate(ignore.findall("date")):
            jours.append(_jour(noeud, f"calendars/day-types/days/date[{index}]", EMPLACEMENT_IGNORE))
        if ignore.findall("date"):
            avertissements.append(
                "jours fériés sous day-types/days ignorés par la référence (écart A05-m11)"
            )

    feries = tuple(jour.jour.isoformat() for jour in jours if jour.applique and jour.type == "HOLIDAY")
    ajoutes = tuple(jour.jour.isoformat() for jour in jours if jour.applique and jour.type == "WORKING_DAY")
    travail = CalendrierTravail(semaine=semaine.jours, feries=feries, ajoutes=ajoutes)

    return CalendrierGan(
        semaine=semaine,
        jours=tuple(jours),
        seulement_weekends=seulement_weekends,
        base_absente=False,
        avertissements=tuple(avertissements),
        travail=travail,
    )
