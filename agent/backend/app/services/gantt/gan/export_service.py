"""Export d'une révision Kiara en `.gan` (carte GAN-D14).

L'export part d'un instantané du contrat — une révision déterminée — et produit
un `.gan` UTF-8 sans BOM, avec identifiants stables, calendrier, tâches, liens,
ressources et affectations. Le nom, la taille, l'empreinte, la révision et le
rapport de compatibilité sont rendus avec le contenu, pour qu'un téléchargement
ne puisse pas être confondu avec un autre.

Aucune donnée du contrat n'est inventée dans le fichier : ce que le profil
`.gan` ne sait pas porter — coût manuel, devise, priorité — sort dans le rapport.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any
from xml.sax.saxutils import quoteattr

from .. import summaries
from ..calendar import CalendrierTravail
from ..domain import Affectation, Instantane, Lien, Ressource, Tache
from ..graph import index
from ..intervals import intervalle

#: Version de profil écrite par défaut.
PROFIL = "3.3.3330"

#: Locale écrite par défaut.
LOCALE = "fr_FR"

#: Type MIME du fichier produit.
MEDIA_TYPE = "application/xml"

#: Correspondance entre fermeté du contrat et dureté du fichier.
DURETES: dict[str, str] = {"forte": "Strong", "souple": "Rubber"}


@dataclass(frozen=True)
class Export:
    """Fichier exporté et son rapport de compatibilité."""

    nom: str
    media_type: str
    contenu: bytes
    empreinte: str
    revision: int
    profil: str
    rapport: tuple[str, ...]

    @property
    def taille(self) -> int:
        return len(self.contenu)

    def vers_dict(self) -> dict[str, Any]:
        return {
            "nom": self.nom,
            "media_type": self.media_type,
            "taille": self.taille,
            "empreinte": self.empreinte,
            "revision": self.revision,
            "profil": self.profil,
            "rapport": list(self.rapport),
        }


def _attributs(valeurs: list[tuple[str, str | None]]) -> str:
    return " ".join(f"{nom}={quoteattr(str(valeur))}" for nom, valeur in valeurs if valeur is not None)


def _nom_fichier(nom: str, revision: int) -> str:
    base = "".join(caractere if caractere.isalnum() or caractere in "-_ " else "_" for caractere in nom)
    base = "_".join(base.split()) or "planning"
    return f"{base}-r{revision}.gan"


def exporter(instantane: Instantane, *, profil: str = PROFIL, locale: str = LOCALE) -> Export:
    """Sérialiser une révision du contrat en `.gan`, sans rien inventer."""
    rapport: list[str] = []
    taches = sorted(instantane.taches, key=lambda tache: (tache.ordre is None, tache.ordre or 0))
    liens: tuple[Lien, ...] = tuple(instantane.liens)
    ressources: tuple[Ressource, ...] = tuple(instantane.ressources)
    affectations: tuple[Affectation, ...] = tuple(instantane.affectations)
    absences = tuple(instantane.absences)

    ids: dict[str, str] = {tache.cle: str(index) for index, tache in enumerate(taches)}
    ids_ressources: dict[str, str] = {ressource.cle: str(index) for index, ressource in enumerate(ressources)}
    roles: dict[str, str] = {}
    for ressource in ressources:
        if ressource.role and ressource.role not in roles:
            roles[ressource.role] = str(len(roles))

    lignes = ['<?xml version="1.0" encoding="UTF-8"?>']
    lignes.append(
        "<project "
        + _attributs(
            [
                ("name", instantane.projet.nom),
                ("company", ""),
                ("webLink", ""),
                ("version", profil),
                ("locale", locale),
            ]
        )
        + ">"
    )
    lignes.append("    <description/>")

    calendrier = instantane.calendrier
    lignes.append("    <calendars>")
    for ferie in calendrier.feries:
        try:
            annee, mois, jour = (int(partie) for partie in ferie.split("-"))
        except ValueError:
            rapport.append(f"férié ignoré, date illisible: {ferie}")
            continue
        lignes.append(
            "        <date "
            + _attributs(
                [
                    ("year", str(annee)),
                    ("month", str(mois)),
                    ("date", str(jour)),
                    ("type", "HOLIDAY"),
                ]
            )
            + "/>"
        )
    lignes.append("        <day-types>")
    lignes.append('            <day-type id="0"/>')
    lignes.append('            <day-type id="1"/>')
    semaine = calendrier.semaine
    attributs_semaine = [("id", "1"), ("name", "default")]
    for attribut, travaille in zip(("mon", "tue", "wed", "thu", "fri", "sat", "sun"), semaine):
        attributs_semaine.append((attribut, "0" if travaille else "1"))
    lignes.append(f"            <default-week {_attributs(attributs_semaine)}/>")
    lignes.append('            <only-show-weekends value="false"/>')
    lignes.append("            <overriden-day-types/>")
    lignes.append("            <days/>")
    lignes.append("        </day-types>")
    lignes.append("    </calendars>")

    enfants: dict[str | None, list[Tache]] = {}
    for tache in taches:
        parent = tache.parent if tache.parent in ids else None
        enfants.setdefault(parent, []).append(tache)
    enveloppes = {}
    if any(parent is not None for parent in enfants):
        travail = CalendrierTravail.depuis_contrat(calendrier)
        intervalles = {
            tache.cle: intervalle(tache.debut, tache.duree, travail, jalon=tache.type == "jalon")
            for tache in taches if tache.debut is not None and tache.cle not in enfants
        }
        enveloppes = summaries.enveloppes(index(taches, ()), intervalles, travail)
    liens_par_source: dict[str, list[Lien]] = {}
    for lien in liens:
        liens_par_source.setdefault(lien.predecesseur, []).append(lien)

    lignes.append("    <tasks>")
    lignes.append("        <taskproperties>")
    for identifiant, nom in (
        ("tpd0", "type"),
        ("tpd1", "priority"),
        ("tpd2", "info"),
        ("tpd3", "name"),
        ("tpd4", "begindate"),
        ("tpd5", "enddate"),
        ("tpd6", "duration"),
        ("tpd7", "completion"),
    ):
        type_champ = "date" if nom in {"begindate", "enddate"} else (
            "int" if nom in {"duration", "completion"} else ("icon" if nom in {"type", "priority", "info"} else "text")
        )
        lignes.append(
            "            <taskproperty "
            + _attributs([("id", identifiant), ("name", nom), ("type", "default"), ("valuetype", type_champ)])
            + "/>"
        )
    lignes.append("        </taskproperties>")

    def ecrire(tache: Tache, profondeur: int) -> None:
        marge = "    " * profondeur
        groupe = enveloppes.get(tache.cle)
        plage = groupe.intervalle if groupe is not None else None
        attributs = _attributs(
            [
                ("id", ids[tache.cle]),
                ("uid", tache.cle),
                ("name", tache.nom),
                ("meeting", "true" if tache.type == "jalon" else "false"),
                ("start", plage.debut.isoformat() if plage is not None else tache.debut),
                ("duration", str(plage.duree if plage is not None else tache.duree)),
                ("complete", str(tache.avancement)),
                ("expand", "true"),
            ]
        )
        sous = enfants.get(tache.cle, [])
        mes_liens = liens_par_source.get(tache.cle, [])
        if tache.contrainte is not None:
            rapport.append(f"contrainte de {tache.nom} non écrite: profil sans code mesuré")
        if tache.cout_manuel is not None:
            rapport.append(f"coût manuel de {tache.nom} non écrit: absent du profil .gan")
        if not sous and not mes_liens:
            lignes.append(f"{marge}<task {attributs}/>")
            return
        lignes.append(f"{marge}<task {attributs}>")
        for lien in mes_liens:
            lignes.append(
                f"{marge}    <depend "
                + _attributs(
                    [
                        ("id", ids.get(lien.successeur)),
                        ("type", str(lien.type)),
                        ("difference", str(lien.decalage)),
                        ("hardness", DURETES.get(lien.fermete, "Strong")),
                    ]
                )
                + "/>"
            )
        for enfant in sous:
            ecrire(enfant, profondeur + 1)
        lignes.append(f"{marge}</task>")

    for racine in enfants.get(None, []):
        ecrire(racine, 2)
    lignes.append("    </tasks>")

    lignes.append("    <resources>")
    for ressource in ressources:
        taux = tuple(ressource.taux)
        entete = (
            "        <resource "
            + _attributs(
                [
                    ("id", ids_ressources[ressource.cle]),
                    ("name", ressource.nom),
                    ("function", roles.get(ressource.role or "", None)),
                    ("contacts", ressource.courriel or ""),
                    ("phone", ressource.telephone or ""),
                ]
            )
        )
        if not taux:
            lignes.append(entete + "/>")
            continue
        lignes.append(entete + ">")
        for nom_taux, valeur in taux:
            lignes.append(
                f"            <rate {_attributs([('name', nom_taux), ('value', str(valeur))])}/>"
            )
        lignes.append("        </resource>")
    lignes.append("    </resources>")

    lignes.append('    <roles roleset-name="Default">')
    for nom_role, identifiant in roles.items():
        lignes.append(f"        <role {_attributs([('id', identifiant), ('name', nom_role)])}/>")
    lignes.append("    </roles>")

    lignes.append("    <allocations>")
    for affectation in affectations:
        lignes.append(
            "        <allocation "
            + _attributs(
                [
                    ("task-id", ids.get(affectation.tache)),
                    ("resource-id", ids_ressources.get(affectation.ressource)),
                    ("function", roles.get(affectation.role or "", None)),
                    ("responsible", "true" if affectation.responsable else "false"),
                    ("load", str(affectation.charge)),
                ]
            )
            + "/>"
        )
    lignes.append("    </allocations>")

    lignes.append("    <vacations>")
    lignes.append("        <previous/>")
    for absence in absences:
        lignes.append(
            "        <vacation "
            + _attributs(
                [
                    ("start", absence.debut),
                    ("end", absence.fin),
                    ("resourceid", ids_ressources.get(absence.ressource)),
                ]
            )
            + "/>"
        )
    lignes.append("    </vacations>")
    lignes.append("</project>")

    if instantane.projet.devise and instantane.projet.devise != "EUR":
        rapport.append(f"devise {instantane.projet.devise} non écrite: absente du profil .gan")

    xml = "\n".join(lignes) + "\n"
    contenu = xml.encode("utf-8")
    nom = _nom_fichier(instantane.projet.nom, instantane.revision)
    return Export(
        nom=nom,
        media_type=MEDIA_TYPE,
        contenu=contenu,
        empreinte=hashlib.sha256(contenu).hexdigest(),
        revision=instantane.revision,
        profil=profil,
        rapport=tuple(rapport),
    )
