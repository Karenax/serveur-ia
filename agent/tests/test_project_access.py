"""Real HTTP/internal policy, cross-store scopes, filtered lists and no role spoofing."""
import asyncio
import hashlib
import json
import os
import re
import subprocess
import sys
import uuid
from pathlib import Path

from fastapi import HTTPException
from fastapi.testclient import TestClient
from fastapi.staticfiles import StaticFiles
import pytest

from app import main as web_application
from app.main import app
from app.db import SessionLocal as Brain
from app.models import AuditLog, KnowledgeItem, Project as BrainProject, Proposal, Source
from app.workspace_models import AssistantThread
from app.services import local_dispatch
from app.services.project_access import authorize
from backend.app.db import SessionLocal as ERP
from backend.app.models import BrainLink, Meeting, Milestone
from backend.app.project_identity_schemas import IdentityPatch, PersonCreate, ReferenceCreate
from backend.app.services import project_identity as identity

client = TestClient(app)


def test_individual_archive_partitions_shared_and_previously_linked_erp_content(monkeypatch):
    from app.models import MemoryProjection, ProvenanceLink, SourceArtifact
    from backend.app.models import Project as ERPProject
    from backend.app.services.project_archive import export_archive

    monkeypatch.delenv("AGENT_OPERATOR_PROJECT_IDS", raising=False)
    role(monkeypatch, "owner")
    with Brain() as db, ERP() as erp:
        bp = BrainProject(code="ARC-" + uuid.uuid4().hex[:8], name="Base fictive")
        db.add(bp)
        db.flush()
        left, right = [ERPProject(code="ARC-" + uuid.uuid4().hex[:8], title=name) for name in ("Affaire A", "Affaire B")]
        erp.add_all([left, right])
        erp.flush()
        erp.add_all([BrainLink(project_id=p.id, brain_project_id=bp.id) for p in (left, right)])
        erp.commit()
        for project, marker in ((left, "ALPHA_SOURCE"), (right, "BRAVO_SOURCE")):
            row = Source(project_id=bp.id, status="resolved", source_type="document",
                         original_uri="test://archive", sha256=uuid.uuid4().hex,
                         source_metadata={"erp_project_id": project.id, "subject": marker})
            fact = KnowledgeItem(project_id=bp.id, kind="decision", subject=marker, value="Retenue")
            db.add_all([row, fact])
            db.flush()
            db.add_all([SourceArtifact(source_id=row.id, kind="body_text", content_text=marker),
                        ProvenanceLink(knowledge_item_id=fact.id, source_id=row.id),
                        MemoryProjection(project_id=bp.id, source_id=row.id, purpose="evidence", content_hash=marker),
                        AssistantThread(project_id=bp.id, erp_project_id=project.id, title=marker)])
        db.commit()
        for scope in (None, [left.id, right.id], [left.id]):
            if scope is not None:
                role(monkeypatch, "editor", scope)
            archive = export_archive(erp, left.id)
            assert "ALPHA_SOURCE" in json.dumps(archive) and "BRAVO_SOURCE" not in json.dumps(archive)
            assert len(archive["brain"]["knowledge_items"]) == len(archive["brain"]["provenance_links"]) == 1
            assert len(archive["brain"]["memory_projections"]) == len(archive["brain"]["source_artifacts"]) == 1
        # A relink removes the second live association, while its projected rows remain in the old Brain.
        monkeypatch.delenv("AGENT_OPERATOR_PROJECT_IDS", raising=False)
        role(monkeypatch, "owner")
        erp.delete(erp.get(BrainLink, right.id))
        erp.commit()
        assert "BRAVO_SOURCE" not in json.dumps(export_archive(erp, left.id))
        ambiguous = Source(project_id=bp.id, status="resolved", source_type="document",
                           original_uri="test://archive", sha256=uuid.uuid4().hex)
        db.add(ambiguous)
        db.commit()
        with pytest.raises(HTTPException) as unavailable:
            export_archive(erp, left.id)
        assert unavailable.value.status_code == 409 and "sauvegarde globale" in unavailable.value.detail


def test_shared_brain_keeps_project_sources_and_conversations_in_their_erp_scope(context, monkeypatch):
    from app.routers import core
    from app.routers.source_library import passages
    from app.schemas import ChatQuery
    from app.services.project_access import filter_sources, selected_erp_scope
    from app.models import SourceArtifact

    affair_a, affair_b = context["pids"]
    brain_id = context["bids"][0]
    with ERP() as erp:
        erp.get(BrainLink, affair_b).brain_project_id = brain_id
        erp.commit()
    with Brain() as db:
        ids = []
        for owner, label in ((affair_a, "Alpha"), (affair_b, "Bravo")):
            row = Source(project_id=brain_id, status="resolved", source_type="document",
                         original_uri="test://shared", sha256=uuid.uuid4().hex,
                         source_metadata={"erp_project_id": owner, "origin_kind": "published_erp_note"})
            db.add(row)
            db.flush()
            db.add(SourceArtifact(source_id=row.id, kind="body_text", content_text=label))
            ids.append(row.id)
        db.commit()
        class Adapter:
            async def recall(self, project_id, query, scopes):
                return [{"source_id": sid, "scope": "evidence", "text": text}
                        for sid, text in zip(ids, ("Alpha", "Bravo"))]

        monkeypatch.setattr(core, "get_memory_adapter", lambda _: Adapter())
        def prompt(selected):
            body = ChatQuery(project_id=brain_id, erp_project_id=selected, query="preuve")
            _, messages, meta = asyncio.run(core.prepare_chat(body, db, inputs=({}, [db.get(BrainProject, brain_id)])))
            return messages[-1]["content"], {c["source_id"] for c in meta["citations"]}

        text, cited = prompt(None)
        assert "Alpha" in text and "Bravo" in text
        assert cited == set(ids)
        text, cited = prompt(affair_a)
        assert "Alpha" in text and "Bravo" not in text and cited == {ids[0]}
        with selected_erp_scope(affair_a, brain_id):
            assert {row.id for row in filter_sources(db.query(Source)).filter(Source.id.in_(ids))} == {ids[0]}
            with pytest.raises(HTTPException) as hidden:
                passages(ids[1], db)
            assert hidden.value.status_code == 404
        role(monkeypatch, "reader", [affair_a])
        assert prompt(None)[1] == {ids[0]}

    monkeypatch.delenv("AGENT_OPERATOR_PROJECT_IDS", raising=False)
    role(monkeypatch, "owner")
    endpoint = "/api/v1/workspace/assistant-threads"
    thread_ids = []
    for pid in (affair_a, affair_b):
        created = client.post(endpoint, json={"project_id": brain_id, "erp_project_id": pid, "title": "Session"})
        assert created.status_code == 201, created.text
        thread_ids.append(created.json()["id"])
    selected = {"project_id": brain_id, "erp_project_id": affair_a}
    listed = client.get(endpoint, params=selected).json()["items"]
    assert {row["id"] for row in listed} == {thread_ids[0]}
    assert client.get(endpoint + "/" + thread_ids[1], params=selected).status_code == 404
    assert client.get(endpoint + "/" + thread_ids[1]).status_code == 200
    role(monkeypatch, "reader", [affair_a])
    assert client.get(endpoint + "/" + thread_ids[1]).status_code == 404


def test_missing_project_bundle_reports_unavailability(tmp_path, monkeypatch):
    monkeypatch.setattr(web_application, "MP_WEB_DIST", tmp_path)
    for path in ("/", "/app", "/app/projets"):
        response = client.get(path)
        assert response.status_code == 503
        assert response.json()["detail"] == "L’interface Projets de Kiara est indisponible."
    assert client.get("/static/index.html").status_code == 404


@pytest.fixture
def context(monkeypatch):
    monkeypatch.delenv("AGENT_OPERATOR_PROJECT_IDS", raising=False)
    monkeypatch.setenv("AGENT_OPERATOR_ROLE", "owner")
    pids, bids, sources, proposals, threads = [], [], [], [], []
    code = "ACCESS-" + uuid.uuid4().hex[:12]
    for index in range(2):
        pid = client.post("/api/v1/projects", json={"code": code + str(index), "title": f"Accès {index}"}).json()["id"]
        bid = client.get(f"/api/v1/projects/{pid}/brain").json()["brain_project_id"]
        with Brain() as db:
            p = db.get(BrainProject, bid)
            source = Source(project_id=p.id, status="resolved", source_type="email", author="Fictif",
                            original_uri="test://access", sha256=uuid.uuid4().hex * 2)
            db.add(source)
            db.flush()
            proposal = Proposal(project_id=p.id, source_id=source.id, kind="decision", subject="Accès décision",
                                value=f"Projet {index}", status="pending")
            thread = AssistantThread(project_id=p.id, title=f"Accès conversation {index}")
            db.add_all([proposal, thread, KnowledgeItem(project_id=p.id, kind="decision", subject="Accès validé",
                                                       value=f"Projet {index}", status="validated")])
            db.commit()
            bids.append(p.id)
            sources.append(source.id)
            proposals.append(proposal.id)
            threads.append(thread.id)
        with ERP() as db:
            db.add(Meeting(project_id=pid, title=f"Accès réunion {index}"))
            db.commit()
        pids.append(pid)
    return {"pids": pids, "bids": bids, "sources": sources, "proposals": proposals, "threads": threads, "code": code}


def role(monkeypatch, value, projects=None):
    monkeypatch.setenv("AGENT_OPERATOR_ROLE", value)
    monkeypatch.setenv("AGENT_OPERATOR_ID", "test-operator")
    if projects is not None:
        monkeypatch.setenv("AGENT_OPERATOR_PROJECT_IDS", json.dumps(projects))


def test_audio_integrity_respects_project_scope(context, monkeypatch):
    permitted, other = context['pids']
    role(monkeypatch, 'owner')
    raw = b'audio-fictif-protege'
    upload = client.post(f'/api/v1/projects/{permitted}/recordings',
                         data={'title':'Réunion fictive', 'date':'2026-11-18', 'num_speakers':0},
                         files={'file':('projet.wav',raw,'audio/wav')})
    assert upload.status_code == 201
    url = f"/api/v1/projects/{permitted}/recordings/{upload.json()['id']}/audio-integrity"
    role(monkeypatch, 'reader', [other])
    assert client.get(url).status_code == 404
    role(monkeypatch, 'reader', [permitted])
    response = client.get(url)
    assert response.status_code == 200 and response.json()['sha256'] == hashlib.sha256(raw).hexdigest()


def test_legacy_knowledge_project_link_opens_the_authorized_kiara_project(context, monkeypatch):
    project, other = context["pids"]
    brain = context["bids"][0]
    with ERP() as db:
        db.get(BrainLink, other).brain_project_id = brain
        db.commit()
    url = f"/ui/projects/{brain}"
    overview = client.get(url, follow_redirects=False)
    assert overview.status_code == 307
    assert overview.headers["location"] == f"/app/knowledge?knowledge_project={brain}"
    role(monkeypatch, "reader", [project])
    response = client.get(url, follow_redirects=False)
    assert response.status_code == 307
    assert response.headers["location"] == f"/app/projets/{project}/documents/connaissance"


def test_portal_rollback_preserves_writes_and_project_scopes(context, monkeypatch):
    bundle_vars = ("KIARA_REHEARSAL_PREVIOUS_WEB", "KIARA_REHEARSAL_CANDIDATE_WEB")
    if not all(os.environ.get(key) for key in bundle_vars):
        pytest.skip("La répétition requiert les deux bundles de déploiement.")
    previous, candidate = (Path(os.environ[key]).resolve(strict=True) for key in bundle_vars)
    assert previous != candidate
    # Default retains the historical legacy-to-current exercise. A later
    # candidate can also be rehearsed against the immediately preceding build.
    previous_legacy = os.environ.get("KIARA_REHEARSAL_PREVIOUS_LEGACY", "1") == "1"
    markers = ("Redimensionner l’assistant", "Des réponses ancrées dans vos sources")
    routes = [route for route in app.router.routes if getattr(route, "path", None) != "/assets"]

    def serve_bundle(directory, legacy):
        monkeypatch.setattr(web_application, "MP_WEB_DIST", directory)
        monkeypatch.setattr(app.router, "routes", routes.copy())
        app.mount("/assets", StaticFiles(directory=directory / "assets"), name="mp-assets")
        page = client.get("/app/projets")
        assert page.status_code == 200
        assert page.text == (directory / "index.html").read_text(encoding="utf-8")
        asset = re.search(r'src="(/assets/[^"]+\.js)"', page.text).group(1)
        payload = client.get(asset)
        assert payload.status_code == 200
        assert payload.content == (directory / asset.removeprefix("/")).read_bytes()
        assert any(marker in payload.text for marker in markers) is legacy
        digest = hashlib.sha256(payload.content)
        # The gateway also serves Conversations and the companion separately from Vite.
        client_dir = os.environ.get("KIARA_REHEARSAL_PREVIOUS_CLIENT" if directory == previous
                                    else "KIARA_REHEARSAL_CANDIDATE_CLIENT")
        if client_dir:
            folder = Path(client_dir).resolve(strict=True)
            gateway = folder.parent / "lanceur"
            program = (
                "import sys; sys.path[:0] = sys.argv[1:]; "
                "from web_conversations import render, render_companion; "
                "sys.stdout.buffer.write(render('fixture', '/kiara', 'fixture') "
                "+ render_companion('fixture', 'fixture', '/kiara'))"
            )
            gateway_python = os.environ.get("KIARA_REHEARSAL_GATEWAY_PYTHON", sys.executable)
            surfaces = subprocess.check_output(
                [gateway_python, "-I", "-B", "-c", program, str(gateway), str(folder.parent / "shared")]
            )
            digest.update(surfaces)
        return digest.hexdigest()

    permitted, excluded = context["pids"]
    role(monkeypatch, "owner", [permitted])
    before = serve_bundle(previous, legacy=previous_legacy)
    existing_path = "/api/v1/workspace/assistant-threads/" + context["threads"][0]
    assert client.get(existing_path).status_code == 200

    after = serve_bundle(candidate, legacy=False)
    assert before != after
    endpoint = "/api/v1/workspace/assistant-threads"
    initial = [{"role": "user", "text": "Écriture effectuée pendant le pilote"}]
    created = client.post(endpoint, json={"project_id": context["bids"][0],
                                          "title": "Fil de recette du pilote", "messages": initial})
    assert created.status_code == 201, created.text
    pilot = created.json()
    path = endpoint + "/" + pilot["id"]

    assert serve_bundle(previous, legacy=previous_legacy) == before
    assert client.get(path).json() == pilot
    assert client.get(existing_path).status_code == 200
    role(monkeypatch, "reader", [excluded])
    assert client.get(path).status_code == 404
    role(monkeypatch, "owner", [permitted])
    messages = initial + [{"role": "assistant", "text": "Suite sur la version rétablie"}]
    saved = client.put(path, json={"messages": messages, "expected_revision": pilot["revision"]})
    assert saved.status_code == 200, saved.text
    assert saved.json()["revision"] == pilot["revision"] + 1

    assert serve_bundle(candidate, legacy=False) == after
    assert client.get(path).json()["messages"] == messages


@pytest.mark.parametrize("method,path", [
    ("PATCH", "/api/v1/projects/{pid}"),
    ("POST", "/api/v1/projects/{pid}/tasks"), ("POST", "/api/v1/projects/{pid}/cdc/items"),
    ("POST", "/api/v1/projects/{pid}/recordings"),
    ("POST", "/api/v1/projects/import-json"), ("POST", "/api/v1/workspace/triage-jobs"),
    ("POST", "/v1/projects"), ("POST", "/v1/sources"), ("PUT", "/v1/settings/ai"),
    ("POST", "/v1/proposals/{proposal}/accept"), ("POST", "/v1/projects/{bid}/memory/reindex"),
    ("DELETE", "/api/v1/projects/{pid}/brain"), ("POST", "/api/v1/open-path"),
])
def test_reader_write_denial_precedes_endpoint_and_cannot_be_spoofed(context, monkeypatch, method, path):
    role(monkeypatch, "reader")
    path = path.format(pid=context["pids"][0], bid=context["bids"][0], proposal=context["proposals"][0])
    out = client.request(method, path, json={"actor": "owner", "role": "owner"}, headers={"x-operator-role": "owner"})
    assert out.status_code == 403, out.text


def test_project_import_roots_are_only_disclosed_to_project_creators(context, monkeypatch, tmp_path):
    monkeypatch.delenv("AGENT_PROJECT_FILES_ON_CLIENT", raising=False)
    monkeypatch.delenv("AGENT_OPERATOR_PROJECT_IDS", raising=False)
    root = str(tmp_path / "dossiers partagés")
    private = str(tmp_path / "dossiers clients")
    monkeypatch.setenv("AGENT_DOCUMENT_ROOTS", json.dumps([root, root]))
    monkeypatch.setenv("AGENT_DOCUMENT_PROJECT_ROOT", json.dumps(private))
    path = "/api/v1/project-import/roots"
    for name in ("owner", "editor"):
        role(monkeypatch, name)
        response = client.get(path)
        assert response.status_code == 200 and response.json() == {"roots": [root]}
        assert "no-store" in response.headers["Cache-Control"]
    for name, scope in (("reader", None), ("owner", [context["pids"][0]]), ("editor", [context["pids"][0]])):
        role(monkeypatch, name, scope)
        response = client.get(path)
        assert response.status_code == 403
        assert "dossiers" not in response.text


def test_unrestricted_reader_can_create_an_erp_project_but_requires_valid_input(context, monkeypatch):
    role(monkeypatch, "reader")
    assert client.post("/api/v1/projects", json={}).status_code == 422
    created = client.post("/api/v1/projects", json={"code": "CREATE-" + context["code"], "title": "Création autorisée"})
    assert created.status_code == 201, created.text
    role(monkeypatch, "reader", [context["pids"][0]])
    assert client.post("/api/v1/projects", json={"code": "LIMITED", "title": "Portée limitée"}).status_code == 403


def test_session_exposes_trusted_role_without_allowing_change(context, monkeypatch):
    role(monkeypatch, "reader", [context["pids"][0]])
    out = client.get("/api/v1/session").json()
    assert out["operator"] == {"id": "test-operator", "role": "reader", "can_edit": False, "can_administer": False,
                                "project_ids": [context["pids"][0]]}
    assert 'token' not in out
    assert client.get("/health").status_code == 200
    assert client.get("/app/projects").status_code == 200


def test_scoped_mail_validation_keeps_other_projects_private(context, monkeypatch):
    first, second = context['bids']
    with Brain() as db:
        records = []
        for target in (first, second):
            source = Source(status='resolution_pending', source_type='email', author='Tri de recette',
                            original_uri='test://triage', sha256=uuid.uuid4().hex * 2)
            db.add(source)
            db.flush()
            proposal = Proposal(source_id=source.id, project_id=target, kind='project_attach', status='pending',
                                subject='Tri de recette', value='{}', confidence=.8)
            db.add(proposal)
            db.flush()
            records.append((source.id, proposal.id))
        db.commit()
    role(monkeypatch, 'owner', [context['pids'][0]])
    visible, hidden = records
    page = client.get('/v1/mail/page?scope=pending&q=Tri%20de%20recette').json()
    assert [row['source_id'] for row in page['rows']] == [visible[0]]
    assert client.get(f'/v1/sources/{visible[0]}').status_code == 200
    assert client.get(f'/v1/sources/{hidden[0]}').status_code == 404
    assert client.post(f'/api/v1/brain/triage/{hidden[1]}/accept', json={}).status_code == 404
    assert client.post(f'/api/v1/brain/triage/{visible[1]}/assign', json={'project_id': second}).status_code == 404
    assert client.post('/api/v1/workspace/triage-jobs', json={}).status_code == 403
    result = client.post(f'/api/v1/brain/triage/{visible[1]}/accept', json={'actor': 'spoofed'})
    assert result.status_code == 200, result.text
    with Brain() as db:
        assert db.get(Source, visible[0]).project_id == first
        assert db.get(Source, hidden[0]).status == 'resolution_pending'
        assert db.query(AuditLog.actor).filter(AuditLog.event_type == 'source.processed.v1',
            AuditLog.payload['source_id'].as_string() == visible[0]).scalar() == 'test-operator'


def test_thunderbird_reply_context_only_prepares_replies_to_visible_classified_mail(context, monkeypatch):
    allowed, hidden = context['sources']
    with Brain() as db:
        for key in (allowed, hidden):
            db.get(Source, key).source_metadata = {'message_id': f'<{key}@example.test>'}
        db.commit()
    role(monkeypatch, 'owner', [context['pids'][0]])
    monkeypatch.setenv('AGENT_OPERATOR_ID', 'kiara-thunderbird-reply')
    status = client.get('/v1/thunderbird/status').json()
    assert status['reply_only'] is True
    assert 'folders' not in status and 'jobs' not in status
    assert client.get('/v1/sources').status_code == 403
    assert client.post('/v1/thunderbird/bridge/jobs/claim').status_code == 403
    draft = {'identity_id': 'recette', 'to': ['contact@example.test'], 'subject': 'Réponse de recette', 'body': 'Texte fictif'}
    assert client.post('/v1/thunderbird/drafts', json=draft).status_code == 403
    assert client.post('/v1/thunderbird/drafts', json={**draft, 'reply_source_id': hidden}).status_code == 404
    response = client.post('/v1/thunderbird/drafts', json={**draft, 'reply_source_id': allowed})
    assert response.status_code == 200, response.text
    try:
        assert response.json()['status'] == 'queued'
    finally:
        from app.models import ThunderbirdJob
        with Brain() as db:
            db.query(ThunderbirdJob).filter_by(id=response.json()['job_id']).delete()
            db.commit()


def test_scoped_mail_rejection_preserves_content_and_prevents_further_triage(context, monkeypatch):
    from email.message import EmailMessage
    import hashlib

    from app.config import RAW_DIR
    from app.models import ValidationDecision
    from app.services.triage import pending_triage_query

    eml = EmailMessage()
    eml["Subject"] = "Mail de recette"
    eml.set_content("Contenu fictif")
    eml.add_attachment("Pièce fictive", filename="notice.txt")
    original = eml.as_bytes()
    digest = hashlib.sha256(original).hexdigest()
    (RAW_DIR / f"{digest}.eml").write_bytes(original)

    records = []
    with Brain() as db:
        for project_id in context["bids"]:
            source = Source(status="resolution_pending", source_type="email", original_uri="test://rejection",
                            sha256=digest if not records else uuid.uuid4().hex * 2,
                            source_metadata={"subject": "Mail de recette"})
            db.add(source)
            db.flush()
            proposal = Proposal(source_id=source.id, project_id=project_id, kind="project_attach",
                                status="pending", subject="Mail de recette", value="{}")
            db.add(proposal)
            db.flush()
            records.append((source.id, proposal.id))
        db.commit()

    visible, hidden = records
    role(monkeypatch, "reader", [context["pids"][0]])
    assert client.post(f"/v1/triage/{visible[1]}/reject").status_code == 403
    role(monkeypatch, "owner", [context["pids"][0]])
    assert client.post(f"/v1/triage/{hidden[1]}/reject").status_code == 404
    result = client.post(f"/v1/triage/{visible[1]}/reject")
    assert result.status_code == 200, result.text
    assert result.json() == {"source_id": visible[0], "status": "rejected"}
    assert client.post(f"/v1/triage/{visible[1]}/reject").status_code == 404
    assert client.get("/v1/mail/page?scope=pending&q=Mail%20de%20recette").json()["total"] == 0
    with Brain() as db:
        source = db.get(Source, visible[0])
        assert source.status == "rejected"
        assert source.source_metadata["subject"] == "Mail de recette"
        assert pending_triage_query(db, force=True).filter(Source.id == visible[0]).count() == 0
        assert db.get(Source, hidden[0]).status == "resolution_pending"
        decision = db.query(ValidationDecision).filter_by(proposal_id=visible[1]).one()
        assert (decision.decision, decision.actor) == ("reject", "test-operator")

    archive = "/v1/mail/page?scope=rejected&q=Mail%20de%20recette"
    detail = f"/v1/sources/{visible[0]}"
    assert [row["source_id"] for row in client.get(archive).json()["rows"]] == [visible[0]]
    assert client.get(detail).json()["status"] == "rejected"
    assert client.get(detail + "/raw").content == original
    assert client.get(detail + "/attachments/0").content.decode().strip() == "Pièce fictive"

    monkeypatch.setenv("AGENT_OPERATOR_ID", "other-editor")
    assert client.get(archive).json()["total"] == 0
    assert client.get(detail).status_code == 404
    assert client.get(detail + "/raw").status_code == 404
    assert client.get(detail + "/attachments/0").status_code == 404

    role(monkeypatch, "owner", [context["pids"][1]])
    assert client.get(archive).json()["total"] == 0
    assert client.get(detail).status_code == 404

    role(monkeypatch, "reader", [context["pids"][0]])
    assert client.get(archive).json()["total"] == 0
    assert client.get(detail).status_code == 404

    role(monkeypatch, "owner")
    monkeypatch.delenv("AGENT_OPERATOR_PROJECT_IDS")
    assert [row["source_id"] for row in client.get(archive).json()["rows"]] == [visible[0]]


def test_knowledge_demotion_obeys_reader_and_project_scope(context, monkeypatch):
    with Brain() as db:
        item = db.query(KnowledgeItem).filter_by(project_id=context['bids'][1]).first()
        kid = item.id
    path = f"/v1/projects/{context['bids'][1]}/knowledge/{kid}/invalidate"
    role(monkeypatch, 'reader')
    assert client.post(path, json={'actor': 'owner'}).status_code == 403
    role(monkeypatch, 'owner', [context['pids'][0]])
    assert client.post(path, json={'actor': 'owner'}).status_code == 404
    wrong = f"/v1/projects/{context['bids'][0]}/knowledge/{kid}/invalidate"
    assert client.post(wrong, json={'actor': 'owner'}).status_code == 404
    bridge = f"/api/v1/projects/{context['pids'][0]}/brain/knowledge/{kid}/invalidate"
    assert client.post(bridge, json={'actor': 'owner'}).status_code == 404


def test_scoped_reader_lists_and_counters_include_only_explicitly_linked_projects(context, monkeypatch):
    role(monkeypatch, "reader", [context["pids"][0]])
    assert [row["id"] for row in client.get("/api/v1/portfolio").json()] == [context["pids"][0]]
    assert [row["id"] for row in client.get("/v1/projects").json()] == [context["bids"][0]]
    sources = client.get("/v1/sources").json()
    assert [row["source_id"] for row in sources] == [context["sources"][0]]
    assert client.get("/v1/stats").json() == {"pending_count": 0, "proposals_count": 1}
    assert [row["id"] for row in client.get("/v1/proposals").json()] == [context["proposals"][0]]
    actions = client.get("/api/v1/actions").json()
    assert actions["pending_mails"] == 0 and all(row["project_id"] == context["pids"][0] for row in actions["actions"])
    knowledge = client.get("/api/v1/workspace/knowledge").json()
    assert knowledge["total"] == 1
    assert all(row["project_id"] == context["bids"][0] for row in knowledge["items"])
    assert all([p["id"] for p in row["erp_projects"]] == [context["pids"][0]] for row in knowledge["items"])
    assert client.get("/api/v1/workspace/meetings").json()["total"] == 1
    assert client.get("/api/v1/workspace/assistant-threads").json()["total"] == 1
    search = client.get("/api/v1/search", params={"q": "Accès"}).json()
    assert search and all(row["project_id"] == context["pids"][0] for row in search)


def test_scoped_mail_page_and_usage_never_expose_other_projects(context, monkeypatch):
    with Brain() as db:
        for project, source in zip(context['bids'], context['sources'], strict=True):
            db.add(AuditLog(event_type='source.processed.v1', project_id=project, actor='test',
                            payload={'source_id': source}))
        db.commit()
    role(monkeypatch, 'reader', [context['pids'][0]])
    response = client.get('/v1/mail/page', params={'scope': 'resolved'})
    assert response.status_code == 200
    assert response.json()['total'] == 1
    assert [row['source_id'] for row in response.json()['rows']] == [context['sources'][0]]
    recent = client.get('/v1/mail/page', params={'scope': 'resolved', 'sort': 'classified', 'limit': 20})
    assert recent.status_code == 200
    assert [row['source_id'] for row in recent.json()['rows']] == [context['sources'][0]]
    assert client.get('/v1/mail/page', params={'project_id': context['bids'][1]}).status_code == 404
    assert client.get('/v1/mail/page', params={'scope': 'pending'}).status_code == 403
    usage = client.get('/v1/mail/project-usage')
    assert usage.status_code == 200
    assert [row['project_id'] for row in usage.json()['projects']] == [context['bids'][0]]


@pytest.mark.parametrize("path", [
    "/api/v1/projects/{pid}", "/api/v1/projects/{pid}/brain/knowledge",
    "/v1/projects/{bid}/knowledge", "/v1/sources/{source}",
    "/api/v1/workspace/assistant-threads/{thread}", "/ui/projects/{bid}",
])
def test_foreign_object_is_hidden_even_if_uuid_is_known(context, monkeypatch, path):
    role(monkeypatch, "reader", [context["pids"][0]])
    path = path.format(pid=context["pids"][1], bid=context["bids"][1], source=context["sources"][1], thread=context["threads"][1])
    assert client.get(path).status_code == 404


def test_empty_scope_does_not_mean_all_projects(context, monkeypatch):
    role(monkeypatch, "reader", [])
    assert client.get("/api/v1/portfolio").json() == []
    assert client.get("/v1/projects").json() == []
    assert client.get("/api/v1/workspace/knowledge").json() == {"items": [], "total": 0}


def test_http_and_internal_dispatch_enforce_same_scope_and_role(context, monkeypatch):
    role(monkeypatch, "reader", [context["pids"][0]])
    assert [row["id"] for row in local_dispatch.call("GET", "/v1/projects")] == [context["bids"][0]]
    with pytest.raises(HTTPException) as error:
        local_dispatch.call("POST", "/v1/projects", {"code": "Denied", "name": "Denied"})
    assert error.value.status_code == 403
    with pytest.raises(HTTPException) as error:
        local_dispatch.call("GET", "/v1/settings")
    assert error.value.status_code == 403
    with pytest.raises(HTTPException) as error:
        local_dispatch.call("GET", f"/v1/sources/{context['sources'][1]}")
    assert error.value.status_code == 404


def test_scoped_editor_can_modify_visible_project_but_not_foreign_project_or_administration(context, monkeypatch):
    role(monkeypatch, "editor", [context["pids"][0]])
    assert client.patch(f"/api/v1/projects/{context['pids'][0]}", json={"title": "Édition autorisée"}).status_code == 200
    assert client.patch(f"/api/v1/projects/{context['pids'][1]}", json={"title": "Interdit"}).status_code == 404
    assert client.put("/v1/settings/ai", json={}).status_code == 403
    assert client.get("/v1/settings").status_code == 403
    assert client.get("/api/v1/workspace/mail-activity").status_code == 403
    assert client.post("/api/v1/projects", json={"code": "Interdit", "title": "Interdit"}).status_code == 403
    assert client.post("/api/v1/projects/import-json", json={}).status_code == 403
    assert client.put(f"/api/v1/projects/{context['pids'][0]}/brain", json={"brain_project_id": context["bids"][1]}).status_code == 403


@pytest.mark.parametrize("action", ["transcribe", "synthesize", "cancel"])
def test_scoped_audio_commands_accept_empty_json_body_and_still_check_project(context, monkeypatch, action):
    visible, foreign = context["pids"]
    headers = {"Content-Type": "application/json"}
    target = f"/api/v1/projects/{visible}/recordings/fixture/{action}"
    role(monkeypatch, "owner", [visible])
    response = client.post(target, headers=headers)
    assert response.status_code == 404 and "Enregistrement" in response.json()["detail"]
    response = client.post(target.replace(visible, foreign), headers=headers)
    assert response.status_code == 404 and response.json()["detail"] == "Projet introuvable"
    response = client.post(target, content="{", headers=headers)
    assert response.status_code == 422 and response.json()["detail"] == "Corps JSON invalide"
    role(monkeypatch, "reader", [visible])
    assert client.post(target, headers=headers).status_code == 403


def test_query_parameter_cannot_expand_authorized_scope(context, monkeypatch):
    role(monkeypatch, "reader", [context["pids"][0]])
    assert client.get("/api/v1/workspace/knowledge", params={"project_id": context["bids"][1]}).status_code == 404
    assert client.get("/api/v1/workspace/meetings", params={"project_id": context["pids"][1]}).status_code == 404
    assert client.get("/v1/sources", params={"project_id": context["bids"][1]}).status_code == 404


def test_autonomy_companion_uses_the_operator_project_scope(context, monkeypatch):
    role(monkeypatch, "reader", [context["pids"][0]])
    # The global reader is allowed for a scoped account; the handler itself
    # filters every affair before reading its questions.
    authorize("GET", "/api/v1/autonomy/solicitations")


def test_chat_and_recall_are_read_queries_with_project_scope(context, monkeypatch):
    role(monkeypatch, "reader", [context["pids"][0]])
    authorize("POST", f"/v1/projects/{context['bids'][0]}/memory/recall", body={"query": "Dates"})
    assert client.post("/v1/projects/chat", json={"project_id": context["bids"][1], "query": "Dates"}).status_code == 404
    allowed = client.post("/v1/projects/chat", json={"project_id": context["bids"][0], "query": "Dates"})
    assert allowed.status_code == 409 and "IA désactivée" in allowed.text


def test_long_project_context_post_is_read_only_and_limited_to_the_operator_project(context, monkeypatch):
    allowed, denied = context["pids"]
    role(monkeypatch, "reader", [allowed])
    body = {"query": "Contexte d’une demande. " * 50 + "AV-2026-21"}
    authorize("POST", f"/internal/kiara/projects/{allowed}/context", body=body)
    with pytest.raises(HTTPException) as rejection:
        authorize("POST", f"/internal/kiara/projects/{denied}/context", body=body)
    assert rejection.value.status_code == 404


def test_private_foreign_person_cannot_be_assigned_by_known_uuid(context, monkeypatch):
    with ERP() as db:
        person = identity.create_person(db, PersonCreate(first_name="Personne", last_name="Privée"))
        ref = identity.create_reference(db, ReferenceCreate(kind="client", code="PRIVATE-" + uuid.uuid4().hex[:8], label="Privé"))
        db.commit()
    role(monkeypatch, "editor", [context["pids"][0]])
    with ERP() as db:
        with pytest.raises(HTTPException) as error:
            identity.patch_identity(db, context["pids"][0], IdentityPatch(expected_revision=0, responsible_id=person["id"]))
        assert error.value.status_code == 404
        db.rollback()
        with pytest.raises(HTTPException) as error:
            identity.patch_identity(db, context["pids"][0], IdentityPatch(expected_revision=0, client_id=ref["id"]))
        assert error.value.status_code == 404
        db.rollback()


def test_invalid_operator_configuration_fails_closed(context, monkeypatch):
    monkeypatch.setenv("AGENT_OPERATOR_ROLE", "unknown")
    assert client.get("/api/v1/session").status_code == 503
    monkeypatch.setenv("AGENT_OPERATOR_ROLE", "reader")
    monkeypatch.setenv("AGENT_OPERATOR_PROJECT_IDS", "all")
    assert client.get("/api/v1/portfolio").status_code == 503


def test_local_host_and_origin_checks_still_precede_authorization(context, monkeypatch):
    role(monkeypatch, "reader")
    assert client.get("/api/v1/session", headers={"host": "foreign.invalid"}).status_code == 400
    assert client.post("/api/v1/projects", json={}, headers={"origin": "https://foreign.invalid"}).status_code == 403


def test_every_registered_write_route_is_denied_to_reader(context, monkeypatch):
    role(monkeypatch, "reader")

    def routes(router):
        for route in router.routes:
            included = getattr(route, "original_router", None)
            if included is not None:
                yield from routes(included)
            else:
                yield route

    checked = 0
    for route in routes(app):
        path = getattr(route, "path", "")
        if not path.startswith(("/api/v1/", "/v1/")):
            continue
        for method in (getattr(route, "methods", None) or set()) - {"GET", "HEAD", "OPTIONS"}:
            if path in {"/api/v1/projects", "/api/v1/sage/run", "/api/v1/session",
                        "/v1/projects/chat", "/v1/projects/chat/stream", "/api/v1/brain/chat",
                        "/api/v1/projects/{project_id}/planning/templates/{version_id}/preview",
                        "/api/v1/projects/{project_id}/documents/preview",
                        "/api/v1/projects/{project_id}/documents/preview-selection",
                        "/api/v1/projects/{project_id}/documents/discover",
                        "/api/v1/projects/{project_id}/documents/discover-folder",
                        "/api/v1/projects/{project_id}/documents/artifacts/{artifact_id}/publication-preview",
                        "/api/v1/projects/{project_id}/deliverable-plan/selection/preview",
                        "/api/v1/projects/{project_id}/gantt/assistant/read",
                        "/api/v1/projects/{project_id}/gantt/assistant/search",
                        "/api/v1/workspace/fusion-settings/personal",
                        "/api/v1/document-settings/personal",
                        "/api/v1/document-settings/personal/restore"} or path.endswith("/memory/recall"):
                continue
            concrete = re.sub(r"\{[^}]+\}", context["pids"][0], path)
            response = client.request(method, concrete, json={})
            assert response.status_code == 403, f"{method} {path}: {response.text}"
            checked += 1
    assert checked >= 70  # Verify the registered ERP and Brain commands, not just sample URLs.


def test_unscoped_editor_cannot_restore_global_references_through_archive_alias(context, monkeypatch):
    role(monkeypatch, "editor")
    assert client.post("/api/v1/projects/import-json", json={}).status_code == 403


def test_scoped_editor_is_not_blocked_from_project_ai_configuration_consumption(context, monkeypatch):
    role(monkeypatch, "editor", [context["pids"][0]])
    out = client.post(f"/api/v1/projects/{context['pids'][0]}/cdc/ai-generate", json={"text": "x" * 100})
    assert out.status_code == 409 and "injoignable" in out.text


def test_global_llm_context_and_erp_dates_do_not_cross_visible_scope(context, monkeypatch):
    from app.services.settings_service import save_section
    import app.services.ai_client as ai_client

    with ERP() as erp:
        # A shared Brain identity does not grant access to another ERP table.
        link = erp.get(BrainLink, context["pids"][1])
        link.brain_project_id = context["bids"][0]
        erp.add(Milestone(project_id=context["pids"][1], title="DATE PRIVÉE", forecast_date="2099-01-01"))
        erp.add(Milestone(project_id=context["pids"][0], title="DATE AUTORISÉE", forecast_date="2027-01-01"))
        erp.commit()
    with Brain() as brain:
        brain.add(KnowledgeItem(project_id=context["bids"][0], kind="decision",
                                subject="Fournisseur retenu", value="ACME", status="validated"))
        brain.add(KnowledgeItem(project_id=context["bids"][1], kind="decision",
                                subject="Prix privé", value="999 999 EUR", status="validated"))
        brain.commit()
        save_section(brain, "ai", {"enabled": True})
    seen = {}

    def fake_chat(cfg, messages, *args, **kwargs):
        seen["messages"] = messages
        return "Contexte reçu."

    monkeypatch.setattr(ai_client, "chat_text", fake_chat)
    role(monkeypatch, "reader", [context["pids"][0]])
    response = client.post("/v1/projects/chat", json={"query": "Fournisseur et dates des jalons ?"})
    assert response.status_code == 200, response.text
    prompt = str(seen["messages"])
    # ERP milestone dates never enter the LLM context, not even for the allowed project.
    assert "DATE PRIVÉE" not in prompt and "2099-01-01" not in prompt
    assert "DATE AUTORISÉE" not in prompt and "2027-01-01" not in prompt
    # A legitimate allowed project fact stays visible; the private one never does.
    assert "ACME" in prompt
    assert "Prix privé" not in prompt and "999 999 EUR" not in prompt
    body = response.json()
    assert body["projects_queried"] == [context["code"] + "0"]
    assert {citation["project_code"] for citation in body["citations"]} == {context["code"] + "0"}
    contexts = client.get("/api/v1/workspace/knowledge").json()["items"]
    assert all([p["id"] for p in row["erp_projects"]] == [context["pids"][0]] for row in contexts)


def test_foreign_source_cannot_be_exposed_via_a_visible_project_proposal(context, monkeypatch):
    with Brain() as db:
        forged = Proposal(project_id=context["bids"][0], source_id=context["sources"][1], kind="decision",
                          subject="Source hors périmètre", value="Texte privé", status="pending")
        db.add(forged)
        db.commit()
        identifier = forged.id
    role(monkeypatch, "editor", [context["pids"][0]])
    listed = client.get("/api/v1/workspace/proposals").json()
    assert listed["total"] == 1 and identifier not in {row["id"] for row in listed["items"]}
    assert client.post(f"/v1/proposals/{identifier}/accept", json={"actor": "owner"}).status_code == 404
