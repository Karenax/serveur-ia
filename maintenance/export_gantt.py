"""Export automatisé d'un planning (GAN-G09).

Entrée : un instantané du contrat de calcul au format JSON, celui que rend
`GET /gantt/state` — un lot peut donc rejouer exactement la révision produite par
le serveur, sans relire la base.

Sortie : une ligne JSON par travail (`etat`, `fichier`, `empreinte`, `code`,
`erreur`), pour qu'un script n'ait pas à lire de la prose.

Codes de sortie : 0 tout est produit, 1 au moins un échec, 2 arguments invalides.

Exemples :

    python maintenance/export_gantt.py --entree etat.json --format csv,pdf --sortie out
    python maintenance/export_gantt.py --entree lot/ --format png --sortie out --periode 2027-02-01:2027-03-31
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "agent"))

from backend.app.services.gantt.domain import ContratInvalide, Instantane  # noqa: E402
from backend.app.services.gantt.reports import jobs  # noqa: E402


def _instantane(chemin: Path) -> Instantane:
    document = json.loads(chemin.read_text(encoding="utf-8"))
    if "instantane" in document and isinstance(document["instantane"], dict):
        document = document["instantane"]
    return Instantane.depuis_dict(document)


def _selection(periode: str | None, colonnes: str | None, titre: str | None) -> dict:
    selection: dict = {}
    if periode:
        debut, _, fin = periode.partition(":")
        selection["debut"] = debut or None
        selection["fin"] = fin or None
    if colonnes:
        selection["colonnes"] = [valeur.strip() for valeur in colonnes.split(",") if valeur.strip()]
    if titre:
        selection["titre"] = titre
    return selection


def _entrees(chemin: Path) -> list[Path]:
    if chemin.is_dir():
        return sorted(chemin.glob("*.json"))
    return [chemin]


def main(argv: list[str] | None = None) -> int:
    analyseur = argparse.ArgumentParser(
        description="Exporte un planning en CSV, tableur, MSPDI, image, HTML ou PDF.")
    analyseur.add_argument("--entree", required=True, type=Path,
                           help="instantané JSON, ou dossier d'instantanés pour un lot")
    analyseur.add_argument("--format", default="csv",
                           help=f"un ou plusieurs formats séparés par virgule : "
                                f"{', '.join(sorted(jobs.FORMATS))}")
    analyseur.add_argument("--sortie", required=True, type=Path,
                           help="dossier où déposer les fichiers produits")
    analyseur.add_argument("--periode", default=None,
                           help="période au format AAAA-MM-JJ:AAAA-MM-JJ (fin incluse)")
    analyseur.add_argument("--colonnes", default=None,
                           help="colonnes du rapport séparées par virgule")
    analyseur.add_argument("--titre", default=None, help="titre du rapport")
    analyseur.add_argument("--projet", default="", help="identifiant de projet")
    analyseur.add_argument("--demandeur", default="maintenance", help="auteur du travail")
    analyseur.add_argument("--differer", action="store_true",
                           help="mettre en file sans exécuter, pour un traitement ultérieur")
    arguments = analyseur.parse_args(argv)

    formats = [valeur.strip() for valeur in arguments.format.split(",") if valeur.strip()]
    inconnus = [valeur for valeur in formats if valeur not in jobs.FORMATS]
    if inconnus or not formats:
        print(json.dumps({"code": "format_inconnu", "formats": inconnus or formats},
                         ensure_ascii=False))
        return 2
    entrees = _entrees(arguments.entree)
    if not entrees:
        print(json.dumps({"code": "entree_absente", "entree": str(arguments.entree)},
                         ensure_ascii=False))
        return 2
    arguments.sortie.mkdir(parents=True, exist_ok=True)
    selection = _selection(arguments.periode, arguments.colonnes, arguments.titre)
    echecs = 0
    for entree in entrees:
        try:
            instantane = _instantane(entree)
        except (ContratInvalide, ValueError, OSError) as erreur:
            echecs += 1
            print(json.dumps({"entree": entree.name, "etat": "echec",
                              "code": "entree_illisible", "erreur": str(erreur)},
                             ensure_ascii=False))
            continue
        for format_ in formats:
            try:
                travail = jobs.enfiler(instantane, format_, projet=arguments.projet,
                                       demandeur=arguments.demandeur,
                                       selection=selection or None,
                                       differer=arguments.differer)
            except ContratInvalide as erreur:
                echecs += 1
                print(json.dumps({"entree": entree.name, "format": format_,
                                  "etat": "echec", "code": "refus",
                                  "erreur": str(erreur)}, ensure_ascii=False))
                continue
            if travail.etat == "termine":
                source = jobs.racine() / travail.id / (travail.nom_fichier or "")
                copie = arguments.sortie / (travail.nom_fichier or "export")
                copie.write_bytes(source.read_bytes())
                ligne = {"entree": entree.name, "format": format_, "etat": "termine",
                         "fichier": str(copie), "octets": travail.octets,
                         "empreinte": travail.empreinte, "revision": travail.revision}
            else:
                if travail.etat == "echec":
                    echecs += 1
                ligne = {"entree": entree.name, "format": format_, "etat": travail.etat,
                         "travail": travail.id, "code": travail.code,
                         "erreur": travail.erreur}
            print(json.dumps(ligne, ensure_ascii=False))
    return 0 if echecs == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
