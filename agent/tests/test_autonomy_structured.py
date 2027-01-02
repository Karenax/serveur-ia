"""Faits structurés, régression de sélection et revalidation des pièces hors sections."""
from contextlib import contextmanager
import hashlib
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import db as brain_db
from app import models as brain_models
from app.db_support import configure_sqlite
from backend.app import db as erp_db
from backend.app.models import BrainLink, Project
from backend.app.project_autonomy_models import ProjectAutonomyNote, ProjectAutonomyState
from backend.app.routers import project_autonomy as api
from backend.app.services import progress_evidence, project_autonomy as worker
from backend.app.services import project_delivery_summary


def _item(piece, kind, index):
    return {"id": f"{piece}-{kind}-{index}", "kind": kind,
            "quote": f"Observation vérifiée {kind} numéro {index} de la pièce {piece}.",
            "proof": {"artifact_id": piece}}


def _observation():
    return {
        "metrics": {"task_total": 0, "task_done": 0, "blocked": 0, "overdue": 0,
                    "consumed_hours": None, "budget_hours": None, "remaining_hours": None,
                    "current_milestone": None, "next_deadline": None, "source_health": {}},
        "refs": [], "targets": [],
        "inventory": {"pieces": {"total": 3, "complete": True, "pages": 1},
                      "targets": {"total": 0, "complete": True, "pages": 0}},
        "limited": False, "mode": "observe", "today": "2026-12-16",
        "families": ["planning", "operations", "documents"],
        "policy_version": worker.inputs.POLICY_VERSION,
        "business_audit": {"phase": {"id": "unknown", "label": "Inconnue"}, "checks": [],
                           "families": ["planning", "operations", "documents"], "limited": False},
    }


def test_content_keeps_every_item_without_the_former_selection_loop():
    plan = {"a": {"facts": 30}, "b": {"decisions": 4, "risks": 3}, "c": {"actions": 5}}
    keys, results = [], {}
    for piece, themes in plan.items():
        for kind, count in themes.items():
            for index in range(count):
                key = f"{piece}-{kind}-{index}"
                keys.append(key)
                results[key] = {"valid": True, "items": [_item(piece, kind, index)]}
    content = worker._content({"observation": _observation(), "keys": keys, "results": results,
                               "gateway": True})
    included = [item for section in content["sections"] for item in section["items"]]
    assert len(included) == len(keys)
    # The unbounded selection cursor that used to loop is gone rather than fixed.
    assert not hasattr(worker, "_selection_order")


def test_delivery_summary_reads_ce_declarations_and_lop_cells():
    ce = ("Déclaration CE de conformité\n"
          "Réf : DCE-2026-041\nSN : 001\n")
    lop = ("A12 = 41 | B12 = Armoire | H12 = Action en cours de traitement | "
           "K12 = Point clos pour le lot 2\n"
           "A13 = 42 | B13 = Coffret | H13 = Action en cours de traitement | K13 = En attente\n"
           "A14 = 43 | B14 = Câblage | H14 = Soldé | K14 = Point clos pour le lot 4\n"
           "Points non clos extraits | B6 = 2\n")
    summary = project_delivery_summary.summarize([ce, lop])
    assert summary["ce"] == {"declarations": 1, "serials": ["001"]}
    assert summary["lop"] == {"non_closed": [41, 42], "count": 2, "b6": 2,
                              "conflict": True, "conflict_points": [41]}
    text = project_delivery_summary.format_summary(summary)
    assert "Déclarations CE : 1 | SN 001." in text
    assert ("Points non clos extraits : 2 | B6 = 2 | points en conflit H/K : 41."
            in text)
    # No free text, name, price or milestone date leaves the deterministic block.
    assert "Armoire" not in text and "lot 2" not in text and "2026" not in text


@pytest.fixture()
def stores(tmp_path, monkeypatch):
    engines = [create_engine(f"sqlite:///{(tmp_path / name).as_posix()}",
                             connect_args={"check_same_thread": False})
               for name in ("structured-erp.db", "structured-brain.db")]
    for engine in engines:
        configure_sqlite(engine)
    erp_db.Base.metadata.create_all(engines[0])
    brain_db.Base.metadata.create_all(engines[1])
    erp, brain = (sessionmaker(bind=engine, autoflush=False) for engine in engines)
    for module, name, value in ((worker, "SessionLocal", erp), (progress_evidence, "ERP", erp),
                                (api, "Brain", brain), (brain_db, "SessionLocal", brain)):
        monkeypatch.setattr(module, name, value)
    monkeypatch.delenv("AGENT_OPERATOR_PROJECT_IDS", raising=False)
    monkeypatch.setenv("AGENT_OPERATOR_ROLE", "owner")
    monkeypatch.setenv("AGENT_OPERATOR_ID", "local-editor")
    with erp() as db:
        db.add(Project(id="erp-a", code="DEMO-142", title="Affaire A"))
        db.flush()
        db.add(BrainLink(project_id="erp-a", brain_project_id="brain-a"))
        db.commit()
    with brain() as db:
        db.add(brain_models.Project(id="brain-a", code="DIRECTORY", name="Affaires fictives"))
        db.commit()
    return SimpleNamespace(erp=erp, brain=brain)


def _delivery_ref(stores, text="Déclaration CE\nRéf : DCE-2026-041\nSN : 001\n"):
    with stores.brain() as db:
        db.add(brain_models.Source(id="dce", project_id="brain-a", source_type="email",
                                   status="resolved", sha256=hashlib.sha256(b"dce").hexdigest(),
                                   original_uri="fixture://dce",
                                   source_metadata={"erp_project_id": "erp-a", "subject": "DCE"}))
        db.flush()
        db.add(brain_models.SourceArtifact(id="dce-page", source_id="dce", kind="body_text",
                                           content_text=text))
        db.commit()
    with stores.erp() as db, stores.brain() as brain:
        scope = progress_evidence.project_scope(db, "erp-a")
        proof, = progress_evidence.primary_proofs(brain, scope, include_text=False, erp_db=db)
    return progress_evidence.proof_reference(proof)


def _published_note(stores, ref, digest=None):
    summary = {"ce": {"declarations": 1, "serials": ["001"]}}
    data = {"brief": "Le bilan s’appuie sur la déclaration CE.",
            "delivery_summary": summary, "delivery_refs": [ref], "sections": [],
            "metrics": {"task_total": 0, "task_done": 0, "blocked": 0, "overdue": 0,
                        "consumed_hours": None, "budget_hours": None, "remaining_hours": None,
                        "current_milestone": None, "next_deadline": None, "source_health": {}},
            "questions": [], "findings": [], "families": ["documents"],
            "coverage": {"processed": 0, "total": 0, "remaining": 0, "failed": 0, "limited": False},
            "business_audit": {"phase": {"id": "unknown", "label": "Inconnue"}, "checks": [],
                               "families": ["documents"], "limited": False}}
    with stores.erp() as db:
        db.add(ProjectAutonomyState(project_id="erp-a", mode="off", paused=False, revision=0, head=1))
        db.add(ProjectAutonomyNote(project_id="erp-a", revision=1, created_at=1, observed_at=1,
                                   digest=digest or worker._note_digest(data),
                                   input_fingerprint="", data=data))
        db.commit()


def test_read_revalidates_delivery_refs_and_hides_brief_when_access_is_lost(stores):
    ref = _delivery_ref(stores)
    _published_note(stores, ref, digest="empreinte-ancienne")
    with stores.erp() as db:
        # An old note digest is no longer a current brief, even before any rereading.
        assert api.describe("erp-a", db)["note"]["brief"] is None
    with stores.erp() as db:
        note = db.get(ProjectAutonomyNote, ("erp-a", 1))
        note.digest = worker._note_digest(note.data)
        db.commit()
    with stores.erp() as db:
        assert api.describe("erp-a", db)["note"]["brief"] == "Le bilan s’appuie sur la déclaration CE."
    with stores.brain() as brain:
        brain.get(brain_models.Source, "dce").source_metadata = {"erp_project_id": "erp-b"}
        brain.commit()
    with stores.erp() as db:
        view = api.describe("erp-a", db)["note"]
    assert view["brief"] is None
    # The stored references never reach the client: the binding identifiers are
    # absent from the rendered view, not merely the whole dictionary.
    assert "delivery_refs" not in view
    rendered = repr(view)
    for field in ("artifact_id", "source_id", "source_sha256", "scope_stamp"):
        value = ref[field]
        assert isinstance(value, str) and value
        assert value not in rendered, field
