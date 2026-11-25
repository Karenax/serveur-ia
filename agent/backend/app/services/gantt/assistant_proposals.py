"""Propositions applicables de l'assistant (GAN-H04).

Une simulation ne s'applique pas : elle devient une proposition, avec un reçu
opaque signé, lié au projet, à l'opérateur, à la conversation, à la révision et au
contenu simulé. Le reçu s'approuve, se refuse, expire, et ne peut pas être rejoué
pour doubler l'écriture.

Quatre règles :

* le reçu est signé : le modifier invalide la signature, et un autre opérateur ne
  peut pas l'utiliser ;
* l'approbation vérifie la révision courante : une proposition préparée sur une
  révision dépassée est refusée, jamais appliquée à l'aveugle ;
* l'application passe par un identifiant de requête stable, dérivé du reçu : le
  rejouer retrouve le résultat enregistré au lieu de réappliquer ;
* un reçu expiré le dit, avec l'heure, au lieu d'un refus muet.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
from dataclasses import dataclass, field

from .domain import ContratInvalide

DUREE_VIE = 900
OPERATEUR_LONGUEUR = 120
CONVERSATION_LONGUEUR = 120


class RefusProposition(Exception):
    """Refus nommé d'une proposition : l'écran s'appuie sur `code`."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _cle() -> bytes:
    secret = os.environ.get("KIARA_PROPOSITION_KEY") or os.environ.get("AGENT_LOCAL_TOKEN") or ""
    return hashlib.sha256(("proposition:" + secret).encode("utf-8")).digest()


def _signature(charge: str) -> str:
    return hmac.new(_cle(), charge.encode("utf-8"), hashlib.sha256).hexdigest()


def _b64(blob: bytes) -> str:
    import base64

    return base64.urlsafe_b64encode(blob).decode("ascii").rstrip("=")


def _deblob64(texte: str) -> bytes:
    import base64

    return base64.urlsafe_b64decode(texte + "=" * (-len(texte) % 4))


@dataclass(frozen=True)
class Proposition:
    recu: str
    projet: str
    operateur: str
    conversation: str
    revision: int
    condensat: str
    operations: tuple[dict, ...]
    intention: str
    expire_le: int
    empreinte: str
    issues: dict = field(default_factory=dict)

    def vers_dict(self) -> dict:
        return {"recu": self.recu, "projet": self.projet, "operateur": self.operateur,
                "conversation": self.conversation, "revision": self.revision,
                "condensat": self.condensat, "operations": [dict(v) for v in self.operations],
                "intention": self.intention, "expire_le": self.expire_le,
                "empreinte": self.empreinte, "issues": dict(self.issues),
                "nombre_operations": len(self.operations)}

    def identifiant_requete(self) -> str:
        """Identifiant stable : rejouer la même proposition ne double pas l'écriture."""
        return "prop-" + hashlib.sha256(self.empreinte.encode("utf-8")).hexdigest()[:24]


def _charge(projet: str, operateur: str, conversation: str, revision: int, condensat: str,
            operations, intention: str, expire_le: int, issues: dict) -> str:
    return json.dumps({"projet": projet, "operateur": operateur, "conversation": conversation,
                       "revision": revision, "condensat": condensat,
                       "operations": list(operations), "intention": intention,
                       "expire_le": expire_le, "issues": dict(issues)},
                      sort_keys=True, ensure_ascii=True)


def creer(*, projet: str, operateur: str, conversation: str, revision: int, condensat: str,
          operations, intention: str, issues: dict | None = None,
          maintenant: float | None = None, duree_vie: int = DUREE_VIE) -> Proposition:
    """Reçu opaque d'une proposition, prêt à être approuvé ou refusé."""
    if not projet or not operateur:
        raise ContratInvalide("proposition : projet et opérateur attendus")
    if len(operateur) > OPERATEUR_LONGUEUR or len(conversation) > CONVERSATION_LONGUEUR:
        raise ContratInvalide("proposition : opérateur ou conversation trop long")
    operations = tuple(dict(operation) for operation in operations or ())
    if not operations:
        raise ContratInvalide("proposition : aucune opération à proposer")
    if not condensat:
        raise ContratInvalide("proposition : condensat de simulation attendu")
    instant = int(maintenant if maintenant is not None else time.time())
    expire_le = instant + int(duree_vie)
    charge = _charge(projet, operateur, conversation, int(revision), condensat, operations,
                     intention, expire_le, issues or {})
    empreinte = hashlib.sha256(charge.encode("utf-8")).hexdigest()
    recu = _b64(json.dumps({"charge": charge, "signature": _signature(charge)},
                           ensure_ascii=True).encode("utf-8"))
    return Proposition(recu=recu, projet=projet, operateur=operateur,
                       conversation=conversation, revision=int(revision), condensat=condensat,
                       operations=operations, intention=intention, expire_le=expire_le,
                       empreinte=empreinte, issues=dict(issues or {}))


def relire(recu: str, *, projet: str, operateur: str, conversation: str | None = None,
           maintenant: float | None = None) -> Proposition:
    """Vérifie signature, projet, opérateur et échéance ; la révision est jugée à part.

    Un reçu déjà appliqué se rejoue : le refuser sur la révision empêcherait de
    retrouver le résultat enregistré, alors que rien n'est réappliqué.
    """
    try:
        contenu = json.loads(_deblob64(recu).decode("utf-8"))
        charge = contenu["charge"]
        signature = contenu["signature"]
    except (KeyError, ValueError, TypeError) as erreur:
        raise RefusProposition("recu_illisible", "le reçu de proposition est illisible") from erreur
    if not hmac.compare_digest(signature, _signature(charge)):
        raise RefusProposition("recu_falsifie",
                               "la signature du reçu ne correspond pas : proposition refusée")
    donnees = json.loads(charge)
    if donnees["projet"] != projet:
        raise RefusProposition("hors_projet", "cette proposition concerne un autre projet")
    if donnees["operateur"] != operateur:
        raise RefusProposition("autre_operateur",
                               "cette proposition a été préparée par un autre opérateur")
    if conversation is not None and donnees["conversation"] != conversation:
        raise RefusProposition("autre_conversation",
                               "cette proposition appartient à une autre conversation")
    instant = int(maintenant if maintenant is not None else time.time())
    if instant > donnees["expire_le"]:
        raise RefusProposition("expiree", "cette proposition a expiré : redemandez un aperçu")
    operations = tuple(dict(operation) for operation in donnees["operations"])
    return Proposition(recu=recu, projet=donnees["projet"], operateur=donnees["operateur"],
                       conversation=donnees["conversation"], revision=int(donnees["revision"]),
                       condensat=donnees["condensat"], operations=operations,
                       intention=donnees["intention"], expire_le=int(donnees["expire_le"]),
                       empreinte=hashlib.sha256(charge.encode("utf-8")).hexdigest(),
                       issues=dict(donnees.get("issues") or {}))


def verifier(recu: str, *, projet: str, operateur: str, revision_courante: int,
             conversation: str | None = None, maintenant: float | None = None) -> Proposition:
    """Relit un reçu et refuse ce qui ne correspond plus au contexte."""
    proposition = relire(recu, projet=projet, operateur=operateur,
                         conversation=conversation, maintenant=maintenant)
    if proposition.revision != int(revision_courante):
        raise RefusProposition("revision_perimee",
                               "le planning a changé depuis l'aperçu : redemandez un aperçu")
    return proposition


@dataclass
class Journal:
    """Journal d'idempotence minimal : un identifiant, un résultat, une fois."""

    resultats: dict = field(default_factory=dict)

    def deja(self, identifiant: str):
        return self.resultats.get(identifiant)

    def enregistrer(self, identifiant: str, resultat: dict) -> dict:
        self.resultats.setdefault(identifiant, dict(resultat))
        return self.resultats[identifiant]

    def taille(self) -> int:
        return len(self.resultats)


def approuver(proposition: Proposition, *, journal: Journal, revision_courante: int,
              appliquer=None) -> dict:
    """Approuve une proposition ; rejouer la même retrouve le résultat."""
    identifiant = proposition.identifiant_requete()
    deja = journal.deja(identifiant)
    if deja is not None:
        return {**deja, "rejoue": True}
    if int(revision_courante) != proposition.revision:
        raise RefusProposition("revision_perimee",
                               "le planning a changé depuis l'aperçu : proposition refusée")
    resultat = {"etat": "approuvee", "identifiant": identifiant, "projet": proposition.projet,
                "revision": proposition.revision, "empreinte": proposition.empreinte,
                "operations": [dict(operation) for operation in proposition.operations]}
    if appliquer is not None:
        resultat["application"] = appliquer(resultat["operations"])
    journal.enregistrer(identifiant, resultat)
    return {**resultat, "rejoue": False}


def refuser(proposition: Proposition, *, motif: str = "") -> dict:
    """Refus explicite : rien n'est appliqué, et le refus est traçable."""
    return {"etat": "refusee", "identifiant": proposition.identifiant_requete(),
            "projet": proposition.projet, "revision": proposition.revision,
            "empreinte": proposition.empreinte, "motif": motif or "refus de l'opérateur"}
