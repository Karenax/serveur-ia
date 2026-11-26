"""Imports d'échange ramenés sur la transaction commune (GAN-G12).

Les lecteurs de G01 à G04 savaient lire un CSV, un classeur, un MSPDI ou un
iCalendar ; ils ne produisaient pas d'opérations du contrat. Ce module les
traduit en opérations `tache_creer` / `lien` recevables par la simulation de C12
et donc par l'application de C13 : un import d'échange suit exactement la même
transaction qu'un import `.gan`, avec aperçu, jeton et diff.

Trois règles :

* une clé proposée est préfixée par son format (`csv-1`, `xlsx-2`, `mspdi-3`) pour
  ne pas entrer en collision avec les clés du projet ; une collision reste
  refusée par la simulation, qui la dit ;
* ce que le fichier ne porte pas est annoncé, jamais inventé : une tâche sans date
  est proposée sans date, une durée en heures est convertie et dite ;
* l'iCalendar n'a pas encore d'opération de calendrier dans le contrat : les jours
  sont proposés en lecture seule avec ce motif, au lieu de faire croire à une
  écriture.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from ..domain import ContratInvalide
from . import csv as csv_exchange
from . import ical as ical_exchange
from . import spreadsheet
from .msproject import mspdi

FORMATS = ("csv", "xlsx", "mspdi", "ical")
MAX_OPERATIONS = 200


@dataclass(frozen=True)
class Proposition:
    format: str
    empreinte: str
    operations: tuple[dict, ...]
    rapport: tuple[str, ...]
    refus: tuple[str, ...]
    lecture_seule: bool = False
    motif: str | None = None
    avertissements: tuple[str, ...] = field(default_factory=tuple)

    def vers_dict(self) -> dict:
        return {"format": self.format, "empreinte": self.empreinte,
                "operations": [dict(operation) for operation in self.operations],
                "rapport": list(self.rapport), "refus": list(self.refus),
                "lecture_seule": self.lecture_seule, "motif": self.motif,
                "avertissements": list(self.avertissements),
                "nombre_operations": len(self.operations)}


def cle_source(prefixe: str, valeur, rang: int = 0) -> str:
    brut = str(valeur or rang).strip().lower()
    propre = "".join(car if car.isalnum() or car in "-_" else "-" for car in brut).strip("-")
    return f"{prefixe}-{propre or rang}"


def _operation_tache(cle: str, nom: str, debut, duree, *, jalon: bool = False,
                     parent=None, avancement: int = 0) -> dict:
    valeurs = {"cle": cle, "nom": nom or cle, "type": "jalon" if jalon else "tache",
               "duree": 0 if jalon else int(float(duree or 0)), "avancement": int(avancement or 0)}
    if debut:
        valeurs["debut"] = str(debut)
    if parent:
        valeurs["parent"] = str(parent)
    return {"type": "tache_creer", "valeurs": valeurs}


def _depuis_lignes(lignes, prefixe: str, rapport: list[str]) -> tuple[list[dict], list[str]]:
    operations: list[dict] = []
    refus: list[str] = []
    for rang, ligne in enumerate(lignes, start=1):
        nom = str(ligne.get("nom") or "").strip()
        if not nom:
            refus.append(f"ligne {rang} : nom absent, ignorée")
            continue
        brut_duree = ligne.get("duree")
        try:
            duree = int(float(brut_duree)) if brut_duree not in (None, "") else 0
        except (TypeError, ValueError):
            refus.append(f"ligne {rang} : durée {brut_duree!r} illisible, tâche ignorée")
            continue
        if duree < 0:
            refus.append(f"ligne {rang} : durée négative, tâche ignorée")
            continue
        type_ = str(ligne.get("type") or "tache").lower()
        operations.append(_operation_tache(
            cle_source(prefixe, ligne.get("cle"), rang), nom, ligne.get("debut"), duree,
            jalon=type_ in ("jalon", "milestone"),
            parent=ligne.get("parent"), avancement=ligne.get("avancement") or 0))
        if len(operations) > MAX_OPERATIONS:
            raise ContratInvalide(
                f"import : {MAX_OPERATIONS} opérations au plus ; découpez le fichier")
    rapport.append(f"{len(operations)} tâche(s) proposée(s), clés préfixées {prefixe}-")
    return operations, refus


def proposer(contenu: bytes | str, format_: str) -> Proposition:
    """Opérations proposées pour un fichier d'échange, sans rien écrire."""
    if format_ not in FORMATS:
        raise ContratInvalide(f"import : format {format_!r} inconnu, attendu {', '.join(FORMATS)}")
    if contenu in (None, b"", ""):
        raise ContratInvalide("import : aucun octet reçu")
    echappe = contenu.encode("utf-8") if isinstance(contenu, str) else contenu
    empreinte = hashlib.sha256(echappe).hexdigest()
    rapport: list[str] = []
    if format_ == "csv":
        lecture = csv_exchange.lire(contenu)
        operations, refus = _depuis_lignes(lecture.lignes, "csv", rapport)
        rapport.extend(lecture.rapport)
        refus = [*lecture.refus, *refus]
        return Proposition("csv", empreinte, tuple(operations), tuple(rapport), tuple(refus))
    if format_ == "xlsx":
        classeur = spreadsheet.lire(contenu)
        operations, refus = _depuis_lignes(classeur.lignes, "xlsx", rapport)
        rapport.extend(classeur.rapport)
        refus = [*classeur.refus, *refus]
        return Proposition("xlsx", empreinte, tuple(operations), tuple(rapport), tuple(refus))
    if format_ == "mspdi":
        lecture = mspdi.lire(contenu)
        operations = []
        refus = list(lecture.refus)
        for rang, tache in enumerate(lecture.taches, start=1):
            if not (tache.nom or "").strip():
                refus.append(f"tâche {rang} : nom absent, ignorée")
                continue
            operations.append(_operation_tache(
                cle_source("mspdi", tache.uid, rang), tache.nom, tache.debut, tache.duree_jours,
                jalon=tache.jalon, parent=None))
        rapport.extend(lecture.rapport)
        rapport.append(f"{len(operations)} tâche(s) MSPDI proposée(s)")
        if any(tache.predecesseurs for tache in lecture.taches):
            rapport.append("les prédécesseurs MSPDI ne sont pas convertis en liens : "
                           "reliez les tâches après import")
        return Proposition("mspdi", empreinte, tuple(operations), tuple(rapport), tuple(refus))
    lecture = ical_exchange.lire(str(contenu) if isinstance(contenu, str)
                                 else contenu.decode("utf-8"))
    rapport.extend(lecture.rapport)
    jours = sorted({jour for evenement in lecture.evenements
                    for jour in (evenement.occurrences or (evenement.debut,))})
    motif = ("le contrat n'accepte pas encore d'opération de calendrier : ces jours sont "
             "proposés en lecture seule, aucun jour férié n'est écrit")
    return Proposition("ical", empreinte, (), tuple(rapport), tuple(lecture.refus),
                       lecture_seule=True, motif=motif,
                       avertissements=(f"{len(jours)} jour(s) lus : {', '.join(jours[:8])}"
                                       + (" …" if len(jours) > 8 else ""),))
