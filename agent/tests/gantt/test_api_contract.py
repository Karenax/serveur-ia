"""GAN-B06 : jeux JSON du contrat d'API, testés côté Python.

Les mêmes fichiers serviront au client TypeScript : ils ne contiennent que du
JSON, sans identifiant Python. Chaque cas dit son modèle, s'il doit être accepté
ou refusé, et le motif attendu.
"""
import json
from pathlib import Path

from pydantic import ValidationError
import pytest

from backend.app import project_planning_schemas as schemas

JEUX = json.loads((Path(__file__).resolve().parent / "api" / "jeux-commandes.json")
                  .read_text(encoding="utf-8"))


@pytest.mark.parametrize("cas", JEUX, ids=[cas["nom"] for cas in JEUX])
def test_jeu_de_commande(cas):
    modele = getattr(schemas, cas["modele"])
    if cas["attendu"] == "accepte":
        valide = modele.model_validate(cas["charge"])
        assert valide.expected_revision >= 0
        return
    with pytest.raises(ValidationError) as erreur:
        modele.model_validate(cas["charge"])
    motifs = {detail["type"] for detail in erreur.value.errors()}
    assert cas["motif"] in motifs, motifs


def test_toutes_les_commandes_portent_revision_et_demande():
    for nom in dir(schemas):
        modele = getattr(schemas, nom)
        if not isinstance(modele, type) or not nom.startswith("Gantt"):
            continue
        if not issubclass(modele, schemas.GanttCommand):
            continue
        champs = modele.model_fields
        assert "expected_revision" in champs, nom
        assert "request_id" in champs, nom


def test_application_exige_condensat_et_version():
    for nom in dir(schemas):
        modele = getattr(schemas, nom)
        if not isinstance(modele, type) or not issubclass(modele, schemas.GanttPreviewed):
            continue
        champs = modele.model_fields
        assert "expected_preview_sha256" in champs, nom
        assert "engine_version" in champs, nom


def test_aucun_champ_de_droit_dans_les_commandes():
    """Un droit ne vient jamais du corps de la requête (contrat B06, GAN-B07)."""
    # « role » reste autorisé : c'est un rôle métier (Concepteur), pas un droit.
    interdits = {"droits", "droit", "privileges", "operator", "operator_id", "owner"}
    for nom in dir(schemas):
        modele = getattr(schemas, nom)
        if not isinstance(modele, type) or not nom.startswith("Gantt"):
            continue
        if not issubclass(modele, schemas.GanttCommand):
            continue
        assert not (set(modele.model_fields) & interdits), nom


def test_champ_inconnu_refuse_partout():
    with pytest.raises(ValidationError):
        schemas.GanttWeek(lundi=True, inconnu=True)
    with pytest.raises(ValidationError):
        schemas.GanttPreviewResponse(revision=1, engine_version="0.1.0",
                                     preview_sha256="0" * 64, inconnu=True)
