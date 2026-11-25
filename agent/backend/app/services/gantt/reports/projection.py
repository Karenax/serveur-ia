"""Projection commune des rapports (GAN-G05).

Un rapport tabulaire, un diagramme, une image ou un PDF doivent raconter la même
chose sur la même révision. Ce module définit donc une seule projection :
période, sélection de tâches, colonnes, légende et type de rendu. Les exporteurs
suivants (G06 à G09) la consomment au lieu de recalculer chacun leurs lignes.

Trois règles :

* une colonne masquée par les droits disparaît, elle n'est pas mise à zéro ;
* une sélection vide reste un rapport vide explicite (`sans_donnees`), jamais une
  erreur ;
* la révision et l'empreinte du contenu sont renvoyées avec les lignes, pour que
  deux rendus de la même révision soient comparables.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date

from ..domain import ContratInvalide

RENDUS = ("tableau", "gantt", "charge")
COLONNES = ("cle", "nom", "type", "debut", "fin", "duree", "avancement", "responsable")
COLONNES_SENSIBLES = ("cout", "cout_saisi", "taux", "montant")
COLONNES_INTERDITES = ("notes_privees", "jeton", "empreinte_interne")


@dataclass(frozen=True)
class Selection:
    """Ce qu'un rapport doit montrer."""

    debut: str | None = None
    fin: str | None = None
    taches: tuple[str, ...] = ()
    colonnes: tuple[str, ...] = COLONNES
    rendu: str = "tableau"
    legende: bool = True
    titre: str = "Planning"

    def vers_dict(self) -> dict:
        return {"debut": self.debut, "fin": self.fin, "taches": list(self.taches),
                "colonnes": list(self.colonnes), "rendu": self.rendu,
                "legende": self.legende, "titre": self.titre}


@dataclass(frozen=True)
class LigneRapport:
    valeurs: dict

    def vers_dict(self) -> dict:
        return dict(self.valeurs)


@dataclass(frozen=True)
class Rapport:
    revision: int
    empreinte: str
    titre: str
    rendu: str
    periode: dict
    colonnes: tuple[str, ...]
    colonnes_masquees: tuple[str, ...]
    lignes: tuple[LigneRapport, ...]
    totaux: dict
    sans_donnees: bool
    avertissements: tuple[str, ...] = field(default_factory=tuple)

    def vers_dict(self) -> dict:
        return {"revision": self.revision, "empreinte": self.empreinte,
                "titre": self.titre, "rendu": self.rendu,
                "periode": dict(self.periode), "colonnes": list(self.colonnes),
                "colonnes_masquees": list(self.colonnes_masquees),
                "lignes": [ligne.vers_dict() for ligne in self.lignes],
                "totaux": dict(self.totaux), "sans_donnees": self.sans_donnees,
                "avertissements": list(self.avertissements)}


def _date(valeur, ou: str) -> date | None:
    if valeur in (None, ""):
        return None
    try:
        return date.fromisoformat(str(valeur))
    except ValueError as erreur:
        raise ContratInvalide(f"rapport : {ou} n'est pas une date ISO ({valeur!r})") from erreur


def selection(donnees) -> Selection:
    """Sélection lue d'un dictionnaire, avec refus des champs inconnus."""
    if donnees is None:
        return Selection()
    if isinstance(donnees, Selection):
        return donnees
    if not isinstance(donnees, dict):
        raise ContratInvalide("rapport : sélection attendue sous forme de dictionnaire")
    inconnus = set(donnees) - {"debut", "fin", "taches", "colonnes", "rendu", "legende", "titre"}
    if inconnus:
        raise ContratInvalide(f"rapport : champs inconnus {sorted(inconnus)}")
    rendu = donnees.get("rendu", "tableau")
    if rendu not in RENDUS:
        raise ContratInvalide(f"rapport : rendu {rendu!r} inconnu, attendu {', '.join(RENDUS)}")
    debut = donnees.get("debut")
    fin = donnees.get("fin")
    premiere, derniere = _date(debut, "debut"), _date(fin, "fin")
    if premiere and derniere and derniere < premiere:
        raise ContratInvalide("rapport : période inversée")
    colonnes = tuple(donnees.get("colonnes") or COLONNES)
    return Selection(debut=debut, fin=fin,
                     taches=tuple(donnees.get("taches") or ()),
                     colonnes=colonnes, rendu=rendu,
                     legende=bool(donnees.get("legende", True)),
                     titre=str(donnees.get("titre") or "Planning"))


def _empreinte(lignes, colonnes, periode) -> str:
    charge = json.dumps({"colonnes": list(colonnes), "periode": periode,
                         "lignes": lignes}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(charge.encode("utf-8")).hexdigest()


def projeter(revision: int, taches, selection_lue: Selection, *,
             can_view_costs: bool = False) -> Rapport:
    """Rapport prêt à rendre, avec colonnes filtrées et empreinte de contenu."""
    avertissements: list[str] = []
    colonnes_demandees = list(selection_lue.colonnes)
    if not colonnes_demandees:
        raise ContratInvalide("rapport : au moins une colonne")
    interdites = [valeur for valeur in colonnes_demandees if valeur in COLONNES_INTERDITES]
    if interdites:
        raise ContratInvalide(f"rapport : colonnes réservées {interdites}")
    inconnues = [valeur for valeur in colonnes_demandees
                 if valeur not in COLONNES + COLONNES_SENSIBLES]
    if inconnues:
        raise ContratInvalide(f"rapport : colonnes inconnues {inconnues}")

    masquees = tuple(valeur for valeur in colonnes_demandees
                     if valeur in COLONNES_SENSIBLES and not can_view_costs)
    colonnes = tuple(valeur for valeur in colonnes_demandees if valeur not in masquees)
    if masquees:
        avertissements.append("colonnes de coût masquées : droit absent")

    debut = _date(selection_lue.debut, "debut")
    fin = _date(selection_lue.fin, "fin")
    retenues = list(taches)
    if selection_lue.taches:
        voulues = set(selection_lue.taches)
        disponibles = {
            str(tache.get("cle") if isinstance(tache, dict) else getattr(tache, "cle", ""))
            for tache in retenues
        }
        absentes = sorted(voulues - disponibles)
        if absentes:
            avertissements.append(f"tâches demandées absentes : {absentes}")
        retenues = [tache for tache in retenues
                    if str(tache.get("cle") if isinstance(tache, dict)
                           else getattr(tache, "cle", "")) in voulues]

    lignes: list[dict] = []
    for tache in retenues:
        donnees = tache if isinstance(tache, dict) else tache.vers_dict()
        debut_tache = _date(donnees.get("debut"), f"tâche {donnees.get('cle')}")
        if debut and debut_tache and debut_tache < debut:
            continue
        if fin:
            termine = _date(donnees.get("fin_affichee") or donnees.get("fin"), "fin de tâche")
            if termine and termine > fin:
                continue
        valeurs = {colonne: donnees.get(colonne) for colonne in colonnes}
        lignes.append(valeurs)

    totaux = {"lignes": len(lignes)}
    if "duree" in colonnes:
        totaux["duree"] = sum(float(valeur.get("duree") or 0) for valeur in lignes)
    if "avancement" in colonnes and lignes:
        totaux["avancement_moyen"] = round(
            sum(float(valeur.get("avancement") or 0) for valeur in lignes) / len(lignes), 2)
    periode = {"debut": selection_lue.debut, "fin": selection_lue.fin}
    empreinte = _empreinte(lignes, colonnes, periode)
    return Rapport(
        revision=int(revision),
        empreinte=empreinte,
        titre=selection_lue.titre,
        rendu=selection_lue.rendu,
        periode=periode,
        colonnes=colonnes,
        colonnes_masquees=masquees,
        lignes=tuple(LigneRapport(valeurs) for valeurs in lignes),
        totaux=totaux,
        sans_donnees=not lignes,
        avertissements=tuple(avertissements),
    )


def identiques(premier: Rapport, second: Rapport) -> bool:
    """Deux rendus décrivent-ils la même révision et le même contenu ?"""
    return premier.revision == second.revision and premier.empreinte == second.empreinte
