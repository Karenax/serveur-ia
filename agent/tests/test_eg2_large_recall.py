"""Recall validation must cost one canonical read per document, never per passage.

These tests stay synthetic: a fake session factory stands in for SQL, ownership and
canonical contents are injected through the module seam, and the index is a
throwaway SQLite file. No real project, source or production data is read.
"""
import asyncio
import json
import math
import unicodedata
from collections import Counter

import pytest

from app.services import eg2_memory
from app.services.eg2_memory import EG2MemoryAdapter, evidence_ref, hybrid_rank

PROFILE = "eg2-large"
PROJECT = "project-large"


class Channel:
    """Deterministic embedding; can mutate canonical contents while the query runs."""

    profile = PROFILE
    model = "text-embedding-embeddinggemma-2"

    def __init__(self, during_embed=None):
        self.during_embed = during_embed

    async def embed(self, texts, query=False):
        if query and self.during_embed:
            self.during_embed()
        return [[1.0, 0.0] for _ in texts]


class FakeDb:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def fake_factory():
    return FakeDb()


def make_adapter(tmp_path, channel=None):
    return EG2MemoryAdapter(db_factory=fake_factory, config={},
                            channel=channel or Channel(), path=tmp_path / "index.db")


def index_document(adapter, project, source, content, texts, profile=PROFILE):
    """Store the passages a real indexing run would have produced for one source."""
    ref = evidence_ref(project, source, content, profile)
    with adapter._connect() as db:
        db.execute("DELETE FROM passages WHERE project=? AND source=?", (project, source))
        db.executemany("INSERT INTO passages VALUES (?,?,?,?,?,?,?)", [
            (project, ref, source, ordinal, text, json.dumps([1.0, 0.0]), profile)
            for ordinal, text in enumerate(texts)])
    return ref


def watch_contents(monkeypatch, contents):
    """Inject canonical contents and count how many times they are read."""
    reads = []

    def read(_db, _projects):
        reads.append(1)
        return contents

    monkeypatch.setattr(eg2_memory, "current_contents", read)
    return reads


def watch_refs(monkeypatch):
    """Count canonical references computed, with the source each one hashed."""
    hashed = []
    genuine = eg2_memory.evidence_ref

    def counting(project, source, content, profile):
        hashed.append((source, profile, len(content)))
        return genuine(project, source, content, profile)

    monkeypatch.setattr(eg2_memory, "evidence_ref", counting)
    return hashed


def passage_texts(count, label="vanne inox 316L"):
    return [f"Passage {index} : {label} repère {index}." for index in range(count)]


def test_a_large_document_is_hashed_once_per_validation_and_ranking_is_unchanged(tmp_path, monkeypatch):
    count = 600
    adapter = make_adapter(tmp_path)
    content = "\n".join(passage_texts(count))
    texts = passage_texts(count)
    ref = index_document(adapter, PROJECT, "doc", content, texts)
    watch_contents(monkeypatch, {"doc": content})
    hashed = watch_refs(monkeypatch)

    hits = asyncio.run(adapter.recall(PROJECT, "vanne inox 316L", ["evidence"]))

    # One canonical read before the query embedding, one after it, never 600.
    assert len(hashed) == 2 and {source for source, _, _ in hashed} == {"doc"}
    docs = [{"ref": ref, "source": "doc", "ordinal": ordinal, "text": text,
             "vector": [1.0, 0.0]} for ordinal, text in enumerate(texts)]
    expected = [f"{ref}:{hit['ordinal']}" for hit in hybrid_rank(
        "vanne inox 316L", docs, [1.0, 0.0], 24)]
    assert [hit["id"] for hit in hits] == expected


def test_each_document_is_hashed_once_per_validation(tmp_path, monkeypatch):
    adapter = make_adapter(tmp_path)
    contents = {}
    for label in ("doc-a", "doc-b", "doc-c"):
        texts = passage_texts(200, label=f"vanne inox {label}")
        content = "\n".join(texts)
        index_document(adapter, PROJECT, label, content, texts)
        contents[label] = content
    watch_contents(monkeypatch, contents)
    hashed = watch_refs(monkeypatch)

    hits = asyncio.run(adapter.recall(PROJECT, "vanne inox", ["evidence"]))

    assert hits and len(hashed) == 6
    assert {source for source, _, _ in hashed} == set(contents)


@pytest.mark.parametrize("outcome", ["edited", "deleted"])
def test_canonical_change_during_query_embedding_closes_the_scope(tmp_path, monkeypatch, outcome):
    adapter = make_adapter(tmp_path)
    texts = passage_texts(400)
    content = "\n".join(texts)
    index_document(adapter, PROJECT, "doc", content, texts)
    contents = {"doc": content}
    reads = watch_contents(monkeypatch, contents)
    hashed = watch_refs(monkeypatch)

    def change():
        if outcome == "edited":
            contents["doc"] = "Document remplacé pendant l’embedding."
        else:
            contents.pop("doc")

    hits = asyncio.run(make_adapter(tmp_path, Channel(change)).recall(
        PROJECT, "vanne inox 316L", ["evidence"]))

    assert hits == []
    assert len(reads) == 2                      # before and after the embedding
    # A still-authorized document is hashed once; a removed one is not hashed at all.
    assert len(hashed) == (2 if outcome == "edited" else 1)
    assert all(source == "doc" for source, _, _ in hashed)


def test_unauthorized_source_is_never_hashed(tmp_path, monkeypatch):
    adapter = make_adapter(tmp_path)
    texts = passage_texts(300)
    content = "\n".join(texts)
    index_document(adapter, PROJECT, "doc", content, texts)
    index_document(adapter, PROJECT, "hidden", "secret", ["Note retirée du périmètre."])
    watch_contents(monkeypatch, {"doc": content})
    hashed = watch_refs(monkeypatch)

    hits = asyncio.run(adapter.recall(PROJECT, "vanne inox 316L", ["evidence"]))

    assert hits and {hit["source_id"] for hit in hits} == {"doc"}
    assert len(hashed) == 2 and {source for source, _, _ in hashed} == {"doc"}


def test_references_are_built_per_distinct_source_and_profile_pair():
    contents = {"doc": "Document de référence."}
    expected = {("doc", profile): evidence_ref(PROJECT, "doc", contents["doc"], profile)
                for profile in ("profile-a", "profile-b")}
    rows = [(expected[("doc", profile)], "doc", ordinal, "text", "[]", profile)
            for ordinal in range(500) for profile in ("profile-b", "profile-a")]
    rows.append(("eg2:stale", "doc", 0, "text", "[]", "profile-a"))

    refs = eg2_memory._authorized_refs(PROJECT, rows, contents)

    assert refs == expected
    kept = eg2_memory._still_current(PROJECT, rows, contents)
    assert len(kept) == 1000 and {row[0] for row in kept} == set(expected.values())
    assert eg2_memory._still_current(PROJECT, rows, {"doc": "Autre texte."}) == []
    assert eg2_memory._still_current(PROJECT, rows, {}) == []


# --- Per-request normalisation: one fold per passage, same semantics, same ranking.

def reference_fold(text):
    """The previous normalisation, kept verbatim as the equivalence oracle."""
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold())
                   if not unicodedata.combining(c))


FOLD_SAMPLES = [
    "",
    "Vanne inox 316L",
    "ÉCOLE — Élève reçu",
    "repère n°4 : câblage salle de contrôle",
    "ﬁchier ﬁnal ligature",
    "Straße GROSS",
    "İstanbul",
    "noe\u0308l décomposé",
    "Ὰͅ grec tonos",
    "ǅungla titlecase",
    "\u00a0espace insécable",
    "Ωμέγα sigma final",
    "Mode opératoire : mise en place",
    "sn",
]


class CountingUnicode:
    """Unicode module stand-in recording every text sent to NFKD."""

    def __init__(self):
        self.normalized = []

    def normalize(self, form, text):
        self.normalized.append(text)
        return unicodedata.normalize(form, text)

    def combining(self, char):
        return unicodedata.combining(char)


def watch_normalisation(monkeypatch):
    counter = CountingUnicode()
    monkeypatch.setattr(eg2_memory, "unicodedata", counter)
    return counter


def watch_folds(monkeypatch):
    """Count how many times each text is folded during one call."""
    calls = Counter()
    genuine = eg2_memory._fold

    def counting(text):
        calls[text] += 1
        return genuine(text)

    monkeypatch.setattr(eg2_memory, "_fold", counting)
    return calls


def test_fold_keeps_the_previous_nfkd_combining_semantics():
    for text in FOLD_SAMPLES:
        assert eg2_memory._fold(text) == reference_fold(text)


def test_ascii_text_skips_the_unicode_normalisation_pass(monkeypatch):
    counter = watch_normalisation(monkeypatch)
    texts = ["Vanne inox 316L", "PURCHASE ORDER 4711 Added Lines: cabling"]
    folded = [eg2_memory._fold(text) for text in texts]

    assert folded == [reference_fold(text) for text in texts]
    assert counter.normalized == []


def test_a_large_recall_folds_each_passage_exactly_once(monkeypatch):
    count = 4800
    texts = [f"Passage {index} : vanne inox repèré sur le chantier du 12/11/2026."
             for index in range(count)]
    rows = [{"source": f"doc-{index % 40}", "ordinal": index, "text": text,
             "vector": [0.5, 0.5]} for index, text in enumerate(texts)]
    calls = watch_folds(monkeypatch)

    hits = hybrid_rank("Quel est le dernier reliquat à livrer sur le chantier ?",
                       rows, [1.0, 0.0])

    assert hits
    # Every passage is folded, and only once for the whole ranking.
    assert {calls[text] for text in texts} == {1}
    # The question and its short tokens add a few folds, never one per passage.
    assert sum(calls.values()) <= count + 8


def test_precomputed_folding_gives_the_same_signals():
    texts = [
        "PURCHASE ORDER 4711\nAdded Lines: supplémentaire câblage salle de contrôle.",
        "CHANGE PROPOSAL CP-12\nAdded Lines: ajout et complément hors marché.",
        "BON DE LIVRAISON BL-2026-014 daté du 12/11/2026 : reliquat à livrer.",
        "Spare Category | Part Type | Part No\nJoints et vannes inox 316L.",
        "Mode opératoire de mise en place sur chantier : purger puis raccorder.",
        "Note interne sur l'organisation des congés 2027.",
    ]
    query = "Quel est le dernier reliquat BL-2026-014 des pièces de rechange à livrer ?"
    folded = [eg2_memory._fold(text) for text in texts]

    assert eg2_memory._lexical_scores(query, texts) == eg2_memory._lexical_scores(
        query, texts, folded=folded)
    active = eg2_memory._active_concepts(query)
    assert eg2_memory._concept_scores(texts, active) == eg2_memory._concept_scores(
        texts, active, folded=folded)
    assert eg2_memory._identifier_scores(query, texts) == eg2_memory._identifier_scores(
        query, texts, folded=folded)
    assert eg2_memory._structure_scores(query, texts) == eg2_memory._structure_scores(
        query, texts, folded=folded)
    for text, folded_text in zip(texts, folded, strict=True):
        assert eg2_memory.passage_date(text) == eg2_memory._passage_date(folded_text)


def test_scalar_product_uses_math_sumprod_when_the_interpreter_provides_it():
    if hasattr(math, "sumprod"):
        assert eg2_memory._sumprod is math.sumprod
    else:
        assert eg2_memory._sumprod is None
    assert eg2_memory._dot([1.0, 2.0, 3.0], [4.0, 5.0, 6.0]) == 32.0


def test_ranking_is_the_same_with_and_without_math_sumprod(monkeypatch):
    texts = passage_texts(120)
    rows = [{"source": f"doc-{index % 7}", "ordinal": index, "text": text,
             "vector": [(index % 5) / 5, 1 - (index % 5) / 5]}
            for index, text in enumerate(texts)]
    query_vector = [0.3, 0.7]
    query = "Quel est le dernier reliquat de vannes inox 316L à livrer ?"

    fast = hybrid_rank(query, rows, query_vector)
    monkeypatch.setattr(eg2_memory, "_sumprod", None)
    slow = hybrid_rank(query, rows, query_vector)

    assert [hit["id"] for hit in fast] == [hit["id"] for hit in slow]
    assert [hit["score"] for hit in fast] == pytest.approx(
        [hit["score"] for hit in slow], abs=1e-9)
    assert [hit["hybrid_score"] for hit in fast] == pytest.approx(
        [hit["hybrid_score"] for hit in slow], abs=1e-9)
