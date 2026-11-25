"""Écriture d'un document .gan (carte GAN-D12).

Le writer sérialise un `DocumentImporte` en XML : encodage UTF-8 sans BOM,
déclaration XML, ordre des sections et des attributs stable, identifiants de
tâches renumérotés dans l'ordre de lecture avec une table de correspondance.

Chaque référence est vérifiée avant écriture : un lien vers une tâche absente,
une affectation vers une tâche ou une ressource absente refusent l'écriture au
lieu de produire un fichier douteux.

Les baselines sont réécrites telles qu'elles ont été lues, avec les
identifiants renumérotés du fichier produit. Deux choses refusent l'écriture
plutôt que d'écrire à moitié : un attribut de baseline que le lecteur n'a pas su
retenir, et une tâche de baseline absente du planning. Une baseline dont plus
aucune tâche ne subsiste sort dans le rapport. Les extensions opaques, elles,
ne sont pas réécrites : elles sont nommées dans le rapport.

Deux appels sur le même document rendent exactement la même chaîne : aucun
horodatage, aucun ordre dépendant d'un dictionnaire.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping
from xml.sax.saxutils import escape, quoteattr

from .reader import DocumentImporte

#: Ordre des sections, celui du profil observé.
SECTIONS: tuple[str, ...] = (
    "description",
    "view",
    "calendars",
    "tasks",
    "resources",
    "roles",
    "allocations",
    "vacations",
    "baselines",
)

#: En-tête du fichier.
DECLARATION = '<?xml version="1.0" encoding="UTF-8"?>'


class EcritureRefusee(ValueError):
    """Écriture refusée : une référence ne se résout pas."""

    def __init__(self, references: tuple[str, ...]) -> None:
        super().__init__("références invalides: " + "; ".join(references))
        self.references = references


@dataclass(frozen=True)
class Ecriture:
    """Résultat d'une écriture : texte XML, correspondances et rapport."""

    xml: str
    correspondances: Mapping[str, str]
    rapport: tuple[str, ...]
    taches: int

    def empreinte(self) -> str:
        import hashlib

        return hashlib.sha256(self.xml.encode("utf-8")).hexdigest()

    def ecrire(self, chemin: str | Path) -> Path:
        fichier = Path(chemin)
        fichier.write_bytes(self.xml.encode("utf-8"))
        return fichier

    def vers_dict(self) -> dict[str, Any]:
        return {
            "octets": len(self.xml.encode("utf-8")),
            "taches": self.taches,
            "correspondances": dict(self.correspondances),
            "rapport": list(self.rapport),
            "empreinte": self.empreinte(),
        }


def _attributs(valeurs: list[tuple[str, str | None]]) -> str:
    morceaux = []
    for nom, valeur in valeurs:
        if valeur is None:
            continue
        morceaux.append(f"{nom}={quoteattr(str(valeur))}")
    return " ".join(morceaux)


def _date(valeur: date | None) -> str | None:
    return valeur.isoformat() if valeur is not None else None


def _lignes_taches(document: DocumentImporte, correspondances: dict[str, str], rapport: list[str]) -> list[str]:
    taches = document.taches.taches if document.taches is not None else ()
    par_id = {tache.id: tache for tache in taches}
    enfants: dict[str | None, list[Any]] = {}
    for tache in taches:
        parent = tache.parent if tache.parent in par_id else None
        enfants.setdefault(parent, []).append(tache)

    definitions = (
        {definition.nom: definition.id for definition in document.taches.definitions}
        if document.taches is not None
        else {}
    )

    lignes: list[str] = []

    def ecrire(tache: Any, profondeur: int) -> None:
        identifiant = correspondances[tache.id]
        attributs = _attributs(
            [
                ("id", identifiant),
                ("uid", tache.uid),
                ("name", tache.nom),
                ("meeting", "true" if tache.reunion else "false"),
                ("start", _date(tache.debut)),
                ("duration", str(tache.duree) if tache.duree is not None else None),
                ("complete", str(tache.avancement)),
                ("expand", "true" if tache.deplie else "false"),
                ("color", tache.couleur),
                ("thirdDate", _date(tache.troisieme_date)),
                ("thirdDate-constraint", str(tache.contrainte) if tache.contrainte is not None else None),
            ]
        )
        marge = "    " * profondeur
        sous = enfants.get(tache.id, [])
        if not sous and not tache.liens and not tache.notes:
            lignes.append(f"{marge}<task {attributs}/>")
            return
        lignes.append(f"{marge}<task {attributs}>")
        for nom, valeur in tache.champs.items():
            definition = definitions.get(nom)
            if definition is None:
                rapport.append(f"champ {nom} non réécrit: définition absente")
                continue
            lignes.append(
                f"{marge}    <taskproperty {_attributs([('id', definition), ('value', valeur)])}/>"
            )
        for lien in tache.liens:
            cible = correspondances.get(lien.predecesseur)
            if cible is None:
                rapport.append(f"lien ignoré: {tache.id} vise {lien.predecesseur} absent")
                continue
            lignes.append(
                f"{marge}    <depend "
                + _attributs(
                    [
                        ("id", cible),
                        ("type", str(lien.type)),
                        ("difference", str(lien.difference)),
                        ("hardness", lien.durete),
                    ]
                )
                + "/>"
            )
        if tache.notes:
            lignes.append(f"{marge}    <notes>{escape(tache.notes)}</notes>")
        for enfant in sous:
            ecrire(enfant, profondeur + 1)
        lignes.append(f"{marge}</task>")

    for racine in enfants.get(None, []):
        ecrire(racine, 2)
    return lignes


def _lignes_baselines(
    document: DocumentImporte,
    correspondances: dict[str, str],
    rapport: list[str],
) -> list[str]:
    """Baselines relues, réécrites avec les identifiants du fichier produit."""
    baselines = document.baselines.baselines if document.baselines is not None else ()
    if not baselines:
        return []
    lignes: list[str] = ["    <baselines>"]
    ecrites = 0
    for baseline in baselines:
        taches = [
            "            <task "
            + _attributs(
                [
                    ("id", correspondances[tache.id]),
                    ("start", _date(tache.debut)),
                    ("duration", str(tache.duree) if tache.duree is not None else None),
                    ("complete", str(tache.avancement) if tache.avancement is not None else None),
                ]
            )
            + "/>"
            for tache in baseline.taches
        ]
        if not taches:
            rapport.append(f"baseline {baseline.id} : aucune tâche, baseline non réécrite")
            continue
        lignes.append(
            "        <baseline "
            + _attributs(
                [
                    ("id", baseline.id),
                    ("name", baseline.nom or None),
                    ("date", _date(baseline.date)),
                ]
            )
            + ">"
        )
        lignes.extend(taches)
        lignes.append("        </baseline>")
        ecrites += 1
    lignes.append("    </baselines>")
    return lignes if ecrites else []


def ecrire_document(document: DocumentImporte) -> Ecriture:
    """Sérialiser le document en .gan stable, après vérification des références."""
    correspondances: dict[str, str] = {}
    if document.taches is not None:
        for index, tache in enumerate(document.taches.taches):
            correspondances[tache.id] = str(index)

    references: list[str] = []
    if document.taches is not None:
        for tache in document.taches.taches:
            for lien in tache.liens:
                if lien.predecesseur not in correspondances:
                    references.append(f"depend {tache.id} -> {lien.predecesseur}")
    ressources = document.ressources.ressources if document.ressources is not None else ()
    ressources_ids = {ressource.id for ressource in ressources}
    if document.ressources is not None:
        for affectation in document.ressources.affectations:
            if affectation.tache_id not in correspondances:
                references.append(f"allocation tâche {affectation.tache_id}")
            if affectation.ressource_id not in ressources_ids:
                references.append(f"allocation ressource {affectation.ressource_id}")
    if document.baselines is not None:
        for baseline in document.baselines.baselines:
            if baseline.attributs_hors_schema:
                references.append(
                    "baseline " + baseline.id + " attributs hors schéma: "
                    + ", ".join(baseline.attributs_hors_schema)
                )
            for tache in baseline.taches:
                if tache.attributs_hors_schema:
                    references.append(
                        f"baseline {baseline.id}/{tache.id} attributs hors schéma: "
                        + ", ".join(tache.attributs_hors_schema)
                    )
                if tache.id not in correspondances:
                    references.append(f"baseline {baseline.id} tâche {tache.id}")
    if references:
        raise EcritureRefusee(tuple(references))

    rapport: list[str] = []
    projet = document.projet
    brut = dict(projet.brut) if projet is not None else {}
    version = brut.get("version", document.version_profil or "")
    racine = _attributs(
        [
            ("name", brut.get("name", projet.nom if projet else "")),
            ("company", brut.get("company", projet.organisation if projet else "")),
            ("webLink", brut.get("webLink", projet.lien if projet else "")),
            ("view-date", brut.get("view-date", projet.date_affichage if projet else None)),
            ("view-index", brut.get("view-index", projet.index_vue if projet else None)),
            ("gantt-divider-location", brut.get("gantt-divider-location", projet.separateur_gantt if projet else None)),
            ("resource-divider-location", brut.get("resource-divider-location", projet.separateur_ressources if projet else None)),
            ("version", version),
            ("locale", brut.get("locale", projet.locale if projet else "fr_FR")),
        ]
    )

    lignes = [DECLARATION, f"<project {racine}>"]
    description = projet.description if projet is not None else ""
    if description:
        lignes.append(f"    <description>{escape(description)}</description>")
    else:
        lignes.append("    <description/>")

    if projet is not None:
        for vue in projet.vues:
            attributs = _attributs([("zooming-state", vue.zoom), ("id", vue.id)])
            lignes.append(f"    <view {attributs}>")
            for colonne in vue.champs:
                lignes.append(
                    "        <field "
                    + _attributs(
                        [
                            ("id", colonne.id),
                            ("name", colonne.nom),
                            ("width", str(colonne.largeur) if colonne.largeur is not None else None),
                            ("order", str(colonne.ordre) if colonne.ordre is not None else None),
                        ]
                    )
                    + "/>"
                )
            for cle, valeur in vue.options.items():
                lignes.append(f"        <option {_attributs([('id', cle), ('value', valeur)])}/>")
            lignes.append("    </view>")

    calendrier = document.calendrier
    lignes.append("    <calendars>")
    if calendrier is not None:
        for jour in calendrier.feries:
            lignes.append(
                "        <date "
                + _attributs(
                    [
                        ("year", str(jour.year)),
                        ("month", str(jour.month)),
                        ("date", str(jour.day)),
                        ("type", "HOLIDAY"),
                    ]
                )
                + "/>"
            )
        for jour in calendrier.ajoutes:
            lignes.append(
                "        <date "
                + _attributs(
                    [
                        ("year", str(jour.year)),
                        ("month", str(jour.month)),
                        ("date", str(jour.day)),
                        ("type", "WORKING_DAY"),
                    ]
                )
                + "/>"
            )
        lignes.append("        <day-types>")
        lignes.append('            <day-type id="0"/>')
        lignes.append('            <day-type id="1"/>')
        semaine = calendrier.semaine
        attributs_semaine = [("id", semaine.id), ("name", semaine.nom)]
        for attribut, travaille in zip(("mon", "tue", "wed", "thu", "fri", "sat", "sun"), semaine.jours):
            attributs_semaine.append((attribut, "0" if travaille else "1"))
        lignes.append(f"            <default-week {_attributs(attributs_semaine)}/>")
        lignes.append(
            "            <only-show-weekends "
            + _attributs([("value", "true" if calendrier.seulement_weekends else "false")])
            + "/>"
        )
        lignes.append("            <overriden-day-types/>")
        ignores = [jour for jour in calendrier.ignores if jour.type == "HOLIDAY"]
        if ignores:
            lignes.append("            <days>")
            for jour in ignores:
                lignes.append(
                    "                <date "
                    + _attributs(
                        [
                            ("year", str(jour.jour.year)),
                            ("month", str(jour.jour.month)),
                            ("date", str(jour.jour.day)),
                            ("type", "HOLIDAY"),
                        ]
                    )
                    + "/>"
                )
            lignes.append("            </days>")
            rapport.append("jours fériés non appliqués réécrits sous day-types/days")
        else:
            lignes.append("            <days/>")
        lignes.append("        </day-types>")
    else:
        lignes.append("        <day-types/>")
    lignes.append("    </calendars>")

    lignes.append("    <tasks>")
    if document.taches is not None and document.taches.definitions:
        lignes.append("        <taskproperties>")
        for definition in document.taches.definitions:
            lignes.append(
                "            <taskproperty "
                + _attributs(
                    [
                        ("id", definition.id),
                        ("name", definition.nom),
                        ("type", definition.type),
                        ("valuetype", definition.valuetype),
                    ]
                )
                + "/>"
            )
        lignes.append("        </taskproperties>")
    lignes.extend(_lignes_taches(document, correspondances, rapport))
    lignes.append("    </tasks>")

    lignes.append("    <resources>")
    for ressource in ressources:
        lignes.append(
            "        <resource "
            + _attributs(
                [
                    ("id", ressource.id),
                    ("name", ressource.nom),
                    ("function", ressource.role_id),
                    ("contacts", ressource.contacts),
                    ("phone", ressource.telephone),
                ]
            )
            + ("/>" if not ressource.taux_detail else ">")
        )
        if ressource.taux_detail:
            for nom, valeur in sorted(ressource.taux_detail.items()):
                lignes.append(
                    f"            <rate {_attributs([('name', nom), ('value', str(valeur))])}/>"
                )
            lignes.append("        </resource>")
    lignes.append("    </resources>")

    lignes.append('    <roles roleset-name="Default">')
    if document.ressources is not None:
        for role in document.ressources.roles:
            lignes.append(f"        <role {_attributs([('id', role.id), ('name', role.nom)])}/>")
    lignes.append("    </roles>")

    lignes.append("    <allocations>")
    if document.ressources is not None:
        for affectation in document.ressources.affectations:
            lignes.append(
                "        <allocation "
                + _attributs(
                    [
                        ("task-id", correspondances[affectation.tache_id]),
                        ("resource-id", affectation.ressource_id),
                        ("function", affectation.role_id),
                        ("responsible", "true" if affectation.responsable else "false"),
                        ("load", str(affectation.charge)),
                    ]
                )
                + "/>"
            )
    lignes.append("    </allocations>")

    lignes.append("    <vacations>")
    lignes.append("        <previous/>")
    if document.ressources is not None:
        for absence in document.ressources.absences:
            lignes.append(
                "        <vacation "
                + _attributs(
                    [
                        ("start", absence.debut.isoformat()),
                        ("end", absence.fin.isoformat()),
                        ("resourceid", absence.ressource_id),
                    ]
                )
                + "/>"
            )
    lignes.append("    </vacations>")

    lignes.extend(_lignes_baselines(document, correspondances, rapport))

    if document.extensions is not None and document.extensions.extensions:
        rapport.append(
            f"{len(document.extensions.extensions)} extension(s) préservée(s) à la lecture, non réécrite(s)"
        )

    lignes.append("</project>")
    xml = "\n".join(lignes) + "\n"
    return Ecriture(
        xml=xml,
        correspondances=MappingProxyType(dict(correspondances)),
        rapport=tuple(rapport),
        taches=len(correspondances),
    )
