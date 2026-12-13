"""KP‑05: strict proposals, shared review, freshness and conditional undo."""
from datetime import date
import hashlib
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.db import SessionLocal as Brain
from app.main import app
from app.models import Project as BrainProject, Source, SourceArtifact
from backend.app.db import SessionLocal as ERP
from backend.app.models import BrainLink, Milestone, MilestoneCandidate
from backend.app.project_planning_models import PlanningChange
from backend.app.services import milestone_proposals, milestone_scan
from backend.app.services.planning_revision import revision
from backend.app.services.progress_evidence import get_primary_proof, project_scope, worker_context

client = TestClient(app)


@pytest.fixture
def project():
    result = client.post("/api/v1/projects", json={"title": "Affaire fictive", "code": uuid4().hex})
    assert result.status_code == 201, result.text
    project_id = result.json()["id"]
    with Brain() as brain:
        bp = BrainProject(code=uuid4().hex, name="Brain fictif")
        brain.add(bp)
        brain.commit()
        brain_id = bp.id
    with ERP() as erp:
        erp.add(BrainLink(project_id=project_id, brain_project_id=brain_id, brain_code=uuid4().hex))
        target = erp.query(Milestone).filter_by(project_id=project_id, title="PDR").one()
        erp.commit()
        return project_id, brain_id, target.id


def original(project, text, *, owner=None, kind="body_text", extra=None, fingerprint=None):
    project_id, brain_id, _ = project
    owner = project_id if owner is None else owner
    with Brain() as db:
        source = Source(project_id=brain_id, source_type="email", status="resolved",
                        original_uri="test://fixture", sha256=fingerprint or hashlib.sha256(uuid4().bytes).hexdigest(),
                        source_metadata={"erp_project_id": owner, "subject": "Courriel fictif", **(extra or {})})
        db.add(source)
        db.flush()
        db.add(artifact := SourceArtifact(source_id=source.id, kind=kind, content_text=text))
        db.commit()
        return source.id, artifact.id


def propose(project, artifact_id, value, quote, *, field="forecast_date", changed_proof=None, target=None):
    project_id, _, milestone_id = project
    with ERP() as erp, Brain() as brain, worker_context(project_id):
        scope = project_scope(erp, project_id, worker=True)
        proof = get_primary_proof(brain, scope, artifact_id, erp_db=erp)
        candidate = {"milestone_id": target or milestone_id, "date_type": field, "date": value,
                     "quote": quote, "proof": changed_proof if changed_proof is not None else proof}
        result = milestone_proposals.store_progress_date_candidates(
            erp, brain, scope, [candidate], today=date(2026, 12, 12)
        )
        erp.commit()
        return result


def base(project):
    return f"/api/v1/projects/{project[0]}/milestones"


def review(project):
    response = client.get(base(project) + "/review")
    assert response.status_code == 200, response.text
    return response.json()


def decide(project, sheet, candidate, decision="accept", **overrides):
    payload = {"decision": decision, "expected_revision": sheet["planning_revision"],
               "expected_group": candidate["group_revision"], "expected_value": candidate["current_value"],
               "milestone_id": candidate["milestone_id"], **overrides}
    return client.post(base(project) + f"/candidates/{candidate['id']}/decision", json=payload)


def test_proof_type_context_and_date_bounds(project):
    for text, quote, value, field in (
        ("PDR non terminée le 2026-11-15.", "PDR non terminée le 2026-11-15.", "2026-11-15", "actual_date"),
        ("Ce n'était qu'une hypothèse : PDR prévue le 2026-11-15.", "PDR prévue le 2026-11-15.", "2026-11-15", "forecast_date"),
        ("PDR terminée le 2099-11-15.", "PDR terminée le 2099-11-15.", "2099-11-15", "actual_date"),
        ("PDR contractuelle le 2026-11-15 et prévue le 2026-12-15.", "PDR contractuelle le 2026-11-15", "2026-11-15", "contractual_date"),
        ("PDR prévue le 2026-11-15.", "PDR prévue le 2026-11-16.", "2026-11-16", "forecast_date"),
        ("PDR prévue le 21 janvier.", "PDR prévue le 21 janvier.", "2027-01-21", "forecast_date"),
    ):
        _, aid = original(project, text)
        assert not propose(project, aid, value, quote, field=field)
    valid = "PDR contractuelle le 2026-11-15. PDR prévue le 2026-12-15."
    _, aid = original(project, valid)
    assert propose(project, aid, "2026-11-15", "PDR contractuelle le 2026-11-15.", field="contractual_date") == 1
    assert propose(project, aid, "2026-12-15", "PDR prévue le 2026-12-15.") == 1
    with ERP() as erp:
        current = erp.get(Milestone, project[2])
        assert not current.contractual_date and not current.forecast_date and not current.actual_date


def test_reject_group_by_exact_proof_and_reject_stale_matched_set(project):
    line = "PDR prévue le 2026-11-15."
    _, first = original(project, line)
    assert propose(project, first, "2026-11-15", line) == 1
    before = review(project)
    candidate = before["candidates"][0]
    assert candidate["origin"] == "progress" and candidate["confidence"] is None
    response = client.post(base(project) + f"/candidates/{candidate['id']}/decision", json={"decision": "accept"})
    assert response.status_code == 422

    _, second = original(project, line)
    assert propose(project, second, "2026-11-15", line) == 1
    other = "PDR prévue le 2026-11-22."
    _, conflicting = original(project, other)
    assert propose(project, conflicting, "2026-11-22", other) == 1
    assert decide(project, before, candidate).status_code == 409
    after = review(project)
    assert after["planning_revision"] == before["planning_revision"]
    assert after["pending_total"] == 2
    group = next(row for row in after["candidates"] if row["date"] == "2026-11-15")
    assert group["proof_count"] == 2 and group["competing_dates"] == ["2026-11-22"] and group["conflict"]
    response = decide(project, after, group, "reject")
    assert response.status_code == 200, response.text
    with ERP() as erp:
        rows = erp.query(MilestoneCandidate).filter_by(project_id=project[0], status="rejected").all()
        assert len(rows) == 2
        event = erp.query(PlanningChange).filter_by(project_id=project[0]).order_by(PlanningChange.revision.desc()).first()
        assert event.actor_id and event.action == "milestone_changed"
        assert event.value["progress_review"]["decision"] == "rejected"
        assert milestone_proposals.planning_review_action(event) == "progress_date_rejected"
    assert not propose(project, first, "2026-11-15", line[:-1])  # Recut of the same proof.
    assert not propose(project, second, "2026-11-15", line)
    assert review(project)["pending_total"] == 1


def test_accept_arbitrates_visible_alternatives_without_reannouncing_unchanged_proof(project):
    choices = (("2026-11-15", "PDR prévue le 2026-11-15."),
               ("2026-11-22", "PDR reportée au 2026-11-22."))
    evidence = [original(project, line)[1] for _, line in choices]
    for (value, line), artifact in zip(choices, evidence, strict=True):
        assert propose(project, artifact, value, line) == 1
    sheet = review(project)
    picked = next(row for row in sheet["candidates"] if row["date"] == choices[0][0])
    response = decide(project, sheet, picked)
    assert response.status_code == 200, response.text
    assert review(project)["pending_total"] == 0
    with ERP() as erp:
        discarded = erp.query(MilestoneCandidate).filter_by(project_id=project[0], status="superseded").one()
        assert discarded.value == choices[1][0]
    value, line = choices[1]
    assert propose(project, evidence[1], value, line) == 0
    updated = original(project, line)[1]
    assert propose(project, updated, value, line) == 1
    assert review(project)["candidates"][0]["conflict"]


def test_reject_stale_proof_across_revision_and_authorization(project, monkeypatch):
    line = "PDR prévue le 2026-11-15."
    source_id, aid = original(project, line)
    assert propose(project, aid, "2026-11-15", line) == 1
    initial = review(project)
    candidate = initial["candidates"][0]
    monkeypatch.setenv("AGENT_OPERATOR_ROLE", "reader")
    assert decide(project, initial, candidate).status_code == 403
    monkeypatch.delenv("AGENT_OPERATOR_ROLE")
    with Brain() as brain:
        brain.get(Source, source_id).source_metadata = {"erp_project_id": "foreign", "subject": "Source réattribuée"}
        brain.commit()
    assert review(project)["candidates"] == []
    assert decide(project, initial, candidate).status_code == 409
    assert review(project)["planning_revision"] == initial["planning_revision"]


def test_accept_and_conditionally_undo_only_the_selected_field(project):
    milestone = base(project) + "/" + project[2]
    response = client.patch(milestone, json={"contractual_date": "2026-11-04", "forecast_date": "2026-11-08"})
    assert response.status_code == 200, response.text
    line = "PDR prévue le 2026-11-15."
    sid, aid = original(project, line)
    assert propose(project, aid, "2026-11-15", line) == 1
    sheet = review(project)
    row = sheet["candidates"][0]
    assert decide(project, sheet, row, expected_revision=sheet["planning_revision"] + 1).status_code == 409
    assert decide(project, sheet, row, expected_value="").status_code == 409
    assert decide(project, sheet, row, milestone_id=str(uuid4())).status_code == 409
    accepted = decide(project, sheet, row)
    assert accepted.status_code == 200, accepted.text
    current = accepted.json()
    assert current["forecast_date"] == "2026-11-15" and current["contractual_date"] == "2026-11-04"
    assert "quote" not in current["date_sources"]["forecast_date"]
    trail = client.get(milestone + "/history").json()
    assert trail[0]["evidence"]["proofs"][0]["quote"] == line and trail[0]["can_undo"]
    undo_url = milestone + f"/history/{trail[0]['id']}/undo"
    assert client.post(undo_url, json={}).status_code == 422
    assert client.post(undo_url, json={"expected_revision": current["revision"] - 1}).status_code == 409
    undone = client.post(undo_url, json={"expected_revision": current["revision"]})
    assert undone.status_code == 200, undone.text
    assert undone.json()["forecast_date"] == "2026-11-08"
    assert undone.json()["contractual_date"] == "2026-11-04"
    assert client.post(undo_url, json={"expected_revision": undone.json()["revision"]}).status_code == 409

    second_line = "PDR prévue le 2026-11-22."
    second_id, second = original(project, second_line)
    assert propose(project, second, "2026-11-22", second_line) == 1
    second_sheet = review(project)
    next_accepted = decide(project, second_sheet, second_sheet["candidates"][0])
    assert next_accepted.status_code == 200, next_accepted.text
    next_change = client.get(milestone + "/history").json()[0]["id"]
    with Brain() as brain:
        brain.get(Source, second_id).status = "discarded"
        brain.commit()
    historic = client.get(milestone + "/history").json()[0]
    assert "proofs" not in historic["evidence"] and second_line not in str(historic)
    modified = client.patch(milestone, json={"forecast_date": "2026-11-25"}).json()
    blocked = client.post(milestone + f"/history/{next_change}/undo", json={"expected_revision": modified["revision"]})
    assert blocked.status_code == 409
    with ERP() as erp:
        assert erp.get(Milestone, project[2]).forecast_date == "2026-11-25"
        assert revision(erp, project[0]) == modified["revision"]


def test_old_scanner_uses_new_registry_for_current_explicit_primary_proof(project, monkeypatch):
    line = "PDR prévue le 2026-11-15."
    _, aid = original(project, line)
    assert propose(project, aid, "2026-11-15", line) == 1
    other = client.post("/api/v1/projects", json={"title": "Seconde affaire", "code": uuid4().hex}).json()["id"]
    with ERP() as erp:
        erp.add(BrainLink(project_id=other, brain_project_id=project[1], brain_code=uuid4().hex))
        erp.commit()
    original(project, "PDR prévue le 2026-11-18.", owner=other)
    original(project, "PDR prévue le 2026-11-22.", kind="ai_summary")
    rootless, _ = original(project, "PDR prévue le 2026-11-26.")
    with Brain() as brain:
        brain.get(Source, rootless).source_metadata = {"subject": "Courriel sans affaire"}
        brain.commit()
    monkeypatch.setattr("backend.app.routers.cdc.brain_ai_settings", lambda: {"enabled": False})
    with ERP() as erp:
        job = milestone_scan.enqueue(erp, project[0])
    milestone_scan.scan(job["id"])
    sheet = review(project)
    assert sheet["pending_total"] == 1
    assert sheet["candidates"][0]["date"] == "2026-11-15" and sheet["candidates"][0]["proof_count"] == 1


def test_portable_project_keeps_decision_not_citations_or_undo_authority(project):
    from backend.app.services import project_archive, project_planning_archive
    line = "PDR prévue le 2026-11-15."
    _, aid = original(project, line)
    assert propose(project, aid, "2026-11-15", line) == 1
    sheet = review(project)
    result = decide(project, sheet, sheet["candidates"][0])
    assert result.status_code == 200, result.text
    pending_line = "PDR prévue le 2026-11-22."
    _, pending = original(project, pending_line)
    assert propose(project, pending, "2026-11-22", pending_line) == 1
    with ERP() as erp:
        assert not erp.query(MilestoneCandidate).filter_by(project_id=project[0], status="pending").count()
        pending_row = erp.query(MilestoneCandidate).filter_by(project_id=project[0], status=milestone_proposals.PENDING).one()
        exported = project_archive.export_archive(erp, project[0])["tables"]
        candidate = next(row for row in exported["milestone_candidates"] if row["status"] == "historical")
        assert candidate["quote"] == "" and "proof" not in candidate["evidence"]
        assert pending_row.quote == "" and pending_row.status == milestone_proposals.PENDING
        assert pending_line not in str(pending_row.evidence)
        trace, = exported["milestone_changes"]
        assert trace["value"] == "2026-11-15" and trace["evidence"]["actor"]
        assert "proofs" not in trace["evidence"] and trace["evidence"]["portable_history"]
        assert any(row["action"] == "candidate_accepted"
                   and row["value"]["progress_review"]["decision"] == "accepted"
                   for row in exported["project_planning_changes"])
        remapped = project_planning_archive.remap_row(candidate, MilestoneCandidate.__table__,
            {candidate["id"]: "portable-candidate", project[2]: "portable-milestone"}, {}, lambda value, _: value)
        assert remapped["evidence"]["milestone_id"] == "portable-milestone"
        assert remapped["fingerprint"] != candidate["fingerprint"] and remapped["status"] == "historical"


def _old_archive_module(name):
    """Run the actual pre-KP05 validators/mapping against synthetic copies."""
    import subprocess
    from pathlib import Path
    from types import ModuleType

    repository = Path(__file__).resolve().parents[2]
    base = "91ec3f4182abb1079db1689021d7c0c9a05478ef"
    path = f"agent/backend/app/services/{name}.py"
    try:
        frozen = subprocess.check_output(
            ["git", "-C", str(repository), "show", f"{base}:{path}"], stderr=subprocess.DEVNULL)
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("Le commit d’archive de retour est absent de ce checkout")
    module = ModuleType(f"backend.app.services._rollback_{name}")
    module.__package__ = "backend.app.services"
    exec(compile(frozen, f"{base}:{path}", "exec"), module.__dict__)
    return module


def test_kp05_dates_export_and_restore_with_old_and_current_archive_contract(project):
    from copy import deepcopy
    from types import SimpleNamespace
    from backend.app.services import project_archive

    old_planning = _old_archive_module("project_planning_archive")
    old_archive = _old_archive_module("project_archive")
    old_archive.planning_archive = old_planning
    # The current test process registered the new tables; the old executable
    # did not. Give the frozen functions their original schema surface.
    registered = old_archive.Base.metadata
    old_tables = {key: table for key, table in registered.tables.items()
                  if not key.startswith("project_autonomy_")}
    old_archive.Base = SimpleNamespace(metadata=SimpleNamespace(
        tables=old_tables, sorted_tables=[table for table in registered.sorted_tables if table.name in old_tables]))
    milestone_url = base(project) + "/" + project[2]
    forecast = "PDR prévue le 2026-11-15."
    _, observed = original(project, forecast)
    assert propose(project, observed, "2026-11-15", forecast) == 1
    sheet = review(project)
    result = decide(project, sheet, sheet["candidates"][0])
    assert result.status_code == 200, result.text
    change = client.get(milestone_url + "/history").json()[0]
    undone = client.post(milestone_url + f"/history/{change['id']}/undo",
                         json={"expected_revision": result.json()["revision"]})
    assert undone.status_code == 200, undone.text
    assert undone.json()["forecast_date"] == ""

    candidate = "PDR reportée au 2026-11-22."
    _, observed = original(project, candidate)
    assert propose(project, observed, "2026-11-22", candidate) == 1
    sheet = review(project)
    assert decide(project, sheet, sheet["candidates"][0], "reject").status_code == 200
    contract = "PDR contractuelle le 2026-11-11."
    _, observed = original(project, contract)
    assert propose(project, observed, "2026-11-11", contract, field="contractual_date") == 1
    sheet = review(project)
    assert decide(project, sheet, sheet["candidates"][0]).status_code == 200
    assert propose(project, original(project, "PDR prévue le 2026-11-30.")[1],
                   "2026-11-30", "PDR prévue le 2026-11-30.") == 1

    visible_history = client.get(f"/api/v1/projects/{project[0]}/planning/history").json()["items"]
    assert {row["action"] for row in visible_history} == {
        "progress_date_accepted", "progress_date_rejected", "progress_date_undone"}

    with ERP() as erp:
        old_export = old_archive.export_archive(erp, project[0])
        new_export = project_archive.export_archive(erp, project[0])
    for portable in (old_export, new_export):
        timeline = portable["tables"]["project_planning_changes"]
        assert {row["action"] for row in timeline} == {"candidate_accepted", "milestone_changed"}
        typed = [SimpleNamespace(**row) for row in timeline]
        assert {milestone_proposals.planning_review_action(row) for row in typed} == {
            "progress_date_accepted", "progress_date_rejected", "progress_date_undone"}
        corrupted = deepcopy(typed[0])
        corrupted.value["progress_review"]["format"] = "unrecognized/v2"
        assert milestone_proposals.planning_review_action(corrupted) == corrupted.action

    for export, importer in ((old_export, project_archive), (new_export, old_archive)):
        with ERP() as erp:
            restored = importer.import_archive(erp, deepcopy(export), code=uuid4().hex)
        restored_id = restored["id"]
        assert restored_id != project[0]
        with ERP() as erp:
            pdr = erp.query(Milestone).filter_by(project_id=restored_id, title="PDR").one()
            assert pdr.contractual_date == "2026-11-11" and not pdr.forecast_date
            timeline = erp.query(PlanningChange).filter_by(project_id=restored_id).all()
            assert {milestone_proposals.planning_review_action(row) for row in timeline} == {
                "progress_date_accepted", "progress_date_rejected", "progress_date_undone"}
            for row in timeline:
                assert row.value["milestone"]["id"] == pdr.id
                pointer = row.value.get("candidate_id")
                if pointer:
                    assert erp.get(MilestoneCandidate, pointer).project_id == restored_id
            moved = (restored_id, None, pdr.id)
        assert not review(moved)["candidates"]
        history = client.get(base(moved) + f"/{moved[2]}/history").json()
        assert history and not any(row["can_undo"] for row in history)

