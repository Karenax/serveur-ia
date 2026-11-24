"""Raccords des chemins historiques au contrat de calcul (GAN-C14).

Les écrans historiques continuent d'écrire dans `TaskPlan`, `Milestone` et les
tables Gantt. Ce module relit cet état et le convertit en `Instantane` du contrat,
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

from datetime import date

from ...models import Milestone, Project, Task
from ...project_planning_models import (PlanningAbsence, PlanningAllocation, PlanningCalendar,
                                        PlanningResource, PlanningTaskDetail, PlanningTaskEdge,
                                        ProjectPlanningState, TaskPlan)
from .. import planning_revision
from .calendar import CalendrierTravail, compter, decaler
from .domain import (JOURS, Absence, Affectation, Calendrier, Contrainte, Instantane, Lien,
                     Projet)
from .domain import Ressource, Tache
from .simulation import MOTEUR
from datetime import date

from fastapi import HTTPException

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


def _calendrier(db, project_id: str) -> Calendrier:
    row = (db.query(PlanningCalendar).filter_by(project_id=project_id)
           .order_by(PlanningCalendar.name).first())
    if row is None:
        return Calendrier()
    semaine = tuple(bool((row.week or {}).get(jour, jour not in {"samedi", "dimanche"}))
                    for jour in JOURS)
    return Calendrier(semaine, tuple(row.holidays or ()))


def _duree(calendrier: CalendrierTravail, debut: str, fin: str) -> int:
    if not debut or not fin:
        return 1
    try:
        debut_jour = _jour(debut)
        fin_exclue = decaler(calendrier, _jour(fin), 1)
        return max(1, compter(calendrier, debut_jour, fin_exclue))
    except (TypeError, ValueError):
        return 1


def _jour(texte: str) -> date:
    return date.fromisoformat(texte)


def instantane_projet(db, project_id: str) -> Instantane:
    """État du projet au contrat de calcul, relu depuis les tables existantes."""
    projet = db.get(Project, project_id)
    if projet is None:
        raise HTTPException(404, "Projet introuvable")
    calendrier = _calendrier(db, project_id)
    travail = CalendrierTravail.depuis_contrat(calendrier)
    etat = db.get(ProjectPlanningState, project_id)
    revision = etat.revision if etat else 0

    plans = {plan.task_id: plan for plan in db.query(TaskPlan).filter_by(project_id=project_id)}
    details = {detail.task_id: detail
               for detail in db.query(PlanningTaskDetail).filter_by(project_id=project_id)}
    taches = []
    for row in db.query(Task).filter_by(project_id=project_id).order_by(Task.title).all():
        plan = plans.get(row.id)
        detail = details.get(row.id)
        debut = (plan.start_date if plan else "") or ""
        contrainte = None
        if detail is not None and detail.constraint_code is not None:
            contrainte = Contrainte(detail.constraint_date or debut, detail.constraint_code)
        taches.append(Tache(
            row.id, row.title, type="tache", duree=_duree(travail, debut,
                                                          (plan.end_date if plan else "") or ""),
            parent=(plan.parent_task_id if plan else None) or None, contrainte=contrainte,
            priorite={"low": "basse", "normal": "normale", "high": "haute",
                      "urgent": "urgente"}.get(plan.priority if plan else "normal", "normale"),
            debut=debut or None))
    for row in db.query(Milestone).filter_by(project_id=project_id).order_by(Milestone.title).all():
        date = row.forecast_date or row.contractual_date or ""
        taches.append(Tache(row.id, row.title, type="jalon", duree=0, debut=date or None))

    liens = []
    for row in db.query(PlanningTaskEdge).filter_by(project_id=project_id).all():
        liens.append(Lien(row.predecessor_task_id, row.successor_task_id, type=row.link_type,
                          decalage=row.lag_days, fermete=row.hardness))
    ressources = []
    identifiants = []
    for row in db.query(PlanningResource).filter_by(project_id=project_id).all():
        identifiants.append(row.id)
        ressources.append(Ressource(row.id, row.name, role=row.role,
                                    telephone=row.phone or None))
    affectations = []
    for row in db.query(PlanningAllocation).filter_by(project_id=project_id).all():
        affectations.append(Affectation(row.task_id, row.resource_id, role=row.role,
                                        charge=row.load_percent, responsable=row.responsible))
    absences = []
    if identifiants:
        for row in (db.query(PlanningAbsence)
                    .filter(PlanningAbsence.resource_id.in_(identifiants)).all()):
            absences.append(Absence(row.resource_id, row.start_date, row.end_date))
    return Instantane(projet=Projet(projet.id, projet.title, devise="EUR"),
                      calendrier=calendrier, taches=tuple(taches), liens=tuple(liens),
                      ressources=tuple(ressources), affectations=tuple(affectations),
                      absences=tuple(absences), revision=revision, version_moteur=MOTEUR)


def revision_courante(db, project_id: str) -> int:
    return planning_revision.revision(db, project_id)
