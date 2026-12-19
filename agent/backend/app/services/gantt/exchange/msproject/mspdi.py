"""Échange Microsoft Project au format MSPDI (GAN-G03).

Le format retenu est **MSPDI**, le XML publié par Microsoft Project : il est
documenté, lisible et réexportable. Les formats binaires `.mpp` et `.mpx` ne sont
pas pris en charge, et le disent : les décoder demanderait une bibliothèque
propriétaire ou une rétro-ingénierie que ce module ne prétend pas faire.

Conversion des durées : le contrat compte en jours, MSPDI en heures ISO 8601
(`PT40H0M0S`). Le module applique huit heures par jour, la même constante que le
calcul des coûts, et nomme les champs qu'il ne sait pas représenter — propriétés
personnalisées, baselines, absences — au lieu de les perdre en silence.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ElementTree

from defusedxml.ElementTree import fromstring
from defusedxml.common import DefusedXmlException
from dataclasses import dataclass
from datetime import date

from ...domain import ContratInvalide
from ...gan.profiles import LIMITE_OCTETS

HEURES_PAR_JOUR = 8
NS = "http://schemas.microsoft.com/project"
FORMATS = ("mspdi", "mpp", "mpx")
EXTENSIONS = {".xml": "mspdi", ".mpp": "mpp", ".mpx": "mpx"}


@dataclass(frozen=True)
class TacheMs:
    uid: str
    nom: str
    debut: str | None
    fin: str | None
    duree_jours: float
    jalon: bool
    parent: str | None
    predecesseurs: tuple[str, ...]

    def vers_dict(self) -> dict:
        return {"uid": self.uid, "nom": self.nom, "debut": self.debut, "fin": self.fin,
                "duree_jours": self.duree_jours, "jalon": self.jalon,
                "parent": self.parent, "predecesseurs": list(self.predecesseurs)}


@dataclass(frozen=True)
class LectureMs:
    taches: tuple[TacheMs, ...]
    projet: str | None
    rapport: tuple[str, ...]
    refus: tuple[str, ...]

    def vers_dict(self) -> dict:
        return {"taches": [valeur.vers_dict() for valeur in self.taches],
                "projet": self.projet, "rapport": list(self.rapport),
                "refus": list(self.refus)}


def format_du_nom(nom: str) -> str:
    """Format déduit de l'extension, ou refus explicite."""
    minuscule = (nom or "").lower()
    for extension, format_ in EXTENSIONS.items():
        if minuscule.endswith(extension):
            if format_ != "mspdi":
                raise ContratInvalide(
                    f"Microsoft Project : format {format_!r} binaire non pris en charge, "
                    "seul MSPDI (.xml) est lu et écrit")
            return format_
    raise ContratInvalide(f"Microsoft Project : extension inconnue pour {nom!r}")


def _heures(jours: float) -> str:
    total = int(round(float(jours) * HEURES_PAR_JOUR * 60))
    return f"PT{total // 60}H{total % 60}M0S"


MOTIF_DUREE = re.compile(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$")


def _jours(duree: str | None, refus: list[str], ou: str) -> float:
    if not duree:
        return 0.0
    trouve = MOTIF_DUREE.match(duree.strip())
    if not trouve or not any(trouve.groups()):
        refus.append(f"{ou} : durée {duree!r} hors du format ISO attendu")
        return 0.0
    heures, minutes = trouve.group(1), trouve.group(2)
    total = int(heures or 0) * 60 + int(minutes or 0)
    return round(total / (HEURES_PAR_JOUR * 60), 4)


def _date(valeur: str | None, ou: str, refus: list[str]) -> str | None:
    if not valeur:
        return None
    texte = valeur.strip()[:10]
    try:
        return date.fromisoformat(texte).isoformat()
    except ValueError:
        refus.append(f"{ou} : date {valeur!r} illisible")
        return None


def lire(contenu: bytes | str) -> LectureMs:
    """Tâches lues d'un MSPDI, avec rapport et refus localisés."""
    if isinstance(contenu, str):
        contenu = contenu.encode("utf-8")
    if len(contenu) > LIMITE_OCTETS:
        raise ContratInvalide("MSPDI : fichier de 8 Mio maximum")
    if not contenu.lstrip().startswith(b"<"):
        raise ContratInvalide("MSPDI : contenu XML attendu")
    try:
        racine = fromstring(contenu, forbid_dtd=True)
    except DefusedXmlException as erreur:
        raise ContratInvalide("MSPDI : déclarations XML interdites") from erreur
    except ElementTree.ParseError as erreur:
        raise ContratInvalide(f"MSPDI : XML illisible ({erreur})") from erreur
    balise = racine.tag.split("}")[-1]
    if balise != "Project":
        raise ContratInvalide(f"MSPDI : racine {balise!r} inattendue, Project attendu")

    rapport: list[str] = []
    refus: list[str] = []
    taches: list[TacheMs] = []
    projet = None
    for enfant in racine:
        nom = enfant.tag.split("}")[-1]
        if nom == "Name":
            projet = enfant.text
        if nom != "Tasks":
            continue
        for tache in enfant:
            uid = tache.findtext(f"{{{NS}}}UID") or tache.findtext("UID")
            titre = tache.findtext(f"{{{NS}}}Name") or tache.findtext("Name")
            if not uid:
                refus.append("tâche sans UID, ignorée")
                continue
            if not titre:
                rapport.append(f"UID {uid} : nom absent")
            ou = f"UID {uid}"
            debut = _date(tache.findtext(f"{{{NS}}}Start") or tache.findtext("Start"), f"{ou}/Start", refus)
            fin = _date(tache.findtext(f"{{{NS}}}Finish") or tache.findtext("Finish"), f"{ou}/Finish", refus)
            duree = _jours(tache.findtext(f"{{{NS}}}Duration") or tache.findtext("Duration"),
                           refus, f"{ou}/Duration")
            jalon = (tache.findtext(f"{{{NS}}}Milestone") or tache.findtext("Milestone") or "0") == "1"
            if jalon and duree == 0:
                rapport.append(f"{ou} : jalon sans durée")
            parent = None
            lien_parent = tache.findtext(f"{{{NS}}}OutlineParent")
            for element in tache:
                if element.tag.split("}")[-1] == "OutlineParent":
                    parent = element.findtext(f"{{{NS}}}UID") or element.findtext("UID")
            if lien_parent:
                parent = lien_parent
            predecesseurs = []
            for lien in tache:
                if lien.tag.split("}")[-1] != "PredecessorLink":
                    continue
                cible = lien.findtext(f"{{{NS}}}PredecessorUID") or lien.findtext("PredecessorUID")
                if cible:
                    predecesseurs.append(cible)
            taches.append(TacheMs(str(uid), titre or "", debut, fin, duree, jalon,
                                  parent, tuple(predecesseurs)))
    if not taches:
        refus.append("aucune tâche lue")
    if any(lien for tache in taches for lien in tache.predecesseurs):
        rapport.append("liens convertis sans type ni décalage : MSPDI les porte à part")
    return LectureMs(tuple(taches), projet, tuple(rapport), tuple(refus))


@dataclass(frozen=True)
class EcritureMs:
    contenu: str
    rapport: tuple[str, ...]


def ecrire(taches, projet: str = "Kiara") -> EcritureMs:
    """MSPDI produit pour des tâches du contrat."""
    rapport: list[str] = []
    racine = ElementTree.Element("Project", {"xmlns": NS})
    ElementTree.SubElement(racine, "Name").text = projet or "Kiara"
    liste = ElementTree.SubElement(racine, "Tasks")
    ordre = {getattr(tache, "cle", str(tache)): rang + 1 for rang, tache in enumerate(taches)}
    for rang, tache in enumerate(taches, start=1):
        cle = getattr(tache, "cle", str(rang))
        nom = getattr(tache, "nom", "") or f"Tâche {rang}"
        duree = float(getattr(tache, "duree", 0) or 0)
        jalon = getattr(tache, "type", "tache") == "jalon" or duree == 0
        element = ElementTree.SubElement(liste, "Task")
        ElementTree.SubElement(element, "UID").text = str(ordre.get(cle, rang))
        ElementTree.SubElement(element, "ID").text = str(rang)
        ElementTree.SubElement(element, "Name").text = nom
        debut = getattr(tache, "debut", None)
        if debut:
            ElementTree.SubElement(element, "Start").text = f"{debut}T08:00:00"
        if jalon:
            ElementTree.SubElement(element, "Milestone").text = "1"
        ElementTree.SubElement(element, "Duration").text = _heures(0 if jalon else duree)
        parent = getattr(tache, "parent", None)
        if parent and parent in ordre:
            bloc = ElementTree.SubElement(element, "OutlineParent")
            ElementTree.SubElement(bloc, "UID").text = str(ordre[parent])
    for champ in ("proprietes", "baselines", "absences", "taux"):
        rapport.append(f"{champ} : non représenté dans MSPDI, conservé côté Kiara")
    rapport.append("durées converties à huit heures par jour")
    return EcritureMs(
        ElementTree.tostring(racine, encoding="unicode", xml_declaration=False),
        tuple(rapport),
    )
