"""Raccords des chemins historiques au contrat de calcul (GAN-C14).

Les écrans historiques continuent d'écrire dans `TaskPlan`, `Milestone` et les
tables Gantt. Ce module relie cet état à l'instantané commun du contrat,
ce qui donne aux anciens écrans et aux éditions Gantt le même état de départ : une
tâche créée depuis une réunion apparaît dans le diagramme dès qu'elle a des
dates, sans double saisie.

Deux effets sont distingués, commande par commande :

* `calcule` : la commande part du contrat, recalcule et écrit des dates
  (simulation, application d'un lot) ;
* `invalide` : la commande écrit une date métier sans recalculer (édition
  historique d'une tâche ou d'un jalon, promotion d'une action de réunion) ; la
  révision du planning change, donc tout aperçu antérieur devient périmé.

La révision reste celle de `planning_revision` : les commandes historiques la
font déjà avancer, ce qui suffit à périmer un jeton d'aperçu. Aucun aperçu n'est
réputé valide après une écriture, même si les dates n'ont pas bougé.
"""
from __future__ import annotations

from dataclasses import replace

from fastapi import HTTPException

from .. import planning_revision
from . import access, projection
from .domain import Instantane

COMMANDES = {
    "planning.patch_task": "invalide",
    "planning.create_task": "invalide",
    "planning.patch_milestone": "invalide",
    "planning.apply_template": "calcule",
    "meetings.promote_action": "invalide",
    "gantt.simulate": "calcule",
    "gantt.apply": "calcule",
}


def effet(commande: str) -> str:
    """Effet déclaré d'une commande : calcule le planning ou invalide l'aperçu."""
    if commande not in COMMANDES:
        raise KeyError(commande)
    return COMMANDES[commande]


def instantane_projet(db, project_id: str) -> Instantane:
    """Lire le contrat commun en conservant le refus HTTP historique."""
    try:
        return projection.lire_instantane(db, project_id)
    except LookupError as erreur:
        raise HTTPException(404, "Projet introuvable") from erreur


def instantane_pour_operateur(db, project_id: str) -> Instantane:
    etat = instantane_projet(db, project_id)
    if access.peut("couts", project_id=project_id):
        return etat
    return replace(etat, ressources=tuple(replace(r, taux=()) for r in etat.ressources),
                   taches=tuple(replace(t, cout_manuel=None) for t in etat.taches))


def revision_courante(db, project_id: str) -> int:
    return planning_revision.revision(db, project_id)
