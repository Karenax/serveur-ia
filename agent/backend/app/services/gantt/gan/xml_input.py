"""Lecture XML bornée des fichiers .gan (carte GAN-D02).

Le parseur est celui de la bibliothèque standard, sans résolution d'entité ni
chargement externe : une déclaration `DOCTYPE` ou `ENTITY` est refusée avant
analyse. Les limites portent sur les octets, la profondeur, le nombre
d'éléments et la longueur des textes ; un dépassement rend un refus nommé avec
la position quand elle est connue, jamais une exception nue.
"""
from __future__ import annotations

import hashlib
import re
import xml.etree.ElementTree as ElementTree
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .profiles import LIMITE_OCTETS, Profil, lire_profil

#: Limites opposables à un document .gan.
LIMITES: dict[str, int] = {
    "octets": LIMITE_OCTETS,
    "profondeur": 64,
    "elements": 20000,
    "texte": 1_000_000,
    "attributs": 128,
}

#: Motifs interdits avant analyse : aucune expansion, aucun chargement externe.
_INTERDITS: tuple[tuple[str, str], ...] = (
    ("<!DOCTYPE", "doctype"),
    ("<!ENTITY", "entite"),
)

#: Entités autorisées : celles du XML lui-même, plus aucune autre.
_PREDEFINIES = frozenset({"amp", "lt", "gt", "quot", "apos"})

#: Référence d'entité nommée, hors références numériques.
_REFERENCE = re.compile(r"&([A-Za-z_][A-Za-z0-9._-]*);")


@dataclass(frozen=True)
class Refus:
    """Refus opposable d'un document."""

    code: str
    message: str
    chemin: str
    ligne: int | None = None
    colonne: int | None = None

    def __str__(self) -> str:
        position = ""
        if self.ligne is not None:
            position = f" (ligne {self.ligne}"
            position += f", colonne {self.colonne})" if self.colonne is not None else ")"
        return f"{self.chemin}: {self.message}{position}"

    def vers_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "chemin": self.chemin,
            "ligne": self.ligne,
            "colonne": self.colonne,
        }


class DocumentRefuse(Exception):
    """Exception portant un `Refus` structuré."""

    def __init__(self, refus: Refus) -> None:
        super().__init__(str(refus))
        self.refus = refus


@dataclass(frozen=True)
class Document:
    """Document .gan lu, profilé et borné."""

    racine: ElementTree.Element = field(repr=False, compare=False)
    profil: Profil
    elements: int
    profondeur: int
    octets: int
    empreinte: str

    @property
    def nom_racine(self) -> str:
        return self.racine.tag

    def texte(self, chemin: str) -> str | None:
        """Texte d'un élément désigné par un chemin simple (`tasks/task`)."""
        noeud: ElementTree.Element | None = self.racine
        for balise in chemin.split("/"):
            if noeud is None:
                return None
            noeud = noeud.find(balise)
        if noeud is None:
            return None
        return noeud.text

    def vers_dict(self) -> dict[str, Any]:
        return {
            "profil": self.profil.vers_dict(),
            "racine": self.nom_racine,
            "elements": self.elements,
            "profondeur": self.profondeur,
            "octets": self.octets,
            "empreinte": self.empreinte,
        }


def _refus(chemin: Path, code: str, message: str, ligne: int | None = None, colonne: int | None = None) -> DocumentRefuse:
    return DocumentRefuse(Refus(code=code, message=message, chemin=str(chemin), ligne=ligne, colonne=colonne))


def _mesurer(racine: ElementTree.Element) -> tuple[int, int]:
    """Compter les éléments et mesurer la profondeur, sans récursion."""
    elements = 0
    profondeur = 0
    pile: list[tuple[ElementTree.Element, int]] = [(racine, 1)]
    while pile:
        noeud, niveau = pile.pop()
        elements += 1
        profondeur = max(profondeur, niveau)
        for enfant in noeud:
            pile.append((enfant, niveau + 1))
    return elements, profondeur


def _verifier_textes(racine: ElementTree.Element, chemin: Path, limite: int) -> None:
    for noeud in racine.iter():
        for texte in (noeud.text, noeud.tail, noeud.get("name"), noeud.get("notes")):
            if texte is not None and len(texte) > limite:
                raise _refus(chemin, "texte", f"texte de plus de {limite} caractères")


def lire_document(chemin: str | Path, *, limites: dict[str, int] | None = None) -> Document:
    """Lire un .gan dans les limites, sans le modifier ni accéder au réseau."""
    fichier = Path(chemin)
    bornes = dict(LIMITES)
    if limites:
        bornes.update(limites)
    try:
        brut = fichier.read_bytes()
    except OSError as erreur:
        raise _refus(fichier, "lecture", f"lecture impossible: {erreur.strerror or erreur}") from erreur

    if not brut:
        raise _refus(fichier, "vide", "fichier vide")
    if len(brut) > bornes["octets"]:
        raise _refus(fichier, "octets", f"fichier de plus de {bornes['octets']} octets")

    profil = lire_profil(fichier)
    if profil.nom == "inconnu":
        detail = profil.racine or "racine absente"
        raise _refus(fichier, "profil", f"profil non couvert ({detail})")

    try:
        texte = brut.decode(profil.encodage, errors="strict")
    except (LookupError, UnicodeDecodeError) as erreur:
        raise _refus(fichier, "encodage", f"décodage impossible en {profil.encodage}: {erreur}") from erreur
    if texte.startswith("\ufeff"):
        texte = texte[1:]

    en_tete = texte[:4096]
    for motif, code in _INTERDITS:
        if motif in en_tete:
            raise _refus(fichier, code, f"déclaration {motif} refusée")
    for nom in _REFERENCE.findall(texte):
        if nom not in _PREDEFINIES:
            raise _refus(fichier, "entite", f"référence d'entité refusée: &{nom};")

    analyseur = ElementTree.XMLPullParser(events=("start", "end"))
    try:
        analyseur.feed(texte)
        racine: ElementTree.Element | None = None
        elements = 0
        profondeur = 0
        for evenement, noeud in analyseur.read_events():
            if evenement == "end":
                profondeur -= 1
                continue
            elements += 1
            profondeur += 1
            if racine is None:
                racine = noeud
            if elements > bornes["elements"]:
                raise _refus(fichier, "elements", f"plus de {bornes['elements']} éléments")
            if profondeur > bornes["profondeur"]:
                raise _refus(fichier, "profondeur", f"profondeur de plus de {bornes['profondeur']}")
            if len(noeud.attrib) > bornes["attributs"]:
                raise _refus(fichier, "attributs", f"plus de {bornes['attributs']} attributs sur {noeud.tag}")
        analyseur.close()
    except ElementTree.ParseError as erreur:
        ligne, colonne = erreur.position
        raise _refus(fichier, "syntaxe", f"XML invalide: {erreur}", ligne, colonne) from erreur

    if racine is None:
        raise _refus(fichier, "syntaxe", "aucun élément racine")

    _verifier_textes(racine, fichier, bornes["texte"])
    mesures, hauteur = _mesurer(racine)
    if mesures > bornes["elements"]:
        raise _refus(fichier, "elements", f"plus de {bornes['elements']} éléments")
    if hauteur > bornes["profondeur"]:
        raise _refus(fichier, "profondeur", f"profondeur de plus de {bornes['profondeur']}")

    return Document(
        racine=racine,
        profil=profil,
        elements=mesures,
        profondeur=hauteur,
        octets=len(brut),
        empreinte=hashlib.sha256(brut).hexdigest(),
    )
