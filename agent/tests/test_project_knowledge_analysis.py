"""Durable idle scheduling, evidence isolation and preservation of human decisions."""
import json
import threading
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.db import SessionLocal as Brain
from app.models import Project as BrainProject, KnowledgeItem, MeetingRecording, Source, SourceArtifact, ProvenanceLink
from app.services import llm_activity
from backend.app.db import SessionLocal as Erp
from backend.app.models import Project, BrainLink, CdcAnalysisJob, CdcItem, CdcSource, Milestone
from backend.app.project_knowledge_models import ProjectKnowledgeAnalysis
from backend.app.services import progress_evidence as evidence, project_knowledge_analysis as service
from backend.app.services.project_operator import Operator, current_operator, operator_context, require_project_access

client = TestClient(app)


@pytest.fixture
def project(monkeypatch):
    with Brain() as brain, Erp() as erp:
        bp = BrainProject(code=uuid.uuid4().hex, name="Analyse fictive")
        brain.add(bp)
        brain.commit()
        p = Project(title="Analyse fictive")
        erp.add(p)
        erp.flush()
        erp.add(BrainLink(project_id=p.id, brain_project_id=bp.id))
        target = CdcItem(project_id=p.id, kind="constraint", title="Tenue à 50 °C", source_quote="Tenue à 50 °C", knowledge_status="confirmed")
        erp.add(target)
        milestone = Milestone(project_id=p.id, title="FAT", contractual_date="2026-10-15")
        erp.add(milestone)
        erp.commit()
        info = {"id": p.id, "brain": bp.id, "target": target.id, "milestone": milestone.id}
    monkeypatch.setattr(service, "configured_operator", lambda: Operator("local", "owner", frozenset([info["id"]])))
    monkeypatch.setattr("backend.app.routers.cdc.brain_ai_settings", lambda: {"enabled": True, "provider": "openai_compatible",
        "model": "test", "base_url": "http://127.0.0.1:8768"})
    return info


def add_source(db, project, text, *, meta=None, artifact_meta=None, kind="document_text"):
    source = Source(project_id=project["brain"], status="resolved", source_type="document",
                    original_uri="test://fixture", sha256=uuid.uuid4().hex * 2,
                    source_metadata={"erp_project_id": project["id"]} if meta is None else meta)
    db.add(source)
    db.flush()
    artifact = SourceArtifact(source_id=source.id, kind=kind, content_text=text, content_json=artifact_meta or {})
    db.add(artifact)
    db.flush()
    return source, artifact


def add_link(db, item_id, source, artifact):
    db.add(ProvenanceLink(knowledge_item_id=item_id, source_id=source.id,
        locator={"artifact_id": artifact.id, "mode": "context"}, excerpt_hash=evidence.digest(artifact.content_text)))


def knowledge(project, value="Essai à 50 °C réalisé : conforme, PV signé.", *, synopsis=None,
              meta=None, artifact_meta=None, kind="document_text"):
    with Brain() as db:
        row = KnowledgeItem(project_id=project["brain"], kind="fact", subject="PV thermique",
                            value=value if synopsis is None else synopsis, validated_by="human")
        db.add(row)
        source, artifact = add_source(db, project, "PV thermique\n" + value, meta=meta,
                                      artifact_meta=artifact_meta, kind=kind)
        add_link(db, row.id, source, artifact)
        db.commit()
        return row.id


def answer(project, kid, **kwargs):
    return {"findings": [{"target_id": project["target"], "state": "satisfied", "reason": "Essai à 50 °C documenté.",
                          "knowledge_id": kid, "quote": "Essai à 50 °C réalisé : conforme, PV signé."}], "dates": [], "highlights": [], **kwargs}


def run():
    return service.process_next(idle_seconds=0)


def make_due(project):
    with Erp() as db:
        db.get(ProjectKnowledgeAnalysis, project["id"]).next_due = service.now() - timedelta(seconds=1)
        db.commit()


def test_due_legacy_report_with_exact_inputs_is_reused(project, monkeypatch):
    kid = knowledge(project)
    monkeypatch.setattr(service, "analyse", lambda *args: answer(project, kid))
    assert run()
    with Erp() as db:
        job = db.get(ProjectKnowledgeAnalysis, project["id"])
        completed = job.completed_at
        old = {key: value for key, value in job.report.items() if key != "_baseline"}
        job.report = old
        db.commit()
    make_due(project)
    monkeypatch.setattr(service, "analyse", lambda *args: pytest.fail("The inputs are identical"))
    assert run()
    with Erp() as db:
        job = db.get(ProjectKnowledgeAnalysis, project["id"])
        assert job.completed_at == completed and job.next_due > service.now()
        assert job.report["_baseline"]["knowledge"].keys() == {kid}
        assert {key: value for key, value in job.report.items() if key != "_baseline"} == old
        assert "_baseline" not in service.describe(db, project["id"])["report"]


def test_new_information_keeps_other_proof_and_sends_only_new_text(project, monkeypatch):
    old = knowledge(project)
    monkeypatch.setattr(service, "analyse", lambda *args: answer(project, old))
    assert run()
    new = knowledge(project, "Essai de contrôle prévu le lendemain.")
    make_due(project)
    calls = []

    def analyse(cfg, passages, targets, dates):
        calls.append(([row["id"] for row in passages], [row["id"] for row in targets], dates))
        return {"findings": [], "dates": [], "highlights": []}

    monkeypatch.setattr(service, "analyse", analyse)
    assert run()
    assert calls == [([new], [project["target"]], True)]
    with Erp() as db:
        job = db.get(ProjectKnowledgeAnalysis, project["id"])
        assert job.report["findings"][0]["proofs"][0]["knowledge_id"] == old
        assert job.report["knowledge_count"] == 2


def test_legacy_full_rerun_switches_to_exactly_recovered_delta(project, monkeypatch):
    original = knowledge(project, "Texte des justificatifs " * 700)
    empty = {"findings": [], "dates": [], "highlights": []}
    monkeypatch.setattr(service, "analyse", lambda *args: empty)
    while run():
        pass
    new = knowledge(project, "Nouveau compte rendu de réception.")
    make_due(project)
    with Erp() as db:
        job = db.get(ProjectKnowledgeAnalysis, project["id"])
        job.report = {key: value for key, value in job.report.items() if key != "_baseline"}
        from backend.app.routers.cdc import brain_ai_settings
        job.snapshot = service.configured_snapshot(db, project["id"], brain_ai_settings())
        job.working, job.cursor, job.status = empty, 1, "running"
        assert len(service.pending_batches(job.snapshot)) > 2
        db.commit()

    def analyse(cfg, passages, targets, dates):
        assert [row["id"] for row in passages] == [new]
        return empty

    monkeypatch.setattr(service, "analyse", analyse)
    assert run()
    with Erp() as db:
        job = db.get(ProjectKnowledgeAnalysis, project["id"])
        assert job.status == "completed" and job.report["_baseline"]["knowledge"].keys() == {original, new}


def test_removed_proof_rechecks_only_affected_requirements(project, monkeypatch):
    removed = knowledge(project)
    retained = knowledge(project, "Réception de l’outillage prévue en atelier.")
    with Erp() as db:
        other = CdcItem(project_id=project["id"], kind="requirement", title="Transport", source_quote="Transport")
        db.add(other)
        db.commit()
        other_id = other.id
    monkeypatch.setattr(service, "analyse", lambda *args: answer(project, removed))
    assert run()
    make_due(project)
    with Brain() as db:
        db.get(KnowledgeItem, removed).status = "invalidated"
        db.commit()

    def analyse(cfg, passages, targets, dates):
        assert [row["id"] for row in passages] == [retained]
        assert [row["id"] for row in targets] == [project["target"]]
        assert not dates
        return {"findings": [], "dates": [], "highlights": []}

    monkeypatch.setattr(service, "analyse", analyse)
    assert run()
    with Erp() as db:
        job = db.get(ProjectKnowledgeAnalysis, project["id"])
        assert {row["id"] for row in job.report["findings"]} == {project["target"], other_id}
        assert all(not row["proofs"] for row in job.report["findings"])


def test_budget_deferral_persists_lot_and_retry(project, monkeypatch):
    knowledge(project, "Long texte " * 800)
    calls = []

    def analyse(cfg, passages, targets, dates):
        calls.append(passages)
        if len(calls) == 2:
            raise llm_activity.Deferred("Quota", retry_after_seconds=120)
        return {"findings": [], "dates": [], "highlights": []}

    monkeypatch.setattr(service, "analyse", analyse)
    assert run()
    assert not run()
    with Erp() as db:
        job = db.get(ProjectKnowledgeAnalysis, project["id"])
        assert job.status == "waiting_idle" and job.cursor == 1 and not job.error
        assert job.retry_after > service.now() + timedelta(seconds=100)
        job.retry_after = service.now() - timedelta(seconds=1)
        db.commit()
    assert run()
    assert calls[1] == calls[2] and calls[0] != calls[1]


def test_managed_gateway_budget_response_is_a_deferral(monkeypatch):
    import io
    from urllib.error import HTTPError
    from app.services import ai_client

    gateway = "http://127.0.0.1:8768"
    monkeypatch.setenv("AGENT_KIARA_INFERENCE_URL", gateway)

    def urlopen(request, timeout):
        assert request.get_header("X-kiara-inference-priority") == "project-analysis"
        body = b'{"error":{"code":"background_budget","retry_after_seconds":45}}'
        raise HTTPError(request.full_url, 429, "Quota", {}, io.BytesIO(body))

    monkeypatch.setattr(ai_client.urllib.request, "urlopen", urlopen)
    with llm_activity.idle(0) as available:
        assert available
        with pytest.raises(llm_activity.Deferred) as caught:
            ai_client._post_json(gateway + "/v1/chat/completions", {})
    assert caught.value.retry_after_seconds == 45


def test_completed_analysis_48h_and_canonical_data_unchanged(project, monkeypatch):
    kid = knowledge(project)
    monkeypatch.setattr(service, "analyse", lambda *args: answer(project, kid))
    assert run()
    with Erp() as db:
        job = db.get(ProjectKnowledgeAnalysis, project["id"])
        assert job.status == "completed"
        assert job.next_due - job.completed_at == timedelta(hours=48)
        assert job.report["counts"]["satisfied"] == 1
        assert db.get(CdcItem, project["target"]).knowledge_status == "confirmed"
        assert db.get(Milestone, project["milestone"]).contractual_date == "2026-10-15"
        report = service.describe(db, project["id"])
        assert not report["stale"] and report["items"][0]["proofs"][0]["knowledge_id"] == kid
    monkeypatch.setattr(service, "analyse", lambda *args: pytest.fail("Reanalysed before 48 hours"))
    assert not run()


def test_foreground_activity_blocks_background_and_releases():
    with llm_activity.foreground():
        with llm_activity.idle(0) as available:
            assert not available
    arrived, completed = threading.Event(), threading.Event()
    def foreground():
        arrived.set()
        with llm_activity.foreground():
            completed.set()
    with llm_activity.idle(0) as available:
        assert available
        thread = threading.Thread(target=foreground)
        thread.start()
        assert arrived.wait(1)
        # Synchronize on the condition, not on timing-dependent sleeps.
        with llm_activity._condition:
            assert llm_activity._condition.wait_for(lambda: llm_activity._waiting > 0, timeout=1)
        assert not completed.is_set()
        with pytest.raises(llm_activity.Deferred):
            llm_activity.acquire()
    thread.join(2)
    assert completed.is_set() and llm_activity.status()["active_calls"] == 0


@pytest.mark.parametrize("cfg", [{}, {"base_url": "http://fixture.test:1234"}])
def test_stream_activity_releases_on_generator_close(monkeypatch, cfg):
    from app.services.ai_stream import ChatStream
    from app.services import inference_scheduler as scheduler
    monkeypatch.setattr(ChatStream, "_iterate", lambda self: iter(["premier", "second"]))
    stream = iter(ChatStream(cfg, []))
    assert next(stream) == "premier" and llm_activity.status()["active_calls"] == 1
    assert scheduler.status()["active"] == (1 if cfg else 0)
    stream.close()
    assert llm_activity.status()["active_calls"] == 0
    assert scheduler.status()["active"] == scheduler.status()["waiting"] == 0


@pytest.mark.parametrize("cfg,message", [
    ({}, "fournisseur IA configuré"),
    ({"enabled": True, "provider": "none"}, "fournisseur IA configuré"),
    ({"enabled": True, "provider": "openai_compatible"}, "Adresse du serveur IA invalide"),
    ({"enabled": True, "provider": "ollama", "base_url": "http://[invalid"}, "Adresse du serveur IA invalide"),
    ({"enabled": True, "provider": "openai_compatible", "base_url": "http://fixture.test:invalid"}, "Adresse du serveur IA invalide"),
    ({"enabled": True, "provider": "ollama", "base_url": "http://user:secret@fixture.test"}, "Adresse du serveur IA invalide"),
])
def test_stream_incomplete_configuration_keeps_public_error_and_releases_activity(monkeypatch, cfg, message):
    from app.services import ai_stream, inference_scheduler as scheduler
    monkeypatch.setattr(ai_stream.http.client, "HTTPConnection", lambda *_args, **_kwargs: pytest.fail("Invalid configuration must not open transport"))
    with pytest.raises(ai_stream.ChatStreamError, match=message) as caught:
        list(ai_stream.ChatStream(cfg, []))
    assert "secret" not in str(caught.value)
    assert llm_activity.status()["active_calls"] == 0
    assert scheduler.status()["active"] == scheduler.status()["waiting"] == 0


def test_background_empty_response_uses_one_network_call(monkeypatch):
    from app.services import ai_client
    calls = []
    monkeypatch.setenv("AGENT_KIARA_INFERENCE_URL", "http://127.0.0.1:1234")
    monkeypatch.setattr(ai_client, "_post_json", lambda *args, **kwargs: calls.append(args) or {"choices": [{"message": {"content": ""}}]})
    with pytest.raises(ValueError):
        service.analyse({"enabled": True, "provider": "openai_compatible", "model": "test", "base_url": "http://127.0.0.1:1234"}, [], [], False)
    assert len(calls) == 1 and calls[0][1]["reasoning_effort"] == "none"
    schema = calls[0][1]["response_format"]["json_schema"]["schema"]
    assert set(schema["required"]) == {"findings", "dates", "highlights"}
    assert all(field["maxItems"] == 0 for field in schema["properties"].values())


def test_llm_receives_bounded_text_without_duplicated_full_values(monkeypatch):
    from app.services import ai_client
    sent = []
    monkeypatch.setattr(ai_client, "chat_json", lambda cfg, payload, **kwargs: sent.append(payload) or '{"findings":[],"dates":[],"highlights":[]}')
    service.analyse({}, [{"id": "k", "text": "Selected text", "value": "Full text" * 10000, "provenance": ["internal"], "sources": []}], [], False)
    body = json.loads(sent[0]["messages"][1]["content"])
    assert body["knowledge"] == [{"id": "K1", "text": "Selected text"}] and len(json.dumps(body)) < 100


def test_model_reference_codes_map_to_persistent_evidence_ids(monkeypatch):
    quote = "La réception en atelier a été validée."
    proof = {"source_id": "source-id"}
    knowledge = [{"id": "knowledge-id", "text": quote, "proof": proof}]
    targets = [{"id": "target-id", "title": "Réception", "kind": "requirement", "wording": "", "criterion": ""}]
    finding = {"target_id": "C1", "knowledge_id": "K1", "quote": quote, "state": "satisfied", "reason": "Réception"}

    def reply(cfg, payload, **kwargs):
        body = json.loads(payload["messages"][1]["content"])
        assert body["knowledge"][0]["id"] == "K1"
        assert body["targets"][0]["id"] == "C1"
        return json.dumps({"findings": [finding, {**finding, "knowledge_id": "K2"}], "dates": [], "highlights": []})

    monkeypatch.setattr("app.services.ai_client.chat_json", reply)
    result = service.supported(service.analyse({}, knowledge, targets, False), knowledge, targets, False)
    assert result["findings"] == [{**finding, "target_id": "target-id", "knowledge_id": "knowledge-id", "sources": ["source-id"],
                                     "proof": proof}]


def test_evidence_is_checked_in_all_passages_of_the_same_knowledge_item():
    quote = "La réception en atelier a été validée."
    # A short tail can share a batch with the preceding 6,000-character passage.
    text = "Réception\n" + quote + " " + "x" * 5500
    proof = {"source_id": "s"}
    item = {"id": "k", "passages": [{"ref": proof, "start": 0, "end": len(text)}]}
    references, targets, dates = service.batches({"knowledge": [item], "targets": []})[0]
    batch = [{**entry, "text": text[entry["start"]:entry["end"]]} for entry in references]
    assert len(batch) == 2 and all(row["id"] == "k" for row in batch)
    result = {"findings": [], "dates": [], "highlights": [
        {"knowledge_id": "k", "quote": quote, "reason": "Réception"},
        {"knowledge_id": "other", "quote": quote, "reason": "Autre"},
        {"knowledge_id": "k", "quote": "Réception jamais effectuée.", "reason": "Autre"},
    ]}
    confirmed = service.supported(result, batch, targets, dates)
    assert confirmed["highlights"] == [{**result["highlights"][0], "sources": ["s"], "proof": proof}]


def test_priority_deferral_is_not_an_llm_failure(project, monkeypatch):
    knowledge(project)
    def deferred(*args, **kwargs):
        raise llm_activity.Deferred("Interactive call waiting")
    monkeypatch.setattr("app.services.ai_client._post_json", deferred)
    assert not run()
    with Erp() as db:
        job = db.get(ProjectKnowledgeAnalysis, project["id"])
        assert job.status == "waiting_idle" and not job.error and not job.retry_after


def test_background_inference_preserves_idle_window_for_knowledge_analysis(monkeypatch):
    import io
    import time
    from app.services import ai_client
    from app.services.inference_scheduler import priority_scope

    last_interaction = time.monotonic() - 60
    monkeypatch.setattr(llm_activity, '_last_activity', last_interaction)
    monkeypatch.setattr(ai_client.urllib.request, 'urlopen', lambda *args, **kwargs: io.BytesIO(b'{}'))
    url = 'http://fixture.test/v1/chat/completions'
    with priority_scope('background'):
        ai_client._post_json(url, {})
    assert llm_activity._last_activity == last_interaction
    with llm_activity.idle(30) as available:
        assert available

    monkeypatch.setattr(llm_activity, '_last_activity', last_interaction)
    ai_client._post_json(url, {})
    with llm_activity.idle(30) as available:
        assert not available


def test_knowledge_analysis_can_reserve_next_turn_during_automated_scan():
    import threading
    started, finish = threading.Event(), threading.Event()

    def scan():
        with llm_activity.foreground(count_as_interaction=False):
            started.set()
            finish.wait(5)

    worker = threading.Thread(target=scan)
    worker.start()
    try:
        assert started.wait(2)
        with llm_activity.idle(0) as available:
            assert available
            with llm_activity.foreground():
                assert llm_activity.status()['active_calls'] == 1
    finally:
        finish.set()
        worker.join(5)
    assert llm_activity.status()['active_calls'] == 0


def test_busy_model_does_not_call_llm(project, monkeypatch):
    knowledge(project)
    monkeypatch.setattr(service, "analyse", lambda *args: pytest.fail("Called a busy model"))
    with llm_activity.foreground():
        assert not run()
    with Erp() as db:
        assert db.get(ProjectKnowledgeAnalysis, project["id"]).status == "waiting_idle"


@pytest.mark.parametrize("fault", ["foreign_id", "invented_quote", "foreign_target", "empty"])
def test_unusable_response_never_completes_or_asserts_compliance(project, monkeypatch, fault):
    kid = knowledge(project)
    result = answer(project, kid)
    if fault == "foreign_id":
        result["findings"][0]["knowledge_id"] = uuid.uuid4().hex
    elif fault == "invented_quote":
        result["findings"][0]["quote"] = "L'ensemble des fonctions est conforme."
    elif fault == "foreign_target":
        result["findings"][0]["target_id"] = uuid.uuid4().hex
    monkeypatch.setattr("app.services.ai_client.chat_json", lambda *args, **kwargs: "" if fault == "empty" else json.dumps(result))
    assert not run()
    with Erp() as db:
        job = db.get(ProjectKnowledgeAnalysis, project["id"])
        assert job.status == "failed" and not job.completed_at and not job.report
        assert job.cursor == 0 and job.retry_after > service.now()


def test_changed_knowledge_during_call_discards_result(project, monkeypatch):
    kid = knowledge(project)
    def changed(*args):
        with Brain() as db:
            db.get(KnowledgeItem, kid).status = "invalidated"
            db.commit()
        return answer(project, kid)
    monkeypatch.setattr(service, "analyse", changed)
    assert run()
    with Erp() as db:
        job = db.get(ProjectKnowledgeAnalysis, project["id"])
        assert job.status == "queued" and not job.report and job.cursor == 0


def test_resume_batches_and_conflicts_are_unclear(project, monkeypatch):
    knowledge(project, "A" * 7000)
    calls = []
    def analysed(cfg, chunk, targets, dates):
        calls.append(chunk[0]["text"])
        return {"findings": [{"target_id": project["target"], "knowledge_id": chunk[0]["id"], "quote": "A" * 20,
                              "state": "satisfied" if len(calls) == 1 else "not_satisfied", "reason": "Interprétations contradictoires."}],
                "dates": [], "highlights": []}
    monkeypatch.setattr(service, "analyse", analysed)
    assert run()
    with Erp() as db:
        job = db.get(ProjectKnowledgeAnalysis, project["id"])
        assert job.cursor == 1 and job.status == "running"
        job.status = "waiting_idle"  # persisted state after interrupted idle lease
        db.commit()
    assert run()
    with Erp() as db:
        job = db.get(ProjectKnowledgeAnalysis, project["id"])
        assert job.status == "completed" and job.report["findings"][0]["state"] == "unclear"
    assert len(calls) == 2 and calls[0] != calls[1]


def test_dense_passage_is_split_by_6500_chars_and_tail_evidence_is_accepted(project, monkeypatch):
    """Ancien seuil : un passage de plus de 6 500 caractères tient sur plusieurs lots."""
    quote = "Le contrôle final a été refusé."
    text = "x" * 19000 + quote
    knowledge(project, text)
    seen = []

    def analyse(cfg, chunk, targets, dates):
        seen.append(chunk)
        if quote not in " ".join(row["text"] for row in chunk):
            return {"findings": [], "dates": [], "highlights": []}
        return {"findings": [{"target_id": project["target"], "knowledge_id": chunk[0]["id"], "quote": quote,
                              "state": "not_satisfied", "reason": "Contrôle refusé."}], "dates": [], "highlights": []}

    monkeypatch.setattr(service, "analyse", analyse)
    while run():
        pass
    assert len(seen) == 4
    assert all(sum(len(row["text"]) for row in chunk) <= 6500 for chunk in seen)
    assert any(quote in row["text"] for chunk in seen for row in chunk)
    with Erp() as db:
        assert db.get(ProjectKnowledgeAnalysis, project["id"]).report["counts"]["not_satisfied"] == 1


def test_contradictory_proofs_survive_resume_without_being_deduplicated(project, monkeypatch):
    knowledge(project, "A" * 7000)
    calls = []

    def analysed(cfg, chunk, targets, dates):
        calls.append(chunk[0]["text"])
        state = "satisfied" if len(calls) == 1 else "not_satisfied"
        return {"findings": [{"target_id": project["target"], "knowledge_id": chunk[0]["id"], "quote": "A" * 20,
                              "state": state, "reason": f"Preuve {state}."}], "dates": [], "highlights": []}

    monkeypatch.setattr(service, "analyse", analysed)
    assert run()
    with Erp() as db:
        job = db.get(ProjectKnowledgeAnalysis, project["id"])
        job.status = "waiting_idle"
        db.commit()
    assert run()
    with Erp() as db:
        finding = db.get(ProjectKnowledgeAnalysis, project["id"]).report["findings"][0]
        assert finding["state"] == "unclear"
        assert [proof["state"] for proof in finding["proofs"]] == ["satisfied", "not_satisfied"]
        assert len({proof["quote"] for proof in finding["proofs"]}) == 1
        assert "contradictoire" in finding["reason"].casefold()


def test_missing_proof_is_unknown_and_stale_content_is_not_rendered(project, monkeypatch):
    kid = knowledge(project)
    monkeypatch.setattr(service, "analyse", lambda *args: {"findings": [], "dates": [], "highlights": []})
    assert run()
    with Erp() as db:
        assert db.get(ProjectKnowledgeAnalysis, project["id"]).report["counts"]["unknown"] == 1
    with Brain() as db:
        db.get(KnowledgeItem, kid).status = "invalidated"
        db.commit()
    response = client.get(f"/api/v1/projects/{project['id']}/knowledge-analysis").json()
    assert response["stale"] and not response["items"] and response["total"] == 0
    assert "counts" not in response["report"] and response["coverage"]["state"] == "no_attributed_proof"


@pytest.mark.parametrize("validator", [None, "auto-default", "human"])
def test_foreign_source_not_used_and_read_only_scope(project, monkeypatch, validator):
    with Brain() as db:
        kid = KnowledgeItem(project_id=project["brain"], kind="fact", subject="Non confirmé", value="Essai prétendu conforme", validated_by=validator)
        source = Source(project_id=None, source_type="email", status="resolved", original_uri="test://foreign", sha256=uuid.uuid4().hex * 2)
        db.add_all([kid, source])
        db.flush()
        db.add(ProvenanceLink(knowledge_item_id=kid.id, source_id=source.id))
        db.commit()
    monkeypatch.setattr(service, "analyse", lambda *args: pytest.fail("No admissible knowledge"))
    assert run()
    with Erp() as db:
        assert db.get(ProjectKnowledgeAnalysis, project["id"]).report["knowledge_count"] == 0
        with operator_context(Operator("reader", "reader", frozenset())):
            from fastapi import HTTPException
            with pytest.raises(HTTPException) as error:
                service.describe(db, project["id"])
            assert error.value.status_code == 404
    assert client.get(f"/api/v1/projects/{project['id']}/knowledge-analysis?limit=100").status_code == 422


def test_date_proposals_require_explicit_date_and_do_not_overwrite(project, monkeypatch):
    kid = knowledge(project, "FAT prévue le 20/10/2026. FAT prévue le 21/10 sans année.")
    monkeypatch.setattr(service, "analyse", lambda *args: {"findings": [], "highlights": [], "dates": [
        {"knowledge_id": kid, "title": "FAT", "quote": "FAT prévue le 20/10/2026.", "date": "2026-10-20", "date_type": "forecast_date"},
        {"knowledge_id": kid, "title": "FAT", "quote": "FAT prévue le 21/10 sans année.", "date": "2026-10-21", "date_type": "forecast_date"}]})
    assert run()
    with Erp() as db:
        dates = db.get(ProjectKnowledgeAnalysis, project["id"]).report["dates"]
        assert len(dates) == 1 and dates[0]["date"] == "2026-10-20"
        row = db.get(Milestone, project["milestone"])
        assert not row.forecast_date and row.contractual_date == "2026-10-15"

def test_shared_brain_keeps_only_positive_erp_origin_before_model_and_report(project, monkeypatch):
    from fastapi import HTTPException

    with Erp() as db:
        other = Project(title="Affaire fictive distincte")
        db.add(other)
        db.flush()
        db.add(BrainLink(project_id=other.id, brain_project_id=project["brain"]))
        foreign = other.id
        db.commit()
    eligible = knowledge(project, synopsis="Cette synthèse n'est pas le procès-verbal.")
    knowledge(project, "Texte de l’autre affaire", meta={"erp_project_id": foreign})
    knowledge(project, "Texte sans attribution", meta={})
    knowledge(project, "Synthèse dérivée à écarter", meta={"erp_project_id": project["id"], "derived": True})
    knowledge(project, "Note privée fictive", meta={"erp_project_id": project["id"], "private": True})
    knowledge(project, "Origines en désaccord", artifact_meta={"erp_project_id": foreign})
    mixed = knowledge(project, "Connaissance composite")
    with Brain() as db:
        source, artifact = add_source(db, project, "Deuxième affaire", meta={"erp_project_id": foreign})
        add_link(db, mixed, source, artifact)
        db.commit()

    def tool(cfg, passages, targets, dates):
        actor = current_operator()
        assert actor == Operator(evidence.WORKER_ID, "reader", frozenset({project["id"]}))
        with pytest.raises(HTTPException) as cause:
            require_project_access(project["id"], write=True)
        assert cause.value.status_code == 403
        assert [x["id"] for x in passages] == [eligible]
        assert passages[0]["text"] == "PV thermique\nEssai à 50 °C réalisé : conforme, PV signé."
        return answer(project, eligible)

    monkeypatch.setattr(service, "analyse", tool)
    assert run()
    path = f"/api/v1/projects/{project['id']}/knowledge-analysis"
    response = client.get(path).json()
    assert not response["stale"] and response["report"]["knowledge_count"] == 1
    proof = response["items"][0]["proofs"][0]
    assert proof["proof"]["erp_project_id"] == project["id"]
    assert proof["sources"] == [proof["proof"]["source_id"]]

    with Brain() as db:
        source = db.get(Source, proof["sources"][0])
        source.source_metadata = {"erp_project_id": foreign}
        db.commit()
    response = client.get(path).json()
    assert response["stale"] and response["report"] == {"dates": [], "dates_total": 0, "highlights": [], "highlights_total": 0}
    assert response["total"] == response["total_batches"] == response["cursor"] == 0
    assert proof["sources"][0] not in json.dumps(response)


def test_historical_and_unbound_reports_are_not_reused(project, monkeypatch):
    knowledge(project, "Source dont seule l'association Brain est connue.", meta={})
    monkeypatch.setattr(service, "analyse", lambda *args: pytest.fail("No source belongs explicitly to this ERP project"))
    with Erp() as db:
        db.add(ProjectKnowledgeAnalysis(project_id=project["id"], status="completed", completed_at=service.now(),
            report={"knowledge_count": 1, "findings": [{"reason": "Note historique à masquer"}],
                    "highlights": [{"quote": "Texte historique à masquer"}], "dates": [{"date": "2026-12-11"}]}))
        db.commit()
    response = client.get(f"/api/v1/projects/{project['id']}/knowledge-analysis").json()
    assert response["stale"] and not response["items"] and not response["report"]["dates"]
    assert "Note historique" not in json.dumps(response) and response["coverage"]["state"] == "no_attributed_proof"
    assert run()
    with Erp() as db:
        result = service.describe(db, project["id"])
        assert result["report"]["knowledge_count"] == 0 and result["report"]["counts"] == {"unclear": 0,
            "satisfied": 0, "partial": 0, "not_satisfied": 0, "unknown": 1}


def test_reference_rechecked_in_current_project_and_operator_context(project):
    from fastapi import HTTPException

    with Erp() as erp, Brain() as brain:
        source, artifact = add_source(brain, project, "Procès-verbal fictif de validation.")
        brain.commit()
        scope = evidence.project_scope(erp, project["id"])
        ref = evidence.primary_proofs(brain, scope, include_text=False, recent=True)[0]
        assert "text" not in ref and ref["created_at"] and ref["artifact_id"] == artifact.id
        assert evidence.proof_is_current(erp, brain, scope, {**ref, "quote": "Procès-verbal fictif"})
        assert not evidence.proof_is_current(erp, brain, scope, {**ref, "quote": "Texte différent"})
        assert not evidence.proof_is_current(erp, brain, scope, {**ref, "locator": {"physical_page": 2}})
        outsider = Operator("lecteur-b", "reader", frozenset())
        with operator_context(outsider):
            assert not evidence.primary_proofs(brain, scope)
            assert not evidence.proof_is_current(erp, brain, scope, ref)
            with pytest.raises(HTTPException):
                with evidence.worker_context(project["id"]):
                    pytest.fail("An unrelated actor must not acquire a project context")
        assert evidence.get_primary_proof(brain, scope, artifact.id)["source_id"] == source.id
        with evidence.worker_context(project["id"]):
            batch_scope = evidence.project_scope(erp, project["id"], worker=True)
            assert evidence.proof_is_current(erp, brain, batch_scope, ref)
        assert current_operator() == scope.operator
        artifact.content_json = {"superseded": True}
        brain.commit()
        assert not evidence.proof_is_current(erp, brain, scope, ref)


def test_reviewed_recording_belongs_to_erp_and_current_revision(project):
    from app.services.meeting_audio import transcript_text

    with Erp() as erp, Brain() as brain:
        rows = [{"id": "p1", "start": 0.0, "end": 1.0, "speaker": "S1", "text": "Date fictive à vérifier."}]
        source, artifact = add_source(brain, project, transcript_text(rows, {}), meta={}, kind="transcription")
        recording = MeetingRecording(project_id=project["brain"], erp_project_id=project["id"], source_id=source.id,
            title="Réunion fictive", filename="test.webm", revision=2, reviewed_revision=1, segments=rows)
        brain.add(recording)
        brain.flush()
        artifact.content_json = {"recording_id": recording.id, "revision": 2, "segments": rows, "speaker_names": {}}
        brain.commit()
        scope = evidence.project_scope(erp, project["id"])
        assert not evidence.primary_proofs(brain, scope)
        recording.reviewed_revision = 2
        brain.commit()
        ref = evidence.primary_proofs(brain, scope)[0]
        assert ref["root_id"] == f"recording:{recording.id}" and ref["source_version"] == "2"
        recording.erp_project_id = str(uuid.uuid4())
        brain.commit()
        assert not evidence.proof_is_current(erp, brain, scope, ref)


def test_analysis_waits_for_local_engine_instead_of_sending_excerpts(project, monkeypatch):
    knowledge(project)
    from backend.app.routers import cdc
    monkeypatch.setattr(cdc, "brain_ai_settings", lambda: {
        "enabled": True, "provider": "openai_compatible", "model": "test", "base_url": "https://fixture.invalid",
        "fallback_enabled": True, "fallback_base_url": "http://127.0.0.1:1234"})
    monkeypatch.setattr(service, "analyse", lambda *args: pytest.fail("No unapproved inference attempt"))
    assert not run()
    with Erp() as db:
        assert db.get(ProjectKnowledgeAnalysis, project["id"]).status == "waiting_model"


def test_canonical_note_version_gates_project_projection(project):
    from app.services import note_evidence_bridge
    from backend.app.project_note_schemas import NoteCreate, NoteSave
    from backend.app.services import project_notes

    def text(value):
        return {"blocks": [{"type": "paragraph", "runs": [{"text": value}]}]}

    with Erp() as erp, operator_context(Operator("relecteur", "owner", frozenset({project["id"]}))):
        first = project_notes.create_note(erp, project["id"], NoteCreate(
            command_id=str(uuid.uuid4()), title="Réception fictive", content=text("Première note relue.")))["note"]
        erp.commit()
    assert note_evidence_bridge.process_pending()["received"] == 1
    with Erp() as erp, Brain() as brain:
        scope = evidence.project_scope(erp, project["id"])
        old = evidence.primary_proofs(brain, scope)[0]
        assert old["kind"] == "note_text" and old["source_version"] == first["version_id"]
        assert old["source_sha256"] == first["sha256"] and old["text"].endswith("Première note relue.")
        # Saving a new human version makes the old indexed passage ineligible
        # immediately, even before the cross-database projection worker sees it.
        second = project_notes.save_note(erp, project["id"], first["id"], NoteSave(
            command_id=str(uuid.uuid4()), expected_revision=first["revision"], title=first["title"],
            content=text("Deuxième note relue."), attachment_ids=[]))["note"]
        erp.commit()
        assert not evidence.proof_is_current(erp, brain, scope, old)
        assert not evidence.primary_proofs(brain, scope)
    assert note_evidence_bridge.process_pending()["received"] == 1
    with Erp() as erp, Brain() as brain:
        scope = evidence.project_scope(erp, project["id"])
        new, = evidence.primary_proofs(brain, scope)
        assert new["root_id"] == old["root_id"] and new["source_version"] == second["version_id"]
        assert new["artifact_sha256"] != old["artifact_sha256"]


def completed_cdc_job(db, project, when, *, project_id=None):
    source = CdcSource(project_id=project_id or project["id"], filename="exigences.pdf")
    db.add(source)
    db.flush()
    db.add(CdcAnalysisJob(project_id=project_id or project["id"], source_id=source.id,
                          status="completed", updated_at=when))
    db.commit()


def test_newer_completed_cdc_job_wakes_analysis_before_next_due(project, monkeypatch):
    kid = knowledge(project)
    monkeypatch.setattr(service, "analyse", lambda *args: answer(project, kid))
    assert run()
    with Erp() as db:
        job = db.get(ProjectKnowledgeAnalysis, project["id"])
        job.completed_at = service.now() - timedelta(hours=2)
        job.next_due = service.now() + timedelta(hours=46)
        db.add(CdcItem(project_id=project["id"], kind="requirement", title="Tenue 10 bar",
                       source_quote="Tenue 10 bar"))
        db.commit()
        new_target = db.query(CdcItem).filter_by(project_id=project["id"], title="Tenue 10 bar").one().id
        # Une fin CDC plus ancienne que le dernier bilan ne réveille pas le worker.
        completed_cdc_job(db, project, service.now() - timedelta(hours=3))
    monkeypatch.setattr(service, "analyse", lambda *args: pytest.fail("An older CDC job must not wake the worker"))
    assert not run()

    # Horodatage aware (UTC) comparé à un bilan naïf : le fuseau est normalisé.
    with Erp() as db:
        completed_cdc_job(db, project, datetime.now(timezone.utc) - timedelta(hours=1))
    calls = []

    def analyse(cfg, passages, targets, dates):
        calls.append(([row["id"] for row in targets], dates))
        return {"findings": [], "dates": [], "highlights": []}

    monkeypatch.setattr(service, "analyse", analyse)
    assert run()
    assert calls == [([new_target], False)]
    with Erp() as db:
        job = db.get(ProjectKnowledgeAnalysis, project["id"])
        assert job.completed_at > service.now() - timedelta(minutes=1)
        assert job.report["_cdc_seen_at"]
        assert "_cdc_seen_at" not in service.describe(db, project["id"])["report"]
    # Le rapprochement déjà effectué ne relance pas le worker en boucle.
    monkeypatch.setattr(service, "analyse", lambda *args: pytest.fail("The same CDC completion was already applied"))
    assert not run()


def test_cdc_wake_is_deferred_by_retry_delay(project, monkeypatch):
    knowledge(project)
    empty = {"findings": [], "dates": [], "highlights": []}
    monkeypatch.setattr(service, "analyse", lambda *args: empty)
    assert run()
    with Erp() as db:
        job = db.get(ProjectKnowledgeAnalysis, project["id"])
        job.completed_at = service.now() - timedelta(hours=2)
        job.next_due = service.now() + timedelta(hours=46)
        job.retry_after = service.now() + timedelta(minutes=10)
        db.commit()
        completed_cdc_job(db, project, service.now() - timedelta(hours=1))
    monkeypatch.setattr(service, "analyse", lambda *args: pytest.fail("Retry delay must be respected"))
    assert not run()
    with Erp() as db:
        db.get(ProjectKnowledgeAnalysis, project["id"]).retry_after = service.now() - timedelta(seconds=1)
        db.commit()
    monkeypatch.setattr(service, "analyse", lambda *args: empty)
    assert run()


def archive(project):
    with Erp() as db:
        db.get(Project, project["id"]).status = "archived"
        db.commit()


def test_archive_before_the_model_call_preserves_the_plan_without_failure(project, monkeypatch):
    """Une vraie transition avant modèle : le plan antérieur reste intact."""
    knowledge(project, "A" * 7000)
    empty = {"findings": [], "dates": [], "highlights": []}
    monkeypatch.setattr(service, "analyse", lambda *args: empty)
    assert service.process_next(idle_seconds=0)
    with Erp() as db:
        job = db.get(ProjectKnowledgeAnalysis, project["id"])
        assert job.status == "running" and job.cursor == 1 and not job.report
        plan, working = dict(job.snapshot), dict(job.working)
        assert plan["plan_version"] == service.BASELINE_VERSION
        assert len(service.pending_batches(plan)) == 2

    # L'archivage survient pendant la lecture du lot suivant, donc avant le
    # modèle : la portée capturée n'est plus courante et la lecture échoue.
    read_batch = service._read_batch

    def read_then_archive(db, scope, references):
        archive(project)
        return read_batch(db, scope, references)

    monkeypatch.setattr(service, "_read_batch", read_then_archive)
    monkeypatch.setattr(service, "analyse", lambda *args: pytest.fail("An archived project must not call the model"))
    assert service.process_next(idle_seconds=0)
    with Erp() as db:
        job = db.get(ProjectKnowledgeAnalysis, project["id"])
        assert job.status == "queued" and not job.error and not job.retry_after
        assert not job.report and not job.completed_at
        assert job.snapshot == plan and job.working == working and job.cursor == 1
    # The archived project is no longer selected, so it is never relaunched.
    assert not run()


def test_archive_after_the_model_call_keeps_the_last_report_and_does_not_retry(project, monkeypatch):
    kid = knowledge(project)
    monkeypatch.setattr(service, "analyse", lambda *args: answer(project, kid))
    assert run()
    with Erp() as db:
        job = db.get(ProjectKnowledgeAnalysis, project["id"])
        report, completed = dict(job.report), job.completed_at
    knowledge(project, "Nouveau compte rendu de contrôle.")
    make_due(project)

    def analysis_that_archives(*args):
        archive(project)
        return {"findings": [], "dates": [], "highlights": []}

    monkeypatch.setattr(service, "analyse", analysis_that_archives)
    assert service.process_next(idle_seconds=0)
    with Erp() as db:
        job = db.get(ProjectKnowledgeAnalysis, project["id"])
        assert job.report == report and job.completed_at == completed
        assert job.status == "queued" and not job.error and not job.retry_after
        assert job.snapshot["plan_version"] == service.BASELINE_VERSION and job.cursor == 0
    monkeypatch.setattr(service, "analyse", lambda *args: pytest.fail("An archived project must not resume"))
    assert not run()


def test_cdc_wake_ignores_other_accounts_and_inactive_projects(project, monkeypatch):
    completed = service.now() - timedelta(hours=1)
    with Erp() as db:
        db.add(ProjectKnowledgeAnalysis(project_id=project["id"], status="completed",
            completed_at=service.now() - timedelta(hours=2), next_due=service.now() + timedelta(hours=46), report={}))
        archived = Project(title="Affaire archivée", status="archived")
        foreign = Project(title="Autre compte")
        db.add_all([archived, foreign])
        db.flush()
        archived_id, foreign_id = archived.id, foreign.id
        db.commit()
        completed_cdc_job(db, project, completed, project_id=archived_id)
        completed_cdc_job(db, project, completed, project_id=foreign_id)
    monkeypatch.setattr(service, "configured_operator",
                        lambda: Operator("local", "owner", frozenset([project["id"], archived_id])))
    monkeypatch.setattr(service, "analyse", lambda *args: pytest.fail("Out-of-scope projects must not be analysed"))
    assert not run()
    with Erp() as db:
        assert db.get(ProjectKnowledgeAnalysis, archived_id) is None
        assert db.get(ProjectKnowledgeAnalysis, foreign_id) is None
