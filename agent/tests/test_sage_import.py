import json

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.main import app
from backend.app.db import SessionLocal
from backend.app.models import SageAchat, SageBatch, SagePointage
from backend.app.routers import sage as sage_router
from backend.app.services import xproji

PURCHASES = "Affaire;Fournisseur;Designation\n{code};Société;Pompe\n"
TIMES = " affaire ;Nom;Heures\n {code} ;André;7,25\n"


def sage_files(code, purchases=PURCHASES, times=TIMES):
    return {
        "achats": ("achats.csv", purchases.format(code=code).encode("utf-8-sig"), "text/csv"),
        "pointages": ("pointages.csv", times.format(code=code).encode("cp1252"), "text/csv"),
    }


@pytest.fixture
def sage_exports(tmp_path, monkeypatch):
    monkeypatch.delenv("AGENT_OPERATOR_PROJECT_IDS", raising=False)
    monkeypatch.setenv("AGENT_OPERATOR_ROLE", "owner")
    client = TestClient(app)
    # Legacy Sage batches are global. Reset only the already isolated test DB.
    with SessionLocal() as db:
        for model in (SageAchat, SagePointage, SageBatch):
            db.query(model).delete()
        db.commit()

    def create_project(suffix):
        code = f"SAGE-{tmp_path.name}-{suffix}"
        response = client.post("/api/v1/projects", json={"code": code, "title": code})
        assert response.status_code == 201, response.text
        return code, response.json()["id"]

    code, project_id = create_project("principal")
    _, other_id = create_project("autre")
    return client, code, project_id, other_id


def test_latest_sage_invoices_are_available_in_the_correct_project(sage_exports, monkeypatch):
    client, code, project_id, other_id = sage_exports
    response = client.post("/api/v1/sage/run", files=sage_files(code))
    assert response.status_code == 200, response.text
    assert response.json()["total_rows"] == 2
    assert [source["file_name"] for source in response.json()["sources"]] == ["achats.csv", "pointages.csv"]
    assert [source["folder"] for source in response.json()["sources"]] == ["Achats", "Pointages"]
    assert client.get("/api/v1/sage/status").json()["batch"]["root_path"] == ""
    assert client.get("/api/v1/sage/status").json()["batch"]["root_path"] == ""

    purchases = client.get(f"/api/v1/projects/{project_id}/purchases").json()
    assert purchases["count"] == 1
    assert purchases["rows"][0]["supplier"] == "Société"
    times = client.get(f"/api/v1/projects/{project_id}/time-tracking").json()
    assert times["total_hours"] == 7.25
    assert times["entries"][0]["person"] == "André"
    assert client.get(f"/api/v1/projects/{other_id}/purchases").json()["rows"] == []
    assert client.get(f"/api/v1/projects/{other_id}/time-tracking").json()["entries"] == []

    monkeypatch.setenv("AGENT_OPERATOR_ROLE", "editor")
    monkeypatch.setenv("AGENT_OPERATOR_PROJECT_IDS", json.dumps([project_id]))
    assert client.get(f"/api/v1/projects/{project_id}/purchases").status_code == 200
    assert client.get(f"/api/v1/projects/{other_id}/purchases").status_code == 404
    assert client.get(f"/api/v1/projects/{other_id}/time-tracking").status_code == 404
    assert client.post("/api/v1/sage/run", files=sage_files(code)).status_code == 403


@pytest.mark.parametrize("role,has_project", [("owner", True), ("editor", True), ("reader", False)])
def test_sage_promotion_and_global_details_refused_to_scoped_accounts(sage_exports, monkeypatch, role, has_project):
    client, code, project_id, _ = sage_exports
    accepted = client.post("/api/v1/sage/run", files=sage_files(code))
    assert accepted.status_code == 200
    monkeypatch.setenv("AGENT_OPERATOR_ROLE", role)
    monkeypatch.setenv("AGENT_OPERATOR_PROJECT_IDS", json.dumps([project_id] if has_project else []))

    result = client.post("/api/v1/sage/run", files=sage_files("AUTRE"))
    assert result.status_code == 403, result.text
    status = client.get("/api/v1/sage/status")
    assert status.status_code == 200, status.text
    assert status.json() == {"can_import": False, "batch": None, "sources": []}
    with SessionLocal() as db:
        assert db.query(SageBatch).count() == 1
        assert db.query(SageBatch).one().id == accepted.json()["id"]
    assert client.get("/api/v1/sage/config").status_code == 403
    assert client.put("/api/v1/sage/config", json={"root_path": "X:/recette"}).status_code == 403


def test_legacy_post_without_multipart_requires_an_updated_client(sage_exports):
    client, code, _, _ = sage_exports
    previous = client.get("/api/v1/sage/status").json()["batch"]
    response = client.post("/api/v1/sage/run")
    assert response.status_code == 410, response.text
    assert "Mettez Kiara à jour" in response.json()["detail"]
    assert "sélectionnez" in response.json()["detail"].lower()
    assert client.get("/api/v1/sage/status").json()["batch"] == previous


def test_restart_closes_interrupted_sage_batches_and_retains_previous_data(sage_exports):
    from backend.app.db import SessionLocal
    from backend.app.models import SageBatch

    client, code, project_id, _ = sage_exports
    completed = client.post("/api/v1/sage/run", files=sage_files(code)).json()["id"]
    with SessionLocal() as db:
        interrupted = SageBatch(status="running")
        db.add(interrupted)
        db.commit()
        sage_router.recover_interrupted(db)
        assert db.get(SageBatch, completed).status == "success"
        assert interrupted.status == "interrupted" and interrupted.finished_at
    assert client.get(f"/api/v1/projects/{project_id}/purchases").json()["count"] == 1


def test_configured_path_is_still_proposed_without_being_opened(sage_exports, tmp_path):
    client, code, _, _ = sage_exports
    missing = tmp_path / "partage-absent"
    assert client.put("/api/v1/sage/config", json={"root_path": str(missing)}).status_code == 200
    assert client.get("/api/v1/sage/config").json()["root_path"] == str(missing)
    assert client.post("/api/v1/sage/run", files=sage_files(code)).status_code == 200


@pytest.mark.parametrize("bad_name", ["../achats.csv", "dossier\\achats.csv", "achats.txt"])
def test_rejected_file_name_never_touches_the_filesystem(sage_exports, tmp_path, bad_name):
    client, code, project_id, _ = sage_exports
    previous = client.get("/api/v1/sage/status").json()["batch"]
    decoy = tmp_path / "achats.csv"
    decoy.write_text("sentinelle", encoding="utf-8")
    files = sage_files(code)
    files["achats"] = (bad_name, files["achats"][1], "text/csv")
    response = client.post("/api/v1/sage/run", files=files)
    assert response.status_code == 422, response.text
    assert decoy.read_text(encoding="utf-8") == "sentinelle"
    assert client.get("/api/v1/sage/status").json()["batch"] == previous
    assert client.get(f"/api/v1/projects/{project_id}/purchases").json()["rows"] == []


@pytest.mark.parametrize("bad_name", ["achats\x00.csv", "achats\n.csv", "achats\x7f.csv", ".csv",
                                      "C:\\temp\\achats.csv"])
def test_control_characters_in_file_name_are_rejected(bad_name):
    upload = type("Upload", (), {"filename": bad_name})()
    with pytest.raises(HTTPException) as denied:
        sage_router._validated_file_name(upload, "achats")
    assert denied.value.status_code == 422


def test_combined_file_size_is_bounded(sage_exports, monkeypatch):
    client, code, _, _ = sage_exports
    previous = client.get("/api/v1/sage/status").json()["batch"]
    monkeypatch.setattr(sage_router, "DOCUMENT_IMPORT_BYTES", 10)
    response = client.post("/api/v1/sage/run", files=sage_files(code))
    assert response.status_code == 413, response.text
    assert client.get("/api/v1/sage/status").json()["batch"] == previous


def test_replacing_nonempty_sage_source_with_zero_requires_same_files_and_snapshot(sage_exports):
    client, code, project_id, _ = sage_exports
    endpoint = "/api/v1/sage/run"
    assert client.post(endpoint, files=sage_files(code)).status_code == 200
    def empty():
        return sage_files(code, purchases="Affaire;Fournisseur\n")
    response = client.post(endpoint, files=empty())
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert [(item["previous_rows"], item["rows"]) for item in detail["sources"]] == [(1, 0), (1, 1)]
    stored_preview = client.get('/api/v1/sage/status').json()
    assert stored_preview['batch']['status'] == 'confirmation_required'
    assert stored_preview['sources'] == detail['sources']
    assert client.get(f"/api/v1/projects/{project_id}/purchases").json()["count"] == 1
    assert client.post(endpoint, files=sage_files(code)).status_code == 200
    stale = client.post(endpoint, files=empty(), data={"confirmation": detail["confirmation"]})
    assert stale.status_code == 409
    accepted = client.post(endpoint, files=empty(), data={"confirmation": stale.json()["detail"]["confirmation"]})
    assert accepted.status_code == 200
    assert client.get(f"/api/v1/projects/{project_id}/purchases").json()["count"] == 0


@pytest.mark.parametrize(("invalid_export", "message"), [
    ("Affaire,Nom,Heures\n{code},André,7\n", "ligne 1 : colonne Affaire manquante"),
    ("Affaire;Nom;Nom;Heures\n{code};André;André;7\n", "ligne 1 : noms de colonnes en double"),
    ('Affaire;Nom;Heures\n{code};"André\nTest";7\n{code};"inachevé\n', "ligne 4 : format CSV invalide"),
    ("Affaire;Nom;Heures\n{code};André\n", "ligne 2 : 2 colonnes au lieu de 3"),
])
def test_invalid_sage_export_preserves_the_previous_batch(sage_exports, invalid_export, message):
    client, code, project_id, _ = sage_exports
    assert client.post("/api/v1/sage/run", files=sage_files(code)).status_code == 200
    files = sage_files(code)
    files["achats"] = ("achats.csv", f"Affaire;Fournisseur\n{code};Nouveau\n".encode("utf-8"), "text/csv")
    files["pointages"] = ("pointages.csv", invalid_export.format(code=code).encode("utf-8"), "text/csv")

    response = client.post("/api/v1/sage/run", files=files)
    assert response.status_code == 422, response.text
    detail = response.json()["detail"]
    assert detail.startswith(f"pointages.csv, {message}")
    batch = client.get("/api/v1/sage/status").json()["batch"]
    assert batch["status"] == "failed"
    assert batch["finished_at"]
    assert batch["error_message"] == detail
    assert batch["root_path"] == ""
    assert client.get(f"/api/v1/projects/{project_id}/purchases").json()["rows"][0]["supplier"] == "Société"
    assert client.get(f"/api/v1/projects/{project_id}/time-tracking").json()["total_hours"] == 7.25


def dated_files(code, day, **kwargs):
    files = sage_files(code, **kwargs)
    return {key: (f"{key.upper()}_XPL_{day}.csv", value[1], value[2]) for key, value in files.items()}


def test_dated_sage_pointages_have_per_project_proof_and_replay_stable(sage_exports):
    from datetime import datetime, timezone

    client, code, project_id, other_id = sage_exports
    endpoint = "/api/v1/sage/run"
    due = datetime(2026, 12, 8, 12, tzinfo=timezone.utc)
    times = ("Affaire;Nom collab;Date pointage;Durée pointage;Planifié / réel;Pointage validé\n"
             "{code};A;2026-12-07;3,50;Réelle;Oui\n"
             "{code};A;2026-12-07;9;Planifiée;Oui\n"
             "{code};B;2026-12-07;2;Réelle;Non\n")
    files = dated_files(code, "2026-12-08", times=times)
    initial = client.post(endpoint, files=files)
    assert initial.status_code == 200
    with SessionLocal() as db:
        before = xproji.project_time_totals(db, [project_id, other_id], now=due)
    assert before[project_id]['booked_hours'] == 5.5
    assert before[project_id]['validated_hours'] == 3.5
    assert before[project_id]['provisional_hours'] == 2.0
    assert before[project_id]['source_health']['source_date'] == "2026-12-08"
    assert before[project_id]['source_health']['status'] == "current"
    assert before[other_id]['booked_hours'] is None
    assert client.post(endpoint, files=files).json()["unchanged"] is True
    assert client.post(endpoint, files=dated_files(code, "2026-12-07")).status_code == 409
    assert client.post(endpoint, files=dated_files(code, "2099-12-08")).status_code == 422
    with SessionLocal() as db:
        assert xproji.project_time_totals(db, [project_id, other_id], now=due) == before


def test_sage_affair_loss_not_a_silent_global_replacement(sage_exports):
    client, code, project_id, _ = sage_exports
    endpoint = "/api/v1/sage/run"
    assert client.post(endpoint, files=sage_files(code)).status_code == 200
    reduced = client.post(endpoint, files=sage_files("AUTRE"))
    assert reduced.status_code == 409
    assert [item["missing_projects"] for item in reduced.json()["detail"]["sources"]] == [1, 1]
    assert client.get(f"/api/v1/projects/{project_id}/purchases").json()["count"] == 1
    assert client.get(f"/api/v1/projects/{project_id}/time-tracking").json()["total_hours"] == 7.25
