"""Routes d'import complet `.gan` (carte GAN-D11).

Deux routes seulement : un aperçu qui ne mute rien et rend les opérations, puis
une application qui réutilise la transaction commune de C13. Le fichier est
borné avant lecture, le rapprochement reste explicite et aucun remplacement
d'ensemble n'est décidé sans `decision_requise`.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import Field
from sqlalchemy.orm import Session

from ..db import get_db
from ..schemas import DomainInput
from ..services.gantt import access, apply as gantt_apply, legacy, simulation
from ..services.gantt.apply import Demande
from ..services.gantt.domain import ContratInvalide, Instantane
from ..services.gantt.gan.import_service import (
    LIMITE_OCTETS,
    ImportRefuse,
    apercu_import,
    lire_contenu,
)
from ..services.gantt.gan.mapping import MappingInvalide, ObjetConnu
from ..services.gantt.gan.xml_input import DocumentRefuse

router = APIRouter(prefix="/api/v1/projects/{project_id}/gantt/imports", tags=["project-gantt-import"])


class ImportApplyRequest(DomainInput):
    instantane: dict
    operations: list[dict] = Field(max_length=simulation.MAX_OPERATIONS)
    request_id: str = Field(min_length=8, max_length=64, pattern=r"^[a-z0-9][a-z0-9_-]{7,63}$")
    expected_revision: int = Field(ge=0)
    expected_preview_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    engine_version: str = Field(min_length=1, max_length=32)
    mode: str = Field(default="fusion", pattern=r"^(nouveau|sous_planning|fusion|dates_seules)$")
    source_conservee: bool = Field(
        default=False,
        description="Champ historique. L’import Gantt n’archive pas le fichier original.",
        json_schema_extra={"deprecated": True},
    )


@router.post("/preview")
async def preview(
    project_id: str,
    fichier: UploadFile = File(...),
    mode: str = Form("fusion"),
    parent: str | None = Form(None),
    db: Session = Depends(get_db),
) -> dict:
    """Lire un .gan borné, le rapprocher et rendre les opérations proposées."""
    access.require_simulation(project_id)
    contenu = await fichier.read(LIMITE_OCTETS + 1)
    try:
        document = lire_contenu(contenu)
        etat = legacy.instantane_projet(db, project_id)
        if mode == "sous_planning" and not any(
            tache.cle == parent and (tache.type == "groupe" or
                any(enfant.parent == parent for enfant in etat.taches)) for tache in etat.taches
        ):
            raise HTTPException(422, "Sélectionnez le groupe qui recevra le sous-planning.")
        connues = [
            ObjetConnu(t.cle, t.cle, t.nom, "tache", project_id) for t in etat.taches
        ] + [
            ObjetConnu(r.cle, r.cle, r.nom, "ressource", project_id) for r in etat.ressources
        ]
        apercu = apercu_import(
            contenu, mode=mode, document=document, projet=project_id, connues=connues,
            existant=etat, parent=parent,
        )
    except ImportRefuse as refus:
        raise HTTPException(422, str(refus)) from None
    except DocumentRefuse as refus:
        raise HTTPException(422, str(refus)) from None
    except (ContratInvalide, MappingInvalide) as erreur:
        raise HTTPException(422, str(erreur)) from None
    return {**apercu.vers_dict(), "revision": etat.revision}


@router.post("/apply")
def apply_import(project_id: str, payload: ImportApplyRequest, db: Session = Depends(get_db)):
    """Appliquer l'import par la transaction commune, ou refuser."""
    access.require_ecriture(project_id)
    if payload.source_conservee:
        raise HTTPException(
            501,
            "Conservation du document source non branchée : aucune copie n'a été écrite",
        )
    try:
        instantane = Instantane.depuis_dict(payload.instantane)
    except ContratInvalide as erreur:
        raise HTTPException(422, f"Instantané invalide : {erreur}") from None
    demande = Demande(
        payload.request_id,
        payload.expected_revision,
        payload.expected_preview_sha256,
        payload.engine_version,
        instantane,
        tuple(payload.operations),
        (),
    )
    try:
        resultat = gantt_apply.appliquer(db, project_id, demande, verifier_base=True)
        db.commit()
        return resultat
    except Exception:
        db.rollback()
        raise
