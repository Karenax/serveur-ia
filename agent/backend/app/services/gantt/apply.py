"""Application d'un lot simulé dans la transaction existante (GAN-C13).

Une application rejoue la simulation, compare son condensat à celui de l'aperçu,
puis écrit sous le verrou d'écriture du planning. Le verrou est celui de
`planning_revision.begin_change` : révision vérifiée, incrément atomique, une
seule transaction. Aucune écriture partielle n'est possible.

Ce que la carte exige et que ce module fait :

* recontrôler la faculté d'écriture, la révision et la preuve de simulation
  **sous** le verrou, jamais avant seulement ;
* rejouer une demande déjà appliquée avec le même identifiant rend le résultat
  enregistré, sans nouvelle écriture ; un identifiant réutilisé avec un autre
  contenu est refusé ;
* enregistrer les dates de jalons par `milestones.apply_dates`, ce qui conserve
  visas et preuves existants et ajoute une preuve nommée ;
* journaliser l'avant et l'après dans `PlanningChange`, avec la demande et le
  condensat ;
* créer la structure que le lot ajoute — tâches, jalons, liens, ressources,
  affectations, absences — par `apply_structure.persister`, ce qui rend un import
  `.gan` applicable ; une tâche inconnue que le lot ne crée pas reste refusée, et le
  refus est explicite plutôt que silencieux.

La demande porte l'instantané du contrat : c'est le même objet que celui de la
simulation, ce qui garantit que le condensat comparé est bien celui de l'aperçu.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace

from fastapi import HTTPException
from sqlalchemy import func, literal_column

from ...project_planning_models import PlanningChange, PlanningTaskDetail, TaskPlan
from ...models import Milestone, Task
from .. import milestones
from ..planning_revision import begin_change, record_change
from . import access, apply_structure, legacy, simulation, undo
from .domain import ContratInvalide, Instantane


@dataclass(frozen=True)
class Demande:
    request_id: str
    expected_revision: int
    expected_preview_sha256: str
    engine_version: str
    instantane: Instantane
    operations: tuple
    jalons: tuple = ()
    annulation_de: str | None = None


def _empreinte(demande: Demande) -> str:
    corps = json.dumps({
        "request_id": demande.request_id,
        "revision": demande.expected_revision,
        "moteur": demande.engine_version,
        "preview": demande.expected_preview_sha256,
        "instantane": demande.instantane.vers_dict(),
        "operations": [{"type": valeur.type, "valeurs": dict(valeur.valeurs)}
                       if hasattr(valeur, "valeurs") else valeur
                       for valeur in demande.operations],
        "jalons": list(demande.jalons),
        **({"annulation_de": demande.annulation_de} if demande.annulation_de else {}),
    }, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(corps.encode("utf-8")).hexdigest()


def _demande(db, project_id: str, request_id: str):
    return db.query(PlanningChange).filter_by(project_id=project_id, action="gantt_applied").filter(
        func.json_extract(PlanningChange.value, literal_column("'$.request_id'")) == request_id).first()


def _rejouer(ligne, empreinte: str) -> dict:
    valeur = ligne.value or {}
    if valeur.get("empreinte") != empreinte:
        raise HTTPException(409, "Identifiant de demande déjà utilisé pour un autre lot")
    return {**valeur["resultat"], "rejoue": True}


def deja_appliquee(db, project_id: str, request_id: str) -> dict | None:
    """Résultat d'un lot déjà appliqué, pour rejouer sans réécrire."""
    row = _demande(db, project_id, request_id)
    if row is None:
        return None
    return {**((row.value or {}).get("resultat") or {}), "rejoue": True}


def _dates(db, project_id: str) -> dict:
    sortie = {}
    for plan in db.query(TaskPlan).filter_by(project_id=project_id).all():
        sortie[plan.task_id] = {"debut": plan.start_date or "", "fin": plan.end_date or ""}
    return sortie


def annulation_disponible(db, project_id: str, revision: int):
    ligne = (db.query(PlanningChange).filter_by(project_id=project_id, revision=revision,
                                               action="gantt_applied").first())
    return ligne if ligne and (ligne.value or {}).get("contre_operations") else None


def appliquer(db, project_id: str, demande: Demande, *, verifier_base: bool = False) -> dict:
    """Applique un lot simulé ; l'appelant commit ou rollback la transaction."""
    if not isinstance(demande, Demande):
        raise ContratInvalide("application : demande attendue")
    if not isinstance(demande.request_id, str) or not demande.request_id:
        raise ContratInvalide("application : identifiant de demande attendu")
    access.require_ecriture(project_id)
    empreinte = _empreinte(demande)
    deja = _demande(db, project_id, demande.request_id)
    if deja is not None:
        return _rejouer(deja, empreinte)

    try:
        resultat = simulation.simuler(demande.instantane, demande.operations)
    except ContratInvalide as erreur:
        raise HTTPException(422, str(erreur)) from None
    if resultat.version_moteur != demande.engine_version:
        raise HTTPException(409, "Version du moteur différente de celle de l'aperçu")
    if resultat.condensat != demande.expected_preview_sha256:
        raise HTTPException(409, "Aperçu différent de celui qui a été validé")

    try:
        actor, state = begin_change(db, project_id, demande.expected_revision)
    except HTTPException as erreur:
        if erreur.status_code == 409:
            # The write lock can follow a concurrent commit of this same request.
            deja = _demande(db, project_id, demande.request_id)
            if deja is not None:
                return _rejouer(deja, empreinte)
        raise
    if verifier_base:
        base = replace(legacy.instantane_pour_operateur(db, project_id),
                       revision=demande.expected_revision)
        if base.vers_dict() != demande.instantane.vers_dict():
            raise HTTPException(409, "Le planning a changé. Rechargez-le et refaites l’aperçu.")
    if demande.annulation_de:
        origine = annulation_disponible(db, project_id, demande.expected_revision)
        if (origine is None or origine.id != demande.annulation_de
                or origine.value["contre_operations"] != list(demande.operations)):
            raise HTTPException(409, "Cette modification ne peut plus être annulée.")
    avant = _dates(db, project_id)
    jalons = {cle: date for cle, date in demande.jalons}
    apres_contrat = simulation.etat_apres(demande.instantane, demande.operations)
    cles_entree = {tache.cle for tache in demande.instantane.taches}
    creees = {tache.cle for tache in apres_contrat.taches if tache.cle not in cles_entree}
    jalons_projet = {row.id for row in db.query(Milestone).filter_by(project_id=project_id)}
    taches_projet = {row.id for row in db.query(Task).filter_by(project_id=project_id)}
    inconnues = [valeur['cle'] for valeur in resultat.projection['taches']
                 if valeur["cle"] not in taches_projet and valeur["cle"] not in creees
                 and valeur["cle"] not in jalons_projet]
    if inconnues:
        raise HTTPException(
            422, f"Application partielle refusée : tâches inconnues du projet {sorted(inconnues)}")
    structure = apply_structure.persister(db, project_id, demande.instantane, apres_contrat)
    jalons_projet = {row.id for row in db.query(Milestone).filter_by(project_id=project_id)}
    structure["calendrier"] = apply_structure.enregistrer_calendrier(
        db, project_id, demande.instantane, apres_contrat, state.revision)

    jalons_a_dedater = {
        op["valeurs"]["cle"] for op in demande.operations if op.get("type") == "tache_modifier"
        and "debut" in op.get("valeurs", {}) and op["valeurs"]["debut"] is None
    }
    # Un effacement n'écrit pas de date vide si une tâche doit la redéduire
    # dans le même lot. Les écritures datées suivent leur parcours existant.
    taches_datees = {tache["cle"] for tache in resultat.projection["taches"]
                     if tache.get("fin_affichee") or tache.get("debut")}
    jalons_redates = set()
    if jalons_a_dedater:
        jalons_redates = {
            plan.milestone_id for plan in db.query(TaskPlan).filter_by(project_id=project_id)
            if plan.milestone_id in jalons_a_dedater and plan.task_id in taches_datees
        }
    jalons_a_dedater.difference_update(jalons_redates)
    for tache in resultat.projection["taches"]:
        detail = db.get(PlanningTaskDetail, tache["cle"])
        plan = db.get(TaskPlan, tache["cle"])
        if plan is None or plan.project_id != project_id:
            effacer = tache["cle"] in jalons_a_dedater
            if tache["cle"] in jalons_projet and (tache.get("debut") or effacer):
                jalon = db.get(Milestone, tache["cle"])
                date = jalons.get(tache["cle"]) or tache.get("fin_affichee") or tache["debut"] or ""
                if jalon is not None and jalon.project_id == project_id:
                    milestones.apply_dates(db, jalon, {"forecast_date": date},
                                           {"kind": "gantt-simulation",
                                            "label": f"Simulation {demande.request_id}",
                                            "actor": actor.id})
            continue
        plan.start_date = tache.get("debut") or ""
        plan.end_date = tache.get("fin_affichee") or ""
        if detail is not None and detail.project_id == project_id:
            detail.start_date = plan.start_date
            detail.end_date = plan.end_date
        if plan.milestone_id:
            row = db.get(Milestone, plan.milestone_id)
            if row is not None and row.project_id == project_id:
                date = (jalons.get(tache["cle"]) or tache.get("fin_affichee")
                        or tache.get("debut"))
                if not date:
                    continue
                milestones.apply_dates(db, row, {"forecast_date": date},
                                       {"kind": "gantt-simulation",
                                        "label": f"Simulation {demande.request_id}",
                                        "actor": actor.id})
    db.flush()
    apres = _dates(db, project_id)
    journal = {"request_id": demande.request_id, "empreinte": empreinte,
               "condensat": resultat.condensat, "operations": len(demande.operations),
               "taches": resultat.diff.ajoutees, "structure": structure, "resultat": {
                   "revision": state.revision, "engine_version": resultat.version_moteur,
                   "request_id": demande.request_id,
                   "changes": {"taches": len(apres), "datees": sum(
                       1 for valeur in apres.values() if valeur["debut"]),
                        "condensat": resultat.condensat}}}
    contre_operations = undo.inverse_publication(
        demande.instantane, apres_contrat, demande.operations, resultat.projection, jalons=demande.jalons,
    )
    if contre_operations and len(contre_operations) <= simulation.MAX_OPERATIONS:
        journal["contre_operations"] = contre_operations
    if demande.annulation_de:
        journal["annulation_de"] = demande.annulation_de
    record_change(db, actor, state, "gantt_applied",
                  {"dates": avant, "revision": state.revision - 1},
                  {"dates": apres, **journal})
    db.flush()
    return journal["resultat"]
