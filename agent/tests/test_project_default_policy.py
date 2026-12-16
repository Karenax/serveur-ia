"""Politique de suivi par défaut : les nouveaux projets actifs démarrent en mode observation et propositions."""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app
from backend.app.db import SessionLocal
from backend.app.models import Project
from backend.app.project_autonomy_models import ProjectAutonomyControl, ProjectAutonomyState
from backend.app.services.project_autonomy import initialize_policy

client = TestClient(app)


def _code(prefix="AUT"):
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def _state(project_id):
    with SessionLocal() as db:
        return db.get(ProjectAutonomyState, project_id)


def test_new_active_project_starts_in_propose():
    created = client.post("/api/v1/projects", json={"code": _code(), "title": "Suivi par défaut"})
    assert created.status_code == 201
    project_id = created.json()["id"]

    state = _state(project_id)
    assert (state.mode, state.paused) == ("propose", False)
    with SessionLocal() as db:
        controls = db.query(ProjectAutonomyControl).filter_by(project_id=project_id).all()
        assert [(row.action, row.mode) for row in controls] == [("policy", "propose")]
    assert client.get(f"/api/v1/projects/{project_id}/autonomy").json()["mode"] == "propose"


def test_imported_active_project_starts_in_propose():
    code = _code("AUT-IMP")
    data = {"format": "minipilot-export", "project": {"code": code, "title": "Restauration fictive"}}
    imported = client.post("/api/v1/projects/import-json", json={"data": data, "code": code})
    assert imported.status_code == 201
    assert _state(imported.json()["id"]).mode == "propose"


def test_folder_creation_starts_in_propose_once():
    folder = f"00 - AUT{uuid.uuid4().hex[:8].upper()}LT-A - Dossier par defaut"
    created = client.post("/api/v1/projects", json={"folder_name": folder})
    assert created.status_code == 201, created.text
    project_id = created.json()["id"]
    assert _state(project_id).mode == "propose"
    with SessionLocal() as db:
        assert db.query(ProjectAutonomyControl).filter_by(project_id=project_id).count() == 1


def test_inactive_project_and_unavailable_server_keep_default_off():
    paused = client.post("/api/v1/projects", json={
        "code": _code("AUT-PAUSE"), "title": "Projet en pause", "status": "paused"})
    assert paused.status_code == 201
    project_id = paused.json()["id"]
    assert _state(project_id) is None
    assert client.patch(f"/api/v1/projects/{project_id}", json={"status": "active"}).status_code == 200
    assert _state(project_id).mode == "propose"

    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("AGENT_PROJECT_AUTONOMY_ENABLED", "0")
        off = client.post("/api/v1/projects", json={"code": _code("AUT-OFF"), "title": "Serveur sans moteur"})
    assert off.status_code == 201
    assert _state(off.json()["id"]) is None


def test_existing_explicit_choice_is_preserved():
    project_id = f"explicit-{uuid.uuid4().hex[:8]}"
    with SessionLocal() as db:
        db.add(Project(id=project_id, code=_code("AUT-EXP"), title="Choix explicite"))
        db.add(ProjectAutonomyState(project_id=project_id, mode="off", paused=False, revision=3))
        db.commit()
        initialize_policy(db, project_id, "active")
        db.commit()
    with SessionLocal() as db:
        assert db.get(ProjectAutonomyState, project_id).mode == "off"
        assert db.query(ProjectAutonomyControl).filter_by(project_id=project_id).count() == 0
