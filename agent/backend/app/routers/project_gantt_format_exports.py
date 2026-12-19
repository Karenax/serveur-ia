"""Travaux d'export du planning (carte GAN-G09).

Les exporteurs de G01 à G08 sont branchés sur la file de `services/gantt/reports/jobs.py` :
chaque demande fixe la révision, reçoit un identifiant, et le fichier se télécharge
tant qu'il n'a pas expiré. Les messages d'échec portent un code stable, pour qu'un
traitement en lot puisse les classer sans lire le texte.

Comme l'export `.gan` de D14, la route part d'un instantané du contrat : elle ne
relit pas la base, donc un lot peut rejouer exactement la même révision.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import Field

from ..schemas import DomainInput
from ..services.gantt import access
from ..services.gantt.domain import ContratInvalide, Instantane
from ..services.gantt.reports import jobs

router = APIRouter(prefix="/api/v1/projects/{project_id}/gantt/reports",
                   tags=["project-gantt-reports"])


class TravailRequest(DomainInput):
    instantane: dict
    expected_revision: int = Field(ge=0)
    format: str = Field(pattern=r"^[a-z]+$")
    selection: dict | None = None
    cout_visible: bool = False
    options: dict | None = None
    differer: bool = False
    demandeur: str = ""


def _instantane(payload: TravailRequest) -> Instantane:
    try:
        instantane = Instantane.depuis_dict(payload.instantane)
    except ContratInvalide as erreur:
        raise HTTPException(422, f"Instantané invalide : {erreur}") from None
    if payload.expected_revision != instantane.revision:
        raise HTTPException(409, "Révision du planning dépassée")
    return instantane


@router.post("", status_code=201)
def mettre_en_file(project_id: str, payload: TravailRequest) -> dict:
    """Créer un travail d'export et l'exécuter, sauf demande de différer."""
    access.require_exports(project_id)
    instantane = _instantane(payload)
    try:
        travail = jobs.enfiler(
            instantane, payload.format, projet=project_id, demandeur=payload.demandeur,
            selection=payload.selection,
            cout_visible=payload.cout_visible and access.peut("couts", project_id=project_id),
            options=payload.options, differer=payload.differer)
    except ContratInvalide as erreur:
        raise HTTPException(422, str(erreur)) from None
    if travail.etat == "echec":
        raise HTTPException(422, f"{travail.code} : {travail.erreur}")
    return travail.vers_dict()


def _travail_visible(travail: jobs.Travail, project_id: str, *, couts_visibles: bool) -> bool:
    return travail.projet in ("", project_id) and (couts_visibles or not travail.cout_visible)


def _verifier_travail(project_id: str, travail_id: str) -> jobs.Travail:
    travail = jobs.suivre(travail_id)
    if not _travail_visible(travail, project_id, couts_visibles=access.peut("couts", project_id=project_id)):
        raise HTTPException(404, "Travail introuvable")
    return travail


@router.get("")
def lister_travaux(project_id: str, limite: int = Query(default=50, ge=1, le=200)) -> dict:
    """Travaux récents, du plus récent au plus ancien."""
    access.require_exports(project_id)
    couts_visibles = access.peut("couts", project_id=project_id)
    travaux = [travail.vers_dict() for travail in jobs.lister(limite=limite)
               if _travail_visible(travail, project_id, couts_visibles=couts_visibles)]
    return {"travaux": travaux, "duree_vie": jobs.DUREE_VIE,
            "formats": sorted(jobs.FORMATS)}


@router.get("/{travail_id}")
def suivre_travail(project_id: str, travail_id: str) -> dict:
    """Suivi d'un travail : état, messages, empreinte et fichier."""
    access.require_exports(project_id)
    try:
        _verifier_travail(project_id, travail_id)
        return jobs.journal(travail_id)
    except ContratInvalide as erreur:
        raise HTTPException(404, str(erreur)) from None


@router.post("/{travail_id}/annuler")
def annuler_travail(project_id: str, travail_id: str) -> dict:
    """Annuler un travail encore en attente."""
    access.require_exports(project_id)
    try:
        _verifier_travail(project_id, travail_id)
        return jobs.annuler(travail_id).vers_dict()
    except ContratInvalide as erreur:
        raise HTTPException(409, str(erreur)) from None


@router.post("/{travail_id}/reprendre")
def reprendre_travail(project_id: str, travail_id: str) -> dict:
    """Rejouer un travail échoué, annulé ou interrompu."""
    access.require_exports(project_id)
    try:
        _verifier_travail(project_id, travail_id)
        travail = jobs.reprendre(travail_id)
    except ContratInvalide as erreur:
        raise HTTPException(409, str(erreur)) from None
    if travail.etat == "echec":
        raise HTTPException(422, f"{travail.code} : {travail.erreur}")
    return travail.vers_dict()


@router.get("/{travail_id}/fichier")
def telecharger_travail(project_id: str, travail_id: str) -> Response:
    """Fichier d'un travail terminé, avec son empreinte en en-tête."""
    access.require_exports(project_id)
    try:
        travail = _verifier_travail(project_id, travail_id)
        contenu, nom, media_type = jobs.telecharger(travail_id)
    except ContratInvalide as erreur:
        raise HTTPException(409, str(erreur)) from None
    return Response(content=contenu, media_type=media_type, headers={
        "Content-Disposition": f'attachment; filename="{nom}"',
        "X-Travail-Revision": str(travail.revision),
        "X-Travail-Empreinte": travail.empreinte or "",
        "X-Travail-Taille": str(len(contenu)),
    })


@router.post("/purger")
def purger_travaux(project_id: str) -> dict:
    """Expirer les fichiers trop vieux et solder les travaux interrompus."""
    access.require_exports(project_id)
    expires = jobs.purger()
    return {"expires": list(expires), "duree_vie": jobs.DUREE_VIE,
            "travaux_max": jobs.TRAVAUX_MAX}
