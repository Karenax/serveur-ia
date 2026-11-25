"""Mesure de charge du planning (GAN-I02).

À lancer à la main pour remplir `performance.md` :

    cd agent
    PYTHONPATH=. ../toolchain/agent-python/Scripts/python.exe tests/gantt/mesure_performance.py

Le script imprime une ligne JSON par mesure : opération, taille, p50, p95, maximum.
Aucune écriture n'est faite hors du répertoire temporaire.
"""
from __future__ import annotations

import json
import statistics
import sys
import time
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RACINE))

from backend.app.services.gantt.domain import Instantane  # noqa: E402
from backend.app.services.gantt.exchange import csv as csv_exchange  # noqa: E402
from backend.app.services.gantt.gan import export_service, import_service  # noqa: E402
from backend.app.services.gantt.reports import pdf as pdf_report, projection  # noqa: E402
from backend.app.services.gantt.scheduler import calculer  # noqa: E402
from backend.app.services.gantt.simulation import simuler  # noqa: E402

CALENDRIER = {"semaine": {"lundi": True, "mardi": True, "mercredi": True, "jeudi": True,
                          "vendredi": True, "samedi": False, "dimanche": False},
              "feries": []}
MESURES = 7


def instantane(taches: int, liens: int = 0) -> Instantane:
    document = {
        "format": "kiara.contrat-calcul/1", "version_moteur": "1.0.0", "revision": 1,
        "projet": {"cle": "p", "nom": "Mesure"},
        "calendrier": CALENDRIER,
        "taches": [{"cle": str(rang), "nom": f"Tâche {rang}",
                    "debut": f"2027-{1 + rang % 12:02d}-{1 + rang % 27:02d}",
                    "duree": 1 + rang % 5} for rang in range(1, taches + 1)],
        "liens": [{"predecesseur": str(rang), "successeur": str(rang + 1), "type": 2,
                   "decalage": 0, "fermete": "souple"} for rang in range(1, liens + 1)],
        "ressources": [{"cle": "r1", "nom": "Ada"}],
        "affectations": [{"tache": str(rang), "ressource": "r1"} for rang in range(1, taches + 1)],
        "absences": [],
    }
    return Instantane.depuis_dict(document)


def mesurer(nom: str, taille: str, appel, mesures: int = MESURES) -> dict:
    durees = []
    for _ in range(mesures):
        debut = time.perf_counter()
        appel()
        durees.append((time.perf_counter() - debut) * 1000)
    durees.sort()
    return {"operation": nom, "taille": taille, "mesures": mesures,
            "p50_ms": round(statistics.median(durees), 1),
            "p95_ms": round(durees[int(len(durees) * 0.95) - 1], 1),
            "max_ms": round(durees[-1], 1)}


def lignes_rapport(base: Instantane, plan) -> list[dict]:
    """Lignes prêtes à projeter puis exporter pour un planning calculé."""
    return [{"cle": tache.cle, "nom": tache.nom, "type": tache.type,
             "debut": plan.intervalles[tache.cle].debut.isoformat()
             if tache.cle in plan.intervalles else None,
             "duree": tache.duree, "avancement": tache.avancement}
            for tache in base.taches]


def main() -> int:
    resultats = []
    for taille in (50, 200, 500):
        base = instantane(taille, liens=max(0, taille // 2))
        resultats.append(mesurer("calcul", f"{taille} tâches",
                                 lambda base=base: calculer(base)))
        resultats.append(mesurer(
            "simulation", f"{taille} tâches",
            lambda base=base: simuler(base, [{"type": "tache_modifier",
                                             "valeurs": {"cle": "1", "avancement": 30}}])))
        plan = calculer(base)
        lignes = lignes_rapport(base, plan)
        rapport = projection.projeter(base.revision, lignes, projection.Selection())
        resultats.append(mesurer("rapport et PDF", f"{taille} tâches",
                                 lambda rapport=rapport: pdf_report.generer(
                                     rapport, pdf_report.OptionsPdf())))
        resultats.append(mesurer("CSV", f"{taille} tâches",
                                 lambda lignes=lignes: csv_exchange.ecrire(lignes)))
        fichier = export_service.exporter(base)
        resultats.append(mesurer("export .gan", f"{taille} tâches",
                                 lambda base=base: export_service.exporter(base)))
        resultats.append(mesurer("import .gan", f"{taille} tâches",
                                 lambda fichier=fichier: import_service.lire_contenu(
                                     fichier.contenu)))
        print(json.dumps({"operation": "taille .gan", "taille": f"{taille} tâches",
                          "octets": fichier.taille}, ensure_ascii=False))
    for resultat in resultats:
        print(json.dumps(resultat, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
