"""Moteur CDC repris de XPilot : extraction, citations obligatoires, contrôles."""
import json
import os
import sys
import tempfile
import pytest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("MINIPILOT_HOME", tempfile.mkdtemp(prefix="agent-cdc-test-"))

from fastapi.testclient import TestClient  # noqa: E402

import backend.app.services.cdc_generation as cdc_gen  # noqa: E402
from app.db import init_db  # noqa: E402
from app.main import app  # noqa: E402
from backend.app.db import Base, engine, SessionLocal, init_db as init_erp  # noqa: E402

CDC_TEXT = (
    "Le support doit supporter une charge de 250 kg sans deformation.\n"
    "Une tolerance de 0,2 mm est acceptable sur le perçage.\n"
    "La machine doit démarrer automatiquement à 7h.\n"
    "L'interface automate doit exposer un mode maintenance (préférence).\n"
    "Le plan de maintenance est fourni en annexe (information).\n"
)


def _fake_chat_json(cfg, payload, json_schema=None, timeout=None):
    body = payload["messages"][1]["content"]
    page = int(body.split("[[PAGE ")[1].split("]]")[0]) if "[[PAGE " in body else 1
    rev = body.split("[[SOURCE_REVISION ")[1].split("]]")[0]
    return json.dumps({"items": [
        {"kind": "function", "title": "Support structure", "normalized_wording": "supporte 250 kg",
         "source_revision_id": rev, "physical_page": page,
         "source_quote": "doit supporter une charge de 250 kg", "modality": "mandatory",
         "priority": "p1", "confidence": "très haute", "unit": "kg"},
        {"kind": "constraint", "title": "Tolerance perçage",
         "normalized_wording": "tolerance 0,2 mm", "source_revision_id": rev,
         "physical_page": page, "source_quote": "Une tolerance de 0,2 mm",
         "modality": "mandatory", "priority": "p2", "confidence": 0.8},
        {"kind": "requirement", "title": "Demarrage auto", "normalized_wording": "demarrage 7h",
         "source_revision_id": rev, "physical_page": page,
         "source_quote": "La machine doit démarrer", "modality": "mandatory",
         "priority": "p2", "confidence": "90 %"},
        {"kind": "interface", "title": "Mode maintenance", "normalized_wording": "mode maintenance",
         "source_revision_id": rev, "physical_page": page,
         "source_quote": "exposer un mode maintenance", "modality": "preference",
         "priority": "p3", "confidence": 0.4},
        {"kind": "open_point", "title": "Plan maintenance", "normalized_wording": "plan annexe",
         "source_revision_id": rev, "physical_page": page,
         "source_quote": "Le plan de maintenance est fourni", "modality": "information",
         "priority": "unclassified", "confidence": 0.3},
        # citation absente du texte source : doit être rejetée
        {"kind": "requirement", "title": "Invente", "normalized_wording": "resistance 900 MPa",
         "source_revision_id": rev, "physical_page": page,
         "source_quote": "resistance 900 MPa", "modality": "mandatory",
         "priority": "p1", "confidence": 0.9},
    ]})


def setup_function(_):
    Base.metadata.drop_all(bind=engine)
    init_erp()
    init_db()


@pytest.fixture(autouse=True)
def fake_cdc_chat(monkeypatch):
    monkeypatch.setattr(cdc_gen, "chat_json", _fake_chat_json)


def _upload(c, pid, name="cdc.txt", data=None, mime="text/plain"):
    return c.post(f"/api/v1/projects/{pid}/cdc/sources/upload",
                  files={"file": (name, data if data is not None else CDC_TEXT.encode("utf-8"), mime)})


def test_confidence_normalisation():
    base = {"kind": "function", "title": "t", "normalized_wording": "n", "source_revision_id": "r",
            "physical_page": 1, "source_quote": "q", "modality": "information", "priority": "p1"}
    assert cdc_gen.GeneratedCdcItem.model_validate({**base, "confidence": "très haute"}).confidence == 0.98
    assert cdc_gen.GeneratedCdcItem.model_validate({**base, "confidence": "90 %"}).confidence == 0.9
    # kind invalide rejeté par le schéma
    try:
        cdc_gen.GeneratedCdcItem.model_validate({**base, "kind": "nope", "confidence": 0.5})
        assert False, "kind invalide accepté"
    except Exception:
        pass


def test_parse_batch_strips_think_and_fence():
    raw = "<think>réfléchir</think>\n```json\n{\"items\": []}\n```"
    assert cdc_gen.parse_batch(raw).items == []
    try:
        cdc_gen.parse_batch("pas de json")
        assert False, "réponse non JSON acceptée"
    except cdc_gen.CdcGenerationError:
        pass


def test_dense_cdc_answer_keeps_last_item_and_long_evidence():
    quote = "Contrôle de pression. " * 200
    items = [{"kind": "requirement", "title": f"Contrôle {n}", "normalized_wording": f"Contrôle {n}",
              "source_revision_id": "r1", "physical_page": 1, "source_quote": "Pression."}
             for n in range(301)]
    items[-1]["source_quote"] = quote
    result = cdc_gen.parse_batch(json.dumps({"items": items}))
    assert result.invalid_items == 0 and len(result.items) == 301
    assert result.items[-1].source_quote == quote


def test_quote_must_be_grounded_and_unambiguous():
    from backend.app.routers.ai import source_quote
    assert source_quote("Avis : la date est annulée.", "La date est annulée.") == "la date est annulée."
    assert source_quote("Avis : la date est annulée.", "La date est confirmée.") is None
    assert source_quote("DEMAIN ou demain", "Demain") is None


@pytest.mark.parametrize("response", ['{}', '{"items":null}', '{"items":[{"modality":"inconnue"}]}'])
def test_unusable_batch_still_requires_a_retry(response):
    with pytest.raises(cdc_gen.CdcGenerationError, match="format attendu"):
        cdc_gen.parse_batch(response)


def test_cdc_worker_completes_three_batches_despite_three_invalid_modalities(monkeypatch):
    from backend.app.models import CdcEvidenceAnchor, CdcLlmRun, CdcSource, CdcSourcePage
    from backend.app.services import cdc_jobs

    c = TestClient(app)
    project = c.post("/api/v1/projects", json={"code": "CDC-MOD", "title": "Modalités CDC"}).json()["id"]
    source = _upload(c, project).json()["source_id"]
    quote = "Le plan de maintenance est fourni"
    with SessionLocal() as db:
        for number in range(2, 7):
            db.add(CdcSourcePage(source_id=source, physical_page=number, extracted_text=quote))
        db.get(CdcSource, source).pages = 6
        db.commit()
    batches = []

    def generate(_cfg, payload, json_schema=None, timeout=None):
        body = payload["messages"][1]["content"]
        pages = [int(part.split("]]")[0]) for part in body.split("[[PAGE ")[1:]]
        batches.append(pages)
        page = pages[-2]
        modalities = ([" facultatif ", "Préférence", " INFORMATION "] + ["information"] * 13
                      + ["open_point", "unknown", "option/mandatory"]) if page == 1 else ["information"]
        return {"items": [
            {"kind": "data", "title": f"Élément {page}-{index}", "normalized_wording": f"Élément {page}-{index}",
             "source_revision_id": source, "physical_page": page,
             "source_quote": "Citation absente du document" if page == 1 and index == 15 else quote,
             "modality": modality}
            for index, modality in enumerate(modalities)
        ]}

    monkeypatch.setattr(cdc_gen, "chat_json", generate)
    base = f"/api/v1/projects/{project}/cdc"
    queued = c.post(base + "/jobs", json={"source_id": source, "pages_per_batch": 2})
    assert queued.status_code in {200, 201, 202}, queued.text
    assert cdc_jobs.process_next()
    job = c.get(base + "/jobs").json()[0]
    assert job["status"] == "completed" and job["completed_batches"] == job["total_batches"] == 3
    assert batches == [[1, 2], [2, 3, 4], [4, 5, 6]]
    assert {key: job["result"][key] for key in ("created", "returned", "rejected")} == {
        "created": 17, "returned": 21, "rejected": 4,
    }
    items = c.get(base + "/items").json()
    assert {item["modality"] for item in items} == {"option", "preference", "information"}
    assert all(item["evidence"] and item["knowledge_status"] == "candidate" for item in items)
    with SessionLocal() as db:
        run = db.query(CdcLlmRun).filter_by(source_id=source).one()
        assert (run.items_returned, run.items_accepted, run.items_rejected) == (21, 17, 4)
        assert db.query(CdcEvidenceAnchor).filter_by(source_id=source).count() == 17


def test_requirements_route_batches_dense_text_beyond_60000(monkeypatch):
    """Ancien seuil : le texte de 60 000 caractères était refusé (422)."""
    from backend.app.routers import ai as ai_router

    quote = "Mesure documentée. " * 220 + "Le support doit supporter une charge de 250 kg."
    text = ("Ligne de contexte sans exigence.\n" * 7000) + quote
    assert len(text) > 200000 and len(quote) > 4000
    seen = []

    def generate(chunk):
        seen.append(chunk)
        if quote not in chunk:
            return []
        return [{"kind": "requirement", "title": "Charge support", "normalized_wording": "charge 250 kg",
                 "physical_page": 3, "source_quote": quote, "modality": "mandatory", "confidence": 0.8}]

    monkeypatch.setattr(ai_router, "_call_llm", generate)
    c = TestClient(app)
    project = c.post("/api/v1/projects", json={"code": "CDC-AI-1", "title": "Texte long"}).json()
    response = c.post(f"/api/v1/projects/{project['id']}/cdc/ai-generate", json={"text": text})
    assert response.status_code == 201, response.text
    assert response.json()["created"] == 1
    assert response.json()["coverage"] == {
        "characters_read": len(text), "batches_read": len(seen), "requires_semantic_review": True,
    }
    assert len(seen) > 1
    assert max(len(chunk) for chunk in seen) <= ai_router.TEXT_BATCH_CHARS
    # la citation de la dernière ligne reste couverte malgré la découpe
    assert any(quote in chunk for chunk in seen)


def test_local_second_read_grounds_only_missing_evidence(monkeypatch):
    from app.services import ai_client
    from backend.app.routers import ai

    text = "Offre initiale. Offre annulée."
    calls = []

    def generate(cfg, payload, **kwargs):
        calls.append(payload["messages"][-1]["content"])
        refs = [(1, 1), (2, 99)] if len(calls) == 1 else [(1, 1), (2, 2)]
        return json.dumps({"items": [{"source_start": start, "source_end": end,
                                     "source_quote": "Fausse preuve"} for start, end in refs]})

    monkeypatch.setattr(ai_client, "chat_json", generate)
    monkeypatch.setattr(ai, "llm_config", lambda: {"base_url": "http://127.0.0.1:8080"})
    assert [row.get("source_quote") for row in ai._call_llm(text)] == [
        "Offre initiale.", None, "Offre annulée."]
    assert len(calls) == 2 and "[2] *" in calls[1]


def test_unclassified_cancellation_stays_visible_for_review(monkeypatch):
    from backend.app.routers import ai

    text = "Offre annulée. La date reste à confirmer."
    monkeypatch.setattr(ai, "llm_config", lambda: {})
    monkeypatch.setattr(ai, "_read_passages", lambda *args: [])
    review, = ai._call_llm(text)
    assert review["source_quote"] == "Offre annulée." and review["kind"] == "open_point"
    assert review["confidence"] == 0
    assert ai.proposed_modality({"modality": "mandatory"}, "Sous réserve de signature.") == "assumption"
    assert ai.proposed_modality({"modality": "mandatory"}, "La date reste à confirmer.") == "assumption"


def test_interrupted_document_rolls_back_first_batch(monkeypatch):
    from backend.app.routers import ai
    from backend.app.models import CdcItem

    calls = []
    def generate(chunk):
        calls.append(chunk)
        if len(calls) == 2:
            raise ai.HTTPException(503, "Indisponible")
        return [{"kind": "requirement", "title": "Lecture", "source_quote": "début"}]

    monkeypatch.setattr(ai, "_call_llm", generate)
    c = TestClient(app)
    pid = c.post("/api/v1/projects", json={"code": "CDC-ROLLBACK", "title": "Reprise"}).json()["id"]
    response = c.post(f"/api/v1/projects/{pid}/cdc/ai-generate", json={"text": "début " * 10000})
    assert response.status_code == 503 and "passage 2" in response.json()["detail"]
    with SessionLocal() as db:
        assert db.query(CdcItem).filter_by(project_id=pid).count() == 0


def test_page_batches_split_pages_by_real_density():
    from backend.app.models import CdcSourcePage
    dense = [CdcSourcePage(physical_page=number, extracted_text="x" * 20000) for number in (1, 2, 3)]
    assert [[p.physical_page for p in batch] for batch in cdc_gen.page_batches(None, dense, 10)] == \
        [[1], [2], [3]]
    short = [CdcSourcePage(physical_page=number, extracted_text="x" * 100) for number in (1, 2)]
    assert [[p.physical_page for p in batch] for batch in cdc_gen.page_batches(None, short, 2)] == [[1, 2]]


def test_interpage_quote_is_kept_with_evidence_on_its_starting_page(monkeypatch):
    from backend.app.models import CdcEvidenceAnchor, CdcSource, CdcSourcePage

    c = TestClient(app)
    project = c.post("/api/v1/projects", json={"code": "CDC-INTER", "title": "Passage interpages"}).json()
    source = _upload(c, project["id"], data=b"Le support doit supporter").json()["source_id"]
    with SessionLocal() as db:
        db.add(CdcSourcePage(source_id=source, physical_page=2,
                             extracted_text="une charge de 250 kg sans deformation."))
        db.get(CdcSource, source).pages = 2
        db.commit()

    def generate(_cfg, payload, json_schema=None, timeout=None):
        body = payload["messages"][1]["content"]
        if "Le support doit supporter" not in body or "une charge de 250 kg" not in body:
            return json.dumps({"items": []})
        return json.dumps({"items": [{
            "kind": "requirement", "title": "Charge support", "normalized_wording": "charge 250 kg",
            "source_revision_id": source, "physical_page": 2,
            "source_quote": "supporter une charge de 250 kg", "modality": "mandatory",
            "priority": "p1", "confidence": 0.9}]})

    monkeypatch.setattr(cdc_gen, "chat_json", generate)
    result = c.post(f"/api/v1/projects/{project['id']}/cdc/analyze", json={"source_id": source, "pages_per_batch": 1}).json()
    assert (result["created"], result["rejected"]) == (1, 0)
    item = c.get(f"/api/v1/projects/{project['id']}/cdc/items").json()[0]
    assert item["physical_page"] == 1
    with SessionLocal() as db:
        anchor = db.query(CdcEvidenceAnchor).filter_by(source_id=source).one()
        assert anchor.physical_page == 1 and "supporter une charge" in anchor.quote


def test_quote_guard():
    assert cdc_gen.quote_is_present("250 kg", "charge de 250 kg")
    assert not cdc_gen.quote_is_present("900 MPa", "charge de 250 kg")
    assert not cdc_gen.quote_is_present("a", "abc")  # < 4 caractères


def test_upload_analyze_and_checks():
    c = TestClient(app)
    # source héritée d'avant le moteur : ni fichier stocké ni texte
    legacy_src = c.post("/api/v1/projects", json={"code": "CDC-LEGACY",
                                                   "title": "Source legacy"}).json()
    from backend.app.models import CdcSource
    db = SessionLocal()
    try:
        db.add(CdcSource(project_id=legacy_src["id"], filename="ancien.pdf",
                         revision="R1", status="ready", pages=12, size_bytes=999,
                         storage_path=None))
        db.commit()
        legacy_id = db.query(CdcSource).filter_by(project_id=legacy_src["id"]).first().id
    finally:
        db.close()
    r = c.post(f"/api/v1/projects/{legacy_src['id']}/cdc/analyze", json={"source_id": legacy_id})
    assert r.status_code == 400, r.text
    assert "ré-importe" in r.json()["detail"]

    p = c.post("/api/v1/projects", json={"code": "CDC-1", "title": "Projet CDC"}).json()
    up = _upload(c, p["id"])
    assert up.status_code == 200, up.text
    body = up.json()
    assert body["status"] == "ready", body
    src = body["source_id"]

    # idempotence par empreinte
    dup = _upload(c, p["id"]).json()
    assert dup["status"] == "duplicate"

    # pages extraites et consultables
    pages = c.get(f"/api/v1/projects/{p['id']}/cdc/sources/{src}/pages").json()
    assert pages and pages[0]["chars"] > 0
    assert pages[0]["quality"] >= 0.5

    res = c.post(f"/api/v1/projects/{p['id']}/cdc/analyze", json={"source_id": src})
    assert res.status_code == 200, res.text
    out = res.json()
    assert out["returned"] == 6
    assert out["created"] == 5          # la citation absente est rejetée
    assert out["rejected"] == 1

    items = c.get(f"/api/v1/projects/{p['id']}/cdc/items").json()
    kinds = {i["kind"] for i in items}
    assert kinds == {"function", "constraint", "requirement", "interface", "open_point"}
    # identifiants humains + preuve attachée
    assert any(i["human_id"] == "FCT-001" for i in items)
    assert all(i["evidence"] for i in items)
    # confidence normalisée
    assert any(i["confidence"] == 0.98 for i in items)
    assert any(i["confidence"] == 0.9 for i in items)
    # la citation retirée n'est jamais enregistrée
    assert not any("900 MPa" in i["source_quote"] for i in items)

    # A restored database can retain the digest and evidence without the PDF.
    with SessionLocal() as db:
        source = db.get(CdcSource, src)
        original = Path(source.storage_path)
        original.unlink()
        source.storage_path = str(original.parent / 'ancien-poste' / original.name)
        db.commit()
    missing = c.get(f"/api/v1/projects/{p['id']}/cdc/sources").json()[0]
    assert missing['analyzable'] and 'Réimportez' in missing['hint']
    original.write_bytes(b'un autre fichier')
    assert _upload(c, p['id']).status_code == 409
    assert original.read_bytes() == b'un autre fichier'
    original.unlink()
    recovered = _upload(c, p['id'], name='original-retrouve.txt')
    assert recovered.status_code == 200, recovered.text
    assert recovered.json()['status'] == 'restored' and recovered.json()['source_id'] == src
    assert original.read_bytes() == CDC_TEXT.encode('utf-8')
    assert c.get(f"/api/v1/projects/{p['id']}/cdc/sources/{src}/pages").json() == pages
    assert c.get(f"/api/v1/projects/{p['id']}/cdc/items").json() == items
    assert c.get(f"/api/v1/projects/{p['id']}/cdc/sources").json()[0]['hint'] == ''
    assert _upload(c, p['id']).json()['status'] == 'duplicate'

    # contrôles déterministes
    checks = c.get(f"/api/v1/projects/{p['id']}/cdc/checks").json()
    assert all(ch["code"] for ch in checks)
    # trace d'appel IA
    runs = c.get(f"/api/v1/projects/{p['id']}/cdc/runs").json()
    assert runs and runs[0]["status"] == "completed"
    assert runs[0]["accepted"] == 5 and runs[0]["rejected"] == 1

    # transfert BE toujours produit avec la mention NC
    assert c.post(f"/api/v1/projects/{p['id']}/cdc/transfer").status_code == 409
    tr = c.post(f"/api/v1/projects/{p['id']}/cdc/transfer?draft=true")
    assert tr.status_code == 200 and "Réponse technique du BE" in tr.json()["markdown"]


def test_analyze_without_ai_returns_409():
    c = TestClient(app)
    cdc_gen.chat_json = lambda cfg, payload, json_schema=None, timeout=None: None
    p = c.post("/api/v1/projects", json={"code": "CDC-2", "title": "Sans IA"}).json()
    up = _upload(c, p["id"]).json()
    r = c.post(f"/api/v1/projects/{p['id']}/cdc/analyze", json={"source_id": up["source_id"]})
    assert r.status_code == 409
    assert "Réglages" in r.json()["detail"]


def test_upload_rejects_unsupported_format():
    c = TestClient(app)
    p = c.post("/api/v1/projects", json={"code": "CDC-3", "title": "Format"}).json()
    r = c.post(f"/api/v1/projects/{p['id']}/cdc/sources/upload",
               files={"file": ("mauvais.zip", b"x", "application/zip")})
    assert r.status_code == 400
    assert "Format CDC" in r.json()["detail"]


def test_review_flow_validates_one_by_one():
    """Revue élément par élément : statuts, retouches, sélection multiple."""
    c = TestClient(app)
    p = c.post("/api/v1/projects", json={"code": "CDC-REV", "title": "Revue"}).json()
    up = _upload(c, p["id"]).json()
    c.post(f"/api/v1/projects/{p['id']}/cdc/analyze", json={"source_id": up["source_id"]})
    items = c.get(f"/api/v1/projects/{p['id']}/cdc/items").json()
    assert len(items) == 5
    assert all(i["knowledge_status"] == "candidate" for i in items)

    stats = c.get(f"/api/v1/projects/{p['id']}/cdc/review").json()
    assert stats["total"] == 5 and stats["reviewed"] == 0 and stats["remaining"] == 5
    assert stats["by_status"]["candidate"] == 5

    first, second = items[0], items[1]
    # validation unitaire + retouche des champs de chiffrage
    r = c.patch(f"/api/v1/projects/{p['id']}/cdc/items/{first['id']}", json={
        "knowledge_status": "confirmed", "criterion": "charge admissible",
        "unit": "kg", "estimated_hours": 3.5})
    assert r.status_code == 200, r.text
    assert r.json()["knowledge_status"] == "confirmed"
    updated = [i for i in c.get(f"/api/v1/projects/{p['id']}/cdc/items").json()
               if i["id"] == first["id"]][0]
    assert updated["estimated_hours"] == 3.5 and updated["unit"] == "kg"
    assert updated["criterion"] == "charge admissible"

    # statut invalide refusé
    bad = c.patch(f"/api/v1/projects/{p['id']}/cdc/items/{first['id']}",
                  json={"knowledge_status": "inconnu"})
    assert bad.status_code == 400
    # élément inexistant / autre projet
    assert c.patch(f"/api/v1/projects/{p['id']}/cdc/items/nope",
                   json={"knowledge_status": "confirmed"}).status_code == 404

    # validation en série
    bulk = c.post(f"/api/v1/projects/{p['id']}/cdc/items/bulk-status", json={
        "ids": [second["id"], items[2]["id"]], "knowledge_status": "to_confirm"})
    assert bulk.status_code == 200 and bulk.json()["updated"] == 2
    assert c.post(f"/api/v1/projects/{p['id']}/cdc/items/bulk-status",
                  json={"ids": [second["id"]], "knowledge_status": "nope"}).status_code == 400
    assert c.post(f"/api/v1/projects/{p['id']}/cdc/items/bulk-status",
                  json={"ids": [], "knowledge_status": "confirmed"}).status_code == 400

    stats2 = c.get(f"/api/v1/projects/{p['id']}/cdc/review").json()
    assert stats2["reviewed"] == 3 and stats2["remaining"] == 2
    assert stats2["by_status"]["to_confirm"] == 2

    # rejet : l'élément ne doit plus être compté comme actif dans les contrôles
    c.patch(f"/api/v1/projects/{p['id']}/cdc/items/{items[2]['id']}",
            json={"knowledge_status": "rejected"})
    rejected = [i for i in c.get(f"/api/v1/projects/{p['id']}/cdc/items").json()
                if i["id"] == items[2]["id"]][0]
    assert rejected["knowledge_status"] == "rejected"


def test_unit_missing_check():
    c = TestClient(app)
    p = c.post("/api/v1/projects", json={"code": "CDC-4", "title": "Unités"}).json()
    up = _upload(c, p["id"]).json()
    c.post(f"/api/v1/projects/{p['id']}/cdc/analyze", json={"source_id": up["source_id"]})
    from backend.app.models import CdcItem
    db = SessionLocal()
    try:
        item = db.query(CdcItem).filter_by(project_id=p["id"], kind="constraint").first()
        item.unit = None
        db.commit()
        checks = cdc_gen.run_deterministic_checks(db, p["id"])
        assert any(ch["code"] == "UNIT_MISSING" for ch in checks)
    finally:
        db.close()
