"""Routes d'import d'échange (carte GAN-G12).

Les lecteurs CSV, classeur, MSPDI et iCalendar passent par le même contrat que le
`.gan` : un aperçu rend les opérations, la simulation de C12 les valide, et
l'application de C13 les écrit. Cette route ne mute rien : elle n'expose que
l'aperçu, pour qu'un import d'échange ne puisse pas contourner le jeton de
prévisualisation.
"""
from __future__ import annotations

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from ..services.gantt import access
from ..services.gantt.domain import ContratInvalide
from ..services.gantt.exchange import format_imports

router = APIRouter(prefix="/api/v1/projects/{project_id}/gantt/imports/format",
                   tags=["project-gantt-format-import"])

#: Limite de lecture d'un fichier d'échange : la même borne que le `.gan`.
LIMITE_OCTETS = 8 * 1024 * 1024


def formats_acceptes() -> list[str]:
    """Formats que l'aperçu sait lire, dans l'ordre où l'écran les propose."""
    return list(format_imports.FORMATS)


@router.get("/formats")
def lister_formats(project_id: str) -> dict:
    """Formats acceptés par l'aperçu, avec ce que chacun ne porte pas."""
    access.require_simulation(project_id)
    return {"formats": formats_acceptes(),
            "lecture_seule": ["ical"],
            "motifs": {"ical": "le contrat n'accepte pas encore d'opération de calendrier"}}


@router.post("/preview")
async def apercu_format(
    project_id: str,
    fichier: UploadFile = File(...),
    format_: str = Form(..., alias="format"),
) -> dict:
    """Lire un fichier d'échange borné et rendre les opérations proposées."""
    access.require_simulation(project_id)
    contenu = await fichier.read(LIMITE_OCTETS + 1)
    if len(contenu) > LIMITE_OCTETS:
        raise HTTPException(422, f"Fichier trop gros : {LIMITE_OCTETS} octets au plus")
    try:
        proposition = format_imports.proposer(contenu, format_)
    except ContratInvalide as erreur:
        raise HTTPException(422, str(erreur)) from None
    return proposition.vers_dict()
