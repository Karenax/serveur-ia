"""Lecture des ressources, rôles et affectations d'un .gan (carte GAN-D07).

Le corpus observé (3.3.3330) porte l'identité, le rôle, les contacts et le
téléphone, les affectations avec leur charge, les absences et un ou plusieurs taux par
ressource (`<rate name="standard" value="40"/>`). Le taux `standard` devient
`taux`, tous les taux restent dans `taux_detail`, et l'aperçu sait les masquer
pour ne pas exposer de donnée financière à un public qui n'y a pas droit.

Deux ressources peuvent porter le même nom avec des rôles distincts : leur
identité est l'`id`, jamais le nom. `rapprocher` signale les noms qui
correspondent à plusieurs fiches d'équipe au lieu d'en choisir une au hasard.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from types import MappingProxyType
from typing import Any, Iterable, Mapping

from .read_tasks import Taches, lire_taches
from .xml_input import Document, lire_document

#: Codes d'écart de lecture des ressources.
CODES: dict[str, str] = {
    "RESSOURCE_INCONNUE": "affectation ou absence vers une ressource absente",
    "TACHE_INCONNUE": "affectation vers une tâche absente",
    "CHARGE_HORS_BORNES": "charge d'affectation hors de 0 à 100",
}

#: Champs considérés comme financiers.
FINANCIERS: tuple[str, ...] = ("taux", "taux_detail")


class RessourceInvalide(ValueError):
    """Ressource invalide, avec le chemin fautif."""

    def __init__(self, chemin: str, message: str) -> None:
        super().__init__(f"{chemin}: {message}")
        self.chemin = chemin
        self.message = message


@dataclass(frozen=True)
class Role:
    """Rôle déclaré dans `<roles>`."""

    id: str
    nom: str

    def vers_dict(self) -> dict[str, Any]:
        return {"id": self.id, "nom": self.nom}


@dataclass(frozen=True)
class RessourceGan:
    """Ressource d'un projet, identifiée par son `id`."""

    id: str
    nom: str
    role_id: str | None
    contacts: str
    telephone: str
    taux: float | None
    taux_detail: Mapping[str, float]
    proprietes: Mapping[str, str]
    brut: Mapping[str, str]

    def vers_dict(self, *, financier: bool = False) -> dict[str, Any]:
        valeurs: dict[str, Any] = {
            "id": self.id,
            "nom": self.nom,
            "role_id": self.role_id,
            "contacts": self.contacts,
            "telephone": self.telephone,
            "proprietes": dict(self.proprietes),
        }
        if financier:
            valeurs["taux"] = self.taux
            valeurs["taux_detail"] = dict(self.taux_detail)
        return valeurs


@dataclass(frozen=True)
class Affectation:
    """Affectation d'une ressource à une tâche, avec sa charge en pourcentage."""

    tache_id: str
    ressource_id: str
    role_id: str | None
    responsable: bool
    charge: float
    brut: Mapping[str, str]

    def vers_dict(self) -> dict[str, Any]:
        return {
            "tache_id": self.tache_id,
            "ressource_id": self.ressource_id,
            "role_id": self.role_id,
            "responsable": self.responsable,
            "charge": self.charge,
        }


@dataclass(frozen=True)
class Absence:
    """Indisponibilité d'une ressource, bornes incluses."""

    ressource_id: str
    debut: date
    fin: date
    brut: Mapping[str, str]

    def vers_dict(self) -> dict[str, Any]:
        return {
            "ressource_id": self.ressource_id,
            "debut": self.debut.isoformat(),
            "fin": self.fin.isoformat(),
        }


@dataclass(frozen=True)
class Ecart:
    """Écart de lecture, avec la ressource et la tâche concernées."""

    code: str
    ressource: str | None
    tache: str | None
    message: str

    def vers_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "ressource": self.ressource,
            "tache": self.tache,
            "message": self.message,
        }


@dataclass(frozen=True)
class Correspondance:
    """Rapprochement d'une ressource avec les fiches d'équipe homonymes."""

    ressource: str
    nom: str
    candidats: tuple[str, ...]

    @property
    def multiple(self) -> bool:
        return len(self.candidats) > 1

    def vers_dict(self) -> dict[str, Any]:
        return {
            "ressource": self.ressource,
            "nom": self.nom,
            "candidats": list(self.candidats),
            "multiple": self.multiple,
        }


@dataclass(frozen=True)
class Ressources:
    """Ressources, rôles, affectations et absences d'un projet."""

    roles: tuple[Role, ...]
    ressources: tuple[RessourceGan, ...]
    affectations: tuple[Affectation, ...]
    absences: tuple[Absence, ...]
    ecarts: tuple[Ecart, ...]
    empreinte: str

    def par_id(self) -> dict[str, RessourceGan]:
        return {ressource.id: ressource for ressource in self.ressources}

    def role(self, identifiant: str | None) -> Role | None:
        if identifiant is None:
            return None
        return next((role for role in self.roles if role.id == identifiant), None)

    def affectations_de(self, tache: str) -> tuple[Affectation, ...]:
        return tuple(affect for affect in self.affectations if affect.tache_id == tache)

    def absences_de(self, ressource: str) -> tuple[Absence, ...]:
        return tuple(absence for absence in self.absences if absence.ressource_id == ressource)


    @property
    def taux_porte(self) -> bool:
        """Vrai si le fichier porte au moins un taux (faux dans le corpus 3.3.3330)."""
        return any(ressource.taux_detail for ressource in self.ressources)

    def sans_financier(self) -> "Ressources":
        """Même relevé, taux retiré : l'aperçu ne porte aucune donnée financière."""
        return replace(
            self,
            ressources=tuple(
                replace(ressource, taux=None, taux_detail=MappingProxyType({}))
                for ressource in self.ressources
            ),
        )

    def vers_dict(self, *, financier: bool = False) -> dict[str, Any]:
        return {
            "roles": [role.vers_dict() for role in self.roles],
            "ressources": [ressource.vers_dict(financier=financier) for ressource in self.ressources],
            "affectations": [affect.vers_dict() for affect in self.affectations],
            "absences": [absence.vers_dict() for absence in self.absences],
            "ecarts": [ecart.vers_dict() for ecart in self.ecarts],
            "empreinte": self.empreinte,
        }


def _nombre(valeur: str | None, chemin: str) -> float:
    if valeur is None:
        raise RessourceInvalide(chemin, "nombre attendu")
    try:
        return float(valeur)
    except ValueError as erreur:
        raise RessourceInvalide(chemin, f"nombre attendu, reçu {valeur!r}") from erreur


def _booleen(valeur: str | None) -> bool:
    return valeur == "true"


def _date(valeur: str | None, chemin: str) -> date:
    if valeur is None:
        raise RessourceInvalide(chemin, "date ISO attendue")
    try:
        return date.fromisoformat(valeur)
    except ValueError as erreur:
        raise RessourceInvalide(chemin, f"date ISO attendue, reçu {valeur!r}") from erreur


def _roles(noeud: Any) -> tuple[Role, ...]:
    if noeud is None:
        return ()
    roles = []
    for index, role in enumerate(noeud.findall("role")):
        identifiant = role.get("id")
        if identifiant is None:
            raise RessourceInvalide(f"roles/role[{index}]", "rôle sans identifiant")
        roles.append(Role(id=identifiant, nom=role.get("name", "")))
    return tuple(roles)


def _ressource(noeud: Any, chemin: str) -> RessourceGan:
    brut = dict(noeud.attrib)
    identifiant = brut.get("id")
    if identifiant is None:
        raise RessourceInvalide(chemin, "ressource sans identifiant")
    taux_brut = brut.get("rate") or brut.get("cost-rate")
    taux_detail: dict[str, float] = {}
    for index, noeud_taux in enumerate(noeud.findall("rate")):
        nom_taux = noeud_taux.get("name") or "standard"
        valeur_taux = noeud_taux.get("value")
        if valeur_taux is None:
            raise RessourceInvalide(f"{chemin}/rate[{index}]", "taux sans valeur")
        taux_detail[nom_taux] = _nombre(valeur_taux, f"{chemin}/rate[{index}]/value")
    proprietes: dict[str, str] = {}
    for propriete in noeud.findall("custom-property"):
        cle = propriete.get("id")
        if cle:
            proprietes[cle] = propriete.get("value", "")
    if taux_brut is None and "rate" in proprietes:
        taux_brut = proprietes["rate"]
    return RessourceGan(
        id=identifiant,
        nom=brut.get("name", ""),
        role_id=brut.get("function"),
        contacts=brut.get("contacts", ""),
        telephone=brut.get("phone", ""),
        taux=(
            taux_detail["standard"]
            if "standard" in taux_detail
            else next(iter(taux_detail.values()), None)
        )
        if taux_detail
        else (_nombre(taux_brut, f"{chemin}/rate") if taux_brut is not None else None),
        taux_detail=MappingProxyType(taux_detail),
        proprietes=MappingProxyType(proprietes),
        brut=MappingProxyType(brut),
    )


def _affectation(noeud: Any, chemin: str) -> Affectation:
    brut = dict(noeud.attrib)
    tache = brut.get("task-id")
    ressource = brut.get("resource-id")
    if tache is None or ressource is None:
        raise RessourceInvalide(chemin, "affectation sans tâche ou sans ressource")
    charge = _nombre(brut.get("load", "0"), f"{chemin}/load")
    return Affectation(
        tache_id=tache,
        ressource_id=ressource,
        role_id=brut.get("function"),
        responsable=_booleen(brut.get("responsible")),
        charge=charge,
        brut=MappingProxyType(brut),
    )


def _absence(noeud: Any, chemin: str) -> Absence:
    brut = dict(noeud.attrib)
    ressource = brut.get("resourceid")
    if ressource is None:
        raise RessourceInvalide(chemin, "absence sans ressource")
    debut = _date(brut.get("start"), f"{chemin}/start")
    fin = _date(brut.get("end"), f"{chemin}/end")
    if fin < debut:
        raise RessourceInvalide(chemin, "absence terminée avant de commencer")
    return Absence(ressource_id=ressource, debut=debut, fin=fin, brut=MappingProxyType(brut))


def lire_ressources(
    chemin: str | Path,
    *,
    document: Document | None = None,
    taches: Taches | None = None,
) -> Ressources:
    """Lire ressources, rôles, affectations et absences d'un .gan déjà borné."""
    lu = document if document is not None else lire_document(chemin)
    lues = taches if taches is not None else lire_taches(chemin, document=lu)

    roles = _roles(lu.racine.find("roles"))
    section = lu.racine.find("resources")
    ressources: tuple[RessourceGan, ...] = ()
    if section is not None:
        ressources = tuple(
            _ressource(noeud, f"resources/resource[{index}]")
            for index, noeud in enumerate(section.findall("resource"))
        )
    identifiants = {ressource.id for ressource in ressources}

    affectations: list[Affectation] = []
    allocations = lu.racine.find("allocations")
    if allocations is not None:
        for index, noeud in enumerate(allocations.findall("allocation")):
            affectation = _affectation(noeud, f"allocations/allocation[{index}]")
            affectations.append(affectation)

    absences: list[Absence] = []
    vacations = lu.racine.find("vacations")
    if vacations is not None:
        for index, noeud in enumerate(vacations.findall("vacation")):
            absences.append(_absence(noeud, f"vacations/vacation[{index}]"))

    ecarts: list[Ecart] = []
    taches_connues = {tache.id for tache in lues.taches}
    for affectation in affectations:
        if affectation.ressource_id not in identifiants:
            ecarts.append(
                Ecart(
                    code="RESSOURCE_INCONNUE",
                    ressource=affectation.ressource_id,
                    tache=affectation.tache_id,
                    message=f"{CODES['RESSOURCE_INCONNUE']}: {affectation.ressource_id}",
                )
            )
        if affectation.tache_id not in taches_connues:
            ecarts.append(
                Ecart(
                    code="TACHE_INCONNUE",
                    ressource=affectation.ressource_id,
                    tache=affectation.tache_id,
                    message=f"{CODES['TACHE_INCONNUE']}: {affectation.tache_id}",
                )
            )
        if not 0 <= affectation.charge <= 100:
            ecarts.append(
                Ecart(
                    code="CHARGE_HORS_BORNES",
                    ressource=affectation.ressource_id,
                    tache=affectation.tache_id,
                    message=f"{CODES['CHARGE_HORS_BORNES']}: {affectation.charge}",
                )
            )
    for absence in absences:
        if absence.ressource_id not in identifiants:
            ecarts.append(
                Ecart(
                    code="RESSOURCE_INCONNUE",
                    ressource=absence.ressource_id,
                    tache=None,
                    message=f"{CODES['RESSOURCE_INCONNUE']}: {absence.ressource_id}",
                )
            )
    return Ressources(
        roles=roles,
        ressources=ressources,
        affectations=tuple(affectations),
        absences=tuple(absences),
        ecarts=tuple(ecarts),
        empreinte=lu.empreinte,
    )


def _cle(nom: str) -> str:
    return " ".join(nom.casefold().split())


def rapprocher(ressources: Ressources, equipe: Iterable[str]) -> tuple[Correspondance, ...]:
    """Rapprocher les ressources des fiches d'équipe, sans choisir à leur place."""
    index: dict[str, list[str]] = {}
    for nom in equipe:
        index.setdefault(_cle(nom), []).append(nom)
    correspondances = []
    for ressource in ressources.ressources:
        candidats = tuple(sorted(index.get(_cle(ressource.nom), ())))
        correspondances.append(
            Correspondance(ressource=ressource.id, nom=ressource.nom, candidats=candidats)
        )
    return tuple(correspondances)
