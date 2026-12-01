"""Routes d'import d'échange (carte GAN-G12).

Les lecteurs CSV, classeur, MSPDI et iCalendar passent par le même contrat que le
`.gan` : un aperçu rend les opérations, la simulation de C12 les valide, et
l'application de C13 les écrit. Cette route ne mute rien : elle n'expose que
l'aperçu, pour qu'un import d'échange ne puisse pas contourner le jeton de
prévisualisation.
"""
from __future__ import annotations

from uuid import NAMESPACE_URL, uuid5

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from kiara_shared.agent_http import GANTT_IMPORT_BYTES

from ..db import get_db
from ..services.gantt import access, legacy
from ..services.gantt.domain import ContratInvalide
from ..services.gantt.exchange import format_imports

router = APIRouter(prefix="/api/v1/projects/{project_id}/gantt/imports/format",
                   tags=["project-gantt-format-import"])

#: Limite de lecture d'un fichier d'échange : la même borne que le `.gan`.
LIMITE_OCTETS = GANTT_IMPORT_BYTES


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
    db: Session = Depends(get_db),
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
    etat = legacy.instantane_projet(db, project_id)
    donnees = proposition.vers_dict()
    operations = donnees["operations"]
    cles = {operation["valeurs"]["cle"]: str(uuid5(
        NAMESPACE_URL,
        f"kiara:{project_id}:{format_}:{proposition.empreinte}:{operation['valeurs']['cle']}",
    )) for operation in operations}
    deja_importees = {tache.cle for tache in etat.taches}
    ajoutees = []
    for operation in operations:
        valeurs = operation["valeurs"]
        cle = cles[valeurs["cle"]]
        if cle in deja_importees:
            continue
        valeurs = {**valeurs, "cle": cle}
        if valeurs.get("parent"):
            parent = cles.get(format_imports.cle_source(format_, valeurs["parent"]))
            if parent is None:
                donnees["avertissements"].append(
                    f"Le groupe parent de « {valeurs['nom']} » est absent du fichier."
                )
                valeurs.pop("parent")
            else:
                valeurs["parent"] = parent
        ajoutees.append({**operation, "valeurs": valeurs})
    if len(ajoutees) < len(operations):
        donnees["rapport"].append("Les tâches déjà importées depuis ce fichier sont conservées.")
    return {**donnees, "operations": ajoutees, "nombre_operations": len(ajoutees)}
