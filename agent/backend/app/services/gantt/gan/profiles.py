"""Profils documentaires des fichiers .gan (carte GAN-D01).

La lecture est strictement binaire et bornee : aucun parseur XML, aucune
reecriture. Un fichier inconnu produit un profil explicite et un diagnostic
exploitable plutot qu'une exception ou une alteration silencieuse.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from kiara_shared.agent_http import GANTT_IMPORT_BYTES

#: Profils connus, du plus recent au plus ancien.
PROFILS: tuple[str, ...] = (
    "ganttproject-3",
    "ganttproject-2",
    "ganttproject-sans-version",
    "inconnu",
)

#: Sections suivies, dans l'ordre documentaire de GanttProject.
SECTIONS: tuple[str, ...] = (
    "description",
    "view",
    "calendars",
    "tasks",
    "resources",
    "roles",
    "allocations",
    "vacations",
    "taskproperties",
    "dependencies",
)

#: Taille maximale inspectee, en octets.
LIMITE_OCTETS: int = GANTT_IMPORT_BYTES

_BOMS: tuple[tuple[bytes, str], ...] = (
    (b"\xef\xbb\xbf", "utf-8-sig"),
    (b"\xff\xfe\x00\x00", "utf-32-le"),
    (b"\x00\x00\xfe\xff", "utf-32-be"),
    (b"\xff\xfe", "utf-16-le"),
    (b"\xfe\xff", "utf-16-be"),
)

_DECLARATION = re.compile(r"<\?xml[^>]*encoding\s*=\s*[\"']([A-Za-z0-9._-]+)[\"']")
_RACINE = re.compile(r"<([A-Za-z_][A-Za-z0-9_.:-]*)((?:\s+[A-Za-z_][A-Za-z0-9_.:-]*\s*=\s*[\"'][^\"']*[\"'])*)\s*/?>")
_ATTRIBUT = re.compile(r"([A-Za-z_][A-Za-z0-9_.:-]*)\s*=\s*[\"']([^\"']*)[\"']")
_BALISE = re.compile(r"<([A-Za-z_][A-Za-z0-9_.:-]*)")


@dataclass(frozen=True)
class Profil:
    """Profil documentaire d'un fichier .gan."""

    nom: str
    famille: str
    version: str | None
    encodage: str
    bom: bool
    racine: str | None
    locale: str | None
    sections: tuple[str, ...]
    octets: int
    empreinte: str
    diagnostics: tuple[str, ...]

    def vers_dict(self) -> dict[str, Any]:
        return {
            "profil": self.nom,
            "famille": self.famille,
            "version": self.version,
            "encodage": self.encodage,
            "bom": self.bom,
            "racine": self.racine,
            "locale": self.locale,
            "sections": list(self.sections),
            "octets": self.octets,
            "empreinte": self.empreinte,
            "diagnostics": list(self.diagnostics),
        }


def _texte(brut: bytes, encodage: str) -> str:
    if encodage in {"utf-8", "utf-8-sig", "ascii"}:
        return brut.decode("utf-8", errors="replace")
    if encodage in {"utf-16", "utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be"}:
        return brut.decode(encodage, errors="replace")
    return brut.decode("latin-1", errors="replace")


def _famille(racine: str | None, version: str | None) -> str:
    if racine is None:
        return "inconnu"
    if racine not in {"project", "ganttproject"}:
        return "inconnu"
    if not version:
        return "ganttproject-sans-version"
    majeur = version.split(".")[0]
    if majeur == "2":
        return "ganttproject-2"
    if majeur == "3":
        return "ganttproject-3"
    return "inconnu"


def _diagnostic_lecture(erreur: OSError) -> str:
    return f"lecture impossible: {erreur.strerror or erreur}"


def lire_profil(chemin: str | Path) -> Profil:
    """Classer un fichier .gan sans le modifier ni l'interpreter en XML."""
    fichier = Path(chemin)
    diagnostic: list[str] = []
    brut = b""
    octets = 0
    try:
        octets = fichier.stat().st_size
        with fichier.open("rb") as flux:
            brut = flux.read(LIMITE_OCTETS + 1)
        if len(brut) > LIMITE_OCTETS:
            brut = brut[:LIMITE_OCTETS]
    except OSError as erreur:
        return Profil(
            nom="inconnu",
            famille="inconnu",
            version=None,
            encodage="inconnu",
            bom=False,
            racine=None,
            locale=None,
            sections=(),
            octets=0,
            empreinte="",
            diagnostics=(_diagnostic_lecture(erreur),),
        )

    if octets > LIMITE_OCTETS:
        diagnostic.append(f"fichier tronque a {LIMITE_OCTETS} octets pour analyse")

    bom = False
    encodage: str | None = None
    for marque, nom in _BOMS:
        if brut.startswith(marque):
            bom, encodage = True, nom
            break
    if encodage is None:
        declaration = _DECLARATION.search(brut[:1024].decode("latin-1"))
        encodage = declaration.group(1).lower() if declaration else "utf-8"
    if not brut:
        diagnostic.append("fichier vide")
        return Profil(
            nom="inconnu",
            famille="inconnu",
            version=None,
            encodage=encodage,
            bom=bom,
            racine=None,
            locale=None,
            sections=(),
            octets=octets,
            empreinte=hashlib.sha256(brut).hexdigest(),
            diagnostics=tuple(diagnostic),
        )

    texte = _texte(brut, encodage)
    racine: str | None = None
    attributs: dict[str, str] = {}
    correspondance = _RACINE.search(texte)
    if correspondance:
        racine = correspondance.group(1)
        for nom, valeur in _ATTRIBUT.findall(correspondance.group(2) or ""):
            attributs.setdefault(nom, valeur)
        if racine not in {"project", "ganttproject"}:
            diagnostic.append(f"racine inattendue: {racine}")
    else:
        diagnostic.append("aucun element racine")

    version = attributs.get("version")
    if racine in {"project", "ganttproject"} and not version:
        diagnostic.append("version absente de la racine")
    locale = attributs.get("locale")
    if racine in {"project", "ganttproject"} and not locale:
        diagnostic.append("locale absente de la racine")

    presents: list[str] = []
    for balise in _BALISE.findall(texte):
        if balise in SECTIONS and balise not in presents:
            presents.append(balise)
    if racine is not None and "tasks" not in presents:
        diagnostic.append("section tasks absente")

    famille = _famille(racine, version)
    if famille == "inconnu" and racine is not None:
        diagnostic.append(f"version non couverte: {version}")
    return Profil(
        nom=famille,
        famille=famille,
        version=version,
        encodage=encodage,
        bom=bom,
        racine=racine,
        locale=locale,
        sections=tuple(presents),
        octets=octets,
        empreinte=hashlib.sha256(brut).hexdigest(),
        diagnostics=tuple(diagnostic),
    )


def inventaire(chemins: Iterable[str | Path]) -> list[Profil]:
    """Classer plusieurs fichiers, dans l'ordre fourni."""
    return [lire_profil(chemin) for chemin in chemins]
