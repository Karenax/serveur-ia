"""EG2 binary storage: codec, binary-only schema, migration, pruning and reads.

Everything here is synthetic: a throwaway SQLite index, a deterministic embedding
channel and, for the search integration, the isolated test database built by
``conftest``. No project file, production index or real data is touched.
"""
import asyncio
import hashlib
import json
import math
import re
import sqlite3
import struct
import unicodedata
import uuid
from collections import Counter
from contextlib import closing
from types import SimpleNamespace

import pytest

from app.services import eg2_memory, eg2_packed
from app.services.eg2_memory import EG2MemoryAdapter, hybrid_rank
from app.services.eg2_packed import EG2VectorCorruption, decode_vector, pack_vector
from app.services.unified_search import read_index

PROFILE = "eg2-binary"
PROJECT = "project-binary"

LEGACY_PASSAGES_DDL = (
    "CREATE TABLE passages (project TEXT NOT NULL, ref TEXT NOT NULL, "
    "source TEXT NOT NULL, ordinal INTEGER NOT NULL, text TEXT NOT NULL, vector TEXT NOT NULL, "
    "profile TEXT NOT NULL, PRIMARY KEY(project,ref,ordinal))")
LEGACY_CACHE_DDL = (
    "CREATE TABLE embedding_cache (profile TEXT NOT NULL, digest TEXT NOT NULL, "
    "vector TEXT NOT NULL, PRIMARY KEY(profile,digest))")
LEGACY_PACKED_DDL = (
    "CREATE TABLE vector_packed (project TEXT NOT NULL, ref TEXT NOT NULL, "
    "ordinal INTEGER NOT NULL, vector BLOB NOT NULL, PRIMARY KEY(project,ref,ordinal))")


class Channel:
    profile = PROFILE
    model = "text-embedding-embeddinggemma-2"
    dimensions = 4

    async def embed(self, texts, query=False):
        return [[1.0, 0.0, 0.0, 0.0] if "316L" in text else [0.0, 1.0, 0.0, 0.0]
                for text in texts]


def make_adapter(tmp_path, channel=None):
    return EG2MemoryAdapter(config={}, channel=channel or Channel(),
                            path=tmp_path / "index.db")


def binary_rows(adapter, rows, profile=PROFILE, project=PROJECT):
    """Insert passages the way the current writer does: one binary vector per row."""
    with adapter._connect() as db:
        db.executemany("INSERT INTO passages VALUES (?,?,?,?,?,?,?)", [
            (project, ref, source, ordinal, text, pack_vector(vector), profile)
            for ref, source, ordinal, text, vector in rows])


def legacy_index(path, rows, cache=(), packed=(), *, project=PROJECT, profile=PROFILE):
    """Write an index exactly as the previous format left it: JSON text vectors."""
    with closing(sqlite3.connect(path)) as db:
        with db:
            db.execute(LEGACY_PASSAGES_DDL)
            db.execute(LEGACY_CACHE_DDL)
            db.executemany("INSERT INTO passages VALUES (?,?,?,?,?,?,?)", [
                (project, ref, source, ordinal, text, json.dumps(vector), profile)
                for ref, source, ordinal, text, vector in rows])
            db.executemany("INSERT INTO embedding_cache VALUES (?,?,?)", [
                (owner, digest, json.dumps(vector)) for owner, digest, vector in cache])
            if packed:
                db.execute(LEGACY_PACKED_DDL)
                db.executemany("INSERT INTO vector_packed VALUES (?,?,?,?)", list(packed))
    return path


def schema_types(db):
    return {row[1]: (row[2] or "").upper() for row in db.execute("PRAGMA table_info(passages)")}


def table_names(db):
    return {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def trigger_names(db):
    return {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}


def stored_vectors(db, table="passages"):
    return db.execute(f"SELECT ref, ordinal, vector FROM {table} ORDER BY ref, ordinal").fetchall()


# --- Binary format and the shared decoder.

def test_packed_vector_is_little_endian_float64():
    blob = pack_vector([1.0, -2.5, 0.0])
    assert blob == struct.pack("<3d", 1.0, -2.5, 0.0)
    assert len(blob) == 3 * 8
    assert decode_vector(blob) == [1.0, -2.5, 0.0]
    assert decode_vector(blob, 3) == [1.0, -2.5, 0.0]


def test_the_historical_json_column_stays_readable():
    # Only a read-only index that was never migrated still carries JSON text.
    assert decode_vector(json.dumps([0.5, 1, -3])) == [0.5, 1.0, -3.0]
    assert decode_vector(json.dumps([0.5, 1]), 2) == [0.5, 1.0]


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf"),
                                 True, False, "1.0", None, [1.0]])
def test_packing_rejects_anything_that_cannot_score(bad):
    with pytest.raises(ValueError):
        pack_vector([1.0, bad])


@pytest.mark.parametrize("raw", [
    b"", b"\x00" * 7, b"\x00" * 4,
    struct.pack("<2d", float("nan"), 1.0),
    struct.pack("<2d", float("inf"), 1.0),
    "pas un vecteur", "{}", "[]", '["x", 0]', "[true, 0]", "[NaN, 0]", "[1]", None,
])
def test_decoding_rejects_corruption_without_a_result(raw):
    with pytest.raises(ValueError):
        decode_vector(raw, 2)


def test_decoding_rejects_a_dimension_mismatch():
    with pytest.raises(ValueError):
        decode_vector(pack_vector([1.0, 2.0, 3.0]), 2)
    with pytest.raises(ValueError):
        decode_vector(json.dumps([1.0, 2.0]), 3)


# --- A fresh index stores one binary vector and nothing else.

def test_a_new_index_declares_and_stores_blob_vectors_only(tmp_path):
    adapter = make_adapter(tmp_path)
    asyncio.run(adapter.remember_evidence(PROJECT, "Inox 316L", {"source_id": "src"}))

    with adapter._connect() as db:
        assert schema_types(db)["vector"] == "BLOB"
        stored = stored_vectors(db)
        cache = db.execute("SELECT typeof(vector) FROM embedding_cache").fetchall()
        assert table_names(db).isdisjoint({"vector_packed", "passages_migrated"})
        assert trigger_names(db) == set()

    assert len(stored) == 1 and isinstance(stored[0][2], bytes)
    assert decode_vector(stored[0][2], 4) == [1.0, 0.0, 0.0, 0.0]
    assert cache == [("blob",)]


def test_remember_evidence_never_writes_a_json_vector(tmp_path):
    adapter = make_adapter(tmp_path)
    asyncio.run(adapter.remember_evidence(PROJECT, "Inox 316L\n\nNote annexe.", {"source_id": "src"}))
    with adapter._connect() as db:
        texts = [row[0] for row in db.execute(
            "SELECT typeof(vector) FROM passages UNION ALL SELECT typeof(vector) FROM embedding_cache")]
        rows = db.execute("SELECT vector FROM passages").fetchall()
    assert set(texts) == {"blob"}
    assert all(isinstance(row[0], bytes) for row in rows)


def test_the_embedding_cache_is_binary_and_reused(tmp_path):
    class Counting(Channel):
        calls = 0

        async def embed(self, texts, query=False):
            type(self).calls += len(texts)
            return await super().embed(texts, query)

    adapter = make_adapter(tmp_path, Counting())
    asyncio.run(adapter.remember_evidence(PROJECT, "Inox 316L", {"source_id": "doc-1"}))
    asyncio.run(adapter.remember_evidence(PROJECT, "Inox 316L", {"source_id": "doc-2"}))
    with adapter._connect() as db:
        digest, raw = db.execute("SELECT digest, vector FROM embedding_cache").fetchone()
    assert digest == hashlib.sha256("Inox 316L".encode()).hexdigest()
    assert decode_vector(raw, 4) == [1.0, 0.0, 0.0, 0.0]
    # The second source reused the cached vector instead of calling the channel.
    assert Counting.calls == 1


def test_recall_never_parses_a_json_vector(tmp_path, monkeypatch):
    adapter = make_adapter(tmp_path)
    asyncio.run(adapter.remember_evidence(PROJECT, "Inox 316L", {"source_id": "src"}))

    def forbidden(*args, **kwargs):
        raise AssertionError("Un vecteur JSON a été analysé sur un index binaire")

    monkeypatch.setattr(eg2_packed.json, "loads", forbidden)
    hits = asyncio.run(adapter.recall(PROJECT, "Inox 316L", ["evidence"]))
    assert [hit["source_id"] for hit in hits] == ["src"]


def test_a_corrupt_binary_vector_yields_no_hit(tmp_path):
    adapter = make_adapter(tmp_path)
    with adapter._connect() as db:
        db.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?)",
                   (PROJECT, "eg2:x", "doc", 0, "Inox 316L",
                    struct.pack("<4d", float("nan"), 0.0, 0.0, 0.0), PROFILE))
    hits = asyncio.run(adapter.recall(PROJECT, "Inox 316L", ["evidence"]))
    assert all("source_id" not in hit for hit in hits)
    assert any("invalides" in hit.get("error", "") for hit in hits)


# --- Migration of a legacy index.

def test_opening_a_legacy_index_migrates_it_automatically(tmp_path):
    path = legacy_index(tmp_path / "index.db", [
        ("eg2:a", "doc-a", 0, "Inox 316L", [1.0, 0.0, 0.0, 0.0]),
        ("eg2:b", "doc-b", 0, "Note de congés", [0.0, 1.0, 0.0, 0.0]),
    ], cache=[(PROFILE, "d1", [1.0, 0.0, 0.0, 0.0])])
    adapter = EG2MemoryAdapter(config={}, channel=Channel(), path=path)

    with adapter._connect() as db:
        assert schema_types(db)["vector"] == "BLOB"
        assert {row[0] for row in db.execute("SELECT typeof(vector) FROM passages")} == {"blob"}
        assert {row[0] for row in db.execute("SELECT typeof(vector) FROM embedding_cache")} == {"blob"}
        assert table_names(db).isdisjoint({"vector_packed", "passages_migrated"})
        assert stored_vectors(db)[0][2] == pack_vector([1.0, 0.0, 0.0, 0.0])
        cached = db.execute("SELECT vector FROM embedding_cache").fetchone()[0]
    assert decode_vector(cached, 4) == [1.0, 0.0, 0.0, 0.0]


def test_prepare_search_migrates_explicitly_and_is_idempotent(tmp_path):
    path = legacy_index(tmp_path / "index.db", [
        ("eg2:a", "doc-a", 0, "Passage a", [1.0, 0.0, 0.0, 0.0]),
        ("eg2:b", "doc-b", 0, "Passage b", [0.0, 1.0, 0.0, 0.0]),
    ])
    adapter = EG2MemoryAdapter(config={}, channel=Channel(), path=path)

    with adapter._connect(ensure_migrated=False) as db:
        assert schema_types(db)["vector"] == "TEXT"

    first = adapter.prepare_search(PROJECT, batch_size=1)
    second = adapter.prepare_search(PROJECT)

    assert first == {"project": PROJECT, "migrated": True, "passages": 2,
                     "cache": 0, "discarded": 0}
    assert second == {"project": PROJECT, "migrated": False, "passages": 0,
                      "cache": 0, "discarded": 0}


def test_migration_refuses_corruption_and_leaves_the_old_index_intact(tmp_path):
    path = legacy_index(tmp_path / "index.db", [
        ("eg2:a", "doc-a", 0, "Passage a", [1.0, 0.0, 0.0, 0.0]),
        ("eg2:b", "doc-b", 0, "Passage b", "corrompu"),
    ])
    with closing(sqlite3.connect(path)) as db:
        raw_before = db.execute(
            "SELECT vector FROM passages WHERE ref='eg2:b'").fetchone()[0]
    adapter = EG2MemoryAdapter(config={}, channel=Channel(), path=path)

    with pytest.raises(EG2VectorCorruption):
        adapter.prepare_search(PROJECT)

    with closing(sqlite3.connect(path)) as db:
        assert schema_types(db)["vector"] == "TEXT"
        assert db.execute(
            "SELECT vector FROM passages WHERE ref='eg2:b'").fetchone()[0] == raw_before
        assert db.execute("SELECT count(*) FROM passages").fetchone()[0] == 2
        assert "passages_migrated" not in table_names(db)


def test_an_unmigrated_corrupt_index_stays_readable_and_is_not_rescanned(tmp_path):
    path = legacy_index(tmp_path / "index.db", [
        ("eg2:a", "doc-a", 0, "Inox 316L", [1.0, 0.0, 0.0, 0.0]),
        ("eg2:b", "doc-b", 0, "Inox 316L révisé", "corrompu"),
    ])
    adapter = EG2MemoryAdapter(config={}, channel=Channel(), path=path)

    hits = asyncio.run(adapter.recall(PROJECT, "Inox 316L", ["evidence"]))

    assert [hit["source_id"] for hit in hits if "source_id" in hit] == ["doc-a"]
    assert any("invalides" in hit.get("error", "") for hit in hits)
    with closing(sqlite3.connect(path)) as db:
        assert schema_types(db)["vector"] == "TEXT"
        assert db.execute("SELECT value FROM eg2_state WHERE key='migration_error'").fetchone()
    # The marker avoids rescanning the file on every connection.
    with adapter._connect() as db:
        assert schema_types(db)["vector"] == "TEXT"
    # An explicit migration still refuses the corruption instead of guessing.
    with pytest.raises(EG2VectorCorruption):
        adapter.prepare_search(PROJECT)


def test_migration_trusts_the_authoritative_json_over_the_packed_blob(tmp_path):
    path = legacy_index(
        tmp_path / "index.db",
        [("eg2:x", "doc", 0, "Inox 316L", [1.0, 0.0, 0.0, 0.0])],
        packed=[(PROJECT, "eg2:x", 0, pack_vector([0.0, 1.0, 0.0, 0.0]))])
    adapter = EG2MemoryAdapter(config={}, channel=Channel(), path=path)

    result = adapter.prepare_search(PROJECT)

    assert result["migrated"] is True and result["passages"] == 1
    with adapter._connect() as db:
        # The JSON column wins: the derived blob may be stale.
        assert stored_vectors(db)[0][2] == pack_vector([1.0, 0.0, 0.0, 0.0])
        assert "vector_packed" not in table_names(db)
    hits = asyncio.run(adapter.recall(PROJECT, "Inox 316L", ["evidence"]))
    assert [hit["source_id"] for hit in hits] == ["doc"]


def test_migration_refuses_a_non_finite_blob_copied_byte_for_byte(tmp_path):
    path = legacy_index(tmp_path / "index.db", [
        ("eg2:a", "doc-a", 0, "Passage a", [1.0, 0.0, 0.0, 0.0]),
    ])
    damaged = struct.pack("<4d", float("nan"), 0.0, 0.0, 0.0)
    with closing(sqlite3.connect(path)) as db:
        # A BLOB survives the TEXT affinity: it must still be validated.
        db.execute("UPDATE passages SET vector=? WHERE ref='eg2:a'", (damaged,))
        db.commit()
    adapter = EG2MemoryAdapter(config={}, channel=Channel(), path=path)

    with pytest.raises(EG2VectorCorruption):
        adapter.prepare_search(PROJECT)

    with closing(sqlite3.connect(path)) as db:
        assert schema_types(db)["vector"] == "TEXT"
        assert db.execute("SELECT vector FROM passages").fetchone()[0] == damaged
        assert "passages_migrated" not in table_names(db)


def test_migration_never_drops_a_foreign_staging_table_and_rolls_back(tmp_path):
    path = legacy_index(tmp_path / "index.db", [
        ("eg2:a", "doc-a", 0, "Passage a", [1.0, 0.0, 0.0, 0.0]),
    ])
    with closing(sqlite3.connect(path)) as db:
        db.execute(eg2_packed.MIGRATED_PASSAGES_DDL)
        db.execute("INSERT INTO passages_migrated VALUES (?,?,?,?,?,?,?)",
                   ("autre", "eg2:foreign", "doc-foreign", 0, "Étranger",
                    pack_vector([0.0, 1.0, 0.0, 0.0]), PROFILE))
        db.commit()
    adapter = EG2MemoryAdapter(config={}, channel=Channel(), path=path)

    with pytest.raises(EG2VectorCorruption):
        adapter.prepare_search(PROJECT)

    with closing(sqlite3.connect(path)) as db:
        assert schema_types(db)["vector"] == "TEXT"
        assert db.execute("SELECT count(*) FROM passages").fetchone()[0] == 1
        assert db.execute("SELECT ref, text FROM passages_migrated").fetchall() == [
            ("eg2:foreign", "Étranger")]
        assert "vector_packed" not in table_names(db)


def test_migration_recreates_every_index_including_the_partial_ones(tmp_path):
    path = legacy_index(tmp_path / "index.db", [
        ("eg2:a", "doc-a", 0, "Passage a", [1.0, 0.0, 0.0, 0.0])])
    adapter = EG2MemoryAdapter(config={}, channel=Channel(), path=path)

    adapter.prepare_search(PROJECT)

    with adapter._connect() as db:
        names = {row[0] for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='index'")}
    assert {"passages_project", "passages_source", "passages_source_scope",
            "passages_profile_scope", "passages_binary_check",
            "embedding_cache_binary_check"} <= names


def test_a_binary_index_left_with_the_derived_table_is_finished_without_rewriting(tmp_path):
    adapter = make_adapter(tmp_path)
    asyncio.run(adapter.remember_evidence(PROJECT, "Inox 316L", {"source_id": "src"}))
    with adapter._connect() as db:
        before = stored_vectors(db)[0][2]
        db.execute(LEGACY_PACKED_DDL)
        db.execute("INSERT INTO vector_packed VALUES (?,?,?,?)",
                   (PROJECT, "eg2:other", 0, pack_vector([0.0, 1.0, 0.0, 0.0])))

    result = adapter.prepare_search(PROJECT)

    assert result == {"project": PROJECT, "migrated": True, "passages": 1,
                      "cache": 1, "discarded": 0}
    with adapter._connect() as db:
        assert stored_vectors(db)[0][2] == before
        assert "vector_packed" not in table_names(db)
        assert trigger_names(db) == set()
    # Nothing left to migrate: a new pass copies nothing.
    assert adapter.prepare_search(PROJECT)["migrated"] is False


def test_unreadable_cache_entries_are_dropped_without_touching_evidence(tmp_path):
    path = legacy_index(
        tmp_path / "index.db",
        [("eg2:a", "doc-a", 0, "Passage a", [1.0, 0.0, 0.0, 0.0])],
        cache=[(PROFILE, "good", [1.0, 0.0, 0.0, 0.0]), (PROFILE, "bad", "illisible")])
    adapter = EG2MemoryAdapter(config={}, channel=Channel(), path=path)

    result = adapter.prepare_search(PROJECT)

    assert result == {"project": PROJECT, "migrated": True, "passages": 1,
                      "cache": 1, "discarded": 1}
    with adapter._connect() as db:
        assert [row[0] for row in db.execute("SELECT digest FROM embedding_cache")] == ["good"]


def test_migration_does_not_change_the_ranking_of_a_synthetic_corpus(tmp_path):
    texts = CORPUS * 2
    vectors = [[1.0, 0.0, 0.0, 0.0] if index % 2 else [0.0, 1.0, 0.0, 0.0]
               for index, _text in enumerate(texts)]
    rows = [(f"eg2:{index}", f"doc-{index % 4}", index, text, vector)
            for index, (text, vector) in enumerate(zip(texts, vectors, strict=True))]
    legacy_index(tmp_path / "index.db", rows)
    adapter = EG2MemoryAdapter(config={}, channel=Channel(), path=tmp_path / "index.db")

    expected = []
    for query in QUERIES:
        docs = [{"source": source, "ordinal": ordinal, "text": text, "vector": vector}
                for _ref, source, ordinal, text, vector in rows]
        expected.append([(hit["source"], hit["ordinal"])
                         for hit in hybrid_rank(query, docs, [1.0, 0.0, 0.0, 0.0])])

    migrated = adapter.prepare_search(PROJECT)
    assert migrated["migrated"] is True and migrated["passages"] == len(texts)

    for query, order in zip(QUERIES, expected, strict=True):
        with adapter._connect() as db:
            docs = [{"source": row[1], "ordinal": row[2], "text": row[3],
                     "vector": decode_vector(row[4], 4)}
                    for row in eg2_memory._profile_rows(db, PROJECT, PROFILE, None)]
        assert [(hit["source"], hit["ordinal"])
                for hit in hybrid_rank(query, docs, [1.0, 0.0, 0.0, 0.0])] == order


# --- Compaction.

def test_compact_index_reclaims_the_space_left_by_a_migration(tmp_path):
    # A realistic embedding keeps a long decimal form in JSON (~18 bytes) while
    # the blob costs 8 bytes: the migration must really give space back.
    vector = [0.1234567890123456] * 96
    path = legacy_index(tmp_path / "index.db", [
        (f"eg2:{index}", f"doc-{index}", 0, "Inox 316L " * 20, vector)
        for index in range(80)])
    adapter = EG2MemoryAdapter(config={}, channel=Channel(), path=path)

    report = adapter.compact_index()

    assert report["data_dir"] == str(path)
    assert path.is_file() and report["reclaimed"] > 0
    assert report["after"] < report["before"]
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)


# --- Pruning the cache: only vectors no passage references any more.

def test_prune_removes_only_unreferenced_cache_vectors(tmp_path):
    adapter = make_adapter(tmp_path)
    asyncio.run(adapter.remember_evidence(PROJECT, "Inox 316L", {"source_id": "doc"}))
    orphan = hashlib.sha256(b"orphelin").hexdigest()
    with adapter._connect() as db:
        db.execute("INSERT INTO embedding_cache VALUES (?,?,?)",
                   (PROFILE, orphan, pack_vector([1.0, 0.0, 0.0, 0.0])))
        db.execute("INSERT INTO embedding_cache VALUES (?,?,?)",
                   ("autre-profil", orphan, pack_vector([1.0, 0.0, 0.0, 0.0])))
        kept = hashlib.sha256("Inox 316L".encode()).hexdigest()

    assert adapter.prune_embedding_cache() == {"profile": PROFILE, "removed": 1}

    with adapter._connect() as db:
        remaining = {(row[0], row[1]) for row in db.execute(
            "SELECT profile, digest FROM embedding_cache")}
    assert remaining == {(PROFILE, kept), ("autre-profil", orphan)}


def test_prune_keeps_a_text_still_indexed_in_another_project(tmp_path):
    adapter = make_adapter(tmp_path)
    asyncio.run(adapter.remember_evidence(PROJECT, "Inox 316L", {"source_id": "doc"}))
    asyncio.run(adapter.remember_evidence("autre-projet", "Inox 316L",
                                          {"source_id": "doc"}))

    assert adapter.prune_embedding_cache()["removed"] == 0

    with adapter._connect() as db:
        assert db.execute("SELECT count(*) FROM embedding_cache").fetchone()[0] == 1


def test_prune_holds_the_write_lock_while_it_reads(tmp_path):
    adapter = make_adapter(tmp_path)
    asyncio.run(adapter.remember_evidence(PROJECT, "Inox 316L", {"source_id": "doc"}))
    genuine = eg2_memory.hashlib.sha256
    attempted = []

    def racing(data):
        if not attempted:
            attempted.append(True)
            with closing(sqlite3.connect(adapter.path, timeout=0)) as other:
                with pytest.raises(sqlite3.OperationalError):
                    other.execute("INSERT INTO embedding_cache VALUES (?,?,?)",
                                  (PROFILE, "concurrent", pack_vector([0.0] * 4)))
                    other.commit()
        return genuine(data)

    eg2_memory.hashlib.sha256 = racing
    try:
        adapter.prune_embedding_cache()
    finally:
        eg2_memory.hashlib.sha256 = genuine
    assert attempted


def test_forgetting_the_last_source_prunes_its_cached_vectors(tmp_path):
    adapter = make_adapter(tmp_path)

    async def run():
        first = await adapter.remember_evidence(PROJECT, "Inox 316L", {"source_id": "doc-1"})
        await adapter.remember_evidence(PROJECT, "Inox 316L", {"source_id": "doc-2"})
        with adapter._connect() as db:
            assert db.execute("SELECT count(*) FROM embedding_cache").fetchone()[0] == 1
        await adapter.forget_projection(PROJECT, first)
        with adapter._connect() as db:
            assert db.execute("SELECT count(*) FROM embedding_cache").fetchone()[0] == 1
        with adapter._connect() as db:
            second = db.execute("SELECT ref FROM passages").fetchone()[0]
        await adapter.forget_projection(PROJECT, second)
        with adapter._connect() as db:
            assert db.execute("SELECT count(*) FROM embedding_cache").fetchone()[0] == 0

    asyncio.run(run())


def test_forget_projection_only_drops_the_cache_vector_it_unreferenced(tmp_path):
    adapter = make_adapter(tmp_path)
    asyncio.run(adapter.remember_evidence(PROJECT, "Inox 316L", {"source_id": "doc"}))
    with adapter._connect() as db:
        ref = db.execute("SELECT ref FROM passages").fetchone()[0]
        unrelated = hashlib.sha256(b"vecteur d'un autre texte").hexdigest()
        db.execute("INSERT INTO embedding_cache VALUES (?,?,?)",
                   (PROFILE, unrelated, pack_vector([0.0, 1.0, 0.0, 0.0])))
        # A full prune would rescan every passage: forgetting one source must not.
        adapter.prune_embedding_cache = lambda *args, **kwargs: (
            pytest.fail("Prune intégral relancé pour un oubli individuel"))

    asyncio.run(adapter.forget_projection(PROJECT, ref))

    with adapter._connect() as db:
        remaining = {row[0] for row in db.execute("SELECT digest FROM embedding_cache")}
    assert remaining == {unrelated}


def test_forgetting_an_unknown_projection_runs_no_purge(tmp_path):
    adapter = make_adapter(tmp_path)
    asyncio.run(adapter.remember_evidence(PROJECT, "Inox 316L", {"source_id": "doc"}))
    with adapter._connect() as db:
        orphan = hashlib.sha256(b"orphelin").hexdigest()
        db.execute("INSERT INTO embedding_cache VALUES (?,?,?)",
                   (PROFILE, orphan, pack_vector([0.0, 1.0, 0.0, 0.0])))
        adapter.prune_embedding_cache = lambda *args, **kwargs: (
            pytest.fail("Aucune purge ne doit partir quand rien n'est oublié"))

    assert asyncio.run(adapter.forget_projection(PROJECT, "eg2:absent")) is True

    with adapter._connect() as db:
        digests = {row[0] for row in db.execute("SELECT digest FROM embedding_cache")}
    assert orphan in digests


# --- Unified search: read-only, both formats, and a corrupt vector never scores.

def test_read_index_reads_a_legacy_json_index_in_read_only_mode(tmp_path):
    path = legacy_index(tmp_path / "legacy.db", [
        ("eg2:a", "src", 0, "Inox 316L", [1.0, 0.0, 0.0, 0.0])])

    class Adapter:
        channel = SimpleNamespace(profile=PROFILE)

    Adapter.path = path
    rows = list(read_index(Adapter, {PROJECT}, ["src"]))
    assert len(rows) == 1
    assert isinstance(rows[0][5], str)
    assert decode_vector(rows[0][5], 4) == [1.0, 0.0, 0.0, 0.0]


def test_read_index_streams_the_blob_and_only_the_current_profile(tmp_path):
    adapter = make_adapter(tmp_path)
    asyncio.run(adapter.remember_evidence(PROJECT, "Inox 316L", {"source_id": "src"}))
    with adapter._connect() as db:
        ref = db.execute("SELECT ref FROM passages").fetchone()[0]
        db.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?)",
                   (PROJECT, ref, "src", 1, "Autre profil",
                    pack_vector([0.0, 1.0, 0.0, 0.0]), "another-profile"))

    rows = list(read_index(adapter, {PROJECT}, ["src"]))
    assert [row[3] for row in rows] == [0]
    assert rows[0][5] == pack_vector([1.0, 0.0, 0.0, 0.0])
    assert {row[1] for row in read_index(adapter, {PROJECT}, ["src"], profiles=True)} == {
        "another-profile", PROFILE}


def test_unified_search_warns_and_scores_nothing_on_a_corrupt_blob(tmp_path):
    from app.db import SessionLocal
    from app.models import Project, Source, SourceArtifact
    from app.services.unified_search import search

    with SessionLocal() as db:
        project = Project(code="BIN-" + uuid.uuid4().hex, name="Binary")
        db.add(project)
        db.flush()
        source = Source(project_id=project.id, status="resolved", source_type="email",
                        original_uri="test://binary", sha256=uuid.uuid4().hex)
        db.add(source)
        db.flush()
        db.add(SourceArtifact(source_id=source.id, kind="body_text",
                              content_text="Capteur témoin, rapport fictif."))
        db.commit()
        project_id, source_id = project.id, source.id

    adapter = make_adapter(tmp_path)
    asyncio.run(adapter.remember_evidence(
        project_id, "Capteur témoin, rapport fictif.", {"source_id": source_id}))
    with adapter._connect() as db:
        db.execute("UPDATE passages SET vector=?",
                   (struct.pack("<4d", float("nan"), 0.0, 0.0, 0.0),))

    with SessionLocal() as db:
        result = asyncio.run(search(db, query="retard", project_id=project_id, adapter=adapter))

    assert result["items"] == []
    assert any("invalides" in warning for warning in result["warnings"])


# --- Optimised signals: bit-for-bit parity with the previous implementations.

CORPUS = [
    "BON DE LIVRAISON BL-2026-014 : reliquat de vannes inox 316L à livrer.",
    "BON DE LIVRAISON BL-2024-002 du 05/03/2024, reliquat soldé.",
    "Note interne sur l'organisation des congés 2027.",
    "Mode opératoire de mise en place : purger le circuit puis raccorder.",
    "PURCHASE ORDER 4711\nAdded Lines: supplémentaire câblage salle de contrôle.",
    "Spare Category | Part Type | Part No\nJoints et vannes inox 316L.",
    "Vanne inox 316L vanne vanne : repère 4, repère 5, repère 6.",
    "Réception FAT prévue le 18 décembre, réception SAT en janvier.",
    "Declaration of conformity CE, serial number SN-4471.",
    "",
]

QUERIES = [
    "Quel est le dernier reliquat à livrer BL-2026-014 ?",
    "vannes inox 316L montage",
    "vannes vannes inox reliquat",
    "réception FAT",
    "pièces de rechange et déclaration CE",
]


def reference_fold(text):
    """The historical normalisation, kept verbatim as the equivalence oracle."""
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold())
                   if not unicodedata.combining(c))


def reference_lexical(query, texts):
    """The historical lexical scoring, kept verbatim as the equivalence oracle."""
    terms = eg2_memory._terms(query)
    if not terms:
        return [0.0] * len(texts)
    folded = [eg2_memory._fold(text) for text in texts]
    tokens = [re.findall(r"[a-z0-9]+", text) for text in folded]
    total = len(texts)
    frequency = Counter(term for token_list in tokens for term in set(token_list))
    average = sum(len(token_list) for token_list in tokens) / max(1, total)
    bigrams = set(zip(terms, terms[1:]))
    scores = []
    for token_list in tokens:
        counts = Counter(token_list)
        score = 0.0
        for term in terms:
            hits = counts.get(term, 0)
            if not hits:
                continue
            rarity = math.log(1 + (total - frequency[term] + 0.5) / (frequency[term] + 0.5))
            score += rarity * hits * 2.2 / (hits + 1.2 * (
                0.25 + 0.75 * len(token_list) / max(1.0, average)))
        score += 0.8 * len(bigrams & set(zip(token_list, token_list[1:])))
        scores.append(score)
    return scores


def reference_identifier_scores(query, texts):
    """The historical reference scoring, kept verbatim as the equivalence oracle."""
    patterns = [re.compile(r"(?<!\w)" + re.escape(identifier) + r"(?!\w)")
                for identifier in sorted(eg2_memory._identifiers(query))]
    if not patterns:
        return [0.0] * len(texts), [False] * len(texts)
    folded = [eg2_memory._fold(text) for text in texts]
    scores = [0.0] * len(texts)
    protected = [False] * len(texts)
    for pattern in patterns:
        matched = [pattern.search(text) is not None for text in folded]
        hits = sum(matched)
        if not hits or hits == len(texts):
            continue
        for index, hit in enumerate(matched):
            if hit:
                scores[index] += 1.0
                protected[index] = True
    return scores, protected


def reference_concept_scores(texts, active):
    """The historical concept scoring, kept verbatim as the equivalence oracle."""
    folded = [eg2_memory._fold(text) for text in texts]
    return [float(sum(1 for _name, patterns in active
                      for pattern in patterns if pattern.search(text)))
            for text in folded]


FOLD_SAMPLES = [
    "", "Vanne inox 316L", "ÉCOLE — Élève reçu", "repère n°4 : câblage salle de contrôle",
    "ﬁchier ﬁnal ligature", "Straße GROSS", "İstanbul", "noe\u0308l décomposé",
    "Ὰͅ grec tonos", "ǅungla titlecase", "\u00a0espace insécable", "Ωμέγα sigma final",
    "Ærøskøbing", "１」pleine largeur", "\u200bzero width",
]


def test_fold_matches_the_character_loop_reference_on_every_sample():
    for text in FOLD_SAMPLES:
        assert eg2_memory._fold(text) == reference_fold(text)


def test_fold_never_tests_combining_on_an_ascii_character(monkeypatch):
    def forbidden(char):
        raise AssertionError("Test de composition payé sur un caractère ASCII")

    monkeypatch.setattr(eg2_memory.unicodedata, "combining", forbidden)
    assert eg2_memory._fold("Vanne inox 316L") == "vanne inox 316l"


@pytest.mark.parametrize("query", QUERIES)
def test_lexical_scores_match_the_token_list_reference(query):
    assert eg2_memory._lexical_scores(query, CORPUS) == reference_lexical(query, CORPUS)
    folded = [eg2_memory._fold(text) for text in CORPUS]
    assert eg2_memory._lexical_scores(
        query, CORPUS, folded=folded, query_folded=eg2_memory._fold(query)
    ) == reference_lexical(query, CORPUS)


def test_lexical_scores_keep_duplicate_query_terms_and_bigram_order():
    query = "vannes vannes inox reliquat"
    assert eg2_memory._lexical_scores(query, CORPUS) == reference_lexical(query, CORPUS)
    short = "vanne inox"
    assert eg2_memory._lexical_scores(short, ["vanne inox", "inox"]) == reference_lexical(
        short, ["vanne inox", "inox"])


@pytest.mark.parametrize("query", [
    "Que dit le BL-2026-014 et l'article 12.4/B ?",
    "Reprendre le SN.4-71 et le repère 4.2",
    "Comparer CP-12 avec le document 2026/014",
])
def test_identifier_scores_match_the_literal_reference(query):
    texts = CORPUS + ["Le SN.4-71 figure en annexe.", "xsn.4-71y n'est pas la référence.",
                      "CP-12 puis CP-12/A, article 12.4/B.", "Repère 4.2 repris."]
    assert eg2_memory._identifier_scores(query, texts) == reference_identifier_scores(query, texts)


def test_a_reference_prechecked_by_literal_still_reaches_its_passage():
    texts = ["Le SN.4-71 figure en annexe.", "xsn.4-71y n'est pas la référence.",
             "Aucune référence ici."]
    scores, protected = eg2_memory._identifier_scores("Reprendre le SN.4-71", texts)
    assert scores == [1.0, 0.0, 0.0]
    assert protected == [True, False, False]


def test_concept_scores_match_the_reference_for_compiled_and_direct_patterns():
    direct = [
        ("direct", [re.compile(r"(?<!\w)reliquat(?:s)?(?!\w)"),
                    re.compile(r"(?<!\w)vannes?\s+inox(?!\w)"),
                    re.compile(r"(?i)bl-\d{4}"),
                    re.compile(r"alpha|beta"),
                    re.compile(r"(?i:RELIQUAT)")]),
    ]
    texts = CORPUS + ["alpha seul", "beta et RELIQUAT soldé.", "BL-2026-014"]
    assert eg2_memory._concept_scores(texts, direct) == reference_concept_scores(texts, direct)


def test_concept_scores_match_the_reference_on_every_question():
    for query in QUERIES:
        active = eg2_memory._active_concepts(query)
        assert eg2_memory._concept_scores(CORPUS, active) == reference_concept_scores(
            CORPUS, active)
        folded = [eg2_memory._fold(text) for text in CORPUS]
        assert eg2_memory._concept_scores(
            CORPUS, active, folded=folded) == reference_concept_scores(CORPUS, active)


def test_every_surface_pattern_carries_its_longest_word_as_hint():
    query = "reliquat de livraison, pièces de rechange, déclaration CE, mode opératoire"
    active = eg2_memory._active_concepts(query)
    assert active
    for _name, patterns in active:
        for pattern in patterns:
            hint = eg2_memory._CONCEPT_HINTS[(pattern.pattern, pattern.flags)]
            assert re.escape(hint) in pattern.pattern


def test_every_concept_surface_has_a_hint():
    for _name, surfaces in eg2_memory._CONCEPTS:
        for surface in surfaces:
            pattern = eg2_memory._surface_pattern(surface)
            assert eg2_memory._CONCEPT_HINTS[(pattern.pattern, pattern.flags)] == max(
                surface.split(), key=len)


@pytest.mark.parametrize("source,text", [
    (r"(?<!\w)bon\s+de\s+livraison(?:s|es)?(?!\w)", "bon de livraison"),
    (r"(?<!\w)sn(?:s|es)?(?!\w)", "le sn de la machine"),
    (r"[a-z]+reliquat", "unreliquat soldé"),
    (r"reliquat|solde", "solde"),
    (r"(?i)reliquat", "RELIQUAT"),
    (r"(?i:reliquat)", "ReLiQuAt"),
    (r"a{0,2}b", "b"),
])
def test_a_concept_hint_is_always_present_in_a_matching_text(source, text):
    pattern = re.compile(source)
    assert pattern.search(text) is not None
    hint = eg2_memory._CONCEPT_HINTS.get((pattern.pattern, pattern.flags))
    if hint is not None:
        assert hint in text


def test_a_hexadecimal_escape_pattern_is_never_prefiltered():
    # ``ab\x63d`` matches "abcd", but the removed scanner read the escape as the
    # plain run "63d" and skipped the passage: the regex must now always run.
    pattern = re.compile(r"(?<!\w)ab\x63d(?!\w)")
    direct = [("hexadecimal", [pattern])]
    texts = ["abcd", "axcd", "rien du tout"]
    assert pattern.search("abcd") is not None
    assert (pattern.pattern, pattern.flags) not in eg2_memory._CONCEPT_HINTS
    assert eg2_memory._concept_scores(texts, direct) == [1.0, 0.0, 0.0]
    assert eg2_memory._concept_scores(texts, direct) == reference_concept_scores(texts, direct)


# --- Second pass on recall: one vector at a time, identical ranking.

QUERY_VECTOR = [1.0, 0.0, 0.0, 0.0]


def synthetic_rows(texts, vectors):
    return [{"source": f"doc-{index % 4}", "ordinal": index, "text": text,
             "vector": vector}
            for index, (text, vector) in enumerate(zip(texts, vectors, strict=True))]


def test_precomputed_scores_rank_exactly_like_the_vector_path():
    """The keyword-only ``semantic`` list must not move a single score."""
    vectors = [[1.0, 0.0, 0.0, 0.0] if index % 2 else [0.0, 1.0, 0.0, 0.0]
               for index, _text in enumerate(CORPUS)]
    rows = synthetic_rows(CORPUS, vectors)
    semantic = [eg2_memory._dot(QUERY_VECTOR, row["vector"]) for row in rows]
    bare = [{key: value for key, value in row.items() if key != "vector"} for row in rows]

    expected = [hybrid_rank(query, rows, QUERY_VECTOR) for query in QUERIES]
    scored = [hybrid_rank(query, bare, QUERY_VECTOR, 24, semantic=semantic)
              for query in QUERIES]

    assert scored == expected
    # The query vector is not read again once the scores are supplied.
    assert [hybrid_rank(query, bare, [0.0] * 4, semantic=semantic)
            for query in QUERIES] == expected


def test_precomputed_scores_must_cover_every_passage():
    rows = synthetic_rows(CORPUS[:3], [[1.0, 0.0, 0.0, 0.0]] * 3)
    bare = [{key: value for key, value in row.items() if key != "vector"} for row in rows]
    with pytest.raises(ValueError):
        hybrid_rank("reliquat", bare, QUERY_VECTOR, semantic=[1.0, 0.0])
    with pytest.raises(ValueError):
        hybrid_rank("reliquat", bare, QUERY_VECTOR, semantic=[1.0, 0.0, 0.0, 0.0])


def test_recall_hands_scores_over_and_keeps_no_float_vector(tmp_path, monkeypatch):
    adapter = make_adapter(tmp_path)
    texts = ["Inox 316L vanne", "Note de congés", "Inox 316L pompe"]
    binary_rows(adapter, [
        (f"eg2:{index}", f"doc-{index}", 0, text,
         [1.0, 0.0, 0.0, 0.0] if index != 1 else [0.0, 1.0, 0.0, 0.0])
        for index, text in enumerate(texts)])

    seen = {}
    original = eg2_memory.hybrid_rank

    def spy(query, rows, query_vector, limit=24, **kwargs):
        seen["rows"] = rows
        seen["semantic"] = kwargs.get("semantic")
        return original(query, rows, query_vector, limit, **kwargs)

    monkeypatch.setattr(eg2_memory, "hybrid_rank", spy)
    asyncio.run(adapter.recall(PROJECT, "Inox 316L", ["evidence"]))

    assert seen["rows"] and all("vector" not in row for row in seen["rows"])
    scores = dict(zip((row["text"] for row in seen["rows"]), seen["semantic"], strict=True))
    assert scores == {"Inox 316L vanne": pytest.approx(1.0),
                      "Note de congés": pytest.approx(0.0),
                      "Inox 316L pompe": pytest.approx(1.0)}


def test_a_corrupt_vector_never_shifts_the_following_scores(tmp_path):
    adapter = make_adapter(tmp_path)
    binary_rows(adapter, [
        ("eg2:a", "doc-a", 0, "Inox 316L alpha", [1.0, 0.0, 0.0, 0.0]),
        ("eg2:b", "doc-b", 0, "Inox 316L beta", [1.0, 0.0, 0.0, 0.0]),
        ("eg2:c", "doc-c", 0, "Inox 316L gamma", [0.0, 1.0, 0.0, 0.0]),
    ])
    with adapter._connect() as db:
        db.execute("UPDATE passages SET vector=? WHERE ref=?",
                   (struct.pack("<4d", float("nan"), 0.0, 0.0, 0.0), "eg2:b"))

    hits = asyncio.run(adapter.recall(PROJECT, "Inox 316L", ["evidence"]))
    scores = {hit["id"]: hit["score"] for hit in hits if "id" in hit}

    assert set(scores) == {"eg2:a:0", "eg2:c:0"}
    assert scores["eg2:a:0"] == pytest.approx(1.0)
    assert scores["eg2:c:0"] == pytest.approx(0.0)
    assert any("invalides" in hit.get("error", "") for hit in hits)


# --- Foreign-profile counts: answered by the covering index.

def test_foreign_profile_count_is_answered_by_the_covering_index(tmp_path):
    adapter = make_adapter(tmp_path)
    binary_rows(adapter, [
        ("eg2:a", "doc-0", 0, "Passage connu", [1.0, 0.0, 0.0, 0.0]),
        ("eg2:b", "doc-1", 0, "Passage d'un autre profil", [1.0, 0.0, 0.0, 0.0]),
        ("eg2:c", "doc-2", 0, "Passage d'un autre profil", [1.0, 0.0, 0.0, 0.0]),
    ])
    with adapter._connect() as db:
        db.execute("UPDATE passages SET profile=? WHERE ref IN ('eg2:b','eg2:c')", ("autre",))
        plan = " ".join(str(part) for row in db.execute(
            "EXPLAIN QUERY PLAN SELECT count(*) FROM passages p WHERE p.project=? AND p.profile<>?",
            (PROJECT, PROFILE)) for part in row)
        assert "passages_profile_scope" in plan and "COVERING INDEX" in plan
        assert eg2_memory._foreign_profile_count(db, PROJECT, PROFILE, None) == 2
        assert eg2_memory._foreign_profile_count(db, PROJECT, PROFILE, {"doc-0", "doc-1"}) == 1
        assert eg2_memory._foreign_profile_count(db, PROJECT, PROFILE, set()) == 0


def test_a_legacy_index_gains_the_counting_index_without_losing_rows(tmp_path):
    path = legacy_index(tmp_path / "legacy.db", [
        ("eg2:a", "doc-0", 0, "Passage connu", [1.0, 0.0, 0.0, 0.0]),
        ("eg2:b", "doc-1", 0, "Passage d'un autre profil", [1.0, 0.0, 0.0, 0.0]),
    ])
    with closing(sqlite3.connect(path)) as db:
        db.execute("UPDATE passages SET profile='autre' WHERE ref='eg2:b'")
        db.commit()

    adapter = EG2MemoryAdapter(config={}, channel=Channel(), path=path)
    with adapter._connect() as db:
        assert db.execute("SELECT count(*) FROM passages").fetchone()[0] == 2
        assert eg2_memory._foreign_profile_count(db, PROJECT, PROFILE, None) == 1
        names = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    assert "passages_profile_scope" in names


# --- Read mapping: the real file size, 64-bit only.

def test_mmap_budget_follows_the_real_file_size_and_the_pointer_width(tmp_path, monkeypatch):
    path = tmp_path / "index.db"
    assert eg2_memory.mmap_budget(path) == 0
    path.write_bytes(b"\0" * 4096)
    assert eg2_memory.mmap_budget(path) == 4096
    monkeypatch.setattr(eg2_memory.sys, "maxsize", 2 ** 31)
    assert eg2_memory.mmap_budget(path) == 0


def test_mmap_budget_has_no_artificial_ceiling_above_one_gib(tmp_path, monkeypatch):
    assert not hasattr(eg2_memory, "_MMAP_LIMIT")
    huge = (1 << 30) + 4096

    class SimulatedStat:
        st_size = huge

    class SimulatedPath:
        def stat(self):
            return SimulatedStat()

    assert eg2_memory.mmap_budget(SimulatedPath()) == huge
    # The fake path avoids creating a real file larger than 1 GiB.
    assert not any(tmp_path.iterdir())

    def missing(self):
        raise OSError("absent")

    monkeypatch.setattr(eg2_memory.Path, "stat", missing)
    assert eg2_memory.mmap_budget(tmp_path / "absent.db") == 0


def test_a_search_connection_maps_the_file_without_touching_the_journal(tmp_path):
    adapter = make_adapter(tmp_path)
    asyncio.run(adapter.remember_evidence(PROJECT, "Inox 316L", {"source_id": "src"}))
    with closing(sqlite3.connect(adapter.path)) as plain:
        default = plain.execute("PRAGMA mmap_size").fetchone()[0]

    size = adapter.path.stat().st_size
    budget = eg2_memory.mmap_budget(adapter.path)
    with adapter._connect(search=True) as db:
        mapped = db.execute("PRAGMA mmap_size").fetchone()[0]
        page = db.execute("PRAGMA page_size").fetchone()[0]
        mode = db.execute("PRAGMA journal_mode").fetchone()[0]

    assert budget == size > 0
    assert 0 < mapped <= budget and mapped >= budget - page
    assert mode in {"wal", "delete"}

    with adapter._connect() as db:
        # A writing connection keeps the historical setting: no mapping, no cache.
        assert db.execute("PRAGMA mmap_size").fetchone()[0] == default
