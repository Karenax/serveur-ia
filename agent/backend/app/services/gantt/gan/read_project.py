"""Métadonnées et réglages d'un projet .gan (carte GAN-D03).

Chaque champ lu est affecté à une portée : `partageable` quand il décrit le
projet pour tous, `preference_locale` quand il ne décrit que la machine de
l'utilisateur — date d'affichage, séparateurs, vues, colonnes, zoom. La valeur
brute de chaque attribut est conservée pour une réexportation équivalente.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping

from .xml_input import Document, lire_document

#: Portées possibles d'un champ.
PARTAGEABLE = "partageable"
PREFERENCE_LOCALE = "preference_locale"

#: Portée de chaque champ lu, par nom de champ.
PORTEES: dict[str, str] = {
    "nom": PARTAGEABLE,
    "organisation": PARTAGEABLE,
    "description": PARTAGEABLE,
    "lien": PARTAGEABLE,
    "locale": PARTAGEABLE,
    "version": PARTAGEABLE,
    "date_affichage": PREFERENCE_LOCALE,
    "index_vue": PREFERENCE_LOCALE,
    "separateur_gantt": PREFERENCE_LOCALE,
    "separateur_ressources": PREFERENCE_LOCALE,
    "vues": PREFERENCE_LOCALE,
}

#: Attribut du fichier portant chaque champ, quand il existe.
ATTRIBUTS: dict[str, str] = {
    "nom": "name",
    "organisation": "company",
    "description": "description",
    "lien": "webLink",
    "locale": "locale",
    "version": "version",
    "date_affichage": "view-date",
    "index_vue": "view-index",
    "separateur_gantt": "gantt-divider-location",
    "separateur_ressources": "resource-divider-location",
}


def _gele(valeurs: Mapping[str, str]) -> Mapping[str, str]:
    return MappingProxyType(dict(valeurs))


@dataclass(frozen=True)
class Colonne:
    """Colonne d'une vue, avec ses attributs bruts."""

    id: str
    nom: str
    largeur: int | None
    ordre: int | None
    attributs: Mapping[str, str]

    def vers_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "nom": self.nom,
            "largeur": self.largeur,
            "ordre": self.ordre,
            "attributs": dict(self.attributs),
        }


@dataclass(frozen=True)
class Vue:
    """Vue du projet : identifiant, colonnes, options, zoom."""

    id: str
    zoom: str | None
    champs: tuple[Colonne, ...]
    options: Mapping[str, str]
    attributs: Mapping[str, str]

    def vers_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "zoom": self.zoom,
            "champs": [champ.vers_dict() for champ in self.champs],
            "options": dict(self.options),
            "attributs": dict(self.attributs),
        }


@dataclass(frozen=True)
class Projet:
    """Métadonnées partageables et préférences locales d'un .gan."""

    nom: str
    organisation: str
    description: str
    lien: str
    locale: str
    version: str | None
    date_affichage: str | None
    index_vue: str | None
    separateur_gantt: str | None
    separateur_ressources: str | None
    vues: tuple[Vue, ...]
    brut: Mapping[str, str]
    profil_nom: str
    empreinte: str

    def portee(self, champ: str) -> str:
        if champ not in PORTEES:
            raise KeyError(f"champ inconnu: {champ}")
        return PORTEES[champ]

    def champ(self, nom: str) -> str | None:
        """Valeur brute d'un champ, telle qu'écrite dans le fichier."""
        attribut = ATTRIBUTS.get(nom)
        if attribut is None:
            raise KeyError(f"champ sans attribut: {nom}")
        return self.brut.get(attribut)

    def _valeurs(self, portee: str) -> dict[str, str]:
        valeurs: dict[str, str] = {}
        for nom, portee_connue in PORTEES.items():
            if portee_connue != portee or nom not in ATTRIBUTS:
                continue
            valeur = self.champ(nom)
            if valeur is not None:
                valeurs[nom] = valeur
        return valeurs

    def partageables(self) -> dict[str, str]:
        return self._valeurs(PARTAGEABLE)

    def preferences(self) -> dict[str, str]:
        return self._valeurs(PREFERENCE_LOCALE)

    def vers_dict(self) -> dict[str, Any]:
        return {
            "nom": self.nom,
            "organisation": self.organisation,
            "description": self.description,
            "lien": self.lien,
            "locale": self.locale,
            "version": self.version,
            "date_affichage": self.date_affichage,
            "index_vue": self.index_vue,
            "separateur_gantt": self.separateur_gantt,
            "separateur_ressources": self.separateur_ressources,
            "vues": [vue.vers_dict() for vue in self.vues],
            "partageables": self.partageables(),
            "preferences": self.preferences(),
            "portees": dict(PORTEES),
            "profil": self.profil_nom,
            "empreinte": self.empreinte,
        }


def _entier(valeur: str | None) -> int | None:
    if valeur is None:
        return None
    try:
        return int(valeur)
    except ValueError:
        return None


def _colonne(noeud: Any) -> Colonne:
    attributs = dict(noeud.attrib)
    return Colonne(
        id=attributs.get("id", ""),
        nom=attributs.get("name", ""),
        largeur=_entier(attributs.get("width")),
        ordre=_entier(attributs.get("order")),
        attributs=_gele(attributs),
    )


def _vue(noeud: Any) -> Vue:
    attributs = dict(noeud.attrib)
    champs = tuple(_colonne(champ) for champ in noeud.findall("field"))
    options: dict[str, str] = {}
    for option in noeud.findall("option"):
        identifiant = option.get("id")
        if identifiant:
            options.setdefault(identifiant, option.get("value", ""))
    return Vue(
        id=attributs.get("id", ""),
        zoom=attributs.get("zooming-state"),
        champs=champs,
        options=_gele(options),
        attributs=_gele(attributs),
    )


def lire_projet(chemin: str | Path, *, document: Document | None = None) -> Projet:
    """Lire les métadonnées et les réglages d'un .gan déjà profilé."""
    lu = document if document is not None else lire_document(chemin)
    racine = lu.racine
    brut = _gele(racine.attrib)
    description = racine.findtext("description") or ""
    vues = tuple(_vue(noeud) for noeud in racine.findall("view"))
    return Projet(
        nom=brut.get("name", ""),
        organisation=brut.get("company", ""),
        description=description,
        lien=brut.get("webLink", ""),
        locale=brut.get("locale", ""),
        version=brut.get("version"),
        date_affichage=brut.get("view-date"),
        index_vue=brut.get("view-index"),
        separateur_gantt=brut.get("gantt-divider-location"),
        separateur_ressources=brut.get("resource-divider-location"),
        vues=vues,
        brut=brut,
        profil_nom=lu.profil.nom,
        empreinte=lu.empreinte,
    )
