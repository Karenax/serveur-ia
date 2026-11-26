"""Publication et lecture .gan dans le dossier WebDAV configuré pour Kiara."""
from __future__ import annotations

import base64
import os
import re
from urllib.parse import quote, unquote, urlsplit
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import Field
from sqlalchemy.orm import Session

from ..db import get_db
from ..schemas import DomainInput
from ..services.gantt import access, legacy
from ..services.gantt.domain import ContratInvalide
from ..services.gantt.exchange import remote_files
from ..services.gantt.gan.export_service import exporter
from ..services.gantt.scheduler import calculer

router = APIRouter(prefix="/api/v1/projects/{project_id}/gantt/remote", tags=["project-gantt-remote"])
NOM_GAN = re.compile(r"[^/\\\\\x00-\x1f\x7f]{1,180}\.gan$", re.I)
ETAG = re.compile(r'"[^"\r\n]+"')


def _connexion(project_id: str):
    access.require_partage(project_id)
    racine = os.environ.get("KIARA_GANTT_WEBDAV_URL", "").strip()
    url = urlsplit(racine)
    if (url.scheme != "https" or not url.hostname or url.username is not None
            or url.password is not None or url.query or url.fragment):
        raise HTTPException(503, "Le dossier WebDAV du planning doit être configuré sur le serveur.")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", project_id):
        raise HTTPException(404, "Projet introuvable")
    identifiant = os.environ.get("KIARA_GANTT_WEBDAV_USER", "")
    secret = os.environ.get("KIARA_GANTT_WEBDAV_PASSWORD", "")
    entetes = {}
    if identifiant:
        preuve = base64.b64encode(f"{identifiant}:{secret}".encode()).decode("ascii")
        entetes["Authorization"] = f"Basic {preuve}"
    dossier = f"{racine.rstrip('/')}/{project_id}/"
    return remote_files.TransportHttp(entetes), dossier


def _nom_fichier(nom: str) -> str:
    if not NOM_GAN.fullmatch(nom) or nom.startswith("."):
        raise HTTPException(422, "Choisissez un nom de fichier .gan valide.")
    return nom


def _erreur_distant(erreur: remote_files.RefusDistant) -> HTTPException:
    statut = {"conflit": 409, "absent": 404, "verrouille": 423, "session_expiree": 424,
              "dossier_absent": 424}.get(erreur.code, 502)
    return HTTPException(statut, {"code": erreur.code, "message": erreur.message})


@router.get("")
def lister(project_id: str, db: Session = Depends(get_db)):
    transport, dossier = _connexion(project_id)
    legacy.instantane_projet(db, project_id)
    cible = urlsplit(dossier)
    try:
        fichiers = remote_files.lister(transport, dossier)
    except remote_files.RefusDistant as erreur:
        raise _erreur_distant(erreur) from None
    noms = set()
    for fichier in fichiers:
        url = urlsplit(fichier.url)
        if ((url.scheme, url.netloc) != (cible.scheme, cible.netloc)
                or not url.path.startswith(cible.path) or url.query or url.fragment):
            continue
        nom = unquote(url.path[len(cible.path):])
        if NOM_GAN.fullmatch(nom) and not nom.startswith("."):
            noms.add(nom)
    return {"fichiers": [{"nom": nom, "url": nom, "etag": None} for nom in sorted(noms)]}


@router.get("/file")
def lire(project_id: str, nom: str = Query(max_length=184), db: Session = Depends(get_db)):
    transport, dossier = _connexion(project_id)
    legacy.instantane_projet(db, project_id)
    url = dossier + quote(_nom_fichier(nom), safe="")
    try:
        lecture = remote_files.lire(transport, url)
    except remote_files.RefusDistant as erreur:
        raise _erreur_distant(erreur) from None
    entetes = {"ETag": lecture.etag} if lecture.etag and ETAG.fullmatch(lecture.etag) else {}
    return Response(lecture.contenu, media_type="application/x-ganttproject", headers=entetes)


class Publication(DomainInput):
    nom: str | None = Field(default=None, max_length=184)
    etag: str | None = Field(default=None, max_length=512)
    copie: bool = False
    expected_revision: int = Field(ge=0)


@router.post("")
def publier(project_id: str, payload: Publication, db: Session = Depends(get_db)):
    transport, dossier = _connexion(project_id)
    etat = legacy.instantane_pour_operateur(db, project_id)
    if etat.revision != payload.expected_revision:
        raise HTTPException(409, "Le planning a changé. Rechargez-le avant de publier.")
    if payload.copie:
        nom = f"planning-{etat.revision}-{uuid4().hex[:10]}.gan"
    elif not payload.nom or not payload.etag or not ETAG.fullmatch(payload.etag):
        raise HTTPException(422, "Lisez le fichier distant pour vérifier sa version avant de le remplacer.")
    else:
        nom = _nom_fichier(payload.nom)
    try:
        fichier = exporter(calculer(etat).instantane)
        publication = remote_files.publier(
            transport, dossier + quote(nom, safe=""), fichier.contenu,
            etag_attendu=payload.etag if not payload.copie else None, nouveau=payload.copie,
        )
    except remote_files.RefusDistant as erreur:
        raise _erreur_distant(erreur) from None
    except ContratInvalide as erreur:
        raise HTTPException(422, str(erreur)) from None
    return {"nom": nom, "etag": publication.etag,
            "avertissements": [*fichier.rapport, *publication.avertissements]}
