"""Rapprochement et diff d'un import .gan (carte GAN-D10).

Le rapprochement se fait par UID, jamais par nom : un renommage garde son UID
donc reste un appariement, et deux homonymes restent deux objets distincts.
Quatre modes sont explicites :

- `nouveau` : tout est créé, rien n'est supprimé ;
- `sous_planning` : tout est ajouté au périmètre existant, rien n'est supprimé ;
- `fusion` : les UID connus sont appariés, les absents deviennent des suppressions
  proposées, qui demandent une décision ;
- `dates_seules` : seules les dates des tâches appariées changent, aucune création.

Un UID connu mais rattaché à un autre projet n'est pas apparié : il devient
candidat avec sa raison. Les références vers des objets hors périmètre sont
listées à part, et un réimport identique ne produit ni création ni doublon.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping

from .reader import DocumentImporte

#: Modes d'import reconnus.
MODES: tuple[str, ...] = ("nouveau", "sous_planning", "fusion", "dates_seules")

#: Actions de rapprochement.
APPARIE = "apparie"
CREE = "cree"
CANDIDAT = "candidat"
IGNORE = "ignore"
SUPPRIME = "supprime"

#: Codes de diagnostic.
CODES: dict[str, str] = {
    "UID_AUTRE_PROJET": "UID connu mais rattaché à un autre projet",
    "DOUBLON_UID": "UID présent deux fois dans le fichier",
    "HOMONYME": "plusieurs objets portent le même nom",
    "REFERENCE_HORS_PERIMETRE": "référence vers un objet absent de l'import",
    "SUPPRESSION_PROPOSEE": "objet connu absent du fichier, suppression proposée",
    "DIFFERENCE_DATE": "date changée depuis la dernière importation",
}


class MappingInvalide(ValueError):
    """Mode ou entrée de rapprochement invalide."""


@dataclass(frozen=True)
class ObjetConnu:
    """Objet déjà présent côté Kiara, avec son UID et son projet."""

    cle: str
    uid: str | None
    nom: str
    genre: str
    projet: str = ""


@dataclass(frozen=True)
class Correspondance:
    """Sort d'un objet du fichier : apparié, créé, candidat ou ignoré."""

    genre: str
    uid: str | None
    nom: str
    action: str
    cle: str | None
    raison: str | None = None

    def vers_dict(self) -> dict[str, Any]:
        return {
            "genre": self.genre,
            "uid": self.uid,
            "nom": self.nom,
            "action": self.action,
            "cle": self.cle,
            "raison": self.raison,
        }


@dataclass(frozen=True)
class Proposition:
    """Proposition d'import : appariements, créations, suppressions, différences."""

    mode: str
    correspondances: tuple[Correspondance, ...]
    creations: tuple[str, ...]
    doublons: tuple[str, ...]
    suppressions: tuple[str, ...]
    references_hors_perimetre: tuple[str, ...]
    differences: tuple[str, ...]
    dates_seules: bool
    decision_requise: bool

    def par_action(self, action: str) -> tuple[Correspondance, ...]:
        return tuple(item for item in self.correspondances if item.action == action)

    def vers_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "correspondances": [item.vers_dict() for item in self.correspondances],
            "creations": list(self.creations),
            "doublons": list(self.doublons),
            "suppressions": list(self.suppressions),
            "references_hors_perimetre": list(self.references_hors_perimetre),
            "differences": list(self.differences),
            "dates_seules": self.dates_seules,
            "decision_requise": self.decision_requise,
        }


def _index(connues: Iterable[ObjetConnu], genre: str) -> dict[str, ObjetConnu]:
    return {objet.uid: objet for objet in connues if objet.genre == genre and objet.uid}


def _noms(connues: Iterable[ObjetConnu], genre: str) -> dict[str, tuple[str, ...]]:
    index: dict[str, list[str]] = {}
    for objet in connues:
        if objet.genre != genre:
            continue
        index.setdefault(objet.nom.casefold(), []).append(objet.cle)
    return {nom: tuple(cles) for nom, cles in index.items()}


def _apparier(
    genre: str,
    uid: str | None,
    nom: str,
    index: Mapping[str, ObjetConnu],
    noms: Mapping[str, tuple[str, ...]],
    projet: str,
) -> Correspondance:
    if uid and uid in index:
        objet = index[uid]
        if projet and objet.projet and objet.projet != projet:
            return Correspondance(
                genre=genre,
                uid=uid,
                nom=nom,
                action=CANDIDAT,
                cle=objet.cle,
                raison=f"{CODES['UID_AUTRE_PROJET']}: {objet.projet}",
            )
        return Correspondance(genre=genre, uid=uid, nom=nom, action=APPARIE, cle=objet.cle)
    cles = noms.get(nom.casefold(), ())
    if genre == "ressource" and len(cles) == 1:
        return Correspondance(genre=genre, uid=uid, nom=nom, action=APPARIE, cle=cles[0])
    if len(cles) > 1:
        return Correspondance(
            genre=genre,
            uid=uid,
            nom=nom,
            action=CANDIDAT,
            cle=None,
            raison=f"HOMONYME: {', '.join(cles)}",
        )
    return Correspondance(genre=genre, uid=uid, nom=nom, action=CREE, cle=None)


def proposer(
    document: DocumentImporte,
    *,
    mode: str,
    connues: Iterable[ObjetConnu] = (),
    origine: Mapping[str, str] | None = None,
    projet: str = "",
) -> Proposition:
    """Proposer le sort de chaque objet du fichier, sans rien appliquer."""
    if mode not in MODES:
        raise MappingInvalide(f"mode inconnu: {mode!r}; attendus: {', '.join(MODES)}")
    objets = tuple(connues)
    index_taches = _index(objets, "tache")
    index_ressources = _index(objets, "ressource")
    noms_taches = _noms(objets, "tache")
    noms_ressources = _noms(objets, "ressource")

    correspondances: list[Correspondance] = []
    creations: list[str] = []
    doublons: list[str] = []
    vus: set[str] = set()

    taches = document.taches.taches if document.taches is not None else ()
    for tache in taches:
        uid = tache.uid
        if uid:
            if uid in vus:
                doublons.append(uid)
            vus.add(uid)
        if mode in ("nouveau", "sous_planning"):
            item = Correspondance(genre="tache", uid=uid, nom=tache.nom, action=CREE, cle=None)
        else:
            item = _apparier("tache", uid, tache.nom, index_taches, noms_taches, projet)
        if mode == "dates_seules" and item.action == CREE:
            item = Correspondance(
                genre="tache",
                uid=uid,
                nom=tache.nom,
                action=IGNORE,
                cle=None,
                raison="mode dates seules : aucune création",
            )
        correspondances.append(item)
        if item.action == CREE:
            creations.append(uid or tache.id)

    ressources = document.ressources.ressources if document.ressources is not None else ()
    for ressource in ressources:
        item = _apparier("ressource", None, ressource.nom, index_ressources, noms_ressources, projet)
        if mode == "dates_seules":
            item = Correspondance(
                genre="ressource",
                uid=None,
                nom=ressource.nom,
                action=IGNORE,
                cle=item.cle,
                raison="mode dates seules : ressources inchangées",
            )
        correspondances.append(item)
        if item.action == CREE:
            creations.append(ressource.id)

    apparies = {
        item.cle
        for item in correspondances
        if item.action == APPARIE and item.cle is not None
    }
    suppressions: tuple[str, ...] = ()
    if mode == "fusion":
        suppressions = tuple(
            sorted(objet.cle for objet in objets if objet.genre == "tache" and objet.cle not in apparies)
        )

    references: list[str] = []
    if document.liens is not None:
        for ecart in document.liens.ecarts:
            if ecart.code == "CIBLE_INCONNUE":
                references.append(f"lien {ecart.tache} -> {ecart.cible}")
    if document.ressources is not None:
        for ecart in document.ressources.ecarts:
            if ecart.code in {"RESSOURCE_INCONNUE", "TACHE_INCONNUE"}:
                references.append(f"{ecart.code}: {ecart.ressource or ecart.tache}")

    differences: list[str] = []
    if origine and document.taches is not None:
        for tache in document.taches.taches:
            if not tache.uid or tache.debut is None:
                continue
            ancienne = origine.get(tache.uid)
            if ancienne is not None and ancienne != tache.debut.isoformat():
                differences.append(f"{tache.uid}: {ancienne} -> {tache.debut.isoformat()}")

    return Proposition(
        mode=mode,
        correspondances=tuple(correspondances),
        creations=tuple(creations),
        doublons=tuple(doublons),
        suppressions=suppressions,
        references_hors_perimetre=tuple(references),
        differences=tuple(differences),
        dates_seules=mode == "dates_seules",
        decision_requise=bool(suppressions) or bool(doublons),
    )
