"""Projection d'une baseline et écart avec le planning courant (GAN-F07).

Une baseline est un instantané daté : elle garde ses propres dates et ne bouge
pas quand le planning évolue. Le module compare une baseline lue par D08 à la
projection courante, tâche par tâche, et produit un delta lisible : déplacée,
ajoutée, retirée ou inchangée, avec l'écart en jours et en durée.

Deux règles explicites :

* une baseline incomplète — dates absentes, version historique — ne produit pas
  de faux écart : la tâche est signalée et l'écart reste inconnu ;
* une baseline déjà stockée reste lisible : rien n'est recalculé ni réécrit, la
  comparaison est une lecture.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from .domain import ContratInvalide

STATUTS = ("inchangee", "deplacee", "ajoutee", "retiree", "incomplete")


def _date(valeur) -> date | None:
    if valeur in (None, ""):
        return None
    if isinstance(valeur, date):
        return valeur
    try:
        return date.fromisoformat(str(valeur))
    except ValueError as erreur:
        raise ContratInvalide(f"baseline : date ISO attendue, reçu {valeur!r}") from erreur


def _jours(debut: date | None, fin: date | None) -> int | None:
    return None if debut is None or fin is None else (fin - debut).days


@dataclass(frozen=True)
class EcartTache:
    cle: str
    nom: str
    statut: str
    debut_baseline: str | None
    debut_courant: str | None
    fin_baseline: str | None
    fin_courante: str | None
    ecart_debut: int | None
    ecart_fin: int | None
    duree_baseline: int | None
    duree_courante: int | None
    motif: str | None = None

    def vers_dict(self) -> dict:
        return {"cle": self.cle, "nom": self.nom, "statut": self.statut,
                "debut_baseline": self.debut_baseline, "debut_courant": self.debut_courant,
                "fin_baseline": self.fin_baseline, "fin_courante": self.fin_courante,
                "ecart_debut": self.ecart_debut, "ecart_fin": self.ecart_fin,
                "duree_baseline": self.duree_baseline, "duree_courante": self.duree_courante,
                "motif": self.motif}


@dataclass(frozen=True)
class ProjectionBaseline:
    cle: str
    nom: str
    date_baseline: str | None
    lignes: tuple[EcartTache, ...]
    deplacees: int
    ajoutees: int
    retirees: int
    inchangees: int
    avertissements: tuple[str, ...]

    def vers_dict(self) -> dict:
        return {"cle": self.cle, "nom": self.nom, "date_baseline": self.date_baseline,
                "lignes": [ligne.vers_dict() for ligne in self.lignes],
                "deplacees": self.deplacees, "ajoutees": self.ajoutees,
                "retirees": self.retirees, "inchangees": self.inchangees,
                "avertissements": list(self.avertissements)}


@dataclass(frozen=True)
class UsageBaseline:
    """Trace d'usage : dernière consultation et nombre de comparaisons."""

    cle: str
    consultations: int
    derniere: str | None

    def vers_dict(self) -> dict:
        return {"cle": self.cle, "consultations": self.consultations,
                "derniere": self.derniere}


def _baseline(depuis) -> tuple[str, str, str | None, dict[str, dict]]:
    if isinstance(depuis, dict):
        cle = depuis.get("id") or depuis.get("cle")
        nom = depuis.get("nom") or cle
        quand = depuis.get("date")
        taches = {str(item.get("id") or item.get("cle")): item
                  for item in depuis.get("taches", ()) or ()}
    else:
        renomme = getattr(depuis, "vers_dict", None)
        if renomme is None:
            raise ContratInvalide("baseline : objet ou dictionnaire attendu")
        return _baseline(renomme())
    if not cle:
        raise ContratInvalide("baseline : identifiant obligatoire")
    return str(cle), str(nom), None if quand is None else str(quand), taches


def comparer(baseline, projection_taches) -> ProjectionBaseline:
    """Écart entre une baseline et la projection courante, tâche par tâche."""
    cle, nom, quand, taches_baseline = _baseline(baseline)
    courantes = {}
    for tache in projection_taches:
        donnees = tache if isinstance(tache, dict) else tache.vers_dict()
        courantes[str(donnees.get("cle"))] = donnees

    lignes: list[EcartTache] = []
    avertissements: list[str] = []
    deplacees = ajoutees = retirees = inchangees = 0
    for identifiant in sorted(set(taches_baseline) | set(courantes)):
        ancienne = taches_baseline.get(identifiant)
        courante = courantes.get(identifiant)
        nom_tache = (courante or ancienne or {}).get("nom") or identifiant
        if ancienne is not None and courante is None:
            retirees += 1
            lignes.append(EcartTache(
                identifiant, nom_tache, "retiree",
                _texte(ancienne.get("debut")), None, None, None,
                None, None, ancienne.get("duree"), None,
                "tâche absente du planning courant"))
            continue
        if ancienne is None and courante is not None:
            ajoutees += 1
            lignes.append(EcartTache(
                identifiant, nom_tache, "ajoutee",
                None, courante.get("debut"), None, courante.get("fin_affichee"),
                None, None, None, courante.get("duree"),
                "tâche absente de la baseline"))
            continue
        debut_baseline = _date(ancienne.get("debut"))
        duree_baseline = ancienne.get("duree")
        if debut_baseline is None or duree_baseline is None:
            inchangees += 0
            avertissements.append(
                f"baseline {cle} : {identifiant} incomplète, écart non calculable")
            lignes.append(EcartTache(
                identifiant, nom_tache, "incomplete",
                _texte(ancienne.get("debut")), courante.get("debut"),
                None, courante.get("fin_affichee"),
                None, None, duree_baseline, courante.get("duree"),
                "dates absentes de la baseline"))
            continue
        debut_courant = _date(courante.get("debut"))
        ecart_debut = None if debut_courant is None else (debut_courant - debut_baseline).days
        ancienne_fin = (debut_baseline.toordinal() + int(duree_baseline) - 1) if duree_baseline else None
        fin_baseline = date.fromordinal(ancienne_fin) if ancienne_fin else None
        fin_courante = _date(courante.get("fin_affichee"))
        ecart_fin = _jours(fin_baseline, fin_courante)
        statut = "inchangee"
        if ecart_debut not in (None, 0) or (ecart_fin not in (None, 0)):
            statut = "deplacee"
            deplacees += 1
        else:
            inchangees += 1
        lignes.append(EcartTache(
            identifiant, nom_tache, statut,
            debut_baseline.isoformat(), None if debut_courant is None else debut_courant.isoformat(),
            None if fin_baseline is None else fin_baseline.isoformat(),
            None if fin_courante is None else fin_courante.isoformat(),
            ecart_debut, ecart_fin, int(duree_baseline), courante.get("duree")))

    return ProjectionBaseline(cle, nom, quand, tuple(lignes), deplacees, ajoutees,
                              retirees, inchangees, tuple(avertissements))


def _texte(valeur) -> str | None:
    if valeur in (None, ""):
        return None
    return str(valeur)


def usage(baseline, precedent: UsageBaseline | None, aujourdhui: str) -> UsageBaseline:
    """Compteur d'usage d'une baseline, sans toucher à ses données."""
    cle, _, _, _ = _baseline(baseline)
    if precedent is None or precedent.cle != cle:
        return UsageBaseline(cle, 1, aujourdhui)
    return UsageBaseline(cle, precedent.consultations + 1, aujourdhui)


def immuable(baseline) -> dict[str, Any]:
    """Copie défensive : la comparaison ne doit jamais modifier la baseline lue."""
    if isinstance(baseline, dict):
        return {cle: (list(valeur) if isinstance(valeur, list) else valeur)
                for cle, valeur in baseline.items()}
    renomme = getattr(baseline, "vers_dict", None)
    if renomme is None:
        raise ContratInvalide("baseline : objet ou dictionnaire attendu")
    return immuable(renomme())
