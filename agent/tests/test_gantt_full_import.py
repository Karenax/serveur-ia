"""Import complet d'un .gan : aperçu et opérations (carte GAN-D11)."""
from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from backend.app.services.gantt.gan import import_service
from backend.app.services.gantt.gan.import_service import (
    MAX_OPERATIONS,
    ImportRefuse,
    apercu_import,
    lire_contenu,
)
from backend.app.services.gantt.gan.mapping import ObjetConnu

FIXTURES = Path(__file__).resolve().parents[0] / "fixtures" / "gantt" / "scheduling"


def _contenu(nom: str = "m2-fs-base-entree.gan") -> bytes:
    return (FIXTURES / nom).read_bytes()


def test_apercu_nouveau_produit_des_creations() -> None:
    contenu = _contenu()
    apercu = apercu_import(contenu, mode="nouveau")
    assert apercu.taille == len(contenu)
    assert apercu.empreinte == hashlib.sha256(contenu).hexdigest()
    assert len(apercu.operations) == 3
    assert {operation["type"] for operation in apercu.operations} == {"tache_creer", "lien"}
    premiere = apercu.operations[0]["valeurs"]
    assert premiere["nom"] == "t0"
    assert premiere["debut"] == "2026-11-24"
    assert premiere["duree"] == 3
    assert premiere["cle"] == "c10c3bab5937412c829c2fdd4bcb062a"
    assert apercu.decision_requise is False


def test_apercu_reprend_le_calendrier_du_fichier() -> None:
    """Un fichier dont la semaine diffère produit une opération calendrier (I04-4)."""
    fixtures = Path(__file__).resolve().parents[0] / "fixtures" / "gantt" / "scheduling"
    contenu = (fixtures / "m22-samedi-travaille-entree.gan").read_bytes()
    apercu = apercu_import(contenu, mode="nouveau")
    calendrier = [operation for operation in apercu.operations
                  if operation["type"] == "calendrier"]
    assert len(calendrier) == 1
    assert calendrier[0]["valeurs"]["semaine"][5] is True
    assert apercu.operations[0]["type"] == "calendrier"
    dates = apercu_import(contenu, mode="dates_seules")
    assert all(operation["type"] != "calendrier" for operation in dates.operations)


def test_apercu_fusion_apparie_et_cree() -> None:
    connues = [ObjetConnu(cle="t0-kiara", uid="c10c3bab5937412c829c2fdd4bcb062a", nom="t0", genre="tache")]
    apercu = apercu_import(_contenu(), mode="fusion", connues=connues)
    types = [operation["type"] for operation in apercu.operations]
    assert "tache_modifier" in types
    assert "tache_creer" in types
    modification = next(
        operation for operation in apercu.operations if operation["type"] == "tache_modifier"
    )
    assert modification["valeurs"]["cle"] == "t0-kiara"
    assert modification["valeurs"]["debut"] == "2026-11-24"


def test_mode_dates_seules_ne_cree_rien() -> None:
    connues = [ObjetConnu(cle="t0-kiara", uid="c10c3bab5937412c829c2fdd4bcb062a", nom="t0", genre="tache")]
    apercu = apercu_import(_contenu(), mode="dates_seules", connues=connues)
    assert [operation["type"] for operation in apercu.operations] == ["tache_modifier"]
    assert apercu.proposition.dates_seules is True


def test_fichier_vide_refuse() -> None:
    with pytest.raises(ImportRefuse) as capture:
        lire_contenu(b"")
    assert capture.value.code == "fichier_vide"


def test_fichier_trop_gros_refuse(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(import_service, "LIMITE_OCTETS", 10)
    with pytest.raises(ImportRefuse) as capture:
        lire_contenu(b"x" * 11)
    assert capture.value.code == "fichier_trop_gros"


def test_trop_d_operations_refuse(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(import_service, "MAX_OPERATIONS", 1)
    with pytest.raises(ImportRefuse) as capture:
        apercu_import(_contenu(), mode="nouveau")
    assert capture.value.code == "trop_d_operations"


def test_apercu_serialisable() -> None:
    import json

    apercu = apercu_import(_contenu(), mode="nouveau")
    charge = json.loads(json.dumps(apercu.vers_dict()))
    assert charge["mode"] == "nouveau"
    assert charge["cardinalites"]["taches"] == 2
    assert charge["constats"]
    assert charge["operations"][0]["type"] == "tache_creer"
    assert MAX_OPERATIONS == 200


def test_conservation_source_est_un_champ_historique_sans_ecriture(monkeypatch) -> None:
    from fastapi import HTTPException
    from backend.app.routers import project_gantt_imports as routes

    schema = routes.ImportApplyRequest.model_json_schema()["properties"]["source_conservee"]
    assert schema["default"] is False
    assert schema["deprecated"] is True
    payload = routes.ImportApplyRequest(
        instantane={}, operations=[], request_id="import-123", expected_revision=0,
        expected_preview_sha256="a" * 64, engine_version="kiara-gantt/1", source_conservee=True,
    )
    monkeypatch.setattr(routes.access, "require_ecriture", lambda project_id: None)
    with pytest.raises(HTTPException) as refus:
        routes.apply_import("projet", payload, db=object())
    assert refus.value.status_code == 501


def test_routeur_declare_les_deux_routes() -> None:
    from backend.app.routers.project_gantt_imports import router

    chemins = {route.path for route in router.routes}
    assert "/api/v1/projects/{project_id}/gantt/imports/preview" in chemins
    assert "/api/v1/projects/{project_id}/gantt/imports/apply" in chemins


def test_contenu_lu_garde_le_profil() -> None:
    document = lire_contenu(_contenu())
    assert document.profil.nom == "ganttproject-3"
    assert document.cardinalites["taches"] == 2


def test_apercu_signale_les_baselines_non_importees() -> None:
    contenu = (
        b'<?xml version="1.0" encoding="UTF-8"?>'
        b'<project version="3.3.3330" locale="fr_FR">'
        b'<tasks><task id="0" name="A" start="2027-01-04" duration="2" complete="0" expand="true"/></tasks>'
        b'<baselines><baseline id="1" name="Version initiale" date="2026-12-01">'
        b'<task id="0" start="2027-01-04" duration="2" complete="0"/></baseline></baselines>'
        b"</project>"
    )
    apercu = apercu_import(contenu, mode="nouveau")
    assert any("baseline(s) lue(s)" in ligne for ligne in apercu.rapport)
