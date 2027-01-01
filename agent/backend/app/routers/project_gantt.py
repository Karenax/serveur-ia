"""Routes du moteur Gantt : simulation sans mutation (GAN-C12).

La route reçoit l'instantané du contrat, vérifie la révision et les droits,
applique les opérations en mémoire et rend le diff,
les diagnostics et un jeton d'aperçu signé. Aucun octet du projet n'est modifié,
ce qui rend la recette vérifiable : l'empreinte métier est la même avant et après
l'appel.

Le jeton `kga1` lie l'aperçu au projet, à l'opérateur, à la révision, au
condensat du résultat et à la version du moteur. Il expire après quinze minutes
et se vérifie avec `access.verifier_jeton_apercu`, que GAN-C13 utilisera pour
appliquer un lot.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy.orm import Session

from ..db import get_db
from ..project_planning_schemas import GanttCauseJalon, GanttPreviewResponse
from ..schemas import DomainInput
from ..services.gantt import access, apply as gantt_apply, critical_path, explain, legacy, simulation
from ..services.gantt.apply import Demande
from ..services.gantt.domain import ContratInvalide, Instantane
from ..services.gantt.scheduler import calculer

router = APIRouter(prefix="/api/v1/projects/{project_id}/gantt", tags=["project-gantt"])


class GanttSimulationRequest(DomainInput):
    instantane: dict
    operations: list[dict] = Field(default_factory=list, max_length=simulation.MAX_OPERATIONS)
    expected_revision: int | None = Field(default=None, ge=0)


class GanttSimulationResponse(GanttPreviewResponse):
    diff: dict
    projection: dict
    diagnostics: list[dict]
    preview_token: str
    taches: list[dict]
    chemin_critique: dict
    predecesseurs_determinants: dict[str, list[str]] = Field(default_factory=dict)
    causes_jalons: dict[str, list[GanttCauseJalon]] = Field(default_factory=dict)


@router.post("/simulate", response_model=GanttSimulationResponse)
def simulate(project_id: str, payload: GanttSimulationRequest, db: Session = Depends(get_db)):
    """Calcule un aperçu sans rien écrire, puis rend le jeton qui l'engage."""
    access.require_simulation(project_id)
    try:
        instantane = Instantane.depuis_dict(payload.instantane)
    except ContratInvalide as erreur:
        raise HTTPException(422, f"Instantané invalide : {erreur}") from None
    if payload.expected_revision is not None and payload.expected_revision != instantane.revision:
        raise HTTPException(409, "Révision du planning dépassée")
    try:
        resultat = simulation.simuler(instantane, payload.operations)
    except ContratInvalide as erreur:
        raise HTTPException(422, str(erreur)) from None
    jeton = access.emettre_jeton_apercu(project_id, revision=resultat.revision,
                                        condensat=resultat.condensat,
                                        engine_version=resultat.version_moteur)
    impactees = list(dict.fromkeys(valeur.tache for valeur in resultat.diff.changements))
    return {**resultat.vers_dict(), "preview_token": jeton, "taches_impactees": impactees,
            "taches": [tache.vers_dict() for tache in resultat.plan.instantane.taches],
            "chemin_critique": critical_path.analyser(resultat.plan).vers_dict(),
            **explain.reperes_jalons(resultat.plan)}


class GanttApplyRequest(DomainInput):
    instantane: dict
    operations: list[dict] = Field(max_length=simulation.MAX_OPERATIONS)
    request_id: str = Field(min_length=8, max_length=64, pattern=r"^[a-z0-9][a-z0-9_-]{7,63}$")
    expected_revision: int = Field(ge=0)
    expected_preview_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    engine_version: str = Field(min_length=1, max_length=32)
    jalons: dict[str, str] = Field(default_factory=dict)
    annulation_de: str | None = Field(default=None, max_length=36)


@router.post("/apply")
def apply_lot(project_id: str, payload: GanttApplyRequest, db: Session = Depends(get_db)):
    """Applique un lot simulé dans la transaction du planning, ou le refuse."""
    try:
        instantane = Instantane.depuis_dict(payload.instantane)
    except ContratInvalide as erreur:
        raise HTTPException(422, f"Instantané invalide : {erreur}") from None
    demande = Demande(payload.request_id, payload.expected_revision,
                      payload.expected_preview_sha256, payload.engine_version, instantane,
                      tuple(payload.operations), tuple(sorted(payload.jalons.items())), payload.annulation_de)
    try:
        resultat = gantt_apply.appliquer(db, project_id, demande, verifier_base=True)
        db.commit()
        return resultat
    except Exception:
        db.rollback()
        raise


@router.get("/undo")
def apercu_annulation(project_id: str, db: Session = Depends(get_db)):
    access.require_ecriture(project_id)
    revision = legacy.revision_courante(db, project_id)
    ligne = gantt_apply.annulation_disponible(db, project_id, revision)
    if ligne is None:
        raise HTTPException(404, "Aucune modification réversible pour cette révision.")
    return {"id": ligne.id, "revision": revision, "operations": ligne.value["contre_operations"]}


@router.get("/state")
def state(project_id: str, db: Session = Depends(get_db)):
    """Même état pour les anciens écrans et les éditions Gantt (C14)."""
    operateur = access.require_lecture(project_id)
    instantane = legacy.instantane_pour_operateur(db, project_id)
    plan = calculer(instantane)
    reversible = (access.peut("ecriture", project_id=project_id) and
                  gantt_apply.annulation_disponible(db, project_id, instantane.revision) is not None)
    return {"revision": instantane.revision, "engine_version": instantane.version_moteur,
            "annulation_disponible": reversible,
            "operateur": operateur.id,
            "instantane": instantane.vers_dict(),
            "projection": plan.vers_projection("kiara"),
            "chemin_critique": critical_path.analyser(plan).vers_dict(),
            **explain.reperes_jalons(plan),
            "diagnostics": [valeur.vers_dict() for valeur in plan.diagnostics]}


@router.get("/flags")
def flags(project_id: str):
    """Droits d'affichage ; une route d'écriture refuse toujours elle-même."""
    access.require_lecture(project_id)
    return access.drapeaux(project_id)
