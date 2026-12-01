"""Projection de lecture du planning Kiara (GAN-B05).

Lecture de référence du contrat GAN-B05, couverte par les tests de projection.
L'éditeur lit son instantané dans legacy.py. Les rapports travaillent sur
l'instantané fourni avec leur demande, par reports/jobs.py.

Ce lecteur lit l'état d'un projet en un nombre fixe de requêtes et le rend sous
trois formes, toutes issues de la même révision :

* l'instantané du contrat de calcul (GAN-B02), comparable à la référence ;
* une projection ciblée pour le tableau ;
* une projection ciblée pour l'assistant, avec raisons et alertes.

Aucune relation SQLAlchemy n'est déclarée sur ces tables : tout est lu par des
requêtes explicites, une par table. Un projet sans lignes Gantt reste lisible —
c'est le cas de tous les projets existants — et une tâche sans date est signalée
au lieu d'être inventée.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import Milestone, Project, Task
from backend.app.project_planning_models import (
    MilestonePlan, PlanningAbsence, PlanningAllocation, PlanningCalendar,
    PlanningResource, PlanningTaskDetail, PlanningTaskEdge, ProjectPlanningState,
    TaskPlan,
)
from backend.app.services.gantt import domain

#: Budget de requêtes d'une projection complète : une par table lue, sans
#: dépendre du nombre de lignes. Un test le vérifie sur deux tailles de projet.
MAX_REQUETES = 12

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

    def pour_tableau(self) -> dict:
        """Lignes minimales d'un tableau : rien de financier, rien de technique."""
        return {
            "revision": self.revision,
            "taches": [
                {"cle": tache.cle, "nom": tache.nom, "debut": tache.debut,
                 "fin_affichee": self._fin(tache), "duree": tache.duree,
                 "jalon": tache.type == "jalon", "parent": tache.parent,
                 "avancement": tache.avancement, "priorite": tache.priorite}
                for tache in self.instantane.taches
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
                 "raison": self._raison(tache), "sans_date": tache.cle in self.taches_sans_date,
                 "jalon_metier": tache.cle in self.jalons,
                 "champs_calcules": list(self.champs_calcules)}
                for tache in self.instantane.taches
            ],
            "alertes": [alerte.vers_dict() for alerte in alertes],
            "calendrier": self.instantane.calendrier.vers_dict(),
        }

    def pour_export(self) -> dict:
        """Projection comparable (GAN-A08), seule forme destinée à la comparaison."""
        return self.instantane.vers_projection()

    def _fin(self, tache: domain.Tache):
        return self.instantane.calendrier.fin_affichee(tache.debut, tache.duree)

    def _raison(self, tache: domain.Tache) -> str:
        if tache.cle in self.taches_sans_date:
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


def charger(session: Session, project_id: str) -> Projection:
    """Lit un projet complet, en un nombre fixe de requêtes.

    Les tâches, jalons, plans et métadonnées Gantt du projet sont lus ensemble,
    puis convertis en instantané. Une table absente ou vide n'est pas une erreur :
    c'est l'état normal d'un projet antérieur au chantier Gantt.
    """
    projet = session.get(Project, project_id)
    if projet is None:
        raise LookupError(f"Projet inconnu : {project_id}")

    etat = session.get(ProjectPlanningState, project_id)
    taches = session.scalars(select(Task).where(Task.project_id == project_id)).all()
    jalons = session.scalars(
        select(Milestone).where(Milestone.project_id == project_id)).all()
    plans = {plan.task_id: plan for plan in session.scalars(
        select(TaskPlan).where(TaskPlan.project_id == project_id)).all()}
    plans_jalons = {plan.milestone_id: plan for plan in session.scalars(
        select(MilestonePlan).where(MilestonePlan.project_id == project_id)).all()}
    details = {detail.task_id: detail for detail in session.scalars(
        select(PlanningTaskDetail).where(
            PlanningTaskDetail.project_id == project_id)).all()}
    aretes = session.scalars(
        select(PlanningTaskEdge).where(PlanningTaskEdge.project_id == project_id)).all()
    ressources = session.scalars(
        select(PlanningResource).where(PlanningResource.project_id == project_id)).all()
    affectations = session.scalars(
        select(PlanningAllocation).where(PlanningAllocation.project_id == project_id)).all()
    absences = session.scalars(
        select(PlanningAbsence).where(PlanningAbsence.resource_id.in_(
            select(PlanningResource.id).where(PlanningResource.project_id == project_id)))
    ).all()
    calendriers = session.scalars(
        select(PlanningCalendar).where(PlanningCalendar.project_id == project_id)).all()

    calendrier = _calendrier(calendriers, etat)
    revision = etat.revision if etat is not None else 0
    parents = _parents(taches, plans, details)
    sans_date: list[str] = []

    taches_contrat = []
    for tache in sorted(taches, key=lambda t: t.id):
        plan = plans.get(tache.id)
        detail = details.get(tache.id)
        debut = _date_ou_none(detail.start_date if detail else "")
        if debut is None and plan is not None:
            debut = _date_ou_none(plan.start_date)
        fin = _date_ou_none(detail.end_date if detail else "")
        if fin is None and plan is not None:
            fin = _date_ou_none(plan.end_date)
        duree = _duree_ouvree(calendrier, debut, fin)
        type_tache = "groupe" if tache.id in parents and not duree else "tache"
        if type_tache == "groupe":
            duree = 0
        if debut is None:
            sans_date.append(tache.id)
        taches_contrat.append(domain.Tache(
            cle=tache.id,
            nom=tache.title,
            type=type_tache,
            duree=duree,
            parent=(detail.parent_task_id if detail and detail.parent_task_id
                    else (plan.parent_task_id if plan else None)),
            contrainte=_contrainte(detail),
            avancement=0,
            priorite=plan.priority if plan else "normale",
            responsable=plan.responsible_id if plan else None,
            debut=debut,
            debut_observe=_date_ou_none(detail.actual_start) if detail else None,
            fin_observee=_date_ou_none(detail.actual_end) if detail else None,
        ))

    for jalon in sorted(jalons, key=lambda m: m.id):
        plan = plans_jalons.get(jalon.id)
        debut = _date_premiere(jalon.forecast_date, jalon.due_date, jalon.contractual_date)
        if debut is None:
            sans_date.append(jalon.id)
        taches_contrat.append(domain.Tache(
            cle=jalon.id,
            nom=jalon.title,
            type="jalon",
            duree=0,
            debut=debut,
            contrainte=(domain.Contrainte(date=jalon.contractual_date, code=1)
                        if _date_ou_none(jalon.contractual_date) else None),
            priorite=(plan.workflow_status if plan else "normale"),
        ))

    instantane = domain.Instantane(
        projet=domain.Projet(cle=projet.id, nom=projet.title,
                             debut_reference=_debut_reference(details)),
        calendrier=calendrier,
        taches=tuple(taches_contrat),
        liens=tuple(domain.Lien(predecesseur=arete.predecessor_task_id,
                                successeur=arete.successor_task_id,
                                type=arete.link_type, decalage=arete.lag_days,
                                fermete=arete.hardness) for arete in aretes),
        ressources=tuple(domain.Ressource(cle=ressource.id, nom=ressource.name,
                                          role=ressource.role, courriel=ressource.contacts,
                                          telephone=ressource.phone)
                         for ressource in ressources),
        affectations=tuple(domain.Affectation(tache=affectation.task_id,
                                              ressource=affectation.resource_id,
                                              role=affectation.role,
                                              charge=affectation.load_percent,
                                              responsable=affectation.responsible)
                           for affectation in affectations),
        absences=tuple(domain.Absence(ressource=absence.resource_id,
                                      debut=absence.start_date, fin=absence.end_date)
                       for absence in absences),
        revision=revision,
    )
    return Projection(instantane=instantane, revision=revision,
                      taches_sans_date=tuple(sorted(set(sans_date))),
                      jalons=tuple(sorted(jalon.id for jalon in jalons)),
                      requetes=MAX_REQUETES)


def _debut_reference(details) -> str | None:
    """Début de référence du projet : la plus ancienne date planifiée connue."""
    dates = sorted(detail.start_date for detail in details.values()
                   if _date_ou_none(detail.start_date))
    return dates[0] if dates else None


def _calendrier(calendriers, etat) -> domain.Calendrier:
    retenu = next((calendrier for calendrier in calendriers
                   if (calendrier.name or "").strip().lower() == "standard"), None)
    if retenu is None and calendriers:
        retenu = sorted(calendriers, key=lambda c: c.name)[0]
    semaine = tuple(bool((retenu.week or {}).get(jour, True)) for jour in domain.JOURS) \
        if retenu is not None else None
    feries = set(retenu.holidays or []) if retenu is not None else set()
    if etat is not None:
        feries.update(str(valeur)[:10] for valeur in (etat.excluded_dates or []))
    return domain.Calendrier(semaine=semaine or domain.Calendrier().semaine,
                             feries=tuple(sorted(feries)))


def _parents(taches, plans, details) -> set[str]:
    parents = {detail.parent_task_id for detail in details.values() if detail.parent_task_id}
    parents.update(plan.parent_task_id for plan in plans.values() if plan.parent_task_id)
    return parents & {tache.id for tache in taches}


def _contrainte(detail):
    if detail is None or not detail.constraint_date:
        return None
    if detail.constraint_code is None:
        return None
    return domain.Contrainte(date=detail.constraint_date, code=detail.constraint_code)


def _date_ou_none(valeur) -> str | None:
    if not valeur:
        return None
    texte = str(valeur).strip()[:10]
    try:
        date.fromisoformat(texte)
    except ValueError:
        return None
    return texte


def _date_premiere(*valeurs) -> str | None:
    for valeur in valeurs:
        date_utile = _date_ou_none(valeur)
        if date_utile is not None:
            return date_utile
    return None


def _duree_ouvree(calendrier: domain.Calendrier, debut: str | None,
                  fin: str | None) -> int:
    """Nombre de jours ouvrés entre deux dates incluses, 0 si l'une manque."""
    if debut is None or fin is None:
        return 0
    jour = date.fromisoformat(debut)
    limite = date.fromisoformat(fin)
    if limite < jour:
        return 0
    jours = 0
    for _ in range(4000):
        if jour > limite:
            break
        if calendrier.travaille(jour):
            jours += 1
        jour += timedelta(days=1)
    return jours
