"""Parcours de collecte hors production pour la recette de reference.

Une collecte se fait en deux temps, comme la mesure A07 l'a montre :

1. preparer : copier un fichier .gan d'entree dans un dossier de travail sous
   toolchain/, projeter l'entree et ecrire la consigne que l'operateur suivra
   dans GanttProject (ouvrir, Ctrl-S, Ctrl-Q) ;
2. enregistrer : reprendre le fichier que l'application vient de reecrire,
   le projeter, comparer les deux projections et ecrire les ecarts localises.

Rien n'est ecrit dans les dossiers de l'application ni dans une base : la
collecte ne connait que des fichiers. Le dossier de travail est sous
toolchain/, donc hors du depot versionne, et les fichiers ne rejoignent les
fixtures qu'apres relecture.

Usage :
    python collecte.py preparer --entree ../../fixtures/gantt/scheduling/....gan --scenario m3
    python collecte.py enregistrer --scenario m3
    python collecte.py projeter --fichier chemin/vers/fichier.gan
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import sys

import comparaison
import projection

RACINE_PAR_DEFAUT = Path("toolchain") / "collecte" / "a08"

#: Segments interdits dans un chemin de collecte : ils designent l'application
#: en production ou ses donnees, pas un dossier de travail.
SEGMENTS_INTERDITS = ("backend", "storage", "app-data", "kiara-home", "kiara-data")


class CollecteRefusee(ValueError):
    """Dossier de collecte place dans une zone de production."""


def preparer(entree, scenario: str, racine=RACINE_PAR_DEFAUT) -> dict:
    entree = Path(entree)
    if not entree.is_file():
        raise FileNotFoundError(entree)
    dossier = _dossier(scenario, racine)
    dossier.mkdir(parents=True, exist_ok=True)

    copie = dossier / "entree.gan"
    shutil.copyfile(entree, copie)
    projete = projection.depuis_gan(copie)
    projection.ecrire(projete, dossier / "entree.projection.json")

    consigne = dossier / "consigne.txt"
    consigne.write_text(_consigne(entree, copie), encoding="utf-8", newline="\n")

    journal = _journal(dossier)
    journal["preparations"].append({
        "horodatage": _maintenant(),
        "entree": str(entree),
        "sha256": _sha256(copie),
        "empreinte_projection": projection.empreinte(projete),
        "empreinte_planning": projection.empreinte_planning(projete),
    })
    _ecrire_journal(dossier, journal)
    return {
        "dossier": str(dossier),
        "copie": str(copie),
        "consigne": str(consigne),
        "empreinte_projection": projection.empreinte(projete),
        "empreinte_planning": projection.empreinte_planning(projete),
    }


def enregistrer(scenario: str, fichier=None, racine=RACINE_PAR_DEFAUT,
               reference=None) -> dict:
    dossier = _dossier(scenario, racine)
    source = Path(fichier) if fichier else dossier / "sortie.gan"
    if not source.is_file():
        raise FileNotFoundError(
            f"{source} absent : placer le fichier reecrit par l'application, "
            "ou passer --fichier")
    entree = Path(reference) if reference else dossier / "entree.gan"
    if not entree.is_file():
        raise FileNotFoundError(f"{entree} absent : lancer preparer d'abord")
    if reference:
        # Une recollecte se juge contre la sortie deja deposee, pas contre
        # l'entree : c'est la seule facon de prouver que deux executions de
        # l'application donnent le meme planning.
        projection.ecrire(projection.depuis_gan(entree), dossier / "reference.projection.json")

    copie = dossier / "sortie.gan"
    if source.resolve() != copie.resolve():
        shutil.copyfile(source, copie)
    attendue = projection.depuis_gan(entree)
    obtenue = projection.depuis_gan(copie)
    projection.ecrire(obtenue, dossier / "sortie.projection.json")

    ecarts = comparaison.comparer(attendue, obtenue)
    comparaison.ecrire(ecarts, dossier / "ecarts.json")
    (dossier / "ecarts.txt").write_text(comparaison.rapport(ecarts), encoding="utf-8",
                                       newline="\n")

    journal = _journal(dossier)
    journal["enregistrements"].append({
        "horodatage": _maintenant(),
        "reference": str(entree),
        "fichier": str(source),
        "sha256": _sha256(copie),
        "empreinte_projection": projection.empreinte(obtenue),
        "empreinte_planning": projection.empreinte_planning(obtenue),
        "ecarts": len(ecarts),
    })
    _ecrire_journal(dossier, journal)
    return {
        "dossier": str(dossier),
        "ecarts": ecarts,
        "rapport": comparaison.rapport(ecarts),
    }


def projeter(fichier, sortie=None) -> dict:
    fichier = Path(fichier)
    if fichier.suffix.lower() == ".json":
        projete = projection.depuis_json(fichier)
    else:
        projete = projection.depuis_gan(fichier)
    if sortie:
        projection.ecrire(projete, sortie)
    return {"projection": projete, "empreinte": projection.empreinte(projete)}


def _dossier(scenario: str, racine) -> Path:
    if not scenario or "/" in scenario or "\\" in scenario:
        raise ValueError("le scenario est un nom simple, sans separateur")
    racine = Path(racine)
    _verifier_hors_production(racine)
    return racine / scenario


def _verifier_hors_production(racine: Path) -> None:
    resolue = racine.resolve()
    for segment in resolue.parts:
        if segment.lower() in SEGMENTS_INTERDITS:
            raise CollecteRefusee(
                f"{resolue} contient le segment {segment!r} : zone de production, "
                "collecte refusee")
    if (resolue / "agent" / "backend").exists() and "collecte" not in resolue.parts:
        raise CollecteRefusee(
            f"{resolue} est une racine applicative : choisir un dossier de collecte")


def _consigne(entree: Path, copie: Path) -> str:
    return (
        "Collecte de recette de reference\n"
        "\n"
        f"Fichier de travail : {copie}\n"
        f"Fichier d'origine  : {entree}\n"
        "\n"
        "1. Ouvrir le fichier de travail dans GanttProject.\n"
        "2. Attendre la fin du recalcul (le graphe se redessine une fois).\n"
        "3. Enregistrer avec Ctrl-S, sans rien modifier d'autre.\n"
        "4. Fermer avec Ctrl-Q.\n"
        "5. Revenir ici et lancer :\n"
        "\n"
        "   python collecte.py enregistrer --scenario <nom du scenario>\n"
        "\n"
        "Ne pas modifier le projet : la comparaison mesure l'effet du seul\n"
        "enregistrement. Ne jamais collecter sur une base ou un dossier de\n"
        "production.\n"
    )


def _journal(dossier: Path) -> dict:
    chemin = dossier / "journal.json"
    if chemin.is_file():
        return json.loads(chemin.read_text(encoding="utf-8"))
    return {"scenario": dossier.name, "preparations": [], "enregistrements": []}


def _ecrire_journal(dossier: Path, journal: dict) -> None:
    (dossier / "journal.json").write_text(
        json.dumps(journal, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        newline="\n")


def _sha256(chemin: Path) -> str:
    return hashlib.sha256(chemin.read_bytes()).hexdigest()


def _maintenant() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def main(argv=None) -> int:
    analyseur = argparse.ArgumentParser(description=__doc__)
    sous = analyseur.add_subparsers(dest="commande", required=True)

    preparation = sous.add_parser("preparer")
    preparation.add_argument("--entree", required=True)
    preparation.add_argument("--scenario", required=True)
    preparation.add_argument("--racine", default=str(RACINE_PAR_DEFAUT))

    enregistrement = sous.add_parser("enregistrer")
    enregistrement.add_argument("--scenario", required=True)
    enregistrement.add_argument("--fichier")
    enregistrement.add_argument("--reference",
                                help="fichier .gan de reference, au lieu de l'entree")
    enregistrement.add_argument("--racine", default=str(RACINE_PAR_DEFAUT))

    projection_cli = sous.add_parser("projeter")
    projection_cli.add_argument("--fichier", required=True)
    projection_cli.add_argument("--sortie")

    arguments = analyseur.parse_args(argv)
    if arguments.commande == "preparer":
        resultat = preparer(arguments.entree, arguments.scenario, arguments.racine)
        print(json.dumps(resultat, ensure_ascii=False, indent=2))
        return 0
    if arguments.commande == "enregistrer":
        resultat = enregistrer(arguments.scenario, arguments.fichier, arguments.racine,
                               arguments.reference)
        print(resultat["rapport"], end="")
        return 0 if not resultat["ecarts"] else 1
    resultat = projeter(arguments.fichier, arguments.sortie)
    if arguments.sortie:
        print(json.dumps({"sortie": arguments.sortie,
                          "empreinte": resultat["empreinte"]}, ensure_ascii=False, indent=2))
    else:
        print(projection.serialiser(resultat["projection"]), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
