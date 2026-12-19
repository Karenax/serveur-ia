"""État commun du planning et projections du contrat de calcul (GAN-B05)."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from functools import cached_property

from sqlalchemy import func
from sqlalchemy.orm import Session

from ...models import Milestone, Project, Task
from ...project_planning_models import (
    PlanningAbsence, PlanningAllocation, PlanningCalendar, PlanningMilestoneEdge, PlanningMilestoneParent,
    PlanningResource, PlanningTaskDetail, PlanningTaskEdge, ProjectPlanningState, TaskPlan,
)
from . import domain
from .calendar import CalendrierTravail, compter, decaler
from .domain import (
    JOURS, Absence, Affectation, Calendrier, Contrainte, Instantane, Lien, Projet,
    Ressource, Tache,
)
from .scheduler import Plan, calculer
from .simulation import MOTEUR

#: Budget de requêtes d'une projection complète : une par table lue, sans
#: dépendre du nombre de lignes. Un test le vérifie sur deux tailles de projet.
MAX_REQUETES = 13

#: Champs que Kiara dérive au lieu de les stocker. Ils sont signalés à
#: l'assistant pour qu'aucun écran ne les présente comme des saisies.
CHAMPS_CALCULES = ("duree_ouvree", "fin_affichee", "type_groupe", "jalon_metier")


@dataclass(frozen=True)
class Projection:
    instantane: domain.Instantane
    revision: int
    taches_sans_date: tuple[str, ...]
    jalons: tuple[str, ...]
    champs_calcules: tuple[str, ...] = CHAMPS_CALCULES
    requetes: int = 0

    @cached_property
    def plan(self) -> Plan:
        return calculer(self.instantane)

    def pour_tableau(self) -> dict:
        """Lignes minimales d'un tableau : rien de financier, rien de technique."""
        return {
            "revision": self.revision,
            "taches": [
                {"cle": tache.cle, "nom": tache.nom, "debut": tache.debut,
                 "fin_affichee": self._fin(tache), "duree": tache.duree,
                 "jalon": tache.type == "jalon", "parent": tache.parent,
                 "avancement": tache.avancement, "priorite": tache.priorite}
                for tache in self.plan.instantane.taches
            ],
            "alertes_bloquantes": sum(
                1 for alerte in self.instantane.valider() if alerte.gravite == "bloquant"),
        }

    def pour_assistant(self) -> dict:
        """Lignes enrichies : la raison de chaque date et les alertes nommées."""
        alertes = self.instantane.valider()
        return {
            "revision": self.revision,
            "taches": [
                {"cle": tache.cle, "nom": tache.nom, "debut": tache.debut,
                 "fin_affichee": self._fin(tache), "duree": tache.duree,
                 "raison": self._raison(tache), "sans_date": tache.cle not in self.plan.intervalles,
                 "jalon_metier": tache.cle in self.jalons,
                 "champs_calcules": list(self.champs_calcules)}
                for tache in self.plan.instantane.taches
            ],
            "alertes": [alerte.vers_dict() for alerte in alertes],
            "calendrier": self.instantane.calendrier.vers_dict(),
        }

    def pour_export(self) -> dict:
        """Projection comparable (GAN-A08), seule forme destinée à la comparaison."""
        return self.plan.vers_projection()

    def _fin(self, tache: domain.Tache):
        plage = self.plan.intervalles.get(tache.cle)
        return plage.fin_affichee.isoformat() if plage else None

    def _raison(self, tache: domain.Tache) -> str:
        if tache.cle not in self.plan.intervalles:
            return "non-planifiee"
        if tache.type == "groupe":
            return "groupe"
        if tache.type == "jalon":
            return "contrainte" if tache.contrainte else "saisie"
        if tache.contrainte and tache.contrainte.code == 1:
            return "contrainte"
        if any(lien.successeur == tache.cle for lien in self.instantane.liens):
            return "lien"
        return "saisie"


def _calendrier(db: Session, project_id: str, etat: ProjectPlanningState | None) -> Calendrier:
    row = (db.query(PlanningCalendar).filter_by(project_id=project_id)
           .order_by((func.lower(func.trim(PlanningCalendar.name)) == "standard").desc(),
                     PlanningCalendar.name, PlanningCalendar.id).first())
    semaine = dict(zip(JOURS, Calendrier().semaine))
    feries = set(etat.excluded_dates or ()) if etat else set()
    if row is not None:
        semaine.update(row.week or {})
        feries.update(row.holidays or ())
    return Calendrier(tuple(bool(semaine[jour]) for jour in JOURS), tuple(sorted(feries)))


def _duree(calendrier: CalendrierTravail, debut: str, fin: str) -> int:
    if not debut or not fin:
        return 1
    try:
        debut_jour = date.fromisoformat(debut)
        fin_exclue = decaler(calendrier, date.fromisoformat(fin), 1)
        return max(1, compter(calendrier, debut_jour, fin_exclue))
    except (TypeError, ValueError):
        return 1


def lire_instantane(db: Session, project_id: str) -> Instantane:
    """État du projet au contrat de calcul, relu depuis les tables existantes."""
    projet = db.get(Project, project_id)
    if projet is None:
        raise LookupError(f"Projet inconnu : {project_id}")
    etat = db.get(ProjectPlanningState, project_id)
    calendrier = _calendrier(db, project_id, etat)
    travail = CalendrierTravail.depuis_contrat(calendrier)
    revision = etat.revision if etat else 0

    plans = {plan.task_id: plan for plan in db.query(TaskPlan).filter_by(project_id=project_id)}
    details = {detail.task_id: detail
               for detail in db.query(PlanningTaskDetail).filter_by(project_id=project_id)}
    taches = []
    lignes = db.query(Task).filter_by(project_id=project_id).order_by(Task.title, Task.id).all()
    ordres = {row.id: details[row.id].order_index for row in lignes if row.id in details}
    for row in sorted(lignes, key=lambda row: ordres.get(row.id, len(lignes))):
        plan = plans.get(row.id)
        if plan is not None and not plan.active:
            continue
        detail = details.get(row.id)
        dates = plan if plan is not None else detail
        debut = (dates.start_date if dates else "") or ""
        fin = dates.end_date if dates else ""
        meta = (detail.custom_properties or {}).get("gantt", {}) if detail else {}
        type_tache = meta.get("type", "tache")
        duree = _duree(travail, debut, fin) if debut and fin else meta.get("duree", 1)
        contrainte = None
        if detail is not None and detail.constraint_code is not None:
            contrainte = Contrainte(detail.constraint_date or debut, detail.constraint_code)
        taches.append(Tache(
            row.id, row.title, type=type_tache, duree=0 if type_tache != "tache" else duree,
            parent=(dates.parent_task_id if dates else None) or None, contrainte=contrainte,
            priorite={"low": "basse", "normal": "normale", "high": "haute",
                      "urgent": "urgente"}.get(plan.priority if plan else "normal", "normale"),
            avancement=meta.get("avancement", 0),
            responsable=meta.get("responsable", plan.responsible_id if plan else None),
            cout_manuel=meta.get("cout_manuel"),
            debut_observe=(detail.actual_start or None) if detail else None,
            fin_observee=(detail.actual_end or None) if detail else None,
            ordre=ordres.get(row.id),
            debut=debut or None))
    # Rattachements de jalons : lus seulement si leur table existe encore.
    from sqlalchemy import inspect as _inspect
    if _inspect(db.get_bind()).has_table("project_planning_milestone_parents"):
        parents_jalons = {row.milestone_id: row.parent_task_id for row in
                          db.query(PlanningMilestoneParent).filter_by(project_id=project_id)}
    else:
        parents_jalons = {}
    for row in db.query(Milestone).filter_by(project_id=project_id).order_by(Milestone.title, Milestone.id).all():
        debut = row.forecast_date or row.contractual_date or row.due_date
        taches.append(Tache(row.id, row.title, type="jalon", duree=0, debut=debut or None,
                            parent=parents_jalons.get(row.id)))

    connues = {tache.cle for tache in taches}
    taches = [replace(tache, parent=None) if tache.parent and tache.parent not in connues else tache
              for tache in taches]
    liens = []
    for row in db.query(PlanningTaskEdge).filter_by(project_id=project_id):
        if {row.predecessor_task_id, row.successor_task_id} <= connues:
            liens.append(Lien(row.predecessor_task_id, row.successor_task_id, type=row.link_type,
                              decalage=row.lag_days, fermete=row.hardness))
    for row in db.query(PlanningMilestoneEdge).filter_by(project_id=project_id):
        if {row.predecessor_id, row.successor_id} <= connues:
            liens.append(Lien(row.predecessor_id, row.successor_id, type=row.link_type,
                              decalage=row.lag_days, fermete=row.hardness))
    ressources = []
    identifiants = []
    for row in db.query(PlanningResource).filter_by(project_id=project_id).all():
        identifiants.append(row.id)
        ressources.append(Ressource(row.id, row.name, role=row.role,
                                    courriel=row.contacts if "@" in (row.contacts or "") else None,
                                    telephone=row.phone or None,
                                    taux=tuple((row.rates or {}).items()), active=row.active))
    affectations = []
    for row in db.query(PlanningAllocation).filter_by(project_id=project_id).all():
        if row.task_id not in connues:
            continue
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


def charger(session: Session, project_id: str) -> Projection:
    """Décliner le même état de départ que l’éditeur et les rapports."""
    instantane = lire_instantane(session, project_id)
    return Projection(
        instantane=instantane,
        revision=instantane.revision,
        taches_sans_date=tuple(sorted(tache.cle for tache in instantane.taches if tache.debut is None)),
        jalons=tuple(sorted(tache.cle for tache in instantane.taches if tache.type == "jalon")),
        requetes=MAX_REQUETES,
    )
