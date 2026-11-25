"""Extensions préservables d'un .gan (carte GAN-D08).

Tout élément qui n'appartient pas au schéma observé est conservé **passivement** :
son nom, son chemin, ses attributs et son texte sont rendus tels quels, jamais
interprétés. Une donnée opaque n'est donc jamais une commande : ce module ne
produit que des données et n'appelle rien.

Deux situations sont signalées : une référence explicite vers une tâche ou une
ressource absente (`REFERENCE_INVALIDE`), et une extension rencontrée hors des
sections connues (`PORTEE_INCONNUE`). Un contenu opaque n'est jamais parcouru
comme un ordre.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping

from .xml_input import Document, lire_document

#: Éléments du schéma observé, par section.
SCHEMA: dict[str, frozenset[str]] = {
    "racine": frozenset(
        {
            "description",
            "view",
            "calendars",
            "tasks",
            "resources",
            "roles",
            "allocations",
            "vacations",
            "taskproperties",
            "dependencies",
            "baselines",
            "previous",
        }
    ),
    "view": frozenset({"field", "option"}),
    "calendars": frozenset({"day-types", "date"}),
    "day-types": frozenset({"day-type", "default-week", "only-show-weekends", "overriden-day-types", "days"}),
    "days": frozenset({"date"}),
    "tasks": frozenset({"task", "taskproperties"}),
    "task": frozenset({"task", "depend", "notes", "taskproperty", "taskproperties"}),
    "taskproperties": frozenset({"taskproperty"}),
    "resources": frozenset({"resource"}),
    "resource": frozenset({"rate", "custom-property"}),
    "roles": frozenset({"role"}),
    "allocations": frozenset({"allocation"}),
    "vacations": frozenset({"vacation", "previous"}),
    "baselines": frozenset({"baseline"}),
    "baseline": frozenset({"task"}),
    "dependencies": frozenset({"depend"}),
}

#: Attributs qui portent une référence vérifiable.
REFERENCES: frozenset[str] = frozenset(
    {"task-id", "taskid", "resource-id", "resourceid", "depends-on", "ref"}
)

#: Codes d'écart.
CODES: dict[str, str] = {
    "REFERENCE_INVALIDE": "référence d'extension vers un objet absent",
    "PORTEE_INCONNUE": "extension hors d'une section connue",
    "CONTENU_OPAQUE": "contenu conservé sans interprétation",
}


@dataclass(frozen=True)
class Extension:
    """Élément inconnu conservé passivement."""

    chemin: str
    balise: str
    section: str | None
    attributs: Mapping[str, str]
    texte: str
    opaque: bool

    def vers_dict(self) -> dict[str, Any]:
        return {
            "chemin": self.chemin,
            "balise": self.balise,
            "section": self.section,
            "attributs": dict(self.attributs),
            "texte": self.texte,
            "opaque": self.opaque,
        }


@dataclass(frozen=True)
class Ecart:
    """Écart de préservation."""

    code: str
    chemin: str
    reference: str | None
    message: str

    def vers_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "chemin": self.chemin,
            "reference": self.reference,
            "message": self.message,
        }


@dataclass(frozen=True)
class Extensions:
    """Extensions préservées et écarts de préservation."""

    extensions: tuple[Extension, ...]
    ecarts: tuple[Ecart, ...]
    empreinte: str

    def par_balise(self) -> dict[str, tuple[Extension, ...]]:
        index: dict[str, list[Extension]] = {}
        for extension in self.extensions:
            index.setdefault(extension.balise, []).append(extension)
        return {cle: tuple(valeurs) for cle, valeurs in index.items()}

    def vers_dict(self) -> dict[str, Any]:
        return {
            "extensions": [extension.vers_dict() for extension in self.extensions],
            "ecarts": [ecart.vers_dict() for ecart in self.ecarts],
            "empreinte": self.empreinte,
        }


def _parcourir(
    noeud: Any,
    chemin: str,
    section: str | None,
    connues: frozenset[str],
    extensions: list[Extension],
    ecarts: list[Ecart],
    references: Mapping[str, set[str]],
) -> None:
    for index, enfant in enumerate(noeud):
        balise = enfant.tag
        chemin_enfant = f"{chemin}/{balise}[{index}]"
        if balise in connues:
            _parcourir(
                enfant,
                chemin_enfant,
                balise,
                SCHEMA.get(balise, frozenset()),
                extensions,
                ecarts,
                references,
            )
            continue

        attributs = dict(enfant.attrib)
        extension = Extension(
            chemin=chemin_enfant,
            balise=balise,
            section=section,
            attributs=MappingProxyType(attributs),
            texte=(enfant.text or "").strip(),
            opaque=True,
        )
        extensions.append(extension)
        for nom, valeur in attributs.items():
            if nom in REFERENCES:
                autorisees = references.get(nom, set())
                if autorisees and valeur not in autorisees:
                    ecarts.append(
                        Ecart(
                            code="REFERENCE_INVALIDE",
                            chemin=chemin_enfant,
                            reference=valeur,
                            message=f"{CODES['REFERENCE_INVALIDE']}: {nom}={valeur}",
                        )
                    )
        if section is None:
            ecarts.append(
                Ecart(
                    code="PORTEE_INCONNUE",
                    chemin=chemin_enfant,
                    reference=None,
                    message=CODES["PORTEE_INCONNUE"],
                )
            )


def lire_extensions(
    chemin: str | Path,
    *,
    document: Document | None = None,
    taches: set[str] | None = None,
    ressources: set[str] | None = None,
) -> Extensions:
    """Conserver passivement les éléments hors schéma, sans les interpréter."""
    lu = document if document is not None else lire_document(chemin)
    references: dict[str, set[str]] = {
        "task-id": set(taches or ()),
        "taskid": set(taches or ()),
        "depends-on": set(taches or ()),
        "resource-id": set(ressources or ()),
        "resourceid": set(ressources or ()),
        "ref": set(taches or ()) | set(ressources or ()),
    }
    extensions: list[Extension] = []
    ecarts: list[Ecart] = []
    _parcourir(
        lu.racine,
        lu.racine.tag,
        None,
        SCHEMA.get("racine", frozenset()),
        extensions,
        ecarts,
        references,
    )
    return Extensions(extensions=tuple(extensions), ecarts=tuple(ecarts), empreinte=lu.empreinte)
