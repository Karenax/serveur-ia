"""Seconde lecture CDC : périmètre des verdicts, décisions et dédoublonnage.

Chaque test isole un défaut constaté : ligne d'un autre document au même numéro
de page, référence ou citation hors du passage relu, ligne revue manuellement
pendant l'appel IA, confirmation d'une question ouverte, troncature des éléments
vérifiés, décisions dupliquées et première extraction vide.
"""
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("MINIPILOT_HOME", tempfile.mkdtemp(prefix="agent-cdc-verify-"))

import backend.app.services.cdc_generation as cdc_gen  # noqa: E402
from backend.app.db import Base, SessionLocal, engine, init_db  # noqa: E402
from backend.app.models import (BusinessDecision, CdcEvidenceAnchor, CdcItem,  # noqa: E402
                                CdcSource, CdcSourcePage, Project)


def setup_function(_):
    Base.metadata.drop_all(bind=engine)
    init_db()


def _project(db, code="VER", title="Vérification CDC"):
    project = Project(code=code, title=title)
    db.add(project)
    db.flush()
    return project


def _source(db, project, texts: dict[int, str], name="cdc.txt"):
    source = CdcSource(project_id=project.id, filename=name, pages=len(texts))
    db.add(source)
    db.flush()
    pages = {}
    for number, text in texts.items():
        page = CdcSourcePage(source_id=source.id, physical_page=number, extracted_text=text,
                             character_count=len(text))
        db.add(page)
        pages[number] = page
    db.flush()
    return source, pages


def _item(db, project, source, page, *, wording, quote, human_id, kind="requirement",
          status="candidate"):
    item = CdcItem(project_id=project.id, kind=kind, human_id=human_id, title=wording,
                   normalized_wording=wording, source_quote=quote,
                   physical_page=page.physical_page, knowledge_status=status,
                   modality="mandatory")
    db.add(item)
    db.flush()
    db.add(CdcEvidenceAnchor(item_id=item.id, source_id=source.id, source_page_id=page.id,
                             physical_page=page.physical_page, locator="Page physique",
                             quote=quote))
    db.flush()
    return item


def _verify(db, project, source, pages, *, pages_per_batch=1):
    active = db.query(CdcItem).filter_by(project_id=project.id).all()
    existing = {(item.kind, cdc_gen.wording_key(item.normalized_wording)): item
                for item in active}
    kind_numbers = {kind: sum(1 for item in active if item.kind == kind) for kind in cdc_gen.KINDS}
    return cdc_gen.verify_analysis(
        db, project.id, source, list(pages.values()), ai_cfg={"model": "test"}, existing=existing,
        kind_numbers=kind_numbers, pages_per_batch=pages_per_batch)


def _checks_for(payload, quote_by_ref=None):
    """Verdicts « confirmed » pour les seules références réellement proposées."""
    listing = payload["messages"][1]["content"].split("ELEMENTS A VERIFIER:")[1]
    listing = listing.split("SOURCES:")[0]
    checks = []
    for line in listing.splitlines():
        line = line.strip()
        if not line.startswith("- ref="):
            continue
        ref = line.split("ref=")[1].split("|")[0].strip()
        checks.append({"item_ref": ref, "verdict": "confirmed",
                       "source_quote": (quote_by_ref or {}).get(ref, "Le socle doit resister"),
                       "source_revision_id": "", "physical_page": 1})
    return checks


def _auto_decisions(db, project):
    return db.query(BusinessDecision).filter_by(
        project_id=project.id, operation=cdc_gen.AUTO_VERIFY_OPERATION).all()


def test_other_document_item_on_the_same_page_is_never_confirmed(monkeypatch):
    text = "Le capot doit rester ferme pendant le cycle."
    with SessionLocal() as db:
        project = _project(db)
        source_a, pages_a = _source(db, project, {3: text}, name="doc-a.txt")
        source_b, pages_b = _source(db, project, {3: text}, name="doc-b.txt")
        foreign = _item(db, project, source_a, pages_a[3], wording="capot ferme",
                        quote="capot doit rester ferme", human_id="EXG-001")
        db.commit()
        foreign_id = foreign.id

        listings = []

        def fake(_cfg, payload, json_schema=None, timeout=None, **kwargs):
            listings.append(payload["messages"][1]["content"])
            return json.dumps({"checks": [{
                "item_ref": "EXG-001", "verdict": "confirmed",
                "source_quote": "capot doit rester ferme", "source_revision_id": source_b.id,
                "physical_page": 3}], "items": []})

        monkeypatch.setattr(cdc_gen, "chat_json", fake)
        result = _verify(db, project, source_b, pages_b)

        item = db.get(CdcItem, foreign_id)
        db.refresh(item)
        assert item.knowledge_status == "candidate"
        assert item.criterion is None
        assert result["auto_confirmed"] == 0 and result["confirmed"] == 0
        assert _auto_decisions(db, project) == []
        # la ligne de l'autre CDC n'est même pas proposée au modèle
        assert all("EXG-001" not in listing for listing in listings)


def test_quote_outside_the_relayed_passage_is_refused(monkeypatch):
    with SessionLocal() as db:
        project = _project(db)
        source, pages = _source(db, project, {
            1: "Le socle doit resister a 500 kg.",
            2: "La peinture doit etre bleue.",
        })
        item = _item(db, project, source, pages[1], wording="socle 500 kg",
                     quote="Le socle doit resister", human_id="EXG-001")
        db.commit()
        item_id = item.id

        calls = []

        def fake(_cfg, payload, json_schema=None, timeout=None, **kwargs):
            calls.append(payload["messages"][1]["content"])
            # le passage de la page 1 ne contient pas la citation de la page 2
            if len(calls) > 1:
                return json.dumps({"checks": [], "items": []})
            return json.dumps({"checks": [{
                "item_ref": "EXG-001", "verdict": "confirmed",
                "source_quote": "La peinture doit etre bleue",
                "source_revision_id": source.id, "physical_page": 2}], "items": []})

        monkeypatch.setattr(cdc_gen, "chat_json", fake)
        result = _verify(db, project, source, pages, pages_per_batch=1)

        db.refresh(item)
        assert "EXG-001" in calls[0]
        assert item.knowledge_status == "candidate"
        assert result["confirmed"] == 0 and result["auto_confirmed"] == 0
        assert result["unresolved"] >= 1
        assert _auto_decisions(db, project) == []
        pages_with_evidence = {anchor.physical_page for anchor in db.query(
            CdcEvidenceAnchor).filter_by(item_id=item_id).all()}
        assert pages_with_evidence == {1}


def test_manual_review_during_the_ai_call_freezes_the_line(monkeypatch):
    text = "Le socle doit resister a 500 kg."
    with SessionLocal() as db:
        project = _project(db)
        source, pages = _source(db, project, {1: text})
        item = _item(db, project, source, pages[1], wording="socle 500 kg",
                     quote="Le socle doit resister", human_id="EXG-001")
        db.commit()
        item_id = item.id
        listings = []

        def fake(_cfg, payload, json_schema=None, timeout=None, **kwargs):
            listings.append(payload["messages"][1]["content"])
            # le validateur retouche la ligne pendant que l'IA réfléchit : statut inchangé
            db.add(BusinessDecision(project_id=project.id, item_id=item_id, actor="validator",
                                    operation="cdc.review", previous_value="{}",
                                    new_value=json.dumps({"criterion": "charge admissible"})))
            db.commit()
            return json.dumps({"checks": [{
                "item_ref": "EXG-001", "verdict": "confirmed",
                "source_quote": "Le socle doit resister",
                "source_revision_id": source.id, "physical_page": 1}], "items": []})

        monkeypatch.setattr(cdc_gen, "chat_json", fake)
        result = _verify(db, project, source, pages)

        row = db.get(CdcItem, item_id)
        db.refresh(row)
        assert row.knowledge_status == "candidate"
        assert result["auto_confirmed"] == 0
        assert _auto_decisions(db, project) == []
        # la ligne était bien proposée : c'est la relecture en base qui l'a protégée
        assert any("EXG-001" in listing for listing in listings)


def test_manually_reviewed_candidate_is_not_proposed(monkeypatch):
    text = "Le socle doit resister a 500 kg."
    with SessionLocal() as db:
        project = _project(db)
        source, pages = _source(db, project, {1: text})
        item = _item(db, project, source, pages[1], wording="socle 500 kg",
                     quote="Le socle doit resister", human_id="EXG-001")
        db.add(BusinessDecision(project_id=project.id, item_id=item.id, actor="validator",
                                operation="cdc.bulk_review", previous_value="candidate",
                                new_value="to_confirm"))
        db.commit()
        listings = []

        def fake(_cfg, payload, json_schema=None, timeout=None, **kwargs):
            listings.append(payload["messages"][1]["content"])
            return json.dumps({"checks": [], "items": []})

        monkeypatch.setattr(cdc_gen, "chat_json", fake)
        _verify(db, project, source, pages)
        assert all("EXG-001" not in listing for listing in listings)


def test_open_point_is_never_confirmed(monkeypatch):
    text = "Le plan de maintenance est fourni en annexe (information)."
    with SessionLocal() as db:
        project = _project(db)
        source, pages = _source(db, project, {1: text})
        item = _item(db, project, source, pages[1], wording="plan annexe",
                     quote="Le plan de maintenance est fourni", human_id="QST-001",
                     kind="open_point", status="candidate")
        db.commit()
        item_id = item.id

        def fake(_cfg, payload, json_schema=None, timeout=None, **kwargs):
            return json.dumps({"checks": [{
                "item_ref": "QST-001", "verdict": "confirmed",
                "source_quote": "Le plan de maintenance est fourni",
                "source_revision_id": source.id, "physical_page": 1}], "items": []})

        monkeypatch.setattr(cdc_gen, "chat_json", fake)
        result = _verify(db, project, source, pages)

        row = db.get(CdcItem, item_id)
        db.refresh(row)
        assert row.knowledge_status == "candidate"
        assert result["confirmed"] == 0 and result["auto_confirmed"] == 0
        assert _auto_decisions(db, project) == []


def test_identical_decisions_are_recorded_once(monkeypatch):
    text = "Le socle doit resister a 500 kg."
    with SessionLocal() as db:
        project = _project(db)
        source, pages = _source(db, project, {1: text})
        item = _item(db, project, source, pages[1], wording="socle 500 kg",
                     quote="Le socle doit resister", human_id="EXG-001")
        db.commit()
        item_id = item.id

        def fake(_cfg, payload, json_schema=None, timeout=None, **kwargs):
            return json.dumps({"checks": _checks_for(payload), "items": []})

        monkeypatch.setattr(cdc_gen, "chat_json", fake)
        first = _verify(db, project, source, pages)
        second = _verify(db, project, source, pages)

        row = db.get(CdcItem, item_id)
        db.refresh(row)
        assert row.knowledge_status == "confirmed"
        assert first["auto_confirmed"] == 1
        assert second["auto_confirmed"] == 0
        assert len(_auto_decisions(db, project)) == 1
        assert db.query(CdcEvidenceAnchor).filter_by(item_id=item_id).count() == 1


def test_verification_splits_candidates_into_groups(monkeypatch):
    total = cdc_gen.VERIFY_GROUP_SIZE + 10
    text = " ".join(f"Preuve {number}." for number in range(1, total + 1))
    with SessionLocal() as db:
        project = _project(db)
        source, pages = _source(db, project, {1: text})
        for number in range(1, total + 1):
            _item(db, project, source, pages[1], wording=f"preuve {number}",
                  quote=f"Preuve {number}.", human_id=f"EXG-{number:03d}")
        db.commit()
        calls = []

        def fake(_cfg, payload, json_schema=None, timeout=None, **kwargs):
            calls.append(payload["messages"][1]["content"])
            return json.dumps({"checks": _checks_for(payload,
                                                     {f"EXG-{n:03d}": f"Preuve {n}."
                                                      for n in range(1, total + 1)}),
                               "items": []})

        monkeypatch.setattr(cdc_gen, "chat_json", fake)
        result = _verify(db, project, source, pages)

        assert len(calls) == 2
        assert result["auto_confirmed"] == total
        assert db.query(CdcItem).filter_by(
            project_id=project.id, knowledge_status="confirmed").count() == total


def test_empty_first_extraction_still_runs_a_completion_pass(monkeypatch):
    text = "Le capot doit rester ferme pendant le cycle."
    with SessionLocal() as db:
        project = _project(db)
        source, pages = _source(db, project, {1: text})
        listings = []

        def fake(_cfg, payload, json_schema=None, timeout=None, **kwargs):
            listings.append(payload["messages"][1]["content"])
            return json.dumps({"checks": [], "items": [{
                "kind": "requirement", "title": "Capot ferme",
                "normalized_wording": "capot ferme",
                "source_revision_id": source.id, "physical_page": 1,
                "source_quote": "Le capot doit rester ferme",
                "modality": "mandatory", "priority": "p1", "confidence": 0.8}]})

        monkeypatch.setattr(cdc_gen, "chat_json", fake)
        result = _verify(db, project, source, pages)

        assert listings and "(aucun)" in listings[0]
        assert result["created"] == 1
        created = db.query(CdcItem).filter_by(project_id=project.id).all()
        assert len(created) == 1 and created[0].knowledge_status == "candidate"


def test_persist_batch_never_enriches_another_document_line():
    text = "Le capot doit rester ferme pendant le cycle."
    with SessionLocal() as db:
        project = _project(db)
        source_a, pages_a = _source(db, project, {1: text}, name="doc-a.txt")
        source_b, pages_b = _source(db, project, {1: text}, name="doc-b.txt")
        foreign = _item(db, project, source_a, pages_a[1], wording="capot ferme",
                        quote="Le capot doit rester ferme", human_id="EXG-001")
        db.commit()
        foreign_id = foreign.id
        candidate = cdc_gen.GeneratedCdcItem(
            kind="requirement", title="Capot ferme", normalized_wording="capot ferme",
            source_revision_id=source_b.id, physical_page=1,
            source_quote="Le capot doit rester ferme", modality="mandatory",
            priority="p1", criterion="critère du document B", confidence=0.8)
        batch = cdc_gen.GeneratedCdcBatch(items=[candidate], invalid_items=0)
        existing = {("requirement", cdc_gen.wording_key("capot ferme")): foreign}
        kind_numbers = {kind: 1 if kind == "requirement" else 0 for kind in cdc_gen.KINDS}

        accepted, rejected = cdc_gen._persist_batch(
            db, project.id, source_b, list(pages_b.values()), batch, existing,
            kind_numbers, 0, 0)
        db.commit()

        row = db.get(CdcItem, foreign_id)
        db.refresh(row)
        assert row.criterion is None and row.knowledge_status == "candidate"
        anchors = db.query(CdcEvidenceAnchor).filter_by(item_id=foreign_id).all()
        assert [anchor.source_id for anchor in anchors] == [source_a.id]
        assert (accepted, rejected) == (1, 0)
        local = db.query(CdcItem).filter(CdcItem.project_id == project.id,
                                         CdcItem.id != foreign_id).one()
        assert local.criterion == "critère du document B"
        assert {anchor.source_id for anchor in db.query(CdcEvidenceAnchor)
                .filter_by(item_id=local.id).all()} == {source_b.id}


def test_persist_batch_keeps_manually_reviewed_fields():
    text = "Le socle doit resister a 500 kg."
    with SessionLocal() as db:
        project = _project(db)
        source, pages = _source(db, project, {1: text})
        item = _item(db, project, source, pages[1], wording="socle 500 kg",
                     quote="Le socle doit resister", human_id="EXG-001")
        db.add(BusinessDecision(project_id=project.id, item_id=item.id, actor="validator",
                                operation="cdc.review", previous_value="{}",
                                new_value=json.dumps({"criterion": "décision humaine"})))
        db.commit()
        item_id = item.id
        candidate = cdc_gen.GeneratedCdcItem(
            kind="requirement", title="Socle", normalized_wording="socle 500 kg",
            source_revision_id=source.id, physical_page=1,
            source_quote="Le socle doit resister", modality="mandatory", priority="p1",
            criterion="critère IA", unit="kg", confidence=0.9)
        batch = cdc_gen.GeneratedCdcBatch(items=[candidate], invalid_items=0)
        existing = {("requirement", cdc_gen.wording_key("socle 500 kg")): item}
        kind_numbers = {kind: 1 if kind == "requirement" else 0 for kind in cdc_gen.KINDS}

        accepted, _ = cdc_gen._persist_batch(
            db, project.id, source, list(pages.values()), batch, existing,
            kind_numbers, 0, 0)
        db.commit()

        row = db.get(CdcItem, item_id)
        db.refresh(row)
        assert row.criterion is None and row.unit is None
        assert db.query(CdcEvidenceAnchor).filter_by(item_id=item_id).count() == 1
        assert accepted == 0
