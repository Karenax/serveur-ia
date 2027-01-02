"""Synthetic checks of the delivery facts rebuilt from every documentary piece.

No real document, database or network is used: proofs are plain dictionaries and
the summary is captured instead of being computed.
"""
import json
from types import SimpleNamespace

import pytest

from backend.app.services import project_autonomy as autonomy
from backend.app.services import project_autonomy_inputs as inputs
from backend.app.services import project_brief_batches as batches


PROOF_FIELDS = (
    "erp_project_id", "brain_project_id", "scope_stamp", "source_id", "source_sha256",
    "source_version", "artifact_id", "artifact_sha256", "kind", "locator",
)


def ref(artifact_id, kind="document_page", label="PO-4512.pdf", *,
        root_id="root-1", ordinal=1, created_at=""):
    return {"artifact_id": artifact_id, "kind": kind, "label": label, "root_id": root_id,
            "locator": {"ordinal": ordinal}, "created_at": created_at}


def proof(value, text):
    built = {field: f"{field}-{value['artifact_id']}" for field in PROOF_FIELDS}
    built.update({"kind": value["kind"], "locator": value.get("locator") or {}, "text": text})
    return built


def work(refs, *, keys=(), results=None, lots=()):
    return {"observation": {"refs": list(refs)}, "keys": list(keys), "results": dict(results or {}),
            "lots": list(lots)}


def lot(reference, key):
    """One frozen lot entry: the reading plan binds a key to its own piece."""
    return {"ref": reference, "lot": 0, "key": key}


@pytest.fixture()
def reads(monkeypatch):
    """Record every proof read and capture the texts handed to the summary."""
    texts, proofs, seen = {}, {}, []

    def fake_get_proof(claim, reference):
        texts.setdefault(reference["artifact_id"], 1)
        if reference["artifact_id"] not in proofs:
            raise AssertionError("preuve non préparée : " + reference["artifact_id"])
        return proofs[reference["artifact_id"]]

    def summarize(values):
        seen.append(list(values))
        return {"basis": "bl_value_weighted", "coverage": {}, "lines": [],
                "remaining": [], "unjustified": [], "delivery_notes_without_price": [],
                "complete": True}

    monkeypatch.setattr(autonomy, "_get_proof", fake_get_proof)
    monkeypatch.setattr(autonomy, "project_delivery_summary",
                        SimpleNamespace(summarize=summarize, format_summary=lambda value: ""))
    return SimpleNamespace(texts=texts, proofs=proofs, seen=seen)


def test_every_relevant_source_is_read_beyond_the_former_eight(reads):
    refs = []
    for index in range(12):
        value = ref(f"page-{index:02d}", label=f"PO-45{index:02d}.pdf", root_id=f"root-{index:02d}")
        refs.append(value)
        reads.proofs[value["artifact_id"]] = proof(value, f"Livraison du lot {index}.")
    summary, kept = autonomy._documentary_summary(SimpleNamespace(project_id="erp-a"), work(refs))
    assert summary["basis"] == "bl_value_weighted"
    assert len(reads.texts) == 12
    assert len(reads.seen) == 1
    assert len(reads.seen[0]) == 12
    assert all(text.startswith("Livraison du lot") for text in reads.seen[0])
    assert len(kept) == 12


def test_pages_are_regrouped_into_one_text_per_source(reads):
    refs = [ref("page-b", ordinal=2, root_id="root-1"), ref("page-a", ordinal=1, root_id="root-1"),
            ref("page-c", ordinal=3, root_id="root-1"),
            ref("page-other", label="DCE-26-0142.pdf", root_id="root-2")]
    for value, text in (("page-a", "Première page."), ("page-b", "Deuxième page."),
                        ("page-c", "Troisième page."), ("page-other", "Déclaration CE.")):
        entry = next(item for item in refs if item["artifact_id"] == value)
        reads.proofs[value] = proof(entry, text)
    _summary, kept = autonomy._documentary_summary(SimpleNamespace(project_id="erp-a"), work(refs))
    assert reads.seen == [["Déclaration CE.", "Première page.\nDeuxième page.\nTroisième page."]]
    assert len(kept) == 4


def test_a_long_proof_is_neither_truncated_nor_skipped(reads):
    long_text = "B" + "x" * 450_000
    refs = [ref("page-long", root_id="root-long"), ref("page-short", label="DCE-26-0142.pdf",
                                                       root_id="root-short")]
    reads.proofs["page-long"] = proof(refs[0], long_text)
    reads.proofs["page-short"] = proof(refs[1], "Déclaration de conformité.")
    _summary, kept = autonomy._documentary_summary(SimpleNamespace(project_id="erp-a"), work(refs))
    texts = reads.seen[0]
    assert long_text in texts
    assert texts[[len(text) for text in texts].index(len(long_text))] == long_text
    assert "Déclaration de conformité." in texts
    assert len(kept) == 2


def test_mail_bodies_stay_out_but_their_documents_are_read(reads):
    body = ref("mail-body", kind="body_text", label="PO-4512.pdf")
    document = ref("mail-document", kind="attachment_text", label="BLCLIENT-26-12345.pdf",
                   root_id="root-document")
    reads.proofs["mail-body"] = proof(body, "Corps du courriel.")
    reads.proofs["mail-document"] = proof(document, "Livraison du lot.")
    summary, kept = autonomy._documentary_summary(
        SimpleNamespace(project_id="erp-a"), work([body, document]))
    assert summary["basis"] == "bl_value_weighted"
    assert "mail-body" not in reads.texts
    assert reads.seen == [["Livraison du lot."]]
    # The fixture prefixes every proof field with its own name: the kept
    # reference carries the real proof id, not the observation id.
    assert [entry["artifact_id"] for entry in kept] == ["artifact_id-mail-document"]


def test_file_names_without_a_word_boundary_are_recognised():
    for label in ("BLCLIENT-26-12345.pdf", "LOP_points_ouverts.xlsx", "DCE-26-0142.pdf",
                  "PO-4512.pdf", "BL-2026.pdf", "CERTIFICAT-CE-26.pdf"):
        assert autonomy._delivery_candidate(ref("page", label=label)), label
    for label in ("Compte rendu de réunion.pdf", "Liste des invités.xlsx", "CERTIFICAT.docx",
                  "POINT de situation"):
        assert not autonomy._delivery_candidate(ref("page", label=label)), label
    # Non documentary kinds are not candidates either.
    assert not autonomy._delivery_candidate(ref("page", kind="web_page", label="PO-4512.pdf"))


def test_a_source_without_text_keeps_no_reference(reads):
    refs = [ref("page-blank", root_id="root-blank"), ref("page-full", root_id="root-full")]
    reads.proofs["page-blank"] = proof(refs[0], "   ")
    reads.proofs["page-full"] = proof(refs[1], "Livraison du lot M74.")
    _summary, kept = autonomy._documentary_summary(SimpleNamespace(project_id="erp-a"), work(refs))
    assert reads.seen == [["Livraison du lot M74."]]
    assert [entry["artifact_id"] for entry in kept] == ["artifact_id-page-full"]


def test_a_partial_reading_never_produces_a_delivery_summary(reads):
    value = ref("page-1")
    reads.proofs["page-1"] = proof(value, "Livraison du lot M74.")
    state = work([value], keys=["lot-1"], results={"lot-1": {"valid": False}})
    assert autonomy._documentary_summary(SimpleNamespace(project_id="erp-a"), state) == ({}, [])
    assert autonomy._documentary_summary(
        SimpleNamespace(project_id="erp-a"), work([value], keys=["lot-1"])) == ({}, [])
    assert reads.seen == [] and reads.texts == {}


def test_a_failed_lot_outside_the_delivery_sources_no_longer_masks_them(reads):
    """An offer workbook that fails must not hide the BL, CE and LOP facts."""
    order = ref("page-po", label="PO-4512.pdf", root_id="root-po")
    offer = ref("page-offer", kind="document_page", label="Offre technique.xlsx",
                root_id="root-offer")
    reads.proofs["page-po"] = proof(order, "Livraison du lot M74.")
    summary, kept = autonomy._documentary_summary(
        SimpleNamespace(project_id="erp-a"),
        work([order, offer], keys=["lot-po", "lot-offer"],
             results={"lot-po": {"valid": True, "items": []},
                      "lot-offer": {"valid": False, "items": []}},
             lots=[lot(order, "lot-po"), lot(offer, "lot-offer")]))
    assert summary["basis"] == "bl_value_weighted"
    assert reads.seen == [["Livraison du lot M74."]]
    assert [entry["artifact_id"] for entry in kept] == ["artifact_id-page-po"]
    # The delivery sources are complete, the rest of the reading is not: the
    # partial coverage stays attached to the published facts.
    assert summary["reading_partial"] is True


def test_a_failed_lot_of_a_delivery_source_still_refuses_the_summary(reads):
    order = ref("page-po", label="PO-4512.pdf", root_id="root-po")
    reads.proofs["page-po"] = proof(order, "Livraison du lot M74.")
    state = work([order], keys=["lot-po"], results={"lot-po": {"valid": False, "items": []}},
                 lots=[lot(order, "lot-po")])
    assert autonomy._documentary_summary(SimpleNamespace(project_id="erp-a"), state) == ({}, [])
    assert reads.seen == [] and reads.texts == {}


def test_an_indeterminate_failed_lot_refuses_the_summary(reads):
    order = ref("page-po", label="PO-4512.pdf", root_id="root-po")
    reads.proofs["page-po"] = proof(order, "Livraison du lot M74.")
    # The frozen plan no longer says which piece the defective lot came from.
    state = work([order], keys=["lot-po"], results={"lot-po": {"valid": False, "items": []}})
    assert autonomy._documentary_summary(SimpleNamespace(project_id="erp-a"), state) == ({}, [])
    # A lot still to process stays protective, even when only another piece is
    # already verified: its own source is not known yet.
    pending = work([order], keys=["lot-po", "lot-next"],
                   results={"lot-po": {"valid": True, "items": []}},
                   lots=[lot(order, "lot-po")])
    assert autonomy._documentary_summary(SimpleNamespace(project_id="erp-a"), pending) == ({}, [])


def test_a_missing_proof_fails_explicitly_instead_of_being_skipped(monkeypatch):
    def missing(claim, reference):
        raise inputs.InputsChanged

    monkeypatch.setattr(autonomy, "_get_proof", missing)
    with pytest.raises(inputs.InputsChanged):
        autonomy._documentary_summary(SimpleNamespace(project_id="erp-a"), work([ref("page-1")]))


# --- Complete brief built from transport-sized groups ------------------------

REQUEST = ("Fais maintenant le bilan opérationnel complet de l'affaire : couvre tous les sujets "
           "utiles du dossier, sans en choisir un seul.")
SYSTEM = {"role": "system", "content": "Tu es Kiara. Fais le bilan du dossier, sans prix."}


def prompt(data):
    return [SYSTEM, {"role": "user", "content": batches.EVIDENCE_PREFIX + "\n"
                     + json.dumps(data, ensure_ascii=False) + "\n\n" + REQUEST}]


def payload(messages):
    return json.loads(messages[-1]["content"].splitlines()[1])


def test_regrouping_is_not_capped_by_an_arbitrary_number_of_rounds(monkeypatch):
    data = {"date_du_point": "2026-12-16", "extraits": ["Une seule observation."],
            "sources_des_extraits": [{"titre": "Pièce", "date": None, "repere": "page 1"}]}
    messages = prompt(data)
    rounds = []

    def fake_read(system, content, instruction, complete, evidence_text, max_bytes):
        if "syntheses" in content:
            rounds.append(list(content["syntheses"]))
            return list(content["syntheses"])[:-1]
        return [f"Lecture partielle {index}." for index in range(40)]

    def fake_size(batch):
        content = payload(batch)
        if "syntheses" in content and len(content["syntheses"]) <= 1:
            return 0
        return 10 ** 9

    monkeypatch.setattr(batches, "_read", fake_read)
    monkeypatch.setattr(batches, "payload_size", fake_size)
    result = batches.synthesize(messages, lambda batch: "Bilan global rapproché.", max_bytes=2000)
    assert result == "Bilan global rapproché."
    # 40 partial readings shrunk one by one: far more than the former ceiling of 32.
    assert len(rounds) == 39
    assert not hasattr(batches, "MAX_ROUNDS")
