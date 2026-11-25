"""Routes de l'assistant pour le planning (GAN-H02 à H04).

Les services `assistant_read`, `assistant_simulation` et `assistant_proposals`
savaient lire, simuler et signer une proposition ; rien ne les exposait à un
assistant réel. Ces six routes sont la seule porte : elles prennent le planning
courant en base, jamais un instantané fourni par l'appelant, pour qu'un outil ne
puisse pas lire un projet avec les données d'un autre.

Trois règles :

* les droits sont ceux du Gantt : lecture pour lire et chercher, simulation pour
  simuler et proposer, écriture pour approuver — un refus est un 403 nommé ;
* le condensat d'une proposition est recalculé ici par le moteur, jamais repris du
  client, et l'approbation rejoue la transaction commune de GAN-C13 ;
* un reçu expiré, falsifié, d'un autre opérateur ou d'une révision dépassée est
  refusé avant tout effet, avec son motif.
"""
from __future__ import annotations

import threading

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy.orm import Session

from ..db import get_db
from ..schemas import DomainInput
from ..services.gantt import assistant_proposals, assistant_read, assistant_simulation
from ..services.gantt import access, apply as gantt_apply, legacy, simulation
from ..services.gantt.apply import Demande
from ..services.gantt.assistant_proposals import RefusProposition
from ..services.gantt.domain import ContratInvalide

router = APIRouter(prefix="/api/v1/projects/{project_id}/gantt/assistant",
                   tags=["project-gantt-assistant"])

#: Journal d'idempotence du processus. La garantie durable reste la ligne
#: `gantt_applied` écrite par la transaction, qui porte l'identifiant de requête.
_JOURNAL = assistant_proposals.Journal()
_JOURNAL_LOCK = threading.Lock()
JOURNAL_MAX = 500


class LectureRequest(DomainInput):
    sections: list[str] = Field(default_factory=lambda: ["taches"], max_length=len(assistant_read.SECTIONS))
    page: int = Field(default=1, ge=1, le=1000)
    filtre: dict | None = None
    avec_couts: bool = False


class RechercheRequest(DomainInput):
    terme: str = Field(default="", max_length=assistant_read.TERME_MAX)
    cle: str | None = Field(default=None, max_length=200)


class SimulationRequest(DomainInput):
    operations: list[dict] = Field(min_length=1, max_length=simulation.MAX_OPERATIONS)
    libelle: str = Field(default="scénario", max_length=120)
    variantes: list[str] = Field(default_factory=list, max_length=assistant_simulation.VARIANTES_MAX)


class PropositionRequest(DomainInput):
    operations: list[dict] = Field(min_length=1, max_length=simulation.MAX_OPERATIONS)
    intention: str = Field(min_length=1, max_length=2000)
    conversation: str = Field(default="", max_length=assistant_proposals.CONVERSATION_LONGUEUR)


class RecuRequest(DomainInput):
    recu: str = Field(min_length=1, max_length=20000)
    conversation: str = Field(default="", max_length=assistant_proposals.CONVERSATION_LONGUEUR)


class RefusRequest(RecuRequest):
    motif: str = Field(default="", max_length=500)


def _instantane(db: Session, project_id: str):
    return legacy.instantane_projet(db, project_id)


def _refus_proposition(erreur: RefusProposition) -> HTTPException:
    code = {"recu_illisible": 422, "recu_falsifie": 422, "hors_projet": 403,
            "autre_operateur": 403, "autre_conversation": 409, "expiree": 410,
            "revision_perimee": 409}.get(erreur.code, 409)
    return HTTPException(code, str(erreur))


@router.post("/read")
def lire(project_id: str, payload: LectureRequest, db: Session = Depends(get_db)) -> dict:
    """Vue bornée du planning courant, sections choisies et page de cinquante lignes."""
    operateur = access.require_lecture(project_id)
    try:
        reponse = assistant_read.lire(
            _instantane(db, project_id), projet=project_id, sections=tuple(payload.sections),
            page=payload.page, avec_couts=payload.avec_couts,
            couts_autorises=access.peut("couts", operateur, project_id=project_id),
            filtre=payload.filtre)
    except ContratInvalide as erreur:
        raise HTTPException(422, str(erreur)) from None
    return reponse.vers_dict()


@router.post("/search")
def chercher(project_id: str, payload: RechercheRequest, db: Session = Depends(get_db)) -> dict:
    """Retrouve une tâche par clé ou par terme ; l'ambiguïté est dite, pas tranchée."""
    access.require_lecture(project_id)
    try:
        reponse = assistant_read.chercher(_instantane(db, project_id), projet=project_id,
                                          terme=payload.terme, cle=payload.cle)
    except ContratInvalide as erreur:
        raise HTTPException(422, str(erreur)) from None
    return reponse.vers_dict()


@router.post("/simulate")
def simuler(project_id: str, payload: SimulationRequest, db: Session = Depends(get_db)) -> dict:
    """Calcule des variantes sur une copie : la révision du planning ne bouge pas."""
    access.require_simulation(project_id)
    try:
        scenario = assistant_simulation.simuler_variantes(
            _instantane(db, project_id), projet=project_id, operations=payload.operations,
            variantes=tuple(payload.variantes), libelle=payload.libelle)
    except ContratInvalide as erreur:
        raise HTTPException(422, str(erreur)) from None
    return scenario.vers_dict()


@router.post("/propose")
def proposer(project_id: str, payload: PropositionRequest, db: Session = Depends(get_db)) -> dict:
    """Prépare un reçu signé, lié au projet, à l'opérateur, à la conversation et au condensat."""
    operateur = access.require_simulation(project_id)
    instantane = _instantane(db, project_id)
    try:
        resultat = simulation.simuler(instantane, payload.operations)
        proposition = assistant_proposals.creer(
            projet=project_id, operateur=operateur.id, conversation=payload.conversation,
            revision=instantane.revision, condensat=resultat.condensat,
            operations=payload.operations, intention=payload.intention)
        lignes = assistant_simulation.revue(
            instantane, projet=project_id, operations=payload.operations,
            intention=payload.intention)
    except ContratInvalide as erreur:
        raise HTTPException(422, str(erreur)) from None
    return {**proposition.vers_dict(), "revue": lignes}


@router.post("/revue")
def revoir(project_id: str, payload: RecuRequest, db: Session = Depends(get_db)) -> dict:
    """Relit un reçu et rend les lignes et dates affectées, pour un écran ou un lien."""
    operateur = access.require_lecture(project_id)
    instantane = _instantane(db, project_id)
    try:
        proposition = assistant_proposals.relire(
            payload.recu, projet=project_id, operateur=operateur.id,
            conversation=payload.conversation or None)
    except RefusProposition as erreur:
        raise _refus_proposition(erreur) from None
    try:
        lignes = assistant_simulation.revue(
            instantane, projet=project_id, operations=proposition.operations,
            intention=proposition.intention)
    except ContratInvalide as erreur:
        raise HTTPException(422, str(erreur)) from None
    return {**lignes, "recu": proposition.recu, "empreinte": proposition.empreinte,
            "expire_le": proposition.expire_le, "operateur": proposition.operateur,
            "conversation": proposition.conversation,
            "perimee": proposition.revision != instantane.revision}


@router.post("/approve")
def approuver(project_id: str, payload: RecuRequest, db: Session = Depends(get_db)) -> dict:
    """Vérifie le reçu, puis applique les opérations par la transaction du planning."""
    operateur = access.require_ecriture(project_id)
    instantane = _instantane(db, project_id)
    try:
        proposition = assistant_proposals.relire(
            payload.recu, projet=project_id, operateur=operateur.id,
            conversation=payload.conversation)
    except RefusProposition as erreur:
        raise _refus_proposition(erreur) from None
    if proposition.revision != instantane.revision:
        deja = gantt_apply.deja_appliquee(db, project_id, proposition.identifiant_requete())
        if deja is not None:
            return deja
        raise HTTPException(409, "le planning a changé depuis l'aperçu : redemandez un aperçu")
    try:
        resultat = simulation.simuler(instantane, list(proposition.operations))
    except ContratInvalide as erreur:
        raise HTTPException(422, str(erreur)) from None
    demande = Demande(proposition.identifiant_requete(), proposition.revision,
                      resultat.condensat, resultat.version_moteur, instantane,
                      tuple(proposition.operations))
    try:
        with _JOURNAL_LOCK:
            issue = assistant_proposals.approuver(
                proposition, journal=_JOURNAL, revision_courante=instantane.revision,
                appliquer=lambda operations: gantt_apply.appliquer(db, project_id, demande))
            if _JOURNAL.taille() > JOURNAL_MAX:
                _JOURNAL.resultats.clear()
        db.commit()
    except Exception:
        db.rollback()
        raise
    return issue


@router.post("/refuse")
def refuser(project_id: str, payload: RefusRequest, db: Session = Depends(get_db)) -> dict:
    """Refuse une proposition : rien n'est appliqué, le refus porte son motif."""
    operateur = access.require_simulation(project_id)
    instantane = _instantane(db, project_id)
    try:
        proposition = assistant_proposals.verifier(
            payload.recu, projet=project_id, operateur=operateur.id,
            revision_courante=instantane.revision, conversation=payload.conversation)
    except RefusProposition as erreur:
        raise _refus_proposition(erreur) from None
    return assistant_proposals.refuser(proposition, motif=payload.motif)
