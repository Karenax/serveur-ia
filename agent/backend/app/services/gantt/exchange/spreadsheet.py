"""Échange tableur au format Excel (GAN-G02).

Kiara embarque déjà `openpyxl` : le module s'appuie dessus plutôt que d'inventer
un lecteur. Trois règles sont tenues :

* un fichier tableur est reconnu à sa structure (`PK` puis `xl/workbook.xml`) ;
  un CSV renommé en `.xlsx` est refusé en le disant, parce qu'un tableur ne
  l'ouvrirait pas non plus ;
* les valeurs sont typées : date Excel en ISO, nombre en flottant, booléen en
  booléen. Une formule non évaluée n'est pas devinée : elle est signalée ;
* à l'écriture, une valeur commençant par `=` est écrite comme texte, jamais
  comme formule.

Les limites de compatibilité sont nommées : nombre de feuilles, de lignes et de
caractères par cellule.
"""
from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime

from openpyxl import Workbook, load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from ..domain import ContratInvalide

FEUILLES_MAX = 32
LIGNES_MAX = 100_000
COLONNES_MAX = 256
CARACTERES_MAX = 32_767
DEBUTS_FORMULE = ("=", "+", "-", "@")
COLONNES = ("cle", "nom", "type", "debut", "duree", "avancement", "responsable")


@dataclass(frozen=True)
class Classeur:
    feuilles: tuple[str, ...]
    entetes: tuple[str, ...]
    lignes: tuple[dict, ...]
    rapport: tuple[str, ...] = ()
    refus: tuple[str, ...] = field(default_factory=tuple)

    def vers_dict(self) -> dict:
        return {"feuilles": list(self.feuilles), "entetes": list(self.entetes),
                "lignes": [dict(valeur) for valeur in self.lignes],
                "rapport": list(self.rapport), "refus": list(self.refus)}


def _structure(contenu: bytes) -> None:
    """Vérifie qu'il s'agit d'un vrai classeur, pas d'un CSV renommé."""
    if not contenu.lstrip().startswith(b"PK"):
        raise ContratInvalide(
            "XLSX : fichier non reconnu comme classeur (un CSV renommé ne s'ouvre pas)")
    try:
        with zipfile.ZipFile(io.BytesIO(contenu)) as archive:
            noms = set(archive.namelist())
    except zipfile.BadZipFile as erreur:
        raise ContratInvalide("XLSX : archive illisible") from erreur
    if "xl/workbook.xml" not in noms:
        raise ContratInvalide("XLSX : classeur sans xl/workbook.xml")


def _valeur(cellule, refus: list[str], rapport: list[str], rang: str, est_formule: bool = False):
    valeur = cellule.value
    if valeur is None:
        if est_formule:
            refus.append(f"{rang} : formule non évaluée, valeur absente")
        return ""
    if isinstance(valeur, datetime):
        rapport.append(f"{rang} : date et heure ramenées à la date")
        return valeur.date().isoformat()
    if isinstance(valeur, date):
        return valeur.isoformat()
    if isinstance(valeur, bool):
        return valeur
    if isinstance(valeur, (int, float)):
        return float(valeur)
    texte = str(valeur)
    if len(texte) > CARACTERES_MAX:
        refus.append(f"{rang} : plus de {CARACTERES_MAX} caractères")
        return texte[:CARACTERES_MAX]
    return texte


def lire(contenu: bytes | str, feuille: str | None = None) -> Classeur:
    """Classeur lu : feuilles, en-tête de la feuille choisie, lignes typées."""
    if isinstance(contenu, str):
        with open(contenu, "rb") as fichier:
            contenu = fichier.read()
    if not isinstance(contenu, bytes) or not contenu:
        raise ContratInvalide("XLSX : contenu vide")
    _structure(contenu)
    try:
        classeur = load_workbook(io.BytesIO(contenu), data_only=True, read_only=True)
    except InvalidFileException as erreur:
        raise ContratInvalide("XLSX : classeur illisible") from erreur
    noms = tuple(classeur.sheetnames)
    if len(noms) > FEUILLES_MAX:
        raise ContratInvalide(f"XLSX : plus de {FEUILLES_MAX} feuilles")
    choisie = feuille or noms[0]
    if choisie not in noms:
        raise ContratInvalide(f"XLSX : feuille {choisie!r} absente")
    feuille_lue = classeur[choisie]
    # Les formules se lisent sans évaluation : une formule non calculée n'a pas de
    # valeur mise en cache, et `data_only` la rendrait indiscernable d'une cellule vide.
    formules = load_workbook(io.BytesIO(contenu), data_only=False, read_only=True)
    cellules_formule = {
        cellule.coordinate
        for ligne in formules[choisie].iter_rows(values_only=False)
        for cellule in ligne
        if cellule.data_type == "f"
    }
    formules.close()

    rapport: list[str] = []
    refus: list[str] = []
    lignes_brutes = []
    for rang, ligne in enumerate(feuille_lue.iter_rows(values_only=False), start=1):
        if rang > LIGNES_MAX:
            raise ContratInvalide(f"XLSX : plus de {LIGNES_MAX} lignes")
        if rang == 1:
            entetes = tuple(
                str(cellule.value).strip() if cellule.value is not None else ""
                for cellule in ligne[:COLONNES_MAX]
            )
            if not entetes or any(not valeur for valeur in entetes):
                raise ContratInvalide("XLSX : en-tête incomplet")
            continue
        valeurs = {}
        vide = True
        for entete, cellule in zip(entetes, ligne):
            valeur = _valeur(cellule, refus, rapport, f"{choisie}!{cellule.coordinate}",
                             cellule.coordinate in cellules_formule)
            valeurs[entete] = valeur
            if valeur != "":
                vide = False
        if vide:
            continue
        lignes_brutes.append(valeurs)
    feuille_lue.close() if hasattr(feuille_lue, "close") else None
    classeur.close()
    return Classeur(noms, entetes, tuple(lignes_brutes),
                    tuple(sorted(set(rapport))), tuple(refus))


def _texte(valeur) -> str:
    if valeur is None:
        return ""
    if isinstance(valeur, bool):
        return "oui" if valeur else "non"
    if isinstance(valeur, (date, datetime)):
        return (valeur.date() if isinstance(valeur, datetime) else valeur).isoformat()
    return str(valeur)


def ecrire(lignes, colonnes=COLONNES, feuille: str = "Planning") -> tuple[bytes, tuple[str, ...]]:
    """Classeur d'une feuille, avec rapport des conversions."""
    if not feuille.strip():
        raise ContratInvalide("XLSX : nom de feuille obligatoire")
    colonnes = tuple(colonnes)
    if not colonnes or len(colonnes) > COLONNES_MAX:
        raise ContratInvalide("XLSX : nombre de colonnes hors bornes")
    if len(lignes) > LIGNES_MAX:
        raise ContratInvalide(f"XLSX : plus de {LIGNES_MAX} lignes")
    rapport: list[str] = []
    classeur = Workbook()
    onglet = classeur.active
    onglet.title = feuille[:31] or "Planning"
    onglet.append(list(colonnes))
    for ligne in lignes:
        valeurs = []
        for colonne in colonnes:
            brut = ligne.get(colonne, "") if hasattr(ligne, "get") else getattr(ligne, colonne, "")
            texte = _texte(brut)
            if len(texte) > CARACTERES_MAX:
                rapport.append(f"{colonne} : valeur tronquée")
                texte = texte[:CARACTERES_MAX]
            if texte.startswith(DEBUTS_FORMULE):
                texte = "'" + texte
                rapport.append(f"{colonne} : valeur neutralisée")
            valeurs.append(texte)
        onglet.append(valeurs)
    tampon = io.BytesIO()
    classeur.save(tampon)
    classeur.close()
    return tampon.getvalue(), tuple(sorted(set(rapport)))


def feuilles(contenu: bytes) -> tuple[str, ...]:
    """Noms des feuilles, sans lire les valeurs."""
    if not isinstance(contenu, bytes) or not contenu:
        raise ContratInvalide("XLSX : contenu vide")
    _structure(contenu)
    with zipfile.ZipFile(io.BytesIO(contenu)) as archive:
        import re

        xml = archive.read("xl/workbook.xml").decode("utf-8", errors="replace")
    return tuple(re.findall(r'<sheet[^>]*name="([^"]+)"', xml))
