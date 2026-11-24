"""Habilitations du planning Gantt (GAN-B07).

Les droits viennent du service Projets : un opérateur porte un rôle
(owner, editor, reader) et, s'il est borné, une portée de projets. Ce module
en dérive six facultés, refuse ce qui n'est pas permis et lie les aperçus et
les références d'objets au projet et à l'opérateur qui les a produits.

Aucune faculté n'est lue dans une commande : un appelant ne peut pas déclarer
ses privilèges. Une application d'aperçu exige la faculté d'écriture *au moment
de l'application*, pas seulement au moment de la simulation ; un jeton émis
avant un changement de rôle ne redonne donc jamais ce droit.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from dataclasses import dataclass

from fastapi import HTTPException

from ..project_operator import Operator, current_operator

FACULTES = ("lecture", "simulation", "ecriture", "couts", "exports", "partage")

#: Droits hérités du service Projets, sans exception propre au Gantt.
FACULTES_PAR_ROLE = {
    "reader": frozenset({"lecture", "simulation", "exports"}),
    "editor": frozenset({"lecture", "simulation", "ecriture", "exports"}),
    "owner": frozenset({"lecture", "simulation", "ecriture", "couts", "exports", "partage"}),
}

MOTIFS = {
    "ecriture": "Consultation seule : le planning ne peut pas être modifié",
    "couts": "Les champs financiers sont réservés au propriétaire du projet",
    "partage": "Le partage est réservé au propriétaire du projet",
}

GENRES_REFERENCE = (
    "tache", "lien", "ressource", "affectation", "calendrier", "jalon", "baseline", "import", "apercu",
)

#: Champs financiers. budget_hours, charge en heures, reste opérationnel.
CHAMPS_FINANCIERS = frozenset({
    "budget", "budget_financier", "cout", "couts", "cout_fixe", "cout_horaire", "cout_unitaire",
    "devise", "montant", "montants", "prix", "taux_horaire", "tarif",
})


def facultes(operator: Operator | None = None) -> frozenset[str]:
    operator = operator or current_operator()
    return FACULTES_PAR_ROLE[operator.role]


def peut(faculte: str, operator: Operator | None = None, *, project_id: str | None = None) -> bool:
    if faculte not in FACULTES:
        raise ValueError("Faculté inconnue")
    operator = operator or current_operator()
    if project_id is not None and operator.project_ids is not None and project_id not in operator.project_ids:
        return False
    return faculte in facultes(operator)


def require_faculte(project_id: str, faculte: str, *, operator: Operator | None = None) -> Operator:
    """Vérifie la portée puis le rôle, dans cet ordre : hors portée, rien n'existe."""
    if faculte not in FACULTES:
        raise ValueError("Faculté inconnue")
    operator = operator or current_operator()
    if operator.project_ids is not None and project_id not in operator.project_ids:
        raise HTTPException(404, "Projet introuvable")
    if faculte not in facultes(operator):
        raise HTTPException(403, MOTIFS.get(faculte, "Droit insuffisant sur ce projet"))
    return operator


def require_lecture(project_id: str, *, operator: Operator | None = None) -> Operator:
    return require_faculte(project_id, "lecture", operator=operator)


def require_simulation(project_id: str, *, operator: Operator | None = None) -> Operator:
    return require_faculte(project_id, "simulation", operator=operator)


def require_ecriture(project_id: str, *, operator: Operator | None = None) -> Operator:
    return require_faculte(project_id, "ecriture", operator=operator)


def require_couts(project_id: str, *, operator: Operator | None = None) -> Operator:
    return require_faculte(project_id, "couts", operator=operator)


def require_exports(project_id: str, *, operator: Operator | None = None) -> Operator:
    return require_faculte(project_id, "exports", operator=operator)


def require_partage(project_id: str, *, operator: Operator | None = None) -> Operator:
    return require_faculte(project_id, "partage", operator=operator)


def drapeaux(project_id: str, *, operator: Operator | None = None) -> dict[str, bool]:
    """Indicateurs d'affichage ; une route doit toujours refuser elle-même."""
    operator = operator or current_operator()
    return {
        "can_read": peut("lecture", operator, project_id=project_id),
        "can_simulate": peut("simulation", operator, project_id=project_id),
        "can_edit": peut("ecriture", operator, project_id=project_id),
        "can_view_costs": peut("couts", operator, project_id=project_id),
        "can_export": peut("exports", operator, project_id=project_id),
        "can_share": peut("partage", operator, project_id=project_id),
    }


# --- Aperçus liés au projet et à l'opérateur --------------------------------

JETON_VERSION = "kga1"
DUREE_JETON_SECONDES = 900
_SECRET_ENV = "AGENT_GANTT_PREVIEW_SECRET"
_secret_ephemere = secrets.token_bytes(32)


def _secret() -> bytes:
    configured = os.environ.get(_SECRET_ENV)
    if configured:
        if len(configured) < 32:
            raise ValueError("AGENT_GANTT_PREVIEW_SECRET doit faire au moins 32 caractères")
        return configured.encode("utf-8")
    return _secret_ephemere


def _b64(blob: bytes) -> str:
    return base64.urlsafe_b64encode(blob).decode("ascii").rstrip("=")


def _deblob64(texte: str) -> bytes:
    return base64.urlsafe_b64decode(texte + "=" * (-len(texte) % 4))


def _signature(corps: str) -> str:
    return _b64(hmac.new(_secret(), (JETON_VERSION + "." + corps).encode("ascii"), hashlib.sha256).digest())


@dataclass(frozen=True)
class JetonApercu:
    projet: str
    operateur: str
    revision: int
    condensat: str
    moteur: str
    expire: int


def emettre_jeton_apercu(project_id: str, *, revision: int, condensat: str, engine_version: str,
                         ttl: int = DUREE_JETON_SECONDES, operator: Operator | None = None,
                         maintenant: float | None = None) -> str:
    """Émet un jeton opaque pour un aperçu déjà calculé et déjà autorisé."""
    operator = require_simulation(project_id, operator=operator)
    if not isinstance(revision, int) or isinstance(revision, bool) or revision < 0:
        raise ValueError("Révision d'aperçu invalide")
    if not isinstance(condensat, str) or len(condensat) != 64 or any(c not in "0123456789abcdef" for c in condensat):
        raise ValueError("Condensat d'aperçu invalide")
    if not isinstance(engine_version, str) or not 1 <= len(engine_version) <= 32:
        raise ValueError("Version de moteur invalide")
    if not isinstance(ttl, int) or ttl <= 0 or ttl > 86400:
        raise ValueError("Durée de jeton invalide")
    instant = time.time() if maintenant is None else maintenant
    charge = {"v": JETON_VERSION, "projet": project_id, "operateur": operator.id, "revision": revision,
              "condensat": condensat, "moteur": engine_version, "expire": int(instant) + ttl}
    corps = _b64(json.dumps(charge, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8"))
    return corps + "." + _signature(corps)


def lire_jeton_apercu(jeton: str) -> JetonApercu:
    """Décode et authentifie un jeton ; toute anomalie rend le même refus."""
    if not isinstance(jeton, str) or jeton.count(".") != 1 or len(jeton) > 1024:
        raise HTTPException(403, "Jeton d'aperçu invalide")
    corps, signature = jeton.split(".")
    if not hmac.compare_digest(_signature(corps), signature):
        raise HTTPException(403, "Jeton d'aperçu invalide")
    try:
        charge = json.loads(_deblob64(corps).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise HTTPException(403, "Jeton d'aperçu invalide") from exc
    if not isinstance(charge, dict) or charge.get("v") != JETON_VERSION:
        raise HTTPException(403, "Jeton d'aperçu invalide")
    try:
        lu = JetonApercu(projet=charge["projet"], operateur=charge["operateur"],
                         revision=charge["revision"], condensat=charge["condensat"],
                         moteur=charge["moteur"], expire=charge["expire"])
    except (KeyError, TypeError) as exc:
        raise HTTPException(403, "Jeton d'aperçu invalide") from exc
    if not isinstance(lu.projet, str) or not isinstance(lu.operateur, str) or not isinstance(lu.moteur, str):
        raise HTTPException(403, "Jeton d'aperçu invalide")
    if not isinstance(lu.revision, int) or isinstance(lu.revision, bool) or lu.revision < 0:
        raise HTTPException(403, "Jeton d'aperçu invalide")
    if not isinstance(lu.condensat, str) or len(lu.condensat) != 64:
        raise HTTPException(403, "Jeton d'aperçu invalide")
    if not isinstance(lu.expire, int) or isinstance(lu.expire, bool):
        raise HTTPException(403, "Jeton d'aperçu invalide")
    return lu


def verifier_jeton_apercu(jeton: str, *, project_id: str, revision: int | None = None,
                          condensat: str | None = None, moteur: str | None = None,
                          operator: Operator | None = None, maintenant: float | None = None) -> JetonApercu:
    """Refuse un jeton d'un autre projet, d'un autre opérateur, périmé ou dépassé."""
    lu = lire_jeton_apercu(jeton)
    operator = require_simulation(project_id, operator=operator)
    if lu.projet != project_id:
        raise HTTPException(403, "Jeton d'aperçu rattaché à un autre projet")
    if lu.operateur != operator.id:
        raise HTTPException(403, "Jeton d'aperçu émis pour un autre opérateur")
    instant = time.time() if maintenant is None else maintenant
    if lu.expire < instant:
        raise HTTPException(410, "Aperçu expiré, relancez la simulation")
    if revision is not None and lu.revision != revision:
        raise HTTPException(409, "Le planning a changé depuis l'aperçu")
    if condensat is not None and not hmac.compare_digest(lu.condensat, condensat):
        raise HTTPException(409, "Aperçu différent de celui qui a été validé")
    if moteur is not None and lu.moteur != moteur:
        raise HTTPException(409, "Version du moteur différente de celle de l'aperçu")
    return lu


def verifier_application(commande, *, project_id: str, revision_courante: int,
                         moteur_courant: str | None = None,
                         operator: Operator | None = None) -> Operator:
    """Contrôle l'écriture, la révision puis la cohérence de l'aperçu appliqué."""
    operator = require_ecriture(project_id, operator=operator)
    if commande.expected_revision != revision_courante:
        raise HTTPException(409, "Révision du planning dépassée")
    condensat = getattr(commande, "expected_preview_sha256", None)
    if condensat is None:
        raise HTTPException(422, "Aperçu obligatoire pour cette commande")
    moteur = getattr(commande, "engine_version", None)
    if moteur_courant is not None and moteur != moteur_courant:
        raise HTTPException(409, "Version du moteur différente de celle de l'aperçu")
    return operator


# --- Références d'objets liées au projet ------------------------------------


@dataclass(frozen=True)
class Reference:
    projet: str
    genre: str
    identifiant: str

    def describe(self) -> dict:
        return {"project_id": self.projet, "kind": self.genre, "id": self.identifiant}


def reference(project_id: str, *, genre: str, identifiant: str) -> Reference:
    """Construit une référence rattachée au projet ; elle ne circule jamais nue."""
    if genre not in GENRES_REFERENCE:
        raise ValueError("Genre de référence inconnu")
    if not isinstance(identifiant, str) or not identifiant or len(identifiant) > 64:
        raise ValueError("Identifiant de référence invalide")
    return Reference(project_id, genre, identifiant)


def verifier_reference(ref: Reference, *, project_id: str, genre: str | None = None,
                       operator: Operator | None = None) -> Reference:
    """Une référence d'un autre projet ou d'un autre genre est introuvable ici."""
    require_lecture(project_id, operator=operator)
    if not isinstance(ref, Reference) or ref.projet != project_id:
        raise HTTPException(404, "Référence introuvable dans ce projet")
    if genre is not None and ref.genre != genre:
        raise HTTPException(404, "Référence introuvable dans ce projet")
    return ref


# --- Champs financiers ------------------------------------------------------


def _sans_couts(valeur):
    if isinstance(valeur, dict):
        return {cle: _sans_couts(contenu) for cle, contenu in valeur.items() if cle not in CHAMPS_FINANCIERS}
    if isinstance(valeur, (list, tuple)):
        return [_sans_couts(contenu) for contenu in valeur]
    return valeur


def masquer_couts(objet):
    """Retire tout champ financier d'une projection, sans inventer de zéro."""
    return _sans_couts(objet)


def filtrer_couts(objet, *, project_id: str, operator: Operator | None = None):
    """Ne laisse les montants qu'à qui détient la faculté des coûts."""
    operator = require_lecture(project_id, operator=operator)
    if "couts" in facultes(operator):
        return objet
    return masquer_couts(objet)
