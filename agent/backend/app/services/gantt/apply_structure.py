"""Création de la structure d'un planning à l'application d'un lot (GAN-D11).

`apply.appliquer` écrit historiquement des dates sur des tâches connues. Un import
`.gan` produit aussi des objets nouveaux : tâches, jalons, liens, ressources,
affectations et absences. Ce module les persiste dans les tables `project_planning_*`
et les tables métier, en gardant la clé du contrat comme identité quand elle tient
dans la colonne, et en refusant tout ce qui ne peut pas être rattaché au projet.

Rien n'est écrit ici sans que la simulation ait déjà validé le lot : les objets créés
sont exactement ceux qui manquent à l'instantané d'entrée.
"""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import func

from ...models import Milestone, Task
from ...project_planning_models import (
    MilestonePlan,
    PlanningAbsence,
    PlanningAllocation,
    PlanningCalendar,
    PlanningResource,
    PlanningTaskDetail,
    PlanningTaskEdge,
    TaskPlan,
)
from .domain import JOURS, Instantane

LONGUEUR_CLE = 36
PRIORITES = {"basse": "low", "normale": "normal", "haute": "high", "urgente": "urgent"}


def _refus(message: str) -> HTTPException:
    return HTTPException(422, message)


def _verifier_cle(cle: str, deja: bool) -> str:
    """La clé du contrat sert d'identité si elle tient dans la colonne et reste libre."""
    if not cle:
        raise _refus("identité vide : une clé est attendue")
    if len(cle) > LONGUEUR_CLE:
        raise _refus(f"identité {cle!r} : {LONGUEUR_CLE} caractères au plus attendus")
    if deja:
        raise _refus(f"identité {cle!r} : déjà utilisée par un autre objet")
    return cle


def _profondeur(cle: str, parents: dict[str, str | None], vus: frozenset[str] = frozenset()) -> int:
    parent = parents.get(cle)
    if parent is None or parent in vus:
        return 0
    return 1 + _profondeur(parent, parents, vus | {cle})


def _dates(instantane: Instantane, tache) -> tuple[str, str]:
    debut = tache.debut or ""
    if not debut or tache.duree <= 0:
        return debut, debut
    return debut, instantane.calendrier.fin_affichee(debut, tache.duree) or ""


def _creer_taches(db, project_id: str, instantane: Instantane, nouvelles) -> dict:
    """Tâches, jalons, plans et détails, parents avant enfants."""
    details_projet = {
        detail.task_id for detail in db.query(PlanningTaskDetail).filter_by(project_id=project_id)
    }
    parents = {tache.cle: tache.parent for tache in nouvelles}
    ordonnees = sorted(nouvelles, key=lambda tache: (_profondeur(tache.cle, parents), tache.cle))
    comptes = {"taches": 0, "jalons": 0}
    for tache in ordonnees:
        if tache.parent is not None and tache.parent not in details_projet:
            raise _refus(f"tâche {tache.cle} : parent {tache.parent} absent du projet")
        debut, fin = _dates(instantane, tache)
        if tache.type == "jalon":
            _verifier_cle(tache.cle, db.get(Milestone, tache.cle) is not None
                          or db.get(Task, tache.cle) is not None)
            db.add(Milestone(id=tache.cle, project_id=project_id, title=tache.nom,
                             due_date=fin or debut, forecast_date=debut or fin,
                             contractual_date=(tache.contrainte.date
                                               if tache.contrainte else "") or ""))
            db.add(MilestonePlan(milestone_id=tache.cle, project_id=project_id,
                                 workflow_status="pending"))
            comptes["jalons"] += 1
            continue
        _verifier_cle(tache.cle, db.get(Task, tache.cle) is not None
                      or db.get(Milestone, tache.cle) is not None)
        db.add(Task(id=tache.cle, project_id=project_id, title=tache.nom,
                    status="todo", due_date=fin or debut))
        db.add(TaskPlan(task_id=tache.cle, project_id=project_id,
                        parent_task_id=tache.parent,
                        priority=PRIORITES.get(tache.priorite, "normal"),
                        start_date=debut, end_date=fin))
        db.add(PlanningTaskDetail(
            task_id=tache.cle, project_id=project_id, parent_task_id=tache.parent,
            order_index=len(details_projet),
            constraint_code=(tache.contrainte.code if tache.contrainte else None),
            constraint_date=(tache.contrainte.date if tache.contrainte else ""),
            start_date=debut, end_date=fin))
        details_projet.add(tache.cle)
        comptes["taches"] += 1
    db.flush()
    return comptes


def _creer_liens(db, project_id: str, existants, apres: Instantane) -> int:
    connus = {(lien.predecesseur, lien.successeur) for lien in existants}
    details = {
        detail.task_id for detail in db.query(PlanningTaskDetail).filter_by(project_id=project_id)
    }
    crees = 0
    for lien in apres.liens:
        cle = (lien.predecesseur, lien.successeur)
        if cle in connus:
            continue
        for tache in cle:
            if tache not in details:
                raise _refus(f"lien {cle} : {tache} n'a pas de détail de planning ici")
        db.add(PlanningTaskEdge(project_id=project_id,
                                predecessor_task_id=lien.predecesseur,
                                successor_task_id=lien.successeur,
                                link_type=lien.type, lag_days=lien.decalage,
                                hardness=lien.fermete))
        connus.add(cle)
        crees += 1
    return crees


def _creer_ressources(db, project_id: str, existantes, apres: Instantane) -> int:
    connues = {ressource.cle for ressource in existantes}
    noms = {ressource.name for ressource in
            db.query(PlanningResource).filter_by(project_id=project_id)}
    crees = 0
    for ressource in apres.ressources:
        if ressource.cle in connues:
            continue
        if ressource.nom in noms:
            raise _refus(f"ressource {ressource.nom} : homonyme déjà présent dans le projet")
        _verifier_cle(ressource.cle, db.get(PlanningResource, ressource.cle) is not None)
        db.add(PlanningResource(id=ressource.cle, project_id=project_id, name=ressource.nom,
                                role=ressource.role, contacts=ressource.courriel or "",
                                phone=ressource.telephone or ""))
        connues.add(ressource.cle)
        noms.add(ressource.nom)
        crees += 1
    db.flush()
    return crees


def _creer_affectations(db, project_id: str, existantes, apres: Instantane) -> int:
    connues = {(affectation.tache, affectation.ressource) for affectation in existantes}
    ressources = {ressource.id for ressource in
                  db.query(PlanningResource).filter_by(project_id=project_id)}
    crees = 0
    for affectation in apres.affectations:
        cle = (affectation.tache, affectation.ressource)
        if cle in connues:
            continue
        if affectation.ressource not in ressources:
            raise _refus(f"affectation {cle} : ressource absente du projet")
        db.add(PlanningAllocation(project_id=project_id, task_id=affectation.tache,
                                  resource_id=affectation.ressource, role=affectation.role,
                                  load_percent=affectation.charge,
                                  responsible=affectation.responsable))
        connues.add(cle)
        crees += 1
    db.flush()
    return crees


def _creer_absences(db, project_id: str, existantes, apres: Instantane) -> int:
    connues = {(absence.ressource, absence.debut, absence.fin) for absence in existantes}
    ressources = {ressource.id for ressource in
                  db.query(PlanningResource).filter_by(project_id=project_id)}
    crees = 0
    for absence in apres.absences:
        cle = (absence.ressource, absence.debut, absence.fin)
        if cle in connues:
            continue
        if absence.ressource not in ressources:
            raise _refus(f"absence {cle} : ressource absente du projet")
        db.add(PlanningAbsence(resource_id=absence.ressource, start_date=absence.debut,
                               end_date=absence.fin))
        connues.add(cle)
        crees += 1
    return crees


def enregistrer_calendrier(db, project_id: str, avant: Instantane, apres: Instantane,
                           revision: int) -> bool:
    """Écrire semaine type et fériés quand le lot les a changés."""
    if avant.calendrier == apres.calendrier:
        return False
    row = (db.query(PlanningCalendar)
           .filter(PlanningCalendar.project_id == project_id,
                   func.lower(PlanningCalendar.name) == "standard")
           .first())
    if row is None:
        row = PlanningCalendar(project_id=project_id, name="Standard")
        db.add(row)
    row.week = dict(zip(JOURS, apres.calendrier.semaine))
    row.holidays = list(apres.calendrier.feries)
    row.revision = revision
    db.flush()
    return True


def persister(db, project_id: str, avant: Instantane, apres: Instantane) -> dict:
    """Créer les objets présents dans `apres` et absents de `avant`."""
    cles_avant = {tache.cle for tache in avant.taches}
    nouvelles = tuple(tache for tache in apres.taches if tache.cle not in cles_avant)
    comptes = _creer_taches(db, project_id, avant, nouvelles)
    comptes["liens"] = _creer_liens(db, project_id, avant.liens, apres)
    comptes["ressources"] = _creer_ressources(db, project_id, avant.ressources, apres)
    comptes["affectations"] = _creer_affectations(db, project_id, avant.affectations, apres)
    comptes["absences"] = _creer_absences(db, project_id, avant.absences, apres)
    db.flush()
    return comptes
