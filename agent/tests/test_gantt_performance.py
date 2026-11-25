"""Plafonds de temps du planning (GAN-I02).

Les seuils sont volontairement larges : ils attestent qu'aucune opération ne décroche
sur un planning courant, pas une performance de pointe. Les chiffres de référence
sont relevés par `tests/gantt/mesure_performance.py` et consignés dans
`docs/gantt/performance.md`.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from backend.app.services.gantt.domain import ContratInvalide
from backend.app.services.gantt.exchange import csv as csv_exchange
from backend.app.services.gantt.reports import pdf as pdf_report, projection
from backend.app.services.gantt.scheduler import calculer
from backend.app.services.gantt.simulation import simuler

CHEMIN = Path(__file__).parent / "gantt" / "mesure_performance.py"
SPEC = importlib.util.spec_from_file_location("mesure_performance", CHEMIN)
mesure = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mesure)

MESURES_TEST = 3
PLAFOND_CALCUL_MS = 800
PLAFOND_SIMULATION_MS = 3000
PLAFOND_PDF_MS = 8000
PLAFOND_CSV_MS = 800


@pytest.fixture(scope="module")
def base():
    return mesure.instantane(200, liens=100)


def test_calcul_sous_plafond(base):
    releve = mesure.mesurer("calcul", "200 tâches", lambda: calculer(base), mesures=MESURES_TEST)
    assert releve["mesures"] == MESURES_TEST
    assert releve["p95_ms"] < PLAFOND_CALCUL_MS


def test_simulation_sous_plafond(base):
    operations = [{"type": "tache_modifier", "valeurs": {"cle": "1", "avancement": 30}}]
    releve = mesure.mesurer("simulation", "200 tâches", lambda: simuler(base, operations), mesures=MESURES_TEST)
    assert releve["p95_ms"] < PLAFOND_SIMULATION_MS


def test_rapport_et_pdf_sous_plafond(base):
    plan = calculer(base)
    lignes = mesure.lignes_rapport(base, plan)
    rapport = projection.projeter(base.revision, lignes, projection.Selection())
    releve = mesure.mesurer("rapport et PDF", "200 tâches",
                            lambda: pdf_report.generer(rapport, pdf_report.OptionsPdf()),
                            mesures=MESURES_TEST)
    assert releve["p95_ms"] < PLAFOND_PDF_MS


def test_saturation_du_contrat_refusee_avec_message():
    """Au-delà des bornes, le moteur refuse par un message chiffré, sans écriture."""
    hors_bornes = mesure.instantane(2001, liens=0)
    assert hors_bornes.revision > 0
    with pytest.raises(ContratInvalide, match="2000 tâches au plus"):
        calculer(hors_bornes)


def test_saturation_de_simulation_laisse_la_revision_intacte(base):
    """Refus avant écriture : l'instantané reçu garde son empreinte."""
    operations = [{"type": "tache_modifier", "valeurs": {"cle": "1", "avancement": 10}}] * 201
    empreinte = base.empreinte()
    with pytest.raises(ContratInvalide):
        simuler(base, operations)
    assert base.empreinte() == empreinte


def test_csv_sous_plafond(base):
    plan = calculer(base)
    lignes = mesure.lignes_rapport(base, plan)
    releve = mesure.mesurer("CSV", "200 tâches", lambda: csv_exchange.ecrire(lignes), mesures=MESURES_TEST)
    assert releve["p95_ms"] < PLAFOND_CSV_MS
