"""Binary-only vector storage of the EG2 index: little-endian float64 blobs.

The index keeps exactly one copy of every vector, in the ``vector`` column of
``passages`` and of ``embedding_cache``, stored as a BLOB. There is no second
JSON column and no derived table: a 768-dimension vector costs 6 KiB instead of
tens of KiB of text, and ``struct.unpack`` decodes it in a fraction of the JSON
parse time.

A file written by the previous format (``vector TEXT`` plus the ``vector_packed``
derived table) is migrated in place by :func:`migrate`: the two tables are
rebuilt with a BLOB column in one ``BEGIN IMMEDIATE`` transaction, the derived
table and its triggers are dropped, and the result is verified before the commit.
The authoritative ``passages.vector`` is always the source, even when
``vector_packed`` still exists: that derived blob may lag behind a JSON revision.
A vector already stored as a blob is copied byte for byte, never decoded and
re-encoded, but its values are checked for finiteness; a legacy JSON vector is
decoded and packed once. A vector that cannot be read aborts the whole migration
and leaves the file untouched, so no evidence can be lost. A pre-existing
``passages_migrated`` or ``embedding_cache_migrated`` table is never dropped: it
is treated as a conflict and the migration rolls back.

Reading stays tolerant: :func:`decode_vector` still accepts a historical JSON
text, which keeps a read-only index readable by the search service without any
migration.
"""
from __future__ import annotations

import json
import math
import struct

# Declared with a BLOB vector column: a fresh index never stores text.
PASSAGES_DDL = (
    "CREATE TABLE IF NOT EXISTS passages (project TEXT NOT NULL, ref TEXT NOT NULL, "
    "source TEXT NOT NULL, ordinal INTEGER NOT NULL, text TEXT NOT NULL, vector BLOB NOT NULL, "
    "profile TEXT NOT NULL, PRIMARY KEY(project,ref,ordinal))")
CACHE_DDL = (
    "CREATE TABLE IF NOT EXISTS embedding_cache (profile TEXT NOT NULL, "
    "digest TEXT NOT NULL, vector BLOB NOT NULL, PRIMARY KEY(profile,digest))")

# Building blocks of the migration target; the source table is renamed afterwards.
MIGRATED_PASSAGES_DDL = (
    "CREATE TABLE passages_migrated (project TEXT NOT NULL, ref TEXT NOT NULL, "
    "source TEXT NOT NULL, ordinal INTEGER NOT NULL, text TEXT NOT NULL, vector BLOB NOT NULL, "
    "profile TEXT NOT NULL, PRIMARY KEY(project,ref,ordinal))")
MIGRATED_CACHE_DDL = (
    "CREATE TABLE embedding_cache_migrated (profile TEXT NOT NULL, "
    "digest TEXT NOT NULL, vector BLOB NOT NULL, PRIMARY KEY(profile,digest))")

INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS passages_project ON passages(project)",
    "CREATE INDEX IF NOT EXISTS passages_source ON passages(project,source)",
    "CREATE INDEX IF NOT EXISTS passages_source_scope ON passages(source,project)",
    # Foreign-profile counts answer from this index alone: the (project, source,
    # profile) columns cover them, so the query never walks the passage rows.
    "CREATE INDEX IF NOT EXISTS passages_profile_scope ON passages(project,source,profile)",
    # Partial indexes read on every open to detect a text vector left after a
    # column switch. They are part of the migration target too, so the whole
    # physical layout exists before the commit and the first pass is final.
    "CREATE INDEX IF NOT EXISTS passages_binary_check ON passages(profile) "
    "WHERE typeof(vector)<>'blob'",
    "CREATE INDEX IF NOT EXISTS embedding_cache_binary_check ON embedding_cache(profile) "
    "WHERE typeof(vector)<>'blob'",
)

# A failed automatic migration is remembered here, so a corrupted legacy index is
# not rescanned on every search connection; an explicit ``prepare_search`` always
# retries and clears the marker.
STATE_DDL = "CREATE TABLE IF NOT EXISTS eg2_state (key TEXT PRIMARY KEY, value TEXT NOT NULL)"

_PACKED_TABLE = "vector_packed"
_PACKED_TRIGGERS = ("vector_packed_after_delete", "vector_packed_after_update",
                    "vector_packed_after_insert")
_PASSAGE_COLUMNS = ("project", "ref", "source", "ordinal", "text", "vector", "profile")
_CACHE_COLUMNS = ("profile", "digest", "vector")
_MIGRATION_ERROR = "migration_error"
_DOUBLE = struct.Struct("<d")


class EG2VectorCorruption(ValueError):
    """A legacy vector cannot be converted without losing evidence."""


def _number(value) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("Vecteur EG2 invalide : valeurs numériques attendues")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Vecteur EG2 invalide : valeurs finies attendues")
    return number


def pack_vector(values) -> bytes:
    """Encode one vector as little-endian float64; reject anything a dot product cannot use."""
    numbers = [_number(value) for value in values]
    if not numbers:
        raise ValueError("Vecteur EG2 invalide : vecteur vide")
    return struct.pack(f"<{len(numbers)}d", *numbers)


def decode_vector(value, dimensions: int | None = None) -> list[float]:
    """Decode one stored vector: a stored blob, or historical JSON text.

    Both paths validate the length and every value, so corrupted or non-finite
    data raises instead of scoring a passage: a broken vector can never create a
    false search result. The JSON path exists only for a read-only index that has
    not been migrated yet; writing always produces a blob.
    """
    if isinstance(value, memoryview):
        value = value.tobytes()
    if isinstance(value, (bytes, bytearray)):
        if len(value) % _DOUBLE.size:
            raise ValueError("Vecteur EG2 invalide : blob tronqué")
        count = len(value) // _DOUBLE.size
        if dimensions is not None and count != dimensions:
            raise ValueError(f"Vecteur EG2 de {count} dimensions, {dimensions} attendues")
        numbers = struct.unpack(f"<{count}d", value)
        if not numbers or not all(map(math.isfinite, numbers)):
            raise ValueError("Vecteur EG2 invalide : valeurs finies attendues")
        return list(numbers)
    if isinstance(value, str):
        try:
            numbers = json.loads(value)
        except (TypeError, ValueError) as error:
            raise ValueError("Vecteur EG2 invalide : JSON illisible") from error
        if not isinstance(numbers, list):
            raise ValueError("Vecteur EG2 invalide : liste attendue")
        if dimensions is not None and len(numbers) != dimensions:
            raise ValueError(f"Vecteur EG2 de {len(numbers)} dimensions, {dimensions} attendues")
        return [_number(item) for item in numbers]
    raise ValueError("Vecteur EG2 invalide : vecteur absent")


# --- Schema inspection and migration state.

def _columns(db, table: str) -> dict[str, str]:
    """Declared column types of one table, upper-cased; empty when it does not exist."""
    return {row[1]: (row[2] or "").upper() for row in db.execute(f"PRAGMA table_info({table})")}


def _require_columns(db, table: str, required: tuple[str, ...]) -> None:
    missing = [name for name in required if name not in _columns(db, table)]
    if missing:
        raise EG2VectorCorruption(
            f"Index EG2 non migrable : colonnes absentes de {table} ({', '.join(missing)})")


def table_exists(db, name: str = _PACKED_TABLE) -> bool:
    """Whether this index still carries the historical derived table."""
    return db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _legacy_rows(db, table: str, key: str) -> bool:
    """Whether a BLOB-declared table still holds a text vector (inserted before a switch).

    The partial index only indexes the offending rows, so the test is answered from
    the index instead of scanning every passage on each open.
    """
    db.execute(f"CREATE INDEX IF NOT EXISTS {table}_binary_check ON {table}({key}) "
               "WHERE typeof(vector)<>'blob'")
    return db.execute(
        f"SELECT 1 FROM {table} WHERE typeof(vector)<>'blob' LIMIT 1").fetchone() is not None


def _needs_migration(db, table: str, key: str) -> bool:
    declared = _columns(db, table).get("vector")
    if declared is None:
        return False
    return declared != "BLOB" or _legacy_rows(db, table, key)


def migration_state(db) -> dict:
    """What a migration would have to change on this index."""
    return {"passages": _needs_migration(db, "passages", "profile"),
            "cache": _needs_migration(db, "embedding_cache", "profile"),
            "packed": table_exists(db)}


def state_value(db, key: str) -> str | None:
    row = db.execute("SELECT value FROM eg2_state WHERE key=?", (key,)).fetchone()
    return row[0] if row else None


def block_migration(db, error: BaseException) -> None:
    """Remember a failed automatic migration, without keeping a transaction open."""
    message = f"{type(error).__name__}: {error}"[:500]
    db.execute("INSERT OR REPLACE INTO eg2_state VALUES (?,?)", (_MIGRATION_ERROR, message))
    db.commit()


def clear_migration_block(db) -> None:
    db.execute("DELETE FROM eg2_state WHERE key=?", (_MIGRATION_ERROR,))
    db.commit()


# --- Migration.

def _packed_value(raw, table: str):
    """The blob to store: a blob is kept as is, a legacy JSON vector is packed once."""
    if isinstance(raw, memoryview):
        raw = raw.tobytes()
    if isinstance(raw, (bytes, bytearray)):
        blob = bytes(raw)
        if not blob or len(blob) % _DOUBLE.size:
            raise EG2VectorCorruption(
                f"Vecteur EG2 illisible dans {table} : blob de {len(blob)} octets")
        # The blob is kept byte for byte, but every value is checked: a non-finite
        # float copied into the migrated index would make a passage unscoreable
        # and is refused here, like the JSON path below. The raw bytes are never
        # decoded and re-encoded, so a finite vector is copied exactly.
        if not all(math.isfinite(number[0]) for number in
                   struct.iter_unpack("<d", blob)):
            raise EG2VectorCorruption(
                f"Vecteur EG2 illisible dans {table} : valeurs finies attendues")
        return blob
    if raw is None:
        raise EG2VectorCorruption(f"Vecteur EG2 illisible dans {table} : valeur absente")
    try:
        return pack_vector(decode_vector(raw))
    except ValueError as error:
        raise EG2VectorCorruption(
            f"Vecteur EG2 illisible dans {table} : {error}") from error


def _migrate_passages(db, batch_size: int) -> int:
    _require_columns(db, "passages", _PASSAGE_COLUMNS)
    # ``p.vector`` is the authority. The historical ``vector_packed`` blob was a
    # derived copy and may lag behind a JSON revision, so it is never preferred.
    if table_exists(db, "passages_migrated"):
        raise EG2VectorCorruption(
            "Migration EG2 interrompue : table passages_migrated déjà présente")
    db.execute(MIGRATED_PASSAGES_DDL)
    cursor = db.execute(
        "SELECT project,ref,source,ordinal,text,vector,profile FROM passages")
    while True:
        rows = cursor.fetchmany(batch_size)
        if not rows:
            break
        db.executemany("INSERT INTO passages_migrated VALUES (?,?,?,?,?,?,?)", [
            (project, ref, source, ordinal, text,
             _packed_value(raw, "passages"), profile)
            for project, ref, source, ordinal, text, raw, profile in rows])
    cursor.close()
    total = db.execute("SELECT count(*) FROM passages_migrated").fetchone()[0]
    # The old table drops its indexes and triggers with it.
    db.execute("DROP TABLE passages")
    db.execute("ALTER TABLE passages_migrated RENAME TO passages")
    return total


def _migrate_cache(db, batch_size: int) -> tuple[int, int]:
    """Rebuild the cache with blobs; an unreadable cache vector is dropped, not evidence."""
    _require_columns(db, "embedding_cache", _CACHE_COLUMNS)
    if table_exists(db, "embedding_cache_migrated"):
        raise EG2VectorCorruption(
            "Migration EG2 interrompue : table embedding_cache_migrated déjà présente")
    db.execute(MIGRATED_CACHE_DDL)
    cursor = db.execute("SELECT profile,digest,vector FROM embedding_cache")
    total = discarded = 0
    while True:
        rows = cursor.fetchmany(batch_size)
        if not rows:
            break
        entries = []
        for profile, digest, raw in rows:
            try:
                entries.append((profile, digest, _packed_value(raw, "embedding_cache")))
            except EG2VectorCorruption:
                discarded += 1
        if entries:
            db.executemany("INSERT INTO embedding_cache_migrated VALUES (?,?,?)", entries)
            total += len(entries)
    cursor.close()
    db.execute("DROP TABLE embedding_cache")
    db.execute("ALTER TABLE embedding_cache_migrated RENAME TO embedding_cache")
    return total, discarded


def _drop_packed(db) -> None:
    for trigger in _PACKED_TRIGGERS:
        db.execute(f"DROP TRIGGER IF EXISTS {trigger}")
    db.execute(f"DROP TABLE IF EXISTS {_PACKED_TABLE}")


def _verify(db, passages: int, cache: int) -> None:
    """Second verification inside the transaction, before it is committed."""
    for table, expected in (("passages", passages), ("embedding_cache", cache)):
        count = db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        if count != expected:
            raise EG2VectorCorruption(
                f"Migration EG2 incomplète : {count} lignes dans {table}, {expected} attendues")
        bad = db.execute(
            f"SELECT count(*) FROM {table} WHERE vector IS NULL OR typeof(vector)<>'blob' "
            "OR length(vector)%8<>0").fetchone()[0]
        if bad:
            raise EG2VectorCorruption(
                f"Migration EG2 invalide : {bad} vecteur(s) non binaire(s) dans {table}")
    if table_exists(db):
        raise EG2VectorCorruption("Migration EG2 incomplète : table vector_packed toujours présente")


def migrate(db, *, batch_size: int = 500) -> dict:
    """Convert one EG2 index to binary-only vectors, in a single atomic transaction.

    Returns ``{"migrated", "passages", "cache", "discarded"}``. A file already in
    the binary format is left untouched and reports ``migrated`` false. The
    authoritative ``passages.vector`` is read even when ``vector_packed`` exists.
    A vector that cannot be read raises :class:`EG2VectorCorruption` after a
    rollback: the old JSON rows stay exactly as they were, none of them is
    dropped. A foreign ``*_migrated`` table is a conflict, never dropped, and
    also rolls back. Every index, including the partial checks, is recreated
    inside the transaction before the commit, so the first pass is final.

    The write lock is taken before the work and the state is checked a second time
    under it, so two concurrent openings cannot migrate the same file twice. The
    caller runs ``VACUUM`` after the commit, outside any transaction.
    """
    if batch_size < 1:
        raise ValueError("Taille de lot EG2 invalide")
    state = migration_state(db)
    if not any(state.values()):
        return {"migrated": False, "passages": 0, "cache": 0, "discarded": 0}
    owned = not db.in_transaction
    if owned:
        db.execute("BEGIN IMMEDIATE")
    try:
        # Double check under the write lock: another process may have finished.
        state = migration_state(db)
        if not any(state.values()):
            if owned:
                db.execute("COMMIT")
            return {"migrated": False, "passages": 0, "cache": 0, "discarded": 0}
        passages = (_migrate_passages(db, batch_size) if state["passages"]
                    else db.execute("SELECT count(*) FROM passages").fetchone()[0])
        cache, discarded = (_migrate_cache(db, batch_size) if state["cache"]
                            else (db.execute("SELECT count(*) FROM embedding_cache").fetchone()[0], 0))
        _drop_packed(db)
        _verify(db, passages, cache)
        for statement in INDEX_DDL:
            db.execute(statement)
        if owned:
            db.execute("COMMIT")
    except BaseException:
        if owned and db.in_transaction:
            db.execute("ROLLBACK")
        raise
    return {"migrated": True, "passages": passages, "cache": cache, "discarded": discarded}


def compact(db) -> None:
    """Give the freed pages back to the filesystem; must run outside a transaction."""
    db.execute("VACUUM")
