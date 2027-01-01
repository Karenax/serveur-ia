"""Analyse CDC automatique : import -> jobs persistants -> seconde lecture IA.

IA simulée uniquement : aucun serveur local n'est appelé. Les scénarios vérifient
l'enchaînement sans clic client, la vérification croisée, la provenance machine
(jamais une fausse revue humaine), le dédoublonnage et l'import simultané.
"""
import io
import json
import os
import sys
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("MINIPILOT_HOME", tempfile.mkdtemp(prefix="agent-cdc-auto-"))

from fastapi.testclient import TestClient  # noqa: E402

import backend.app.services.cdc_generation as cdc_gen  # noqa: E402
from app.db import init_db  # noqa: E402
from app.main import app  # noqa: E402
from backend.app.db import Base, SessionLocal, engine, init_db as init_erp  # noqa: E402
from backend.app.models import (BusinessDecision, CdcAnalysisJob, CdcEvidenceAnchor,  # noqa: E402
                                CdcItem, CdcSource)
from backend.app.routers import cdc as cdc_router  # noqa: E402
from backend.app.services import cdc_jobs  # noqa: E402

CDC_TEXT = (
    "Le support doit supporter une charge de 250 kg sans deformation.\n"
    "La machine doit demarrer automatiquement a 7h.\n"
    "Le carter doit rester ferme pendant le cycle.\n"
)


def _body(payload):
    return payload["messages"][1]["content"]


def _is_verification(payload):
    return payload["messages"][0]["content"].startswith("Tu es un verificateur")


def _page_of(payload):
    body = _body(payload)
    return int(body.split("[[PAGE ")[1].split("]]")[0]) if "[[PAGE " in body else 1


def _revision_of(payload):
    body = _body(payload)
    return body.split("[[SOURCE_REVISION ")[1].split("]]")[0]


def _first_read(payload):
    """Deux exigences présentes mot pour mot dans le texte de recette."""
    revision, page = _revision_of(payload), _page_of(payload)
    return json.dumps({"items": [
        {"kind": "function", "title": "Support structure",
         "normalized_wording": "supporter une charge de 250 kg",
         "source_revision_id": revision, "physical_page": page,
         "source_quote": "doit supporter une charge de 250 kg",
         "modality": "mandatory", "priority": "p1", "confidence": 0.8},
        {"kind": "requirement", "title": "Demarrage automatique",
         "normalized_wording": "demarrage automatique a 7h",
         "source_revision_id": revision, "physical_page": page,
         "source_quote": "demarrer automatiquement a 7h",
         "modality": "mandatory", "priority": "p2", "confidence": 0.7},
    ]})


def _verification(payload, *, contradict=None, extra_items=(), criterion="charge admissible"):
    body = _body(payload)
    revision, page = _revision_of(payload), _page_of(payload)
    checks = [
        {"item_ref": "FCT-001", "verdict": "confirmed", "source_revision_id": revision,
         "physical_page": page, "source_quote": "supporter une charge de 250 kg",
         "criterion": criterion, "unit": "kg"},
        {"item_ref": "EXG-001",
         "verdict": "contradicted" if contradict else "confirmed",
         "source_revision_id": revision, "physical_page": page,
         "source_quote": contradict or "demarrer automatiquement a 7h",
         "reason": "le cycle interdit un demarrage automatique" if contradict else None},
    ]
    # une citation absente du texte ne doit jamais valider un element
    checks.append({"item_ref": "FCT-001", "verdict": "confirmed",
                   "source_revision_id": revision, "physical_page": page,
                   "source_quote": "resistance 900 MPa"})
    items = list(extra_items)
    if "carter" in body:
        items.append({"kind": "requirement", "title": "Carter ferme",
                      "normalized_wording": "carter ferme pendant le cycle",
                      "source_revision_id": revision, "physical_page": page,
                      "source_quote": "Le carter doit rester ferme pendant le cycle.",
                      "modality": "mandatory", "priority": "p2", "confidence": 0.9,
                      "criterion": "carter ferme", "acceptance_criterion": "aucune ouverture"})
    return json.dumps({"checks": checks, "items": items})


def _fake_ai(verification, first_read=_first_read):
    def generate(cfg, payload, json_schema=None, timeout=None, **_kwargs):
        return verification(payload) if _is_verification(payload) else first_read(payload)
    return generate


def setup_function(_):
    Base.metadata.drop_all(bind=engine)
    init_erp()
    init_db()


@pytest.fixture(autouse=True)
def fake_cdc_chat(monkeypatch):
    monkeypatch.setattr(cdc_gen, "chat_json", _fake_ai(_verification))


@pytest.fixture
def client():
    return TestClient(app)


def _project(client, code):
    return client.post("/api/v1/projects", json={"code": code, "title": code}).json()["id"]


def _upload(client, project_id, name="cdc.txt", data=None):
    return client.post(f"/api/v1/projects/{project_id}/cdc/sources/upload",
                       files={"file": (name, (data or CDC_TEXT).encode("utf-8"), "text/plain")})


def _job(client, project_id):
    return client.get(f"/api/v1/projects/{project_id}/cdc/jobs").json()[0]


def test_import_starts_full_analysis_without_client_click(client):
    pid = _project(client, "AUTO-1")
    text = ("Le support doit supporter une charge de 250 kg sans deformation.\n"
            "La machine doit demarrer automatiquement a 7h.\n")
    upload = _upload(client, pid, data=text)
    assert upload.status_code == 200, upload.text
    body = upload.json()
    # l'import planifie lui-même l'analyse complète, sans appel d'analyse client
    assert body["analysis"]["status"] == "queued"
    assert body["analysis"]["project_id"] == pid
    with SessionLocal() as db:
        job = db.query(CdcAnalysisJob).filter_by(project_id=pid).one()
        assert job.options["auto"] is True and job.options["verify"] is True
        job_id = job.id
    assert cdc_jobs.process_next()
    job = _job(client, pid)
    assert job["id"] == job_id and job["status"] == "completed"
    assert job["result"]["created"] == 2 and job["result"]["verification"]["confirmed"] == 2

    items = client.get(f"/api/v1/projects/{pid}/cdc/items").json()
    assert {item["knowledge_status"] for item in items} == {"confirmed"}
    assert {item["validation"] for item in items} == {"auto"}
    # la seconde lecture complète les critères à partir du texte
    support = next(item for item in items if item["human_id"] == "FCT-001")
    assert support["criterion"] == "charge admissible" and support["unit"] == "kg"
    assert all(item["evidence"] for item in items)

    review = client.get(f"/api/v1/projects/{pid}/cdc/review").json()
    assert review["auto_confirmed"] == 2 and review["human_reviewed"] == 0
    checks = client.get(f"/api/v1/projects/{pid}/cdc/checks").json()
    assert any(check["code"] == "CROSS_VERIFIED" for check in checks)

    # la décision est tracée comme machine, jamais comme un validateur humain
    with SessionLocal() as db:
        decisions = db.query(BusinessDecision).filter_by(project_id=pid).all()
        assert decisions and all(d.actor == "cdc-auto" for d in decisions)
        assert all(d.operation == "cdc.auto_verify" for d in decisions)

    verification = client.get(f"/api/v1/projects/{pid}/cdc/verification").json()
    assert verification["run"]["status"] == "completed"
    assert verification["auto_confirmed"] == 2 and verification["contradicted"] == 0


def test_second_read_contradicts_one_item_and_completes_missing_requirement(client, monkeypatch):
    monkeypatch.setattr(cdc_gen, "chat_json", _fake_ai(
        lambda payload: _verification(payload, contradict="demarrer automatiquement a 7h")))
    pid = _project(client, "AUTO-2")
    _upload(client, pid)
    assert cdc_jobs.process_next()

    items = {item["human_id"]: item for item in
             client.get(f"/api/v1/projects/{pid}/cdc/items").json()}
    assert items["FCT-001"]["knowledge_status"] == "confirmed"
    assert items["EXG-001"]["knowledge_status"] == "contradictory"
    assert items["EXG-001"]["validation"] == "pending"
    # une exigence présente dans le texte mais absente de la première lecture
    carter = next(item for item in items.values() if item["human_id"] == "EXG-002")
    assert carter["knowledge_status"] == "candidate"
    assert carter["criterion"] == "carter ferme"
    assert carter["acceptance_criterion"] == "aucune ouverture"
    assert carter["evidence"][0]["quote"] == "Le carter doit rester ferme pendant le cycle."

    checks = client.get(f"/api/v1/projects/{pid}/cdc/checks").json()
    assert any(check["code"] == "CROSS_CONTRADICTION" and check["severity"] == "blocker"
               for check in checks)
    assert client.post(f"/api/v1/projects/{pid}/cdc/transfer").status_code == 409
    review = client.get(f"/api/v1/projects/{pid}/cdc/review").json()
    assert review["contradictions"] == 1 and review["auto_confirmed"] == 1


def test_ungrounded_verification_quote_never_confirms(client, monkeypatch):
    def ungrounded(payload):
        revision, page = _revision_of(payload), _page_of(payload)
        return json.dumps({"checks": [
            {"item_ref": "FCT-001", "verdict": "confirmed", "source_revision_id": revision,
             "physical_page": page, "source_quote": "resistance 900 MPa"},
            {"item_ref": "EXG-001", "verdict": "confirmed", "source_revision_id": revision,
             "physical_page": page, "source_quote": "demarrer automatiquement a 7h"},
        ], "items": []})

    monkeypatch.setattr(cdc_gen, "chat_json", _fake_ai(ungrounded))
    pid = _project(client, "AUTO-3")
    _upload(client, pid)
    assert cdc_jobs.process_next()
    items = {item["human_id"]: item for item in
             client.get(f"/api/v1/projects/{pid}/cdc/items").json()}
    assert items["FCT-001"]["knowledge_status"] == "candidate"
    assert items["EXG-001"]["knowledge_status"] == "confirmed"
    job = _job(client, pid)
    assert job["result"]["verification"]["unresolved"] == 1
    assert job["result"]["verification"]["auto_confirmed"] == 1


def test_analysis_failure_stays_recoverable_then_retry_completes(client, monkeypatch):
    def broken(cfg, payload, **_kwargs):
        raise RuntimeError("moteur indisponible")

    monkeypatch.setattr(cdc_gen, "chat_json", broken)
    pid = _project(client, "AUTO-4")
    _upload(client, pid)
    assert cdc_jobs.process_next()
    failed = _job(client, pid)
    assert failed["status"] == "failed" and failed["error"]
    assert client.get(f"/api/v1/projects/{pid}/cdc/items").json() == []

    monkeypatch.setattr(cdc_gen, "chat_json", _fake_ai(_verification))
    assert client.post(f"/api/v1/projects/{pid}/cdc/jobs/{failed['id']}/retry").status_code == 200
    assert cdc_jobs.process_next()
    done = _job(client, pid)
    assert done["id"] == failed["id"] and done["status"] == "completed"
    assert client.get(f"/api/v1/projects/{pid}/cdc/review").json()["auto_confirmed"] == 2


def test_cancel_during_verification_keeps_first_read_and_resumes(client, monkeypatch):
    calls = []

    def cancel_on_second_read(cfg, payload, **_kwargs):
        if not _is_verification(payload):
            return _first_read(payload)
        calls.append(payload)
        if len(calls) == 1:
            job_id = client.get(f"/api/v1/projects/{pid}/cdc/jobs").json()[0]["id"]
            assert client.post(
                f"/api/v1/projects/{pid}/cdc/jobs/{job_id}/cancel").status_code == 200
        return _verification(payload)

    pid = _project(client, "AUTO-5")
    monkeypatch.setattr(cdc_gen, "chat_json", cancel_on_second_read)
    upload = _upload(client, pid)
    job_id = upload.json()["analysis"]["id"]
    assert cdc_jobs.process_next()
    state = _job(client, pid)
    assert state["status"] == "cancelled"
    items = client.get(f"/api/v1/projects/{pid}/cdc/items").json()
    assert len(items) == 2 and {item["knowledge_status"] for item in items} == {"candidate"}

    monkeypatch.setattr(cdc_gen, "chat_json", _fake_ai(_verification))
    assert client.post(f"/api/v1/projects/{pid}/cdc/jobs/{job_id}/retry").status_code == 200
    assert cdc_jobs.process_next()
    assert _job(client, pid)["status"] == "completed"
    assert client.get(f"/api/v1/projects/{pid}/cdc/review").json()["auto_confirmed"] == 2


def test_same_file_uploaded_twice_in_parallel_keeps_one_source_and_all_pages():
    pid = _project(TestClient(app), "AUTO-6")
    results = []
    barrier = threading.Barrier(2)

    def upload():
        barrier.wait()
        with SessionLocal() as db:
            results.append(cdc_router.store_uploaded_source(
                pid, SimpleNamespace(file=io.BytesIO(CDC_TEXT.encode("utf-8")),
                                     filename="cdc.txt", content_type="text/plain"), db))

    threads = [threading.Thread(target=upload) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(result["status"] for result in results) == ["duplicate", "ready"]
    with SessionLocal() as db:
        sources = db.query(CdcSource).filter_by(project_id=pid).all()
        assert len(sources) == 1
        assert len(sources[0].page_rows) == 1
        jobs = db.query(CdcAnalysisJob).filter_by(project_id=pid).all()
        assert len(jobs) == 1 and jobs[0].options["auto"] is True


def test_distinct_files_imported_in_parallel_keep_their_own_pages():
    client = TestClient(app)
    pid = _project(client, "AUTO-7")
    barrier = threading.Barrier(2)
    results = []

    def upload(name, text):
        barrier.wait()
        with SessionLocal() as db:
            results.append(cdc_router.store_uploaded_source(
                pid, SimpleNamespace(file=io.BytesIO(text.encode("utf-8")),
                                     filename=name, content_type="text/plain"), db))

    data = {"cdc-a.txt": CDC_TEXT,
            "cdc-b.txt": ("Le carter doit rester ferme pendant le cycle.\n"
                          "La maintenance se fait hors tension.\n"
                          "Le voyant signale tout defaut de fermeture.\n"
                          "La documentation reprend la procedure de controle.\n")}
    threads = [threading.Thread(target=upload, args=item) for item in data.items()]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert [result["status"] for result in results] == ["ready", "ready"]
    assert {len(result["pages"]) for result in results} == {1}
    with SessionLocal() as db:
        sources = db.query(CdcSource).filter_by(project_id=pid).order_by(CdcSource.revision).all()
        assert [source.revision for source in sources] == ["R1", "R2"]
        assert {source.filename for source in sources} == {"cdc-a.txt", "cdc-b.txt"}
        pages = {source.id: len(source.page_rows) for source in sources}
        assert set(pages.values()) == {1}
        jobs = db.query(CdcAnalysisJob).filter_by(project_id=pid).all()
        assert len(jobs) == 2 and len({job.source_id for job in jobs}) == 2


def test_duplicate_upload_does_not_requeue_after_completed_analysis(client):
    pid = _project(client, "AUTO-8")
    first = _upload(client, pid).json()
    assert cdc_jobs.process_next()
    again = _upload(client, pid).json()
    assert again["status"] == "duplicate" and "analysis" not in again
    with SessionLocal() as db:
        assert db.query(CdcAnalysisJob).filter_by(project_id=pid).count() == 1
        assert first["source_id"] == again["source_id"]


def test_source_without_text_is_not_analysed_automatically(client):
    from pypdf import PdfWriter

    pid = _project(client, "AUTO-9")
    buffer = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(200, 200)
    writer.write(buffer)
    response = client.post(f"/api/v1/projects/{pid}/cdc/sources/upload",
                           files={"file": ("vide.pdf", buffer.getvalue(), "application/pdf")})
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "review_required"
    assert "analysis" not in response.json()
    with SessionLocal() as db:
        assert db.query(CdcAnalysisJob).filter_by(project_id=pid).count() == 0


def test_manual_job_request_replaces_pending_automatic_analysis(client, monkeypatch):
    pid = _project(client, "AUTO-10")
    upload = _upload(client, pid).json()
    assert upload["analysis"]["status"] == "queued"
    created = client.post(f"/api/v1/projects/{pid}/cdc/jobs",
                          json={"source_id": upload["source_id"], "pages_per_batch": 1})
    assert created.status_code == 202
    # même job : le client fixe ses paramètres, sans analyse en double
    assert created.json()["id"] == upload["analysis"]["id"]
    with SessionLocal() as db:
        job = db.query(CdcAnalysisJob).filter_by(project_id=pid).one()
        assert job.options == {"pages_per_batch": 1}

    def first_read_only(cfg, payload, **_kwargs):
        return _first_read(payload)

    monkeypatch.setattr(cdc_gen, "chat_json", first_read_only)
    assert cdc_jobs.process_next()
    job = _job(client, pid)
    assert job["status"] == "completed" and job["result"]["created"] == 2
    assert "verification" not in job["result"]
    assert {item["knowledge_status"] for item in
            client.get(f"/api/v1/projects/{pid}/cdc/items").json()} == {"candidate"}


def test_evidence_is_the_exact_document_text(client, monkeypatch):
    def sloppy(cfg, payload, json_schema=None, **_kwargs):
        revision, page = _revision_of(payload), _page_of(payload)
        return json.dumps({"items": [{
            "kind": "function", "title": "Support", "normalized_wording": "charge 250 kg",
            "source_revision_id": revision, "physical_page": page,
            # casse et espaces différents de la source
            "source_quote": "DOIT   supporter une Charge de 250 kg",
            "modality": "mandatory", "confidence": 0.6}]})

    monkeypatch.setattr(cdc_gen, "chat_json", sloppy)
    pid = _project(client, "AUTO-11")
    _upload(client, pid)
    assert cdc_jobs.process_next()
    with SessionLocal() as db:
        anchor = db.query(CdcEvidenceAnchor).join(
            CdcItem, CdcItem.id == CdcEvidenceAnchor.item_id).filter(
            CdcItem.project_id == pid).first()
        assert anchor is not None
        assert anchor.quote == "doit supporter une charge de 250 kg"
