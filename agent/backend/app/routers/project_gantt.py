"""Routes du moteur Gantt : simulation sans mutation (GAN-C12).

La route ne lit ni n'écrit la base : elle reçoit l'instantané du contrat, vérifie
la révision et les droits, applique les opérations en mémoire et rend le diff,
les diagnostics et un jeton d'aperçu signé. Aucun octet du projet n'est modifié,
ce qui rend la recette vérifiable : l'empreinte métier est la même avant et après
l'appel.

Le jeton `kga1` lie l'aperçu au projet, à l'opérateur, à la révision, au
condensat du résultat et à la version du moteur. Il expire après quinze minutes
et se vérifie avec `access.verifier_jeton_apercu`, que GAN-C13 utilisera pour
appliquer un lot.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import Field

from ..project_planning_schemas import GanttPreviewResponse
from ..schemas import DomainInput
from ..services.gantt import access, simulation
from ..services.gantt.domain import ContratInvalide, Instantane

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


@router.post("/simulate", response_model=GanttSimulationResponse)
def simulate(project_id: str, payload: GanttSimulationRequest):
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
    return {**resultat.vers_dict(), "preview_token": jeton, "taches_impactees": impactees}


@router.get("/flags")
def flags(project_id: str):
    """Droits d'affichage ; une route d'écriture refuse toujours elle-même."""
    access.require_lecture(project_id)
    return access.drapeaux(project_id)
