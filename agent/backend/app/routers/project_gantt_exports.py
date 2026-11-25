"""Route d'export `.gan` d'une révision (carte GAN-D14).

L'export part d'un instantané du contrat, comme la simulation de C12 : la révision
est déterminée par l'appelant, et la réponse porte le nom, la taille, l'empreinte
et la révision en en-têtes, pour qu'un téléchargement ne puisse pas être confondu
avec un autre.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Response
from pydantic import Field

from ..schemas import DomainInput
from ..services.gantt import access
from ..services.gantt.domain import ContratInvalide, Instantane
from ..services.gantt.gan.export_service import PROFIL, exporter

router = APIRouter(prefix="/api/v1/projects/{project_id}/gantt", tags=["project-gantt-export"])


class GanttExportRequest(DomainInput):
    instantane: dict
    expected_revision: int = Field(ge=0)
    profil: str = Field(default=PROFIL, pattern=r"^[0-9]+\.[0-9]+\.[0-9]+$")


@router.post("/exports/gan")
def exporter_gan(project_id: str, payload: GanttExportRequest) -> Response:
    """Exporter une révision déterminée en `.gan`, avec ses métadonnées."""
    access.require_exports(project_id)
    try:
        instantane = Instantane.depuis_dict(payload.instantane)
    except ContratInvalide as erreur:
        raise HTTPException(422, f"Instantané invalide : {erreur}") from None
    if payload.expected_revision != instantane.revision:
        raise HTTPException(409, "Révision du planning dépassée")
    try:
        export = exporter(instantane, profil=payload.profil)
    except ContratInvalide as erreur:
        raise HTTPException(422, str(erreur)) from None
    return Response(
        content=export.contenu,
        media_type=export.media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{export.nom}"',
            "X-Export-Empreinte": export.empreinte,
            "X-Export-Revision": str(export.revision),
            "X-Export-Taille": str(export.taille),
            "X-Export-Profil": export.profil,
            "X-Export-Avertissements": str(len(export.rapport)),
        },
    )
