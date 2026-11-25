"""Import et export CSV d'un planning (GAN-G01).

Les profils repris de la référence sont explicites : délimiteur, guillemet,
encodage, fin de ligne et format de date. Rien n'est deviné quand un profil est
fourni ; sans profil, le module détecte le délimiteur parmi ceux observés.

Deux protections sont systématiques :

* à l'export, une valeur qui commencerait par `=`, `+`, `-` ou `@` est précédée
  d'une apostrophe, pour qu'un tableur ne l'interprète pas comme une formule ;
* à l'import, une ligne au nombre de colonnes incohérent est signalée avec son
  numéro, sans être insérée au hasard.

Un champ multiligne entre guillemets reste une seule valeur. Le rapport de
conversion nomme ce qui a été converti, refusé ou approximé.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from datetime import date

from ..domain import ContratInvalide

DELIMITEURS = (";", ",", "\t")
ENCODAGES = ("utf-8", "utf-8-sig", "iso-8859-1")
FORMATS_DATE = ("iso", "fr")
DEBUTS_FORMULE = ("=", "+", "-", "@", "\t", "\r")
COLONNES = ("cle", "nom", "type", "debut", "duree", "avancement", "responsable",
            "parent", "cout_manuel", "notes")


@dataclass(frozen=True)
class ProfilCsv:
    delimiteur: str = ";"
    guillemet: str = '"'
    encodage: str = "utf-8"
    format_date: str = "iso"
    colonnes: tuple[str, ...] = COLONNES

    def vers_dict(self) -> dict:
        return {"delimiteur": self.delimiteur, "guillemet": self.guillemet,
                "encodage": self.encodage, "format_date": self.format_date,
                "colonnes": list(self.colonnes)}


@dataclass(frozen=True)
class Lecture:
    lignes: tuple[dict, ...]
    entetes: tuple[str, ...]
    profil: ProfilCsv
    rapport: tuple[str, ...] = ()
    refus: tuple[str, ...] = field(default_factory=tuple)

    def vers_dict(self) -> dict:
        return {"lignes": [dict(valeur) for valeur in self.lignes],
                "entetes": list(self.entetes), "profil": self.profil.vers_dict(),
                "rapport": list(self.rapport), "refus": list(self.refus)}


def _delimiteur(texte: str) -> str:
    premiere = texte.splitlines()[0] if texte.splitlines() else ""
    meilleur, compte = ";", -1
    for candidat in DELIMITEURS:
        valeur = premiere.count(candidat)
        if valeur > compte:
            meilleur, compte = candidat, valeur
    if compte <= 0:
        raise ContratInvalide("CSV : aucun délimiteur reconnu dans l'en-tête")
    return meilleur


def deduire(texte: str) -> ProfilCsv:
    """Profil minimal déduit du contenu, sans toucher aux valeurs."""
    if not isinstance(texte, str) or not texte.strip():
        raise ContratInvalide("CSV : contenu vide")
    return ProfilCsv(delimiteur=_delimiteur(texte))


def _date(valeur: str, format_: str) -> str:
    texte = (valeur or "").strip()
    if not texte:
        return ""
    if format_ == "fr":
        morceaux = texte.split("/")
        if len(morceaux) != 3:
            raise ContratInvalide(f"CSV : date française attendue, reçu {texte!r}")
        jour, mois, annee = morceaux
        texte = f"{annee}-{mois.zfill(2)}-{jour.zfill(2)}"
    try:
        return date.fromisoformat(texte).isoformat()
    except ValueError as erreur:
        raise ContratInvalide(f"CSV : date ISO attendue, reçu {valeur!r}") from erreur


def lire(contenu: bytes | str, profil: ProfilCsv | None = None) -> Lecture:
    """Lignes du CSV, avec profil, rapport et refus localisés."""
    if isinstance(contenu, bytes):
        encodage = (profil.encodage if profil else "utf-8")
        if encodage not in ENCODAGES:
            raise ContratInvalide(f"CSV : encodage {encodage!r} non pris en charge")
        try:
            texte = contenu.decode(encodage)
        except UnicodeDecodeError as erreur:
            raise ContratInvalide(f"CSV : contenu illisible en {encodage}") from erreur
    else:
        texte = contenu
    if not isinstance(texte, str) or not texte.strip():
        raise ContratInvalide("CSV : contenu vide")
    texte = texte.replace("\r\n", "\n")
    profil = profil or deduire(texte)
    if profil.delimiteur not in DELIMITEURS:
        raise ContratInvalide(f"CSV : délimiteur {profil.delimiteur!r} non pris en charge")
    if profil.format_date not in FORMATS_DATE:
        raise ContratInvalide(f"CSV : format de date {profil.format_date!r} non pris en charge")

    lecteur = csv.reader(io.StringIO(texte), delimiter=profil.delimiteur,
                         quotechar=profil.guillemet)
    try:
        entetes = next(lecteur)
    except StopIteration as erreur:
        raise ContratInvalide("CSV : aucune ligne d'en-tête") from erreur
    entetes = tuple(valeur.strip() for valeur in entetes)
    if not entetes or any(not valeur for valeur in entetes):
        raise ContratInvalide("CSV : en-tête incomplet")

    lignes: list[dict] = []
    rapport: list[str] = []
    refus: list[str] = []
    for rang, valeurs in enumerate(lecteur, start=2):
        if not valeurs or all(not valeur.strip() for valeur in valeurs):
            continue
        if len(valeurs) != len(entetes):
            refus.append(f"ligne {rang} : {len(valeurs)} valeurs pour {len(entetes)} colonnes")
            continue
        ligne = dict(zip(entetes, valeurs))
        if "debut" in ligne:
            try:
                ligne["debut"] = _date(ligne.get("debut", ""), profil.format_date)
            except ContratInvalide as erreur:
                refus.append(f"ligne {rang} : {erreur}")
                continue
        if ligne.get("notes", "").count("\n"):
            rapport.append(f"ligne {rang} : note multiligne conservée")
        lignes.append(ligne)
    if profil.encodage == "utf-8-sig":
        rapport.append("BOM ignoré")
    return Lecture(tuple(lignes), entetes, profil, tuple(rapport), tuple(refus))


def neutraliser(valeur: str) -> str:
    """Neutralise une valeur qu'un tableur interpréterait comme une formule."""
    texte = "" if valeur is None else str(valeur)
    if texte and texte[0] in DEBUTS_FORMULE:
        return "'" + texte
    return texte


def ecrire(lignes, profil: ProfilCsv | None = None) -> tuple[str, tuple[str, ...]]:
    """CSV sérialisé et rapport des neutralisations."""
    profil = profil or ProfilCsv()
    if profil.format_date not in FORMATS_DATE:
        raise ContratInvalide(f"CSV : format de date {profil.format_date!r} non pris en charge")
    colonnes = tuple(profil.colonnes)
    tampon = io.StringIO()
    redacteur = csv.writer(tampon, delimiter=profil.delimiteur, quotechar=profil.guillemet,
                           lineterminator="\n")
    redacteur.writerow(colonnes)
    rapport: list[str] = []
    for ligne in lignes:
        valeurs = []
        for colonne in colonnes:
            brut = ligne.get(colonne, "") if hasattr(ligne, "get") else getattr(ligne, colonne, "")
            texte = "" if brut is None else str(brut)
            if colonne == "debut" and texte and profil.format_date == "fr":
                texte = "/".join(reversed(texte.split("-")))
            neutralisee = neutraliser(texte)
            if neutralisee != texte:
                rapport.append(f"{colonne} : valeur neutralisée")
            valeurs.append(neutralisee)
        redacteur.writerow(valeurs)
    if profil.encodage != "utf-8":
        rapport.append(f"encodage demandé à l'enregistrement : {profil.encodage}")
    return tampon.getvalue(), tuple(sorted(set(rapport)))
