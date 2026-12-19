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
    PlanningMilestoneEdge,
    PlanningMilestoneParent,
    PlanningResource,
    PlanningTaskDetail,
    PlanningTaskEdge,
    ProjectPlanningState,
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


def _detail_tache(db, project_id: str, cle: str) -> PlanningTaskDetail:
    detail = db.get(PlanningTaskDetail, cle)
    if detail is None:
        detail = PlanningTaskDetail(task_id=cle, project_id=project_id, custom_properties={})
        db.add(detail)
    return detail


def _metadonnees(detail: PlanningTaskDetail, tache, champs: set[str]) -> None:
    proprietes = dict(detail.custom_properties or {})
    gantt = dict(proprietes.get("gantt", {}))
    for champ in champs & {"type", "avancement", "responsable", "cout_manuel", "duree"}:
        gantt[champ] = getattr(tache, champ)
    proprietes["gantt"] = gantt
    detail.custom_properties = proprietes
    if "ordre" in champs:
        detail.order_index = tache.ordre or 0
    if "contrainte" in champs:
        detail.constraint_code = tache.contrainte.code if tache.contrainte else None
        detail.constraint_date = tache.contrainte.date if tache.contrainte else ""


def _rattacher_jalon(db, jalon: Milestone, parent_id: str | None) -> None:
    rattachement = db.get(PlanningMilestoneParent, jalon.id)
    if parent_id is None:
        if rattachement is not None:
            db.delete(rattachement)
        return
    parent = db.get(Task, parent_id)
    if parent is None or parent.project_id != jalon.project_id:
        raise _refus("Le groupe parent ne fait pas partie de ce projet.")
    detail = _detail_tache(db, jalon.project_id, parent.id)
    if detail in db.new:
        db.flush()
    if rattachement is None:
        db.add(PlanningMilestoneParent(milestone_id=jalon.id, project_id=jalon.project_id,
                                       parent_task_id=parent.id))
    else:
        rattachement.parent_task_id = parent.id


def _modifier_taches(db, project_id: str, avant: Instantane, apres: Instantane) -> None:
    existantes = {t.cle: t for t in avant.taches}
    for tache in apres.taches:
        ancienne = existantes.get(tache.cle)
        if ancienne is None or ancienne == tache:
            continue
        champs = {nom for nom in ancienne.vers_dict().keys() | tache.vers_dict().keys()
                  if getattr(ancienne, nom) != getattr(tache, nom)}
        row = db.get(Task, tache.cle)
        if row is None:
            jalon = db.get(Milestone, tache.cle)
            if jalon is None or jalon.project_id != project_id:
                raise _refus("La tâche ou le jalon ne fait pas partie de ce projet.")
            if champs - {"nom", "debut", "parent"}:
                raise _refus("Seuls le titre, la date prévisionnelle et le groupe de ce jalon sont modifiables ici.")
            if "nom" in champs:
                jalon.title = tache.nom
            if "parent" in champs:
                _rattacher_jalon(db, jalon, tache.parent)
            continue
        if row.project_id != project_id:
            raise _refus("La tâche ne fait pas partie de ce projet.")
        plan = db.get(TaskPlan, tache.cle)
        if plan is None:
            plan = TaskPlan(task_id=tache.cle, project_id=project_id)
            db.add(plan)
        detail = _detail_tache(db, project_id, tache.cle)
        if "nom" in champs:
            row.title = tache.nom
        if "priorite" in champs:
            plan.priority = PRIORITES[tache.priorite]
        if "parent" in champs:
            if tache.parent:
                parent = db.get(Task, tache.parent)
                if parent is None or parent.project_id != project_id:
                    raise _refus("Le groupe parent ne fait pas partie de ce projet.")
                _detail_tache(db, project_id, parent.id)
                db.flush()
            plan.parent_task_id = tache.parent
            detail.parent_task_id = tache.parent
        _metadonnees(detail, tache, champs)
    db.flush()


def _creer_taches(db, project_id: str, instantane: Instantane, nouvelles) -> dict:
    """Tâches, jalons, plans et détails, parents avant enfants."""
    details_projet = {
        detail.task_id for detail in db.query(PlanningTaskDetail).filter_by(project_id=project_id)
    }
    for tache in instantane.taches:
        if tache.type == "groupe" and tache.cle not in details_projet:
            parent = db.get(Task, tache.cle)
            if parent is not None and parent.project_id == project_id:
                _detail_tache(db, project_id, parent.id)
                details_projet.add(parent.id)
    db.flush()
    parents = {tache.cle: tache.parent for tache in nouvelles}
    ordonnees = sorted(nouvelles, key=lambda tache: (_profondeur(tache.cle, parents), tache.cle))
    comptes = {"taches": 0, "jalons": 0}
    rattachements = []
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
            if tache.parent is not None:
                rattachements.append(PlanningMilestoneParent(
                    milestone_id=tache.cle, project_id=project_id, parent_task_id=tache.parent))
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
        detail = PlanningTaskDetail(
            task_id=tache.cle, project_id=project_id, parent_task_id=tache.parent,
            order_index=len(details_projet), start_date=debut, end_date=fin,
        )
        _metadonnees(detail, tache, set(tache.vers_dict()))
        db.add(detail)
        details_projet.add(tache.cle)
        comptes["taches"] += 1
    db.flush()
    if rattachements:
        db.add_all(rattachements)
        db.flush()
    return comptes


def _creer_liens(db, project_id: str, existants, apres: Instantane) -> int:
    connus = {(lien.predecesseur, lien.successeur): lien for lien in existants}
    voulus = {(lien.predecesseur, lien.successeur): lien for lien in apres.liens}
    lignes = {
        (row.predecessor_task_id, row.successor_task_id): row
        for row in db.query(PlanningTaskEdge).filter_by(project_id=project_id)
    }
    lignes.update({
        (row.predecessor_id, row.successor_id): row
        for row in db.query(PlanningMilestoneEdge).filter_by(project_id=project_id)
    })
    for cle in connus.keys() - voulus.keys():
        if cle in lignes:
            db.delete(lignes[cle])
    taches = {row.id for row in db.query(Task).filter_by(project_id=project_id)}
    jalons = {row.id for row in db.query(Milestone).filter_by(project_id=project_id)}
    crees = 0
    for cle, lien in voulus.items():
        if lien == connus.get(cle):
            continue
        if not set(cle) <= taches | jalons:
            raise _refus("Les deux extrémités du lien doivent appartenir à ce projet.")
        row = lignes.get(cle)
        if row is None:
            if set(cle) & jalons:
                row = PlanningMilestoneEdge(project_id=project_id, predecessor_id=cle[0],
                                            successor_id=cle[1])
            else:
                for identifiant in cle:
                    _detail_tache(db, project_id, identifiant)
                db.flush()
                row = PlanningTaskEdge(project_id=project_id, predecessor_task_id=cle[0],
                                       successor_task_id=cle[1])
            db.add(row)
            crees += 1
        row.link_type = lien.type
        row.lag_days = lien.decalage
        row.hardness = lien.fermete
    return crees


def _creer_ressources(db, project_id: str, existantes, apres: Instantane) -> int:
    connues = {ressource.cle for ressource in existantes}
    noms = {ressource.name for ressource in
            db.query(PlanningResource).filter_by(project_id=project_id)}
    crees = 0
    for ressource in apres.ressources:
        if ressource.cle in connues:
            ancienne = next(r for r in existantes if r.cle == ressource.cle)
            row = db.get(PlanningResource, ressource.cle)
            if row is None or row.project_id != project_id:
                raise _refus("La ressource ne fait pas partie de ce projet.")
            for attribut, champ in (("name", "nom"), ("role", "role"), ("contacts", "courriel"),
                                     ("phone", "telephone"), ("rates", "taux"), ("active", "active")):
                valeur = getattr(ressource, champ)
                if getattr(ancienne, champ) != valeur:
                    if attribut == "name" and valeur in noms and valeur != row.name:
                        raise _refus(f"Une ressource nommée {valeur} existe déjà.")
                    if attribut == "name":
                        noms.discard(row.name)
                        noms.add(valeur)
                    if attribut == "rates":
                        valeur = dict(valeur)
                    elif attribut in ("phone", "contacts"):
                        valeur = valeur or ""
                    setattr(row, attribut, valeur)
            continue
        if ressource.nom in noms:
            raise _refus(f"ressource {ressource.nom} : homonyme déjà présent dans le projet")
        _verifier_cle(ressource.cle, db.get(PlanningResource, ressource.cle) is not None)
        db.add(PlanningResource(id=ressource.cle, project_id=project_id, name=ressource.nom,
                                role=ressource.role, contacts=ressource.courriel or "",
                                phone=ressource.telephone or "", rates=dict(ressource.taux),
                                active=ressource.active))
        connues.add(ressource.cle)
        noms.add(ressource.nom)
        crees += 1
    db.flush()
    return crees


def _creer_affectations(db, project_id: str, existantes, apres: Instantane) -> int:
    connues = {(a.tache, a.ressource): a for a in existantes}
    voulues = {(a.tache, a.ressource) for a in apres.affectations}
    lignes = {(a.task_id, a.resource_id): a for a in
              db.query(PlanningAllocation).filter_by(project_id=project_id)}
    for cle in connues.keys() - voulues:
        if cle in lignes:
            db.delete(lignes[cle])
    ressources = {ressource.id for ressource in
                  db.query(PlanningResource).filter_by(project_id=project_id)}
    crees = 0
    for affectation in apres.affectations:
        cle = (affectation.tache, affectation.ressource)
        if cle in connues:
            if affectation != connues[cle]:
                row = lignes.get(cle)
                if row is None:
                    raise _refus("L’affectation n’existe plus dans ce projet.")
                row.role = affectation.role
                row.load_percent = affectation.charge
                row.responsible = affectation.responsable
            continue
        if affectation.ressource not in ressources:
            raise _refus(f"affectation {cle} : ressource absente du projet")
        tache = db.get(Task, affectation.tache)
        if tache is None or tache.project_id != project_id:
            raise _refus("L’affectation doit viser une tâche du projet.")
        _detail_tache(db, project_id, tache.id)
        db.flush()
        db.add(PlanningAllocation(project_id=project_id, task_id=affectation.tache,
                                  resource_id=affectation.ressource, role=affectation.role,
                                  load_percent=affectation.charge,
                                  responsible=affectation.responsable))
        crees += 1
    db.flush()
    return crees


def _creer_absences(db, project_id: str, existantes, apres: Instantane) -> int:
    connues = {(absence.ressource, absence.debut, absence.fin) for absence in existantes}
    ressources = {ressource.id for ressource in
                  db.query(PlanningResource).filter_by(project_id=project_id)}
    voulues = {(a.ressource, a.debut, a.fin) for a in apres.absences}
    if connues - voulues:
        for row in db.query(PlanningAbsence).filter(PlanningAbsence.resource_id.in_(ressources)):
            if (row.resource_id, row.start_date, row.end_date) in connues - voulues:
                db.delete(row)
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
                   func.lower(func.trim(PlanningCalendar.name)) == "standard")
           .order_by(PlanningCalendar.name, PlanningCalendar.id).first())
    if row is None:
        row = PlanningCalendar(project_id=project_id, name="Standard")
        db.add(row)
    row.week = dict(zip(JOURS, apres.calendrier.semaine))
    state = db.get(ProjectPlanningState, project_id)
    dates_exclues = set(state.excluded_dates or ()) if state else set()
    dates_explicites = set(row.holidays or ())
    if state is not None:
        state.excluded_dates = [jour for jour in (state.excluded_dates or ())
                                if jour in apres.calendrier.feries]
    row.holidays = [jour for jour in apres.calendrier.feries
                    if jour not in dates_exclues or jour in dates_explicites]
    row.revision = revision
    db.flush()
    return True


def persister(db, project_id: str, avant: Instantane, apres: Instantane) -> dict:
    """Créer les objets présents dans `apres` et absents de `avant`."""
    cles_avant = {tache.cle for tache in avant.taches}
    nouvelles = tuple(tache for tache in apres.taches if tache.cle not in cles_avant)
    comptes = _creer_taches(db, project_id, avant, nouvelles)
    _modifier_taches(db, project_id, avant, apres)
    archives = cles_avant - {tache.cle for tache in apres.taches}
    for cle in archives:
        tache = db.get(Task, cle)
        if tache is None or tache.project_id != project_id:
            raise _refus("Seules les tâches du projet peuvent être archivées.")
        plan = db.get(TaskPlan, cle)
        if plan is None:
            plan = TaskPlan(task_id=cle, project_id=project_id)
            db.add(plan)
        plan.active = False
    comptes["taches_archivees"] = len(archives)
    comptes["liens"] = _creer_liens(db, project_id, avant.liens, apres)
    comptes["ressources"] = _creer_ressources(db, project_id, avant.ressources, apres)
    comptes["affectations"] = _creer_affectations(db, project_id, avant.affectations, apres)
    comptes["absences"] = _creer_absences(db, project_id, avant.absences, apres)
    retirees = {r.cle for r in avant.ressources} - {r.cle for r in apres.ressources}
    for row in db.query(PlanningResource).filter(
        PlanningResource.project_id == project_id, PlanningResource.id.in_(retirees),
    ):
        db.delete(row)
    db.flush()
    return comptes
