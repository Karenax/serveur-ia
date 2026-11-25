"""Import complet d'un .gan : aperçu, opérations et application (carte GAN-D11).

Le service transforme un fichier `.gan` téléversé en aperçu sélectionnable, puis
en opérations du moteur (`tache_creer`, `tache_modifier`) que la transaction
commune de C13 applique. Il n'écrit jamais la base lui-même : l'aperçu ne mute
rien, et l'application passe par `apply.appliquer`.

Bornes : la taille du fichier est contrôlée avant lecture, le nombre
d'opérations aussi. Les décisions de rapprochement restent explicites — un
remplacement d'ensemble est proposé avec `decision_requise`, jamais décidé ici.
"""
from __future__ import annotations

import hashlib
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping

from .mapping import Proposition, proposer
from .profiles import LIMITE_OCTETS
from .reader import DocumentImporte, lire_document_importe

#: Nombre maximal d'opérations produites par un import.
MAX_OPERATIONS = 200

#: Mode par défaut, le plus prudent.
MODE_DEFAUT = "fusion"


class ImportRefuse(ValueError):
    """Import refusé avant toute écriture."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


@dataclass(frozen=True)
class Apercu:
    """Aperçu d'import : empreinte, rapprochement, opérations, constats, rapport."""

    empreinte: str
    taille: int
    mode: str
    proposition: Proposition
    operations: tuple[dict, ...]
    constats: tuple[dict, ...]
    cardinalites: Mapping[str, int]
    decision_requise: bool
    rapport: tuple[str, ...]

    def vers_dict(self) -> dict[str, Any]:
        return {
            "empreinte": self.empreinte,
            "taille": self.taille,
            "mode": self.mode,
            "proposition": self.proposition.vers_dict(),
            "operations": [dict(operation) for operation in self.operations],
            "constats": [dict(constat) for constat in self.constats],
            "cardinalites": dict(self.cardinalites),
            "decision_requise": self.decision_requise,
            "rapport": list(self.rapport),
        }


def lire_contenu(contenu: bytes) -> DocumentImporte:
    """Lire un `.gan` reçu en mémoire, par un fichier temporaire borné puis effacé."""
    if not contenu:
        raise ImportRefuse("fichier_vide", "aucun octet reçu")
    if len(contenu) > LIMITE_OCTETS:
        raise ImportRefuse(
            "fichier_trop_gros",
            f"{LIMITE_OCTETS} octets au plus, {len(contenu)} reçus",
        )
    with tempfile.TemporaryDirectory() as dossier:
        fichier = Path(dossier) / "import.gan"
        fichier.write_bytes(contenu)
        return lire_document_importe(fichier)


def construire_operations(
    document: DocumentImporte,
    proposition: Proposition,
) -> tuple[tuple[dict, ...], tuple[str, ...]]:
    """Traduire un rapprochement en opérations du moteur, dans l'ordre du fichier."""
    rapport: list[str] = []
    operations: list[dict] = []
    taches = document.taches.taches if document.taches is not None else ()
    par_id = {tache.id: tache for tache in taches}

    def cle(tache: Any) -> str:
        return tache.uid or f"gan-{tache.id}"

    def ajouter(operation: dict) -> None:
        if len(operations) >= MAX_OPERATIONS:
            raise ImportRefuse(
                "trop_d_operations",
                f"{MAX_OPERATIONS} opérations au plus; le fichier en demande davantage",
            )
        operations.append(operation)

    decisions = [item for item in proposition.correspondances if item.genre == "tache"]
    for tache, item in zip(taches, decisions):
        if item.action == "cree":
            if tache.debut is None or tache.duree is None:
                rapport.append(f"tâche {tache.id} non créée: date ou durée absente")
                continue
            valeurs: dict[str, Any] = {
                "cle": cle(tache),
                "nom": tache.nom,
                "debut": tache.debut.isoformat(),
                "duree": tache.duree,
            }
            if tache.parent is not None and tache.parent in par_id:
                valeurs["parent"] = cle(par_id[tache.parent])
            ajouter({"type": "tache_creer", "valeurs": valeurs})
        elif item.action == "apparie" and item.cle is not None:
            valeurs = {"cle": item.cle}
            if tache.debut is not None:
                valeurs["debut"] = tache.debut.isoformat()
            if tache.duree is not None:
                valeurs["duree"] = tache.duree
            if len(valeurs) > 1:
                ajouter({"type": "tache_modifier", "valeurs": valeurs})
    if any(operation["type"] == "tache_creer" for operation in operations):
        rapport.append("les tâches nouvelles ne sont pas encore écrites : "
                       "seule la mise à jour des dates est appliquée (I04-6)")
    return tuple(operations), tuple(rapport)


def apercu_import(
    contenu: bytes,
    *,
    mode: str = MODE_DEFAUT,
    connues: Iterable[Any] = (),
    origine: Mapping[str, str] | None = None,
    projet: str = "",
    document: DocumentImporte | None = None,
) -> Apercu:
    """Préparer un import : bornes, rapprochement, opérations, constats."""
    lu = document if document is not None else lire_contenu(contenu)
    proposition = proposer(lu, mode=mode, connues=connues, origine=origine, projet=projet)
    operations, rapport = construire_operations(lu, proposition)
    return Apercu(
        empreinte=hashlib.sha256(contenu).hexdigest() if contenu else lu.empreinte,
        taille=len(contenu),
        mode=mode,
        proposition=proposition,
        operations=operations,
        constats=tuple(constat.vers_dict() for constat in lu.constats),
        cardinalites=dict(lu.cardinalites),
        decision_requise=proposition.decision_requise,
        rapport=rapport,
    )
