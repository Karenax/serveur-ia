import json
import re

from fastapi.testclient import TestClient

from backend.app.db import Base, SessionLocal as ERP, engine, init_db
from backend.app.models import Milestone
from app.main import app


def setup_function(_):
    Base.metadata.drop_all(bind=engine)
    init_db()


def test_health():
    c = TestClient(app)
    r = c.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_projects_crud_and_cdc():
    c = TestClient(app)
    p = c.post("/api/v1/projects", json={"code": "PRJ-001", "title": "Machine test"}).json()
    assert p["id"]
    t = c.post(f"/api/v1/projects/{p['id']}/tasks", json={"title": "Plans BE"}).json()
    assert t["id"]
    bad = c.post(f"/api/v1/projects/{p['id']}/cdc/items", json={
        "kind": "nope", "title": "x", "source_quote": "y", "physical_page": 1})
    assert bad.status_code == 400
    ok = c.post(f"/api/v1/projects/{p['id']}/cdc/items", json={
        "kind": "function", "title": "Assemblage", "source_quote": "la machine assemble", "physical_page": 2})
    assert ok.status_code == 201


def test_transfer_be():
    c = TestClient(app)
    p = c.post("/api/v1/projects", json={"code": "PRJ-TR", "title": "Transfert"}).json()
    empty = c.post(f"/api/v1/projects/{p['id']}/cdc/transfer")
    assert empty.status_code == 400
    c.post(f"/api/v1/projects/{p['id']}/cdc/items", json={
        "kind": "constraint", "title": "Cadence", "source_quote": "cadence 100/h", "physical_page": 1})
    assert c.post(f"/api/v1/projects/{p['id']}/cdc/transfer").status_code == 409
    tr = c.post(f"/api/v1/projects/{p['id']}/cdc/transfer?draft=true").json()
    assert tr["items"] == 1
    assert "Réponse technique du BE" in tr["markdown"]


def test_portfolio_and_sources():
    c = TestClient(app)
    p = c.post("/api/v1/projects", json={"code": "PRJ-PF", "title": "Portfolio"}).json()
    pf = c.get("/api/v1/portfolio").json()
    row = [r for r in pf if r["id"] == p["id"]][0]
    assert row["taches"] == "0/0"
    assert row["corrections"] == 0
    # A new project no longer seeds workflow milestones, and the portfolio no
    # longer projects a current milestone or deadline.
    assert not {'jalon_en_cours', 'jalon_echeance'} & set(row)
    with ERP() as db:
        assert db.query(Milestone).filter_by(project_id=p["id"]).count() == 0
    assert c.get(f"/api/v1/projects/{p['id']}/planning/items/milestones").status_code == 422
    # The milestone write endpoints were removed with the planning domain.
    assert c.post(f"/api/v1/projects/{p['id']}/milestones",
                  json={"title": "J1", "due_date": "2027-01-15"}).status_code in (404, 405)
    # upload d'un mini PDF -> source enregistrée
    from pypdf import PdfWriter
    import io

    buf = io.BytesIO()
    w = PdfWriter()
    w.add_blank_page(200, 200)
    w.write(buf)
    buf.seek(0)
    up = c.post(f"/api/v1/projects/{p['id']}/cdc/sources/upload",
                files={"file": ("cdc.pdf", buf.read(), "application/pdf")}).json()
    assert up["status"] in ("ready", "review_required")
    srcs = c.get(f"/api/v1/projects/{p['id']}/cdc/sources").json()
    assert len(srcs) == 1
    assert srcs[0]["revision"] == "R1"


def test_network_links():
    c = TestClient(app)
    p = c.post("/api/v1/projects", json={"code": "PRJ-NET", "title": "Réseau"}).json()
    links = c.get(f"/api/v1/projects/{p['id']}/network-links").json()
    assert [link["code"] for link in links] == ["offre", "dernier_tdao", "dernier_tdsp"]
    assert all(link["required"] for link in links)
    # chemin UNC sur le lien offre
    payload = [{"code": link["code"], "libelle": link["libelle"],
                "chemin": "\\\\srv\\affaires\\PRJ-NET\\offre" if link["code"] == "offre" else link["chemin"]}
               for link in links]
    saved = c.put(f"/api/v1/projects/{p['id']}/network-links", json={"liens": payload}).json()
    assert [link for link in saved if link["code"] == "offre"][0]["chemin"] == "\\\\srv\\affaires\\PRJ-NET\\offre"
    assert {link['code']: link['id'] for link in saved if link['code'] != 'offre'} == {
        link['code']: link['id'] for link in links if link['code'] != 'offre'
    }
    # doublon -> 409
    dup = c.put(f"/api/v1/projects/{p['id']}/network-links",
                json={"liens": payload + [{"code": "offre", "libelle": "bis", "chemin": None}]})
    assert dup.status_code == 409
    # lien obligatoire supprimé -> 400
    missing = c.put(f"/api/v1/projects/{p['id']}/network-links",
                    json={"liens": [link for link in payload if link["code"] != "offre"]})
    assert missing.status_code == 400
    # ouverture : chemin vide -> 422 (validation, aucun appel OS)
    assert c.post("/api/v1/open-path", json={"path": ""}).status_code == 422


def test_project_creation_provisions_its_private_client_directory(tmp_path, monkeypatch):
    root = tmp_path / "clients"
    monkeypatch.setenv("AGENT_DOCUMENT_PROJECT_ROOT", json.dumps(str(root)))
    client = TestClient(app)
    payload = {"code": "PRJ-CLIENT", "title": "Dossier client"}

    assert client.post("/api/v1/projects", json=payload).status_code == 503
    assert not client.get("/api/v1/project-catalogue").json()
    assert not any(row['code'] == payload['code'] for row in client.get('/v1/projects').json())
    root.mkdir()
    response = client.post("/api/v1/projects", json=payload)
    assert response.status_code == 201
    project_id = response.json()["id"]
    assert client.get(f"/api/v1/projects/{project_id}/brain").json()['linked']

    folder = root / project_id
    (link,) = [row for row in client.get(f"/api/v1/projects/{project_id}/network-links").json()
               if row["code"] == "dossier_client_kiara"]
    assert folder.is_dir()
    assert link["chemin"] == str(folder)


def test_new_project_can_immediately_create_a_meeting(monkeypatch):
    from uuid import uuid4
    from app.db import SessionLocal
    from app.services.settings_service import get_section, save_section

    monkeypatch.setenv('AGENT_MEETING_SESSIONS_ENABLED', '1')
    with SessionLocal() as db:
        save_section(db, 'foresight', {**get_section(db, 'foresight'), 'enabled': True})
    client = TestClient(app)
    project = client.post('/api/v1/projects', json={'code': 'NEW-MEETING', 'title': 'Projet réunion'})
    assert project.status_code == 201, project.text
    project_id = project.json()['id']
    link = client.get(f'/api/v1/projects/{project_id}/brain').json()
    assert link['linked']
    meeting = client.post('/api/v1/meeting-sessions', json={
        'command_id': str(uuid4()), 'project_id': project_id, 'title': 'Première réunion',
    })
    assert meeting.status_code in (200, 201), meeting.text
    assert meeting.json()['brain_project_id'] == link['brain_project_id']


def test_import_without_knowledge_provisions_a_private_space():
    client = TestClient(app)
    legacy = client.post('/api/v1/projects/import-json', json={'data': {
        'format': 'minipilot-export', 'project': {'code': 'NEW-LEGACY', 'title': 'Ancienne affaire'},
    }})
    assert legacy.status_code == 201, legacy.text
    original = legacy.json()['id']
    linked = client.get(f'/api/v1/projects/{original}/brain').json()
    assert linked['linked']
    assert client.delete(f'/api/v1/projects/{original}/brain').status_code == 200
    archived = client.get(f'/api/v1/projects/{original}/export').json()
    assert archived['brain'] is None
    restored = client.post('/api/v1/projects/import-json', json={'data': archived, 'code': 'NEW-RESTORE'})
    assert restored.status_code == 201, restored.text
    memory = client.get(f"/api/v1/projects/{restored.json()['id']}/brain").json()
    assert memory['linked'] and memory['brain_project_id'] != linked['brain_project_id']


def test_financial_endpoints_are_removed_but_hours_remain():
    c = TestClient(app)
    p = c.post("/api/v1/projects", json={"code": "PRJ-OF", "title": "Technique"}).json()
    item = c.post(f"/api/v1/projects/{p['id']}/cdc/items", json={
        "kind": "function", "title": "Montage", "source_quote": "montage sur site"}).json()
    assert c.patch(f"/api/v1/projects/{p['id']}/cdc/items/{item['id']}", json={"estimated_hours": 10}).status_code == 200
    assert c.post(f"/api/v1/projects/{p['id']}/offer", json={}).status_code == 404
    assert c.patch(f"/api/v1/projects/{p['id']}", json={"hourly_rate": 100}).status_code == 422
    assert c.get(f"/api/v1/projects/{p['id']}/cdc/items").json()[0]["estimated_hours"] == 10


def _make_tdao(path):
    from openpyxl import Workbook

    wb = Workbook()
    accueil = wb.active
    accueil.title = "Accueil"
    accueil["E6"] = "OFF-001"
    accueil["E8"] = "AIRB26LTx0000-A"
    accueil["E10"] = "Machine de test"
    accueil["K6"] = "Airbus"
    heures = wb.create_sheet("Budget")
    heures["J135"] = "TOTAL HEURES PREVUES"
    heures["J138"] = 100
    heures["K138"] = 24
    heures["N123"] = 47772
    wb.save(path)


def test_import_windows_folder_selection_without_server_share(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_DOCUMENT_ROOTS", "[]")
    workbook = tmp_path / "TDAO.xlsx"
    _make_tdao(workbook)
    name = "00 - AIRB26LTx0000-A - Montage"
    original = rf"V:\\Affaires\\{name}"
    form = {"folder_name": name, "folder_reference": original}
    files = {"tdao": ("BE/TDAO.xlsx", workbook.read_bytes())}
    client = TestClient(app)
    assert client.post("/api/v1/projects/scan", json={"folder": original}).status_code == 409
    preview = client.post("/api/v1/projects/scan-selection", data=form, files=files)
    assert preview.status_code == 200, preview.text
    assert preview.json()["budget_h"] == 124
    assert preview.json()["client_name"] == "Airbus"
    assert preview.json()["tdao_file"].endswith(r"BE\TDAO.xlsx")
    created = client.post("/api/v1/projects/import-selection",
                          data={**form, "code": "TEST-SELECTION", "title": "Montage vérifié"}, files=files)
    assert created.status_code == 201, created.text
    assert created.json()["budget_lines"] == 2
    assert created.json()["title"] == "Montage vérifié"
    links = client.get(f"/api/v1/projects/{created.json()['id']}/network-links").json()
    assert {row["code"] for row in links} >= {"affaire", "dernier_tdao"}
    assert client.post("/api/v1/projects/import-selection", data={**form, "code": "TEST-SELECTION"},
                       files=files).status_code == 409
    assert client.post("/api/v1/projects/scan-selection", data=form,
                       files={"tdao": ("../TDAO.xlsx", workbook.read_bytes())}).status_code == 400
    no_workbook = client.post("/api/v1/projects/import-selection",
                              data={"folder_name": "Dossier sans classeur", "code": "TEST-SELECTION-SANS-TDAO"})
    assert no_workbook.status_code == 201, no_workbook.text
    assert no_workbook.json()["budget_lines"] == 0


def test_create_network_project_before_workstation_analysis_and_enrich_from_sage(tmp_path, monkeypatch):
    from backend.app.db import SessionLocal
    from backend.app.models import Project, SageAchat, SagePointage
    from openpyxl import load_workbook

    monkeypatch.setenv("AGENT_PROJECT_FILES_ON_CLIENT", "1")
    monkeypatch.setenv("AGENT_DOCUMENT_ROOTS", "[]")
    code = "AIRB26LTI743372-A"
    name = f"01 - {code} - Montage"
    folder = rf"V:\Affaires\{name}"
    with SessionLocal() as db:
        db.add_all([
            SageAchat(batch_id="recette", affaire=f" {code.lower()} ",
                      payload=json.dumps({"N° offre": "OF-007", "Nom client": "Airbus", "Fournisseur": "Autre"})),
            SagePointage(batch_id="recette", affaire=code,
                         payload=json.dumps({"Numéro d’offre": "of-007", "Client": "AIRBUS"})),
            SageAchat(batch_id="recette", affaire=code + "-EXT",
                      payload=json.dumps({"Numéro d’offre": "INEXACT", "Client": "Autre"})),
        ])
        db.commit()
    c = TestClient(app)
    created = c.post("/api/v1/projects", json={"folder_name": name, "folder_reference": folder})
    assert created.status_code == 201, created.text
    project = created.json()
    assert (project["code"], project["title"], project["offer_number"], project["client_name"]) == (
        code, "Montage", "OF-007", "Airbus",
    )
    base = f"/api/v1/projects/{project['id']}"
    links_before = {link["code"]: link["chemin"] for link in c.get(base + "/network-links").json()}
    assert links_before == {"affaire": folder, "offre": None, "dernier_tdao": None, "dernier_tdsp": None}
    assert c.get(base + "/folder-analysis").json() == {"folder": folder}

    tdao = tmp_path / "TDAO.xlsx"
    _make_tdao(tdao)
    workbook = load_workbook(tdao)
    workbook["Accueil"]["E8"] = code
    workbook.save(tdao)
    workbook.close()
    form = {"folder_name": name, "folder_reference": folder, "tdao_path": "BE/TDAO.xlsx",
            "tdsp_path": "Suivi/TDSP.xls", "offer_path": "Contrat/Offre 007.pdf"}
    files = {"tdao": ("BE/TDAO.xlsx", tdao.read_bytes())}
    wrong = c.post(base + "/folder-analysis", data={**form, "folder_reference": rf"V:\Autre\{name}"}, files=files)
    assert wrong.status_code == 409
    escape = c.post(base + "/folder-analysis", data={**form, "offer_path": "../offre.pdf"}, files=files)
    assert escape.status_code == 400
    for _ in range(2):
        complete = c.post(base + "/folder-analysis", data=form, files=files)
        assert complete.status_code == 200, complete.text
        assert set(complete.json()["links"]) == {"offre", "dernier_tdao", "dernier_tdsp"}
    links_after = {link["code"]: link["chemin"] for link in c.get(base + "/network-links").json()}
    assert links_after["dernier_tdao"] == folder + r"\BE\TDAO.xlsx"
    assert links_after["dernier_tdsp"] == folder + r"\Suivi\TDSP.xls"
    assert links_after["offre"] == folder + r"\Contrat\Offre 007.pdf"
    assert len(c.get(base + "/cdc/items").json()) == 2
    with SessionLocal() as db:
        stored = db.get(Project, project["id"])
        assert (stored.offer_number, stored.client_name, stored.tdao_budget_h) == ("OF-007", "Airbus", 124)


def test_network_project_skips_conflicting_sage_values_and_keeps_links_for_unreadable_files():
    from backend.app.db import SessionLocal
    from backend.app.models import SageAchat

    code = "AIRB26LTI743373-A"
    with SessionLocal() as db:
        for offer in ("OFF-A", "OFF-B"):
            db.add(SageAchat(batch_id="recette", affaire=code,
                             payload=json.dumps({"N° offre": offer, "Intitulé affaire": "Sujet Sage"})))
        db.commit()
    c = TestClient(app)
    folder = rf"V:\Affaires\{code}"
    created = c.post("/api/v1/projects", json={"folder_name": code, "folder_reference": folder})
    assert created.status_code == 201, created.text
    assert created.json()["offer_number"] == ""
    assert created.json()["title"] == "Sujet Sage"
    base = f"/api/v1/projects/{created.json()['id']}"
    result = c.post(base + "/folder-analysis",
                    data={"folder_name": code, "folder_reference": folder, "tdao_path": "TDAO.xlsx"},
                    files={"tdao": ("TDAO.xlsx", b"Fichier illisible")})
    assert result.status_code == 200, result.text
    assert result.json()["links"] == ["dernier_tdao"]
    assert "illisible" in result.json()["warnings"][0]


def test_scan_and_import(tmp_path, monkeypatch):
    root = tmp_path / "clients"
    root.mkdir()
    monkeypatch.setenv("AGENT_DOCUMENT_PROJECT_ROOT", json.dumps(str(root)))
    c = TestClient(app)
    shared = tmp_path / "affaires"
    shared.mkdir()
    monkeypatch.setenv("AGENT_DOCUMENT_ROOTS", json.dumps([str(shared)]))
    folder = shared / "00 - AIRB26LTx0000-A - Machine de test"
    folder.mkdir()
    _make_tdao(str(folder / "AIRB26LTx0000-A-TDAO-001-A.xlsm"))
    preview = c.post("/api/v1/projects/scan", json={"folder": str(folder)}).json()
    assert preview["code"] == "AIRB26LTx0000-A"
    assert preview["client_name"] == "Airbus"
    assert preview["budget_h"] == 124
    assert "prix_vente" not in preview
    assert preview["tdao_file"] is not None
    created = c.post("/api/v1/projects/import", json={"folder": str(folder)}).json()
    assert created["code"] == "AIRB26LTx0000-A"
    links = c.get(f"/api/v1/projects/{created['id']}/network-links").json()
    codes = [link["code"] for link in links]
    assert "affaire" in codes and "dernier_tdao" in codes
    (client_link,) = [link for link in links if link["code"] == "dossier_client_kiara"]
    assert client_link["chemin"] == str(root / created["id"])
    assert (root / created["id"]).is_dir()
    # doublon -> 409
    dup = c.post("/api/v1/projects/import", json={"folder": str(folder)})
    assert dup.status_code == 409
    # dossier inexistant -> 400
    bad = c.post("/api/v1/projects/scan", json={"folder": str(shared / "nope")})
    assert bad.status_code == 400
    for route in ('scan', 'import'):
        assert c.post(f'/api/v1/projects/{route}', json={'folder': str(tmp_path)}).status_code == 403
    # lignes budgétaires créées à l'import (J138=100, K138=24)
    items = c.get(f"/api/v1/projects/{created['id']}/cdc/items").json()
    by_title = {item["title"]: item for item in items}
    assert by_title["Budget TDAO – Chiffrage BE"]["estimated_hours"] == 100
    # idempotent : second appel -> 400 (déjà chargées)
    again = c.post(f"/api/v1/projects/{created['id']}/budgets-from-tdao")
    assert again.status_code == 400


def test_scan_ignores_placeholders(tmp_path, monkeypatch):
    from openpyxl import Workbook

    from backend.app.routers.scan import _clean_identity, parse_folder_name

    assert _clean_identity({"project_code": "-", "client_name": "Airbus"}) == {"client_name": "Airbus"}
    assert _clean_identity({"project_code": "A remplir obligatoirement"}) == {}
    assert parse_folder_name("00 - AIRB26LTx0000-A - Machine de test") == ("AIRB26LTx0000-A", "Machine de test")
    # TDAO vierge : le code du dossier prime
    c = TestClient(app)
    monkeypatch.setenv("AGENT_DOCUMENT_ROOTS", json.dumps([str(tmp_path)]))
    folder = tmp_path / "00 - AIRB26LTx0000-A - Vierge"
    folder.mkdir()
    wb = Workbook()
    accueil = wb.active
    accueil.title = "Accueil"
    accueil["E8"] = "A remplir obligatoirement"
    wb.save(str(folder / "x-TDAO-y.xlsm"))
    preview = c.post("/api/v1/projects/scan", json={"folder": str(folder)}).json()
    assert preview["code"] == "AIRB26LTx0000-A"


def test_scan_folder_identity_wins_over_old_tdao_and_tdsp(tmp_path, monkeypatch):
    from openpyxl import Workbook
    monkeypatch.setenv("AGENT_DOCUMENT_ROOTS", json.dumps([str(tmp_path)]))
    folder = tmp_path / "AIRB26LTH0205-A - LED 2026"
    folder.mkdir()
    for kind, cell in (("TDAO", "E8"), ("TDSP", "E6")):
        wb = Workbook()
        ws = wb.active
        ws.title = "Accueil" if kind == "TDAO" else "Page d'Accueil"
        ws[cell] = "AIRB23LTH3146-A"
        ws["E10" if kind == "TDAO" else "E8"] = "Catalogue éclairage"
        ws["K6"] = "Ancien client"
        hours = wb.create_sheet("Budget")
        hours["J135"] = "TOTAL HEURES PREVUES"
        hours["J138"] = 100
        wb.save(folder / f"ancien-{kind}.xlsx")
        wb.close()
    c = TestClient(app)
    preview = c.post("/api/v1/projects/scan", json={"folder": str(folder)}).json()
    assert (preview["code"], preview["title"]) == ("AIRB26LTH0205-A", "LED 2026")
    assert len(preview["warnings"]) == 2
    assert preview["budget_h"] == 0 and not preview["client_name"]
    created = c.post("/api/v1/projects/import", json={"folder": str(folder)})
    assert created.status_code == 201, created.text
    result = created.json()
    assert result["code"] == "AIRB26LTH0205-A" and result["title"] == "LED 2026"
    assert result["budget_lines"] == 0
    assert c.get(f"/api/v1/projects/{result['id']}/cdc/items").json() == []


def test_scan_uses_document_identity_when_folder_has_no_project_code(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_DOCUMENT_ROOTS", json.dumps([str(tmp_path)]))
    folder = tmp_path / "Sans référence"
    folder.mkdir()
    _make_tdao(str(folder / "document-TDAO.xlsm"))
    preview = TestClient(app).post("/api/v1/projects/scan", json={"folder": str(folder)}).json()
    assert preview["code"] == "AIRB26LTx0000-A"
    assert preview["title"] == "Machine de test"
    assert preview["warnings"] == [] and preview["budget_h"] == 124


def test_scan_finds_deep_workbooks_without_stopping_at_the_first_pair(tmp_path, monkeypatch):
    import os

    from backend.app.routers.scan import find_docs

    monkeypatch.setenv("AGENT_DOCUMENT_ROOTS", json.dumps([str(tmp_path)]))
    folder = tmp_path / "00 - AIRB26LTx0000-A - Profond"
    deep = folder / "Etudes" / "BE" / "2026" / "Chiffrage" / "Final"
    deep.mkdir(parents=True)
    reference = deep / "AIRB26LTx0000-A-TDAO-A.xlsx"
    _make_tdao(reference)
    tdsp = folder / "Suivi" / "Archives" / "2025" / "TDSP" / "TDSP-2025.xlsx"
    tdsp.parent.mkdir(parents=True)
    tdsp.write_bytes(b"classeur")
    os.utime(tdsp, (1000, 1000))
    docs = find_docs(folder)
    assert docs["tdao"] == str(reference)
    assert docs["tdsp"] == str(tdsp)
    preview = TestClient(app).post("/api/v1/projects/scan", json={"folder": str(folder)}).json()
    assert preview["tdao_file"] is not None and preview["tdsp_file"] is not None
    assert preview["budget_h"] == 124


def test_scan_keeps_the_closest_then_the_newest_workbook_per_type(tmp_path, monkeypatch):
    import os

    from backend.app.routers.scan import find_docs

    monkeypatch.setenv("AGENT_DOCUMENT_ROOTS", json.dumps([str(tmp_path)]))
    folder = tmp_path / "00 - AIRB26LTx0000-A - Choix"
    (folder / "BE").mkdir(parents=True)
    oldest = folder / "TDAO-001.xlsx"
    _make_tdao(oldest)
    os.utime(oldest, (1000, 1000))
    newest = folder / "TDAO-002.xlsx"
    _make_tdao(newest)
    os.utime(newest, (2000, 2000))
    deeper = folder / "BE" / "TDAO-003.xlsx"
    _make_tdao(deeper)
    os.utime(deeper, (3000, 3000))
    assert find_docs(folder)["tdao"] == str(newest)


def test_import_accepts_relative_paths_beyond_four_components(tmp_path, monkeypatch):
    from pathlib import Path, PureWindowsPath

    monkeypatch.setenv("AGENT_DOCUMENT_ROOTS", "[]")
    workbook = tmp_path / "TDAO.xlsx"
    _make_tdao(workbook)
    name = "00 - AIRB26LTx0000-A - Profond"
    folder = rf"V:\Affaires\{name}"
    deep = "Etudes/BE/2026/Chiffrage/Final/TDAO.xlsx"
    expected = str(PureWindowsPath(folder, *deep.split("/")))
    client = TestClient(app)
    form = {"folder_name": name, "folder_reference": folder}
    preview = client.post("/api/v1/projects/scan-selection", data=form,
                          files={"tdao": (deep, workbook.read_bytes())})
    assert preview.status_code == 200, preview.text
    assert preview.json()["tdao_file"] == expected
    created = client.post("/api/v1/projects/import-selection",
                          data={**form, "code": "TEST-PROFOND", "title": "Profond"},
                          files={"tdao": (deep, workbook.read_bytes())})
    assert created.status_code == 201, created.text
    assert Path(created.json()["preview"]["tdao_file"]) == Path(expected)


def test_folder_analysis_accepts_relative_paths_beyond_four_components(tmp_path, monkeypatch):
    from pathlib import PureWindowsPath

    monkeypatch.setenv("AGENT_PROJECT_FILES_ON_CLIENT", "1")
    monkeypatch.setenv("AGENT_DOCUMENT_ROOTS", "[]")
    code = "AIRB26LTI743374-A"
    name = f"01 - {code} - Profond"
    folder = rf"V:\Affaires\{name}"
    c = TestClient(app)
    created = c.post("/api/v1/projects", json={"folder_name": name, "folder_reference": folder})
    assert created.status_code == 201, created.text
    base = f"/api/v1/projects/{created.json()['id']}"
    workbook = tmp_path / "TDAO.xlsx"
    _make_tdao(workbook)
    relative = "Etudes/BE/2026/Chiffrage/Final/TDAO.xlsx"
    result = c.post(base + "/folder-analysis",
                    data={"folder_name": name, "folder_reference": folder, "tdao_path": relative},
                    files={"tdao": (relative, workbook.read_bytes())})
    assert result.status_code == 200, result.text
    assert result.json()["links"] == ["dernier_tdao"]
    links = {link["code"]: link["chemin"] for link in c.get(base + "/network-links").json()}
    assert links["dernier_tdao"] == str(PureWindowsPath(folder, *relative.split("/")))


def test_meetings():
    c = TestClient(app)
    p = c.post("/api/v1/projects", json={"code": "PRJ-CR", "title": "Réunions"}).json()
    m = c.post(f"/api/v1/projects/{p['id']}/meetings", json={
        "date": "2026-09-16", "title": "Point hebdo", "participants": "FLF, BE",
        "decisions": "On valide le plan"}).json()
    a = c.post(f"/api/v1/projects/{p['id']}/meetings/{m['id']}/actions", json={
        "title": "Mettre à jour le plan", "owner": "BE", "due_date": "2026-09-23"}).json()
    t = c.post(f"/api/v1/projects/{p['id']}/meetings/{m['id']}/actions/{a['id']}/to-task").json()
    assert t["title"] == "Mettre à jour le plan (BE)"
    # doublon -> 409
    dup = c.post(f"/api/v1/projects/{p['id']}/meetings/{m['id']}/actions/{a['id']}/to-task")
    assert dup.status_code == 409
    tasks = c.get(f"/api/v1/projects/{p['id']}").json()["tasks"]
    assert any(task["id"] == t["id"] for task in tasks)
    export = c.get(f"/api/v1/projects/{p['id']}/meetings/{m['id']}/export").json()
    assert "On valide le plan" in export["markdown"]
    assert "transférée en tâche" in export["markdown"]


def test_planning_search_export_import(tmp_path, monkeypatch):
    root = tmp_path / "clients"
    root.mkdir()
    monkeypatch.setenv("AGENT_DOCUMENT_PROJECT_ROOT", json.dumps(str(root)))
    c = TestClient(app)
    p = c.post("/api/v1/projects", json={"code": "PRJ-PLAN", "title": "Planning Airbus"}).json()
    t = c.post(f"/api/v1/projects/{p['id']}/tasks",
               json={"title": "Vieille tâche", "due_date": "2020-01-01"}).json()
    c.patch(f"/api/v1/projects/{p['id']}/tasks/{t['id']}", json={"status": "done"})
    got = c.get(f"/api/v1/projects/{p['id']}").json()
    assert [x for x in got["tasks"] if x["id"] == t["id"]][0]["status"] == "done"
    planning = c.get(f"/api/v1/projects/{p['id']}/planning").json()
    assert planning["overdue_count"] == 0  # tâche clôturée
    # recherche globale
    found = c.get("/api/v1/search", params={"q": "airbus"}).json()
    assert any(r["project_id"] == p["id"] for r in found)
    short = c.get("/api/v1/search", params={"q": "x"})
    assert short.status_code == 400
    # recherche restreinte au projet : pas de résultat "project", que les tâches/CDC/CR du projet
    scoped = c.get("/api/v1/search", params={"q": "Vieille", "project_id": p["id"]}).json()
    assert all(r["project_id"] == p["id"] for r in scoped)
    assert all(r["type"] != "project" for r in scoped)
    unknown = c.get("/api/v1/search", params={"q": "Vieille", "project_id": "00000000-0000-0000-0000-000000000000"})
    assert unknown.status_code == 404
    # export puis réimport sous un autre code
    dump = c.get(f"/api/v1/projects/{p['id']}/export").json()
    assert dump["format"] == "agent-project-archive"
    again = c.post("/api/v1/projects/import-json",
                   json={"data": dump, "code": "PRJ-PLAN2"})
    assert again.status_code == 201
    assert again.json()["code"] == "PRJ-PLAN2"
    imported_id = again.json()["id"]
    (link,) = [row for row in c.get(f"/api/v1/projects/{imported_id}/network-links").json()
               if row["code"] == "dossier_client_kiara"]
    assert link["chemin"] == str(root / imported_id)
    assert (root / imported_id).is_dir()
    assert (root / p["id"]).is_dir()
    with monkeypatch.context() as unavailable:
        unavailable.setenv("AGENT_DOCUMENT_PROJECT_ROOT", json.dumps(str(tmp_path / "missing")))
        failed = c.post("/api/v1/projects/import-json", json={"data": dump, "code": "PRJ-PLAN3"})
    assert failed.status_code == 503
    assert {row["code"] for row in c.get("/api/v1/project-catalogue").json()} == {"PRJ-PLAN", "PRJ-PLAN2"}
    dup = c.post("/api/v1/projects/import-json", json={"data": dump})
    assert dup.status_code == 409
    bad = c.post("/api/v1/projects/import-json", json={"data": {"format": "nope"}})
    assert bad.status_code == 400


def test_ai_status_and_unreachable():
    c = TestClient(app)
    status = c.get("/api/v1/ai/status").json()
    assert status["model"] == "llama3.1"
    assert status["reachable"] is False  # aucun serveur LLM sur ce poste
    p = c.post("/api/v1/projects", json={"code": "PRJ-AI", "title": "IA"}).json()
    failed = c.post(f"/api/v1/projects/{p['id']}/cdc/ai-generate",
                    json={"text": "x" * 100, "physical_page": 1})
    assert failed.status_code == 409
    assert "injoignable" in failed.json()["detail"]


def test_ai_status_reveals_destination_only_to_the_unrestricted_owner(monkeypatch):
    from app.services import ai_client
    from backend.app.routers import ai

    config = {"base_url": "http://127.0.0.1:49191", "model": "témoin-ia"}
    monkeypatch.setattr(ai, "llm_config", lambda: config)
    monkeypatch.setattr(ai_client, "check_connection", lambda _: {"ok": True})
    client = TestClient(app)
    expected = {"reachable": True, "detail": "connexion disponible"}
    for role, scope in (("owner", None), ("owner", "[]"), ("editor", None), ("reader", None)):
        monkeypatch.setenv("AGENT_OPERATOR_ROLE", role)
        if scope is None:
            monkeypatch.delenv("AGENT_OPERATOR_PROJECT_IDS", raising=False)
        else:
            monkeypatch.setenv("AGENT_OPERATOR_PROJECT_IDS", scope)
        status = client.get("/api/v1/ai/status")
        assert status.status_code == 200
        if role == "owner" and scope is None:
            assert status.json() == {**expected, "url": config["base_url"], "model": config["model"]}
        else:
            assert status.json() == expected


def test_cdc_invalid_model_response_has_a_correlated_business_message(monkeypatch, caplog):
    from app.services import ai_client

    monkeypatch.setattr(ai_client, "chat_json", lambda *_args, **_kwargs: '{"items": {}}')
    client = TestClient(app)
    project = client.post("/api/v1/projects", json={"code": "PRJ-DIAG", "title": "Cahier de recette"}).json()
    response = client.post(f"/api/v1/projects/{project['id']}/cdc/ai-generate", json={"text": "x" * 100})
    assert response.status_code == 502
    detail = response.json()["detail"]
    reference = re.search(r"Référence ([0-9a-f]{12})\.$", detail)
    assert reference and f"[{reference[1]}]" in caplog.text
    assert "inexploitable" in detail and "items" not in detail


def test_sage_purchases_tracking_bom():
    c = TestClient(app)
    files = {
        "achats": ("achats.csv",
                   "Affaire;Fournisseur;Désignation;Montant;Statut\n"
                   "PRJ-SAGE;Fourni SA;Tôles;1250,50;Commandé\n".encode("utf-8"),
                   "text/csv"),
        "pointages": ("pointages.csv",
                      "Affaire;Nom;Date;Heures;Lot\n"
                      "PRJ-SAGE;Dupont;2026-09-01;7,5;Montage\n".encode("utf-8"),
                      "text/csv"),
    }
    run = c.post("/api/v1/sage/run", files=files).json()
    assert run["status"] == "success"
    assert run["total_rows"] == 2
    status = c.get("/api/v1/sage/status").json()
    assert status["batch"]["status"] == "success"
    p = c.post("/api/v1/projects", json={"code": "PRJ-SAGE", "title": "Sage"}).json()
    purchases = c.get(f"/api/v1/projects/{p['id']}/purchases").json()
    assert purchases["count"] == 1
    assert "total_amount" not in purchases
    assert all("Montant" not in row["payload"] for row in purchases["rows"])
    tracking = c.get(f"/api/v1/projects/{p['id']}/time-tracking").json()
    assert tracking["total_hours"] == 7.5
    assert tracking["by_person"][0]["person"] == "Dupont"
    # saisie manuelle + BOM
    c.post(f"/api/v1/projects/{p['id']}/time-entries",
           json={"person": "FLF", "date": "2026-09-16", "hours": 2, "label": "Plans"})
    tracking = c.get(f"/api/v1/projects/{p['id']}/time-tracking").json()
    assert tracking["total_hours"] == 9.5
    line = c.post(f"/api/v1/projects/{p['id']}/bom", json={
        "reference": "T-001", "designation": "Tôle", "quantity": 4,
        "supplier": "Fourni SA"}).json()
    bom = c.get(f"/api/v1/projects/{p['id']}/bom").json()
    assert "total" not in bom and bom["lines"][0]["quantity"] == 4
    c.patch(f"/api/v1/projects/{p['id']}/bom/{line['id']}", json={"quantity": 5})
    assert c.get(f"/api/v1/projects/{p['id']}/bom").json()["lines"][0]["quantity"] == 5
