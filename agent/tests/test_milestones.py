"""Three meanings of dates, evidence, incremental scan and source isolation."""
from datetime import datetime
import hashlib
import io
import json
from pathlib import Path
import sys
import threading
from urllib.error import HTTPError, URLError
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.main import app
from app.db import SessionLocal as Brain
from app.models import Project as BrainProject, Source, SourceArtifact
from backend.app.db import SessionLocal as Erp
from backend.app.models import BrainLink, Milestone, MilestoneCandidate, MilestoneScanJob, NetworkLink
from backend.app.services import milestones, milestone_scan

client = TestClient(app)


@pytest.fixture
def project():
    p = client.post("/api/v1/projects", json={"code": uuid.uuid4().hex, "title": "Jalons fictifs"}).json()
    with Brain() as brain, Erp() as erp:
        bp = BrainProject(code=uuid.uuid4().hex, name="Jalons fictifs")
        brain.add(bp)
        brain.commit()
        erp.add(BrainLink(project_id=p["id"], brain_project_id=bp.id, brain_code=bp.code))
        erp.commit()
        p["brain_id"] = bp.id
    return p


def mail(project, body):
    with Brain() as db:
        source = Source(project_id=project["brain_id"], status="resolved", source_type="email",
                        original_uri="test://mail", sha256=uuid.uuid4().hex * 2,
                        source_metadata={"subject": "Dates du projet"})
        db.add(source)
        db.flush()
        artifact = SourceArtifact(source_id=source.id, kind="body_text", content_text=body)
        db.add(artifact)
        db.commit()
        return source.id, artifact.id


def scan(project, monkeypatch, cfg=None):
    monkeypatch.setattr("backend.app.routers.cdc.brain_ai_settings", lambda: cfg or {"enabled": False})
    with Erp() as db:
        job = milestone_scan.enqueue(db, project["id"])
        row = db.get(MilestoneScanJob, job["id"])
        row.status = "running"
        db.commit()
    milestone_scan.scan(job["id"])
    return client.get(f"/api/v1/projects/{project['id']}/milestones/review").json()


def test_new_project_receives_full_workflow_in_business_order(project):
    from backend.app.services.project_planning_rules import PROJECT_WORKFLOW
    detail = client.get(f"/api/v1/projects/{project['id']}").json()
    assert [row["title"] for row in detail["milestones"]] == [title for _code, title in PROJECT_WORKFLOW]
    assert [row["code"] for row in detail["milestones"]] == [code for code, _title in PROJECT_WORKFLOW]
    assert [row["order"] for row in detail["milestones"]] == list(range(14))
    with Erp() as db:
        milestones.seed(db, project["id"])
        db.commit()
        assert db.query(Milestone).filter_by(project_id=project["id"]).count() == 14


def test_analysis_waits_for_windows_workstation_and_resumes_after_upload(project, monkeypatch):
    monkeypatch.setenv('AGENT_PROJECT_FILES_ON_CLIENT', '1')
    root = f'/api/v1/projects/{project["id"]}/milestones'
    with Erp() as db:
        db.add(NetworkLink(project_id=project['id'], code='affaire', libelle='Partage',
                           chemin=r'V:\Partage fictif\Projet', ordre=1))
        db.commit()
    pending = client.post(root + '/scan').json()
    assert pending['status'] == milestone_scan.WAITING_CLIENT
    assert client.post(root + '/scan').json()['id'] == pending['id']
    assert client.get(root + '/review').json()['job']['status'] == milestone_scan.WAITING_CLIENT
    generation = client.get(root + '/workstation').json()['generation']
    contents = b'FAT prevue le 2026-10-12.'
    digest = hashlib.sha256(contents).hexdigest()
    payload = {'generation': generation, 'hashes': [digest]}
    assert client.post(root + '/workstation/inventory', json=payload).json() == {'missing': [digest]}
    assert client.post(root + '/workstation/complete', json=payload).status_code == 409
    received = client.post(root + f'/workstation/{generation}/upload', files={'file': ('jalons.txt', contents)})
    assert received.status_code == 200, received.text
    assert client.post(root + '/workstation/inventory', json=payload).json() == {'missing': []}
    resumed = client.post(root + '/workstation/complete', json=payload)
    assert resumed.status_code == 200 and resumed.json()['status'] == 'queued'
    assert client.post(root + '/workstation/complete', json=payload).status_code == 409
    assert client.get(root + '/workstation').json()['generation'] is None


@pytest.mark.skipif(sys.platform != 'win32', reason='Lecture avec les droits de la session Windows')
def test_workstation_reloads_local_folder_and_resumes_when_online(project, tmp_path, monkeypatch):
    monkeypatch.setenv('AGENT_PROJECT_FILES_ON_CLIENT', '1')
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / 'client-qwen'))
    from project_workstation import ProjectWorkstation

    identifier = project['id']
    folder = tmp_path / 'Partage simulé'
    folder.mkdir()
    (folder / 'dates.txt').write_text('PDR prévue le 2026-10-12.', encoding='utf-8')
    (folder / 'Plan.dwg').write_bytes(b'Format hors analyse de dates')
    settings = tmp_path / 'poste.dpapi'
    root = f'/api/v1/projects/{identifier}/milestones'
    sent = threading.Event()

    class Remote:
        def __init__(self, online):
            self.online = online

        def open(self, url, data=None, method='GET', content_type='application/json', **_kwargs):
            if not self.online:
                raise URLError('Poste déconnecté')
            route = url.removeprefix('/v1/business')
            response = client.request(method, route, content=data, headers={'Content-Type': content_type})
            if response.status_code >= 400:
                raise HTTPError(route, response.status_code, '', response.headers, io.BytesIO(response.content))
            if route.endswith('/complete'):
                sent.set()
            return io.BytesIO(response.content)

    def protect(value, decrypt=False):
        return value if isinstance(value, bytes) else value.encode()

    assert client.post(root + '/workstation/enroll').status_code == 200
    before = ProjectWorkstation(Remote(False), settings, protect)
    try:
        before._save(identifier, str(folder.resolve()))
        assert client.get(root + '/review').json()['job']['status'] == milestone_scan.WAITING_CLIENT
    finally:
        before.close()
        before.thread.join(3)

    after = ProjectWorkstation(Remote(True), settings, protect)
    try:
        assert sent.wait(15), after.status(identifier)
        job = client.get(root + '/review').json()['job']
        assert job['status'] == 'queued'
        sources = client.get(f'/api/v1/projects/{identifier}/cdc/sources').json()
        assert [row['filename'] for row in sources] == ['dates.txt']
        monkeypatch.setattr('backend.app.routers.cdc.brain_ai_settings', lambda: {'enabled': False})
        with Erp() as db:
            db.get(MilestoneScanJob, job['id']).status = 'running'
            db.commit()
        milestone_scan.scan(job['id'])
        review = client.get(root + '/review').json()
        assert review['job']['status'] == 'completed'
        assert any(row['title'] == 'PDR' and row['date'] == '2026-10-12' for row in review['candidates'])
    finally:
        after.close()
        after.thread.join(3)


def test_workflow_reception_titles_stay_distinct_and_legacy_aliases_survive(project):
    assert not milestones.title_in_quote("Réception", "Réception commande prévue le 2026-10-01.")
    assert milestones.title_in_quote("Réception commande", "Réception commande prévue le 2026-10-01.")
    text = "Réception CISS prévue le 2026-10-01.\nRéception prévue le 2026-10-02."
    titles = ["Réception", "Réception commande", "Réception CISS"]
    found = milestones.fallback(text, titles)
    assert {item["title"] for item in found} == {"Réception", "Réception CISS"}
    assert milestones.canonical_title("FAT") == "FAT"
    assert milestones.fallback("FAT prévue le 2026-10-03.")[0]["title"] == "FAT"


def test_three_dates_and_completed_milestones_not_overdue(project):
    detail = client.get(f"/api/v1/projects/{project['id']}").json()
    assert len(detail["milestones"]) == 14
    pdr = next(x for x in detail["milestones"] if x["title"] == "PDR")
    assert not any(pdr[field] for field in milestones.DATE_FIELDS)
    url = f"/api/v1/projects/{project['id']}/milestones/{pdr['id']}"
    out = client.patch(url, json={"contractual_date": "2026-10-01", "forecast_date": "2026-10-03", "actual_date": "2026-10-04"}).json()
    assert out["due_date"] == "2026-10-03" and out["variance_days"] == 3 and out["state"] == "completed"
    assert out["date_sources"]["actual_date"]["kind"] == "manual"
    history = client.get(url + "/history").json()
    assert len(history) == 3
    planning = client.get(f"/api/v1/projects/{project['id']}/planning").json()
    pdr_entry = next(x for x in planning["entries"] if x["id"] == pdr["id"])
    assert pdr_entry["status"] == "done" and not pdr_entry["overdue"]
    assert client.patch(url, json={"contractual_date": "2026-02-30"}).status_code == 422
    assert client.patch(url, json={"title": " "}).status_code == 422
    legacy = client.patch(url, json={"due_date": "2026-10-06"}).json()
    assert legacy["forecast_date"] == "2026-10-06" and legacy["contractual_date"] == "2026-10-01"


def test_extraction_keeps_three_meanings_and_refuses_unsupported_claims(project):
    body = "PDR contractuelle le 01/10/2026.\nPDR prévue le 03/10/2026.\nPDR réalisée le 04/10/2026."
    with Erp() as db:
        evidence = {"kind": "test", "label": "Fictif"}
        n = milestones.store_candidates(db, project["id"], body, milestones.fallback(body), evidence)
        db.commit()
        assert n == 3
        fields = {x.date_type for x in db.query(MilestoneCandidate).filter_by(project_id=project["id"])}
        assert fields == set(milestones.DATE_FIELDS)
        for text_value in ["PDR le 4 octobre 2026", "PDR prévue le 04/10", "PDR n'a pas été réalisée le 04/10/2026",
                           "PDR contractuelle le 01/10/2026 et prévue le 03/10/2026"]:
            assert not milestones.fallback(text_value)
        fake = [{"title": "PDR", "date_type": "actual_date", "date": "2099-10-04", "quote": "PDR réalisée le 04/10/2099"}]
        assert milestones.store_candidates(db, project["id"], fake[0]["quote"], fake, evidence) == 0
        fake[0].update(date="2026-10-04", quote="Texte inventé")
        assert milestones.store_candidates(db, project["id"], body, fake, evidence) == 0
    assert milestones.dates_in("prévue le 4 octobre 2026") == {"2026-10-04"}


def test_assigned_mail_to_proposal_validation_and_history(project, monkeypatch):
    mail(project, "PDR prévue le 03/10/2026.")
    review = scan(project, monkeypatch)
    assert review["job"]["status"] == "completed" and len(review["candidates"]) == 1
    candidate = review["candidates"][0]
    assert candidate["evidence"]["source_id"]
    url = f"/api/v1/projects/{project['id']}/milestones/candidates/{candidate['id']}/decision"
    result = client.post(url, json={"decision": "accept"}).json()
    assert result["forecast_date"] == "2026-10-03" and not result["contractual_date"]
    assert client.post(url, json={"decision": "accept"}).status_code == 409
    mail(project, "PDR reportée au 04/10/2026.")
    review = scan(project, monkeypatch)
    next_candidate = review["candidates"][0]
    assert next_candidate["conflict"] and next_candidate["current_value"] == "2026-10-03"
    url = f"/api/v1/projects/{project['id']}/milestones/candidates/{next_candidate['id']}/decision"
    assert client.post(url, json={"decision": "accept", "expected_value": ""}).status_code == 409
    assert client.post(url, json={"decision": "accept", "expected_value": "2026-10-03"}).status_code == 200
    changes = client.get(f"/api/v1/projects/{project['id']}/milestones/{result['id']}/history").json()
    assert changes[0]["previous"] == "2026-10-03" and changes[0]["evidence"]["quote"]


def test_reclassified_mail_cannot_populate_former_project(project, monkeypatch):
    source_id, _ = mail(project, "Livraison prévue le 2026-10-22.")
    candidate = scan(project, monkeypatch)["candidates"][0]
    with Brain() as db:
        db.get(Source, source_id).status = "resolution_pending"
        db.commit()
    url = f"/api/v1/projects/{project['id']}/milestones/candidates/{candidate['id']}/decision"
    assert client.post(url, json={"decision": "accept"}).status_code == 409
    with Erp() as db:
        assert not milestones.matching(db, project["id"], "Livraison").forecast_date


def test_scan_incremental_and_failed_ai_is_retried(project, monkeypatch):
    _, artifact_id = mail(project, "CDR prévue le 2026-10-23.")
    from unittest.mock import Mock
    inference = Mock(return_value=None)
    monkeypatch.setattr("app.services.ai_client.chat_json", inference)
    cfg = {"enabled": True, "provider": "ollama", "model": "test", "timeout_s": 1}
    result = scan(project, monkeypatch, cfg)
    assert result["job"]["status"] == "failed" and len(result["candidates"]) == 1
    inference.return_value = '{"items": []}'
    scan(project, monkeypatch, cfg)
    assert inference.call_count == 2
    result = scan(project, monkeypatch, cfg)
    assert inference.call_count == 2 and result["job"]["total"] == 0
    with Brain() as db:
        db.get(SourceArtifact, artifact_id).content_text = "CDR prévue le 2026-10-24."
        db.commit()
    scan(project, monkeypatch, cfg)
    assert inference.call_count == 3


def test_dense_passage_keeps_later_dated_rows_and_uses_local_progress(monkeypatch):
    rows = [f"Jalon {index} prévu le 2026-10-23." for index in range(45)]
    items = [{"title": f"Jalon {index}", "date_type": "forecast_date", "date": "2026-10-23", "quote": quote}
             for index, quote in enumerate(rows)]
    url = "http://127.0.0.1:19871"
    monkeypatch.setenv("AGENT_KIARA_INFERENCE_URL", url)

    def complete(cfg, payload, **kwargs):
        assert payload["stream"] and payload["max_tokens"] > 6000
        assert kwargs["timeout"] == 600
        return json.dumps({"items": items})

    monkeypatch.setattr("app.services.ai_client.chat_json", complete)
    result, error = milestones.extract("\n".join(rows), {
        "enabled": True, "provider": "openai_compatible", "base_url": url, "timeout_s": 600,
    }, [item["title"] for item in items])
    assert error is None and result == items


@pytest.mark.parametrize("approve", [True, False])
def test_truncated_passage_requires_one_explicit_decision(project, monkeypatch, approve):
    mail(project, "CDR prévue le 2026-10-23.")
    budgets = []

    def completion(cfg, url, payload, *args, **kwargs):
        budgets.append(payload["max_tokens"])
        return {"choices": [{"finish_reason": "length", "message": {"content": '{"items": ['}}]}

    monkeypatch.setattr("app.services.ai_client._post_llm", completion)
    cfg = {"enabled": True, "provider": "openai_compatible", "base_url": "http://localhost:8080",
           "model": "test", "timeout_s": 600}
    first = scan(project, monkeypatch, cfg)
    assert first["job"]["status"] == "failed" and not first["approvals"]
    assert "a été coupée" in first["job"]["error"]
    second = scan(project, monkeypatch, cfg)
    assert second["job"]["status"] == "awaiting_approval"
    [request] = second["approvals"]
    global_alerts = client.get("/api/v1/workspace/milestone-alerts").json()["items"]
    assert request in global_alerts
    assert scan(project, monkeypatch, cfg)["approvals"] == [request]
    assert len(budgets) == 2 and budgets[0] == budgets[1]

    url = f"/api/v1/projects/{project['id']}/milestones/passages/{request['id']}/longer-response"
    assert client.post(url, json={"revision": "0" * 64, "approve": approve}).status_code == 409
    body = {"revision": request["revision"], "approve": approve}
    assert client.post(url, json=body).status_code == 200
    assert client.post(url, json=body).status_code == 409
    after = scan(project, monkeypatch, cfg)
    assert not after["approvals"]
    assert after["job"]["status"] == ("review_required" if approve else "completed")
    assert scan(project, monkeypatch, cfg)["job"]["status"] == ("review_required" if approve else "completed")
    if approve:
        assert budgets == [budgets[0], budgets[0], budgets[0] * 3 // 2]
    else:
        assert len(budgets) == 2


def test_periodic_retry_does_not_overtake_a_queued_project(project, monkeypatch):
    other = client.post('/api/v1/projects', json={'code': uuid.uuid4().hex, 'title': 'Projet en attente'}).json()
    with Erp() as db:
        older = MilestoneScanJob(project_id=project['id'], status='completed', total=30,
                                created_at=datetime(2020, 1, 1), updated_at=datetime(2020, 1, 2))
        waiting = MilestoneScanJob(project_id=other['id'], status='queued', total=30,
                                  created_at=datetime(2020, 2, 1), updated_at=datetime(2020, 2, 1))
        db.add_all([older, waiting])
        db.commit()
        waiting_id = waiting.id
        milestone_scan.enqueue(db, project['id'])

    def check_claim(job_id, should_stop):
        assert job_id == waiting_id
        with Erp() as db:
            job = db.get(MilestoneScanJob, job_id)
            assert job.status == 'running' and job.total == 0
            assert job.updated_at > datetime(2020, 2, 1)
            job.status = 'completed'
            db.commit()

    monkeypatch.setattr(milestone_scan, 'scan', check_claim)
    assert milestone_scan.process_next()
    with Erp() as db:
        assert db.get(MilestoneScanJob, waiting_id).status == 'completed'


def test_result_from_source_changed_during_inference_is_ignored(project, monkeypatch):
    source_id, _ = mail(project, "PDR prévue le 2026-10-23.")
    def changing(*args, **kwargs):
        with Brain() as db:
            db.get(Source, source_id).status = "discarded"
            db.commit()
        return '{"items":[{"title":"PDR","date_type":"forecast_date","date":"2026-10-23","quote":"PDR prévue le 2026-10-23.","confidence":0.9}]}'
    monkeypatch.setattr("app.services.ai_client.chat_json", changing)
    result = scan(project, monkeypatch, {"enabled": True, "provider": "ollama"})
    assert not result["candidates"] and result["job"]["status"] == "failed"


def test_network_scan_bound_to_project_and_documents_must_stay_unchanged(project, tmp_path, monkeypatch):
    folder = tmp_path / "project"
    folder.mkdir()
    path = folder / "planning.txt"
    path.write_text("Livraison contractuelle le 30/10/2026.", encoding="utf-8")
    (tmp_path / "other.txt").write_text("SAT prévue le 01/11/2026.", encoding="utf-8")
    (folder / "copie.txt").write_text("AIRB23LTH3146-A\nFAT prévue le 01/11/2026.", encoding="utf-8")
    with Erp() as db:
        db.add(NetworkLink(project_id=project["id"], code="affaire", libelle="Dossier", chemin=str(folder)))
        db.commit()
    result = scan(project, monkeypatch)
    assert len(result["candidates"]) == 1
    assert "autre numéro" in " ".join(result["job"]["warnings"])
    assert result["candidates"][0]["evidence"]["path"] == str(path.resolve())
    path.write_text("Livraison contractuelle le 31/10/2026.", encoding="utf-8")
    candidate = result["candidates"][0]
    url = f"/api/v1/projects/{project['id']}/milestones/candidates/{candidate['id']}/decision"
    assert client.post(url, json={"decision": "accept"}).status_code == 409


def test_readable_attachment_becomes_traced_candidate(project, monkeypatch):
    from email.message import EmailMessage
    from app.config import RAW_DIR
    message = EmailMessage()
    message.set_content("Planning joint")
    message.add_attachment(b"PDR forecast scheduled 2026-10-22.", maintype="text", subtype="plain", filename="planning.txt")
    raw = message.as_bytes()
    path = RAW_DIR / (uuid.uuid4().hex + ".eml")
    path.write_bytes(raw)
    with Brain() as db:
        src = Source(project_id=project["brain_id"], source_type="email", status="resolved", original_uri=str(path),
                     sha256=hashlib.sha256(raw).hexdigest(), source_metadata={"raw_path": str(path), "attachments": [{"filename": "planning.txt"}]})
        db.add(src)
        db.commit()
    result = scan(project, monkeypatch)
    assert len(result["candidates"]) == 1
    candidate = result["candidates"][0]
    assert candidate["evidence"]["kind"] == "attachment"
    assert client.post(f"/api/v1/projects/{project['id']}/milestones/candidates/{candidate['id']}/decision",
                       json={"decision": "accept"}).status_code == 200
    from backend.app.services import cdc_extraction
    extract = cdc_extraction.extract_document
    extracted = []

    def track_extraction(path, filename):
        extracted.append(filename)
        return extract(path, filename)

    monkeypatch.setattr(cdc_extraction, 'extract_document', track_extraction)
    assert scan(project, monkeypatch)['job']['status'] == 'completed'
    assert extracted == []

    message['Subject'] = 'Planning révisé'
    path.write_bytes(message.as_bytes())
    assert scan(project, monkeypatch)['job']['status'] == 'completed'
    assert extracted == ['planning.txt']


def test_non_destructive_migration_of_single_due_date(tmp_path, monkeypatch):
    import backend.app.db as database
    path = tmp_path / "legacy.db"
    engine = create_engine(f"sqlite:///{path}")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE milestones (id VARCHAR(36) PRIMARY KEY, project_id VARCHAR(36), title VARCHAR(255), due_date VARCHAR(32))"))
        conn.execute(text("INSERT INTO milestones VALUES ('old', 'p', 'FAT', '2026-10-22')"))
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "DB_PATH", path)
    monkeypatch.setattr(database, "APP_DIR", tmp_path)
    database.init_db()
    with engine.connect() as conn:
        row = conn.execute(text("SELECT due_date, forecast_date, contractual_date, actual_date FROM milestones WHERE id='old'")).one()
        assert tuple(row) == ("2026-10-22", "2026-10-22", "", "")
    assert list((tmp_path / "backups").glob("*.db"))
    engine.dispose()


def test_meetings_transcripts_cdc_and_current_chat_table(project, monkeypatch):
    from backend.app.models import CdcSource, CdcSourcePage, Meeting
    mail(project, "PDR prévue le 2026-10-20.")
    with Erp() as db:
        db.add(Meeting(project_id=project["id"], title="Revue", decisions="CDR prévue le 2026-11-03."))
        src = CdcSource(project_id=project["id"], filename="Contrat fictif.txt")
        db.add(src)
        db.flush()
        db.add(CdcSourcePage(source_id=src.id, physical_page=1, extracted_text="Livraison contractuelle le 2026-11-01."))
        db.commit()
    result = scan(project, monkeypatch)
    assert {c["evidence"]["kind"] for c in result["candidates"]} == {"brain", "meeting", "cdc"}
    pdr = next(c for c in result["candidates"] if c["title"] == "PDR")
    assert client.post(f"/api/v1/projects/{project['id']}/milestones/candidates/{pdr['id']}/decision",
                       json={"decision": "accept"}).status_code == 200
    with Brain() as brain:
        hits = milestones.chat_hits([brain.get(BrainProject, project["brain_id"])], "dates PDR")
    hit = next(h for h in hits if h["subject"] == "PDR")
    assert hit["scope"] == "erp_dates" and hit["level"] == "validated"
    assert "prévisionnelle : 2026-10-20" in hit["value"] and "contractuelle : non renseignée" in hit["value"]
    assert any(j["engine"] == "milestones" for j in client.get("/api/v1/workspace/jobs", params={"project_id": project["id"]}).json()["items"])


def test_incremental_batches_do_not_starve_later_inputs(project, monkeypatch):
    for index in range(4):
        mail(project, f"PDR prévue le 2026-10-{20+index}.")
    monkeypatch.setattr(milestone_scan, "MAX_BATCH", 2)
    first = scan(project, monkeypatch)
    assert len(first["candidates"]) == 2 and first["job"]["processed"] == 2
    assert any("prochain passage" in w for w in first["job"]["warnings"])
    second = scan(project, monkeypatch)
    assert len(second["candidates"]) == 4 and second["job"]["processed"] == 2
    last = scan(project, monkeypatch)
    assert last["job"]["total"] == 0
