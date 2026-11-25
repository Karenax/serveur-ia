"""Assemblage et validation d'un document .gan importé (carte GAN-D09).

Le lecteur réunit les sections déjà écrites (profil, projet, tâches, liens,
calendrier, ressources, baselines, extensions), puis rend un rapport structuré
par sévérité, emplacement, champ et règle. Une section illisible produit un
constat d'erreur localisé : l'aperçu continue et présente les autres erreurs du
même fichier, sans jamais écrire dans l'ERP.

Les dates lues dans le fichier restent des **dates sauvegardées** : le rapport ne
les remplace pas par un résultat de recalcul, qui n'a pas lieu ici.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from types import MappingProxyType
from typing import Any, Callable, Mapping

from .extensions import Extensions, lire_extensions
from .profiles import Profil, lire_profil
from .read_baselines import Baselines, lire_baselines
from .read_calendars import CalendrierGan, lire_calendrier
from .read_links import Liens, lire_liens
from .read_project import Projet, lire_projet
from .read_resources import Ressources, lire_ressources
from .read_tasks import Taches, lire_taches
from .xml_input import Document, DocumentRefuse, lire_document

#: Sévérités, de la plus grave à la plus discrète.
SEVERITES: tuple[str, ...] = ("erreur", "avertissement", "information")

#: Rang de tri des sévérités.
RANG: dict[str, int] = {severite: index for index, severite in enumerate(SEVERITES)}

#: Règles du rapport.
REGLES: dict[str, str] = {
    "FICHIER_ILLISIBLE": "le fichier ne peut pas être lu",
    "SECTION_ILLISIBLE": "une section est illisible",
    "LIEN_VERS_ABSENT": "un lien vise une tâche absente",
    "LIEN_SUR_SOI": "une tâche dépend d'elle-même",
    "LIEN_EN_DOUBLE": "deux liens relient les mêmes tâches",
    "CYCLE": "les liens forment une boucle",
    "CHARGE_HORS_BORNES": "une charge d'affectation sort de 0 à 100",
    "RESSOURCE_ABSENTE": "une affectation ou une absence vise une ressource absente",
    "TACHE_ABSENTE": "une affectation vise une tâche absente",
    "FERIE_IGNORE": "des jours fériés sont écrits hors de l'emplacement appliqué",
    "CALENDRIER_ABSENT": "le calendrier de base est absent",
    "BASELINE_ABSENTE": "aucune baseline dans le fichier",
    "BASELINE_TACHE_ABSENTE": "une baseline vise une tâche absente",
    "EXTENSION_PRESERVEE": "un élément hors schéma est conservé passivement",
    "EXTENSION_HORS_SECTION": "une extension est écrite hors des sections connues",
    "EXTENSION_REFERENCE_INVALIDE": "une extension référence un objet absent",
    "PROFIL": "profil documentaire du fichier",
}


@dataclass(frozen=True)
class Constat:
    """Constat du rapport : sévérité, emplacement, champ, règle, message."""

    severite: str
    emplacement: str
    champ: str | None
    regle: str
    message: str

    def vers_dict(self) -> dict[str, Any]:
        return {
            "severite": self.severite,
            "emplacement": self.emplacement,
            "champ": self.champ,
            "regle": self.regle,
            "message": self.message,
        }


@dataclass(frozen=True)
class DocumentImporte:
    """Document normalisé et son rapport, sans recalcul ni écriture."""

    chemin: str
    profil: Profil
    projet: Projet | None
    taches: Taches | None
    liens: Liens | None
    calendrier: CalendrierGan | None
    ressources: Ressources | None
    baselines: Baselines | None
    extensions: Extensions | None
    constats: tuple[Constat, ...]
    cardinalites: Mapping[str, int]
    periode: tuple[date | None, date | None]
    dates_sauvegardees: Mapping[str, str]
    version_profil: str | None
    empreinte: str
    recalcul_effectue: bool = False

    def par_severite(self, severite: str) -> tuple[Constat, ...]:
        return tuple(constat for constat in self.constats if constat.severite == severite)

    def vers_dict(self) -> dict[str, Any]:
        return {
            "chemin": self.chemin,
            "profil": self.profil.vers_dict(),
            "version_profil": self.version_profil,
            "cardinalites": dict(self.cardinalites),
            "periode": [jour.isoformat() if jour else None for jour in self.periode],
            "dates_sauvegardees": dict(self.dates_sauvegardees),
            "recalcul_effectue": self.recalcul_effectue,
            "constats": [constat.vers_dict() for constat in self.constats],
            "empreinte": self.empreinte,
        }


def _section(
    nom: str,
    emplacement: str,
    appel: Callable[[], Any],
    constats: list[Constat],
) -> Any:
    try:
        return appel()
    except (ValueError, OSError) as erreur:
        constats.append(
            Constat(
                severite="erreur",
                emplacement=emplacement,
                champ=None,
                regle="SECTION_ILLISIBLE",
                message=f"{nom}: {erreur}",
            )
        )
        return None


def _constats_liens(liens: Liens, constats: list[Constat]) -> None:
    regles = {
        "CIBLE_INCONNUE": "LIEN_VERS_ABSENT",
        "SOI_MEME": "LIEN_SUR_SOI",
        "DOUBLON": "LIEN_EN_DOUBLE",
        "CYCLE": "CYCLE",
    }
    for ecart in liens.ecarts:
        constats.append(
            Constat(
                severite="avertissement",
                emplacement=ecart.tache or "liens",
                champ="depend",
                regle=regles.get(ecart.code, "LIEN_VERS_ABSENT"),
                message=ecart.message,
            )
        )


def _constats_ressources(ressources: Ressources, constats: list[Constat]) -> None:
    regles = {
        "RESSOURCE_INCONNUE": "RESSOURCE_ABSENTE",
        "TACHE_INCONNUE": "TACHE_ABSENTE",
        "CHARGE_HORS_BORNES": "CHARGE_HORS_BORNES",
    }
    for ecart in ressources.ecarts:
        constats.append(
            Constat(
                severite="avertissement",
                emplacement=ecart.ressource or ecart.tache or "ressources",
                champ="allocation",
                regle=regles.get(ecart.code, "RESSOURCE_ABSENTE"),
                message=ecart.message,
            )
        )


def _constats_calendrier(calendrier: CalendrierGan, constats: list[Constat]) -> None:
    for ecart in calendrier.ignores:
        constats.append(
            Constat(
                severite="avertissement",
                emplacement="calendars",
                champ="date",
                regle="FERIE_IGNORE",
                message=f"jour {ecart.jour.isoformat()} sous {ecart.emplacement}: non appliqué",
            )
        )
    if calendrier.base_absente:
        constats.append(
            Constat(
                severite="avertissement",
                emplacement="calendars",
                champ=None,
                regle="CALENDRIER_ABSENT",
                message="calendrier de base absent: semaine du lundi au vendredi retenue",
            )
        )


def _constats_baselines(baselines: Baselines, constats: list[Constat]) -> None:
    from .read_baselines import CODES as CODES_BASELINES

    for ecart in baselines.ecarts:
        if ecart == CODES_BASELINES["AUCUNE_BASELINE"]:
            constats.append(
                Constat(
                    severite="information",
                    emplacement="baselines",
                    champ=None,
                    regle="BASELINE_ABSENTE",
                    message=ecart,
                )
            )
        else:
            constats.append(
                Constat(
                    severite="avertissement",
                    emplacement="baselines",
                    champ="task",
                    regle="BASELINE_TACHE_ABSENTE",
                    message=ecart,
                )
            )


def _constats_extensions(extensions: Extensions, constats: list[Constat]) -> None:
    for extension in extensions.extensions:
        constats.append(
            Constat(
                severite="information",
                emplacement=extension.chemin,
                champ=extension.balise,
                regle="EXTENSION_PRESERVEE",
                message="élément conservé tel quel, non interprété",
            )
        )
    regles = {
        "PORTEE_INCONNUE": "EXTENSION_HORS_SECTION",
        "REFERENCE_INVALIDE": "EXTENSION_REFERENCE_INVALIDE",
    }
    for ecart in extensions.ecarts:
        constats.append(
            Constat(
                severite="avertissement",
                emplacement=ecart.chemin,
                champ=None,
                regle=regles.get(ecart.code, "EXTENSION_HORS_SECTION"),
                message=ecart.message,
            )
        )


def _periode(taches: Taches | None, calendrier: CalendrierGan | None) -> tuple[date | None, date | None]:
    if taches is None:
        return (None, None)
    debuts = [tache.debut for tache in taches.taches if tache.debut is not None]
    if not debuts:
        return (None, None)
    debut = min(debuts)
    fins = []
    for tache in taches.taches:
        if tache.debut is None or tache.duree is None:
            fins.append(tache.debut)
            continue
        if tache.duree == 0:
            fins.append(tache.debut)
            continue
        travail = calendrier.travail if calendrier is not None else None
        if travail is None:
            fins.append(tache.debut)
            continue
        from ..calendar import decaler

        fins.append(decaler(travail, tache.debut, tache.duree - 1))
    fins_valides = [fin for fin in fins if fin is not None]
    return (debut, max(fins_valides) if fins_valides else debut)


def lire_document_importe(chemin: str | Path) -> DocumentImporte:
    """Assembler un document importé et son rapport, sans écrire ni recalculer."""
    fichier = Path(chemin)
    constats: list[Constat] = []
    profil = lire_profil(fichier)

    try:
        document: Document = lire_document(fichier)
    except DocumentRefuse as refus:
        constats.append(
            Constat(
                severite="erreur",
                emplacement=str(fichier.name),
                champ=None,
                regle="FICHIER_ILLISIBLE",
                message=str(refus),
            )
        )
        return DocumentImporte(
            chemin=str(fichier),
            profil=profil,
            projet=None,
            taches=None,
            liens=None,
            calendrier=None,
            ressources=None,
            baselines=None,
            extensions=None,
            constats=tuple(constats),
            cardinalites=MappingProxyType({}),
            periode=(None, None),
            dates_sauvegardees=MappingProxyType({}),
            version_profil=profil.version,
            empreinte=profil.empreinte,
        )

    projet = _section("projet", "project", lambda: lire_projet(fichier, document=document), constats)
    taches = _section("tâches", "tasks", lambda: lire_taches(fichier, document=document), constats)
    liens = _section("liens", "tasks", lambda: lire_liens(fichier, taches=taches), constats) if taches else None
    calendrier = _section("calendrier", "calendars", lambda: lire_calendrier(fichier, document=document), constats)
    ressources = _section(
        "ressources",
        "resources",
        lambda: lire_ressources(fichier, document=document, taches=taches),
        constats,
    )
    baselines = _section(
        "baselines",
        "baselines",
        lambda: lire_baselines(
            fichier,
            document=document,
            taches_connues={tache.id for tache in taches.taches} if taches else None,
        ),
        constats,
    )
    extensions = _section(
        "extensions",
        "project",
        lambda: lire_extensions(
            fichier,
            document=document,
            taches={tache.id for tache in taches.taches} if taches else None,
            ressources={ressource.id for ressource in ressources.ressources} if ressources else None,
        ),
        constats,
    )

    if liens is not None:
        _constats_liens(liens, constats)
    if ressources is not None:
        _constats_ressources(ressources, constats)
    if calendrier is not None:
        _constats_calendrier(calendrier, constats)
    if baselines is not None:
        _constats_baselines(baselines, constats)
    if extensions is not None:
        _constats_extensions(extensions, constats)

    constats.append(
        Constat(
            severite="information",
            emplacement="profil",
            champ="version",
            regle="PROFIL",
            message=f"{profil.nom} {profil.version or ''}".strip(),
        )
    )
    constats.sort(key=lambda constat: (RANG[constat.severite], constat.emplacement, constat.regle))

    periode = _periode(taches, calendrier)
    dates = (
        {tache.id: tache.debut.isoformat() for tache in taches.taches if tache.debut is not None}
        if taches is not None
        else {}
    )
    cardinalites = {
        "taches": len(taches.taches) if taches else 0,
        "jalons": len(taches.jalons()) if taches else 0,
        "liens": len(liens.liens) if liens else 0,
        "ressources": len(ressources.ressources) if ressources else 0,
        "affectations": len(ressources.affectations) if ressources else 0,
        "absences": len(ressources.absences) if ressources else 0,
        "baselines": len(baselines.baselines) if baselines else 0,
        "extensions": len(extensions.extensions) if extensions else 0,
        "constats": len(constats),
    }
    return DocumentImporte(
        chemin=str(fichier),
        profil=profil,
        projet=projet,
        taches=taches,
        liens=liens,
        calendrier=calendrier,
        ressources=ressources,
        baselines=baselines,
        extensions=extensions,
        constats=tuple(constats),
        cardinalites=MappingProxyType(cardinalites),
        periode=periode,
        dates_sauvegardees=MappingProxyType(dates),
        version_profil=profil.version,
        empreinte=profil.empreinte,
    )
