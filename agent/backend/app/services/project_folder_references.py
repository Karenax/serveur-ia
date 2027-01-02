"""Durable per-file references for one project folder, compared pass after pass.

A folder read produces a temporary manifest and a progress file. Neither is a
stable identity: the manifest is rewritten for every phase and the progress file
is discarded once the reading ends. This module keeps the durable side instead,
``references.json``, in the same private cache of the case but as its own file:

* one stable UUID for the root and one stable UUID per file, kept across passes;
* the last known description of every file (relative path, size, ``mtime_ns``,
  ``sha256`` when the inventory provided one, class ``kind``, reading status,
  ``duplicate_of`` and the reader version that produced it), never the extracted
  text;
* the comparison with the previous state of the same root, as a ``change`` field
  per row (``new``, ``modified``, ``moved``, ``unchanged``, ``retry``,
  ``removed``), the ``previous_path`` of a moved file, aggregate ``counts``, a
  per-row ``needs_rescan`` and the global decision taken when this pass starts.

The per-row ``needs_rescan`` says whether *that* file still needs a reading:
true for a ``new``, ``modified`` or ``retry`` row and for a row whose current
reading failed, false for an unchanged row, an unchanged move and a removal. The
global ``needs_rescan`` is true as soon as one row asks for it, so a single new
file appearing in a later pass is enough.

A removal is published once: a ``removed`` row is not carried into the next
comparison, so the same disappearance is never reported again. Rows whose kind is
``outside`` and whose path has no extension are the synthetic boundary marker of
a folder left out of the envelope: they are not files, so they stay out of the
registry, while a real file outside the perimeter (it keeps its suffix) is kept.
An enumeration error (``kind`` ``error`` without any hash) means the listing is
incomplete, not that files vanished: in that case no removal is published and
the previous row is retained as it was.

Only complete readings are recorded: the caller writes nothing while the folder
is being read, so an interruption, a partial inventory or a failed write leaves
the previous file untouched. The write goes through an atomic replacement
(``project_folder_corpus._write_json``), so a crash never truncates the last
known state.

The comparison rules follow what a human can trust:

* the path wins: a file found at the same relative path is compared to the row
  recorded there;
* a hash, when both sides have one, is authoritative, even when size and date
  match: same hash is ``unchanged``, a different hash is ``modified``;
* without any hash on either side, size and date are compared;
* a move is recognised only from a hash plus an identical extension, and only
  when the pairing is unambiguous in both directions: no copy is ever merged
  into a move, ambiguous duplicates stay ``new`` and their old rows ``removed``;
* a file whose previous reading failed is reported ``retry`` and asks for a new
  scan, as does a change of reader version;
* a removal is only reported when the inventory is known to be complete and its
  emptiness is not suspicious, never when a folder enumeration failed (an
  ``error`` row without a hash).

Nothing here reads the folder, writes the database or touches a source file: the
only input is the entries the corpus already produced.
"""
from __future__ import annotations

import json
import posixpath
import re
import uuid
from datetime import datetime, timezone
from importlib import import_module
from pathlib import Path

FORMAT = 'agent-project-folder-references'
SCHEMA = 1
REFERENCES_NAME = 'references.json'
MANIFEST_NAME = 'manifest.json'

CHANGES = ('new', 'modified', 'moved', 'unchanged', 'retry', 'removed')
RETRY_STATUSES = frozenset({'error'})

_DIGEST = re.compile(r'[0-9a-f]{64}\Z')
_DRIVE = re.compile(r'[A-Za-z]:')


def _corpus():
    """Return the sibling corpus module that owns the atomic JSON writer."""
    return import_module(f'{__package__ or "backend.app.services"}.project_folder_corpus')


def _write_json(path, payload):
    """Atomically replace ``path`` through the corpus writer, the only one used."""
    _corpus()._write_json(path, payload)


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _as_int(value):
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _root_key(root):
    """Lexical identity of a root, tolerating an extended Windows spelling."""
    try:
        return _corpus()._comparable(root)
    except (OSError, TypeError, ValueError):  # pragma: no cover - defensive
        return str(root).replace('\\', '/').rstrip('/').lower()


def _suffix(path):
    return posixpath.splitext(path)[1].lower()


def _normalize_entry(raw):
    """Validate one corpus entry; a contract violation is an explicit error."""
    if not isinstance(raw, dict):
        raise ValueError('Entrée de références invalide : objet attendu')
    path = raw.get('path')
    if not isinstance(path, str) or not path.strip():
        raise ValueError('Entrée de références invalide : chemin absent')
    if path != path.strip() or '\\' in path or '\x00' in path:
        raise ValueError(f'Entrée de références invalide : chemin non POSIX {path!r}')
    parts = path.split('/')
    if (path.startswith('/') or _DRIVE.match(path) or path.endswith('/')
            or any(part in ('', '.', '..') for part in parts)):
        raise ValueError(f'Entrée de références invalide : chemin non relatif {path!r}')
    status = raw.get('status')
    if not isinstance(status, str) or not status.strip():
        raise ValueError(f'Entrée de références invalide : statut absent ({path!r})')
    sha256 = raw.get('sha256')
    sha256 = '' if sha256 is None else str(sha256).strip().lower()
    if sha256 and not _DIGEST.match(sha256):
        sha256 = ''
    duplicate_of = raw.get('duplicate_of')
    duplicate_of = '' if duplicate_of is None else str(duplicate_of)
    kind = raw.get('kind')
    kind = 'document' if kind is None else str(kind).strip()
    if not kind:
        kind = 'document'
    return {
        'path': path,
        'size': _as_int(raw.get('size')),
        'mtime_ns': _as_int(raw.get('mtime_ns')),
        'sha256': sha256,
        'kind': kind,
        'status': status,
        'duplicate_of': duplicate_of,
    }


def _folder_outside_marker(entry):
    """Whether the row is the synthetic boundary marker of a folder outside.

    The inventory reports a folder left out of the envelope with an ``outside``
    kind, no size and no hash, and no extension. A real file outside the
    perimeter keeps its suffix, so it stays a recorded file.
    """
    return entry['kind'] == 'outside' and not _suffix(entry['path'])


def _needs_rescan_row(row):
    """Whether one row still needs to be read: new, modified, retry or failed."""
    if row['change'] in ('new', 'modified', 'retry'):
        return True
    return row['status'] in RETRY_STATUSES or row['kind'] == 'error'


def _load(store):
    """Return the previous references payload, or ``None`` when unusable."""
    try:
        payload = json.loads((store / REFERENCES_NAME).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    if payload.get('format') != FORMAT or payload.get('schema') != SCHEMA:
        return None
    root = payload.get('root')
    entries = payload.get('entries')
    if not isinstance(root, dict) or not isinstance(root.get('id'), str) or not root['id']:
        return None
    if not isinstance(root.get('key'), str) or not isinstance(entries, list):
        return None
    previous = []
    for item in entries:
        if not isinstance(item, dict):
            return None
        if not isinstance(item.get('id'), str) or not item['id']:
            return None
        try:
            row = _normalize_entry(item)
        except ValueError:
            return None
        row['id'] = item['id']
        row['reader_version'] = _as_int(item.get('reader_version'))
        row['change'] = item.get('change') if item.get('change') in CHANGES else 'unchanged'
        row['previous_path'] = str(item.get('previous_path') or '')
        if row['change'] == 'removed' or _folder_outside_marker(row):
            # A removal was published once; the synthetic folder marker is not a
            # file: neither is reused as a previous state.
            continue
        previous.append(row)
    return {'root': root, 'entries': previous, 'complete': payload.get('complete') is not False,
            'removals_blocked': payload.get('removals_blocked') is True,
            'reader_version': _as_int(payload.get('reader_version'))}


def _manifest_summary(store):
    """Summarize the last manifest already present in the cache, if any."""
    try:
        payload = json.loads((store / MANIFEST_NAME).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    counts = payload.get('counts')
    entries = payload.get('entries')
    return {
        'phase': payload.get('phase') if isinstance(payload.get('phase'), str) else '',
        'generated_at': payload.get('generated_at') if isinstance(payload.get('generated_at'), str) else '',
        'total': _as_int(payload.get('total')),
        'entries': len(entries) if isinstance(entries, list) else 0,
        'counts': {str(key): _as_int(value) for key, value in counts.items()}
        if isinstance(counts, dict) else {},
    }


def _same_content(previous, entry):
    """Whether a row kept at the same path still describes the same document."""
    old_sha, new_sha = previous['sha256'], entry['sha256']
    if old_sha and new_sha:
        return old_sha == new_sha
    return (previous['size'], previous['mtime_ns']) == (entry['size'], entry['mtime_ns'])


def _change(previous, entry, version):
    """Classify a row found at the same path as the previous state."""
    if previous['status'] in RETRY_STATUSES:
        return 'retry'
    if previous['reader_version'] != version:
        return 'modified'
    return 'unchanged' if _same_content(previous, entry) else 'modified'


def _signature(entry):
    """Move identity: a real hash and the extension; nothing else qualifies."""
    if not entry['sha256']:
        return None
    suffix = _suffix(entry['path'])
    if not suffix:
        return None
    return entry['sha256'], suffix


def _row(entry, *, entry_id, change, previous_path='', reader_version=0):
    return {
        'id': entry_id,
        'path': entry['path'],
        'previous_path': previous_path,
        'size': entry['size'],
        'mtime_ns': entry['mtime_ns'],
        'sha256': entry['sha256'],
        'kind': entry['kind'],
        'status': entry['status'],
        'duplicate_of': entry['duplicate_of'],
        'reader_version': reader_version,
        'change': change,
    }


def _counts(rows):
    counts = {name: 0 for name in CHANGES}
    for row in rows:
        counts[row['change']] = counts.get(row['change'], 0) + 1
    counts['total'] = len(rows)
    return counts


def _classify(previous_entries, entries, version, *, block_removals=False):
    """Return rows, counts and whether a single row asks for a rescan.

    ``block_removals`` keeps the previous rows of files that the current pass did
    not see: an incomplete enumeration is not a deletion.
    """
    previous_by_path = {}
    for item in previous_entries:
        previous_by_path.setdefault(item['path'], item)
    rows = [None] * len(entries)
    matched = set()
    pending = []
    for index, entry in enumerate(entries):
        previous = previous_by_path.get(entry['path'])
        if previous is None:
            pending.append(index)
            continue
        matched.add(previous['path'])
        rows[index] = _row(entry, entry_id=previous['id'],
                           change=_change(previous, entry, version),
                           reader_version=version)

    # A move needs one origin and one destination for the same hash and the same
    # extension: two candidates on either side make the pairing a guess, so both
    # sides stay a removal and a creation.
    left = [item for item in previous_entries if item['path'] not in matched]
    new_by_signature = {}
    for index in pending:
        signature = _signature(entries[index])
        if signature is not None:
            new_by_signature.setdefault(signature, []).append(index)
    old_by_signature = {}
    for item in left:
        signature = _signature(item)
        if signature is not None:
            old_by_signature.setdefault(signature, []).append(item)

    moved = set()
    for index in pending:
        entry = entries[index]
        signature = _signature(entry)
        origins = old_by_signature.get(signature, []) if signature is not None else []
        destinations = new_by_signature.get(signature, [])
        if signature is not None and len(origins) == 1 and len(destinations) == 1:
            origin = origins[0]
            moved.add(origin['path'])
            rows[index] = _row(entry, entry_id=origin['id'], change='moved',
                               previous_path=origin['path'], reader_version=version)
        else:
            rows[index] = _row(entry, entry_id=str(uuid.uuid4()), change='new',
                               reader_version=version)

    for item in previous_entries:
        if item['path'] in matched or item['path'] in moved:
            continue
        if block_removals:
            rows.append(_row(item, entry_id=item['id'], change=item['change'],
                             previous_path=item['previous_path'],
                             reader_version=item['reader_version']))
            continue
        rows.append(_row(item, entry_id=item['id'], change='removed',
                         reader_version=item['reader_version']))

    for row in rows:
        row['needs_rescan'] = _needs_rescan_row(row)
    rows.sort(key=lambda row: row['path'])
    return rows, _counts(rows), any(row['needs_rescan'] for row in rows)


def update_references(store: Path, root: Path, entries: list[dict], version: int, *,
                      complete: bool = True):
    """Record the durable references of one complete reading of ``root``.

    ``entries`` are the corpus rows of this pass (their ``text`` and ``pages``
    are dropped), ``version`` is the reader version that produced them. The
    comparison is made against the previous state of the *same* root; a state
    recorded for another root is never reused, since a case's cache describes a
    single folder.

    Nothing is written unless the reading is complete: an interrupted or partial
    inventory returns ``written`` false and leaves the last known state intact.
    A suspiciously empty inventory (no entry while a state exists) is treated the
    same way, so a failed enumeration cannot erase real files.
    """
    if not isinstance(version, int) or isinstance(version, bool) or version < 0:
        raise ValueError('Version de lecteur invalide')
    directory = Path(store)
    root_path = Path(root)
    key = _root_key(root_path)
    current = []
    seen = set()
    for item in entries or ():
        row = _normalize_entry(item)
        if _folder_outside_marker(row):
            continue
        if row['path'] in seen:
            raise ValueError(f'Chemin dupliqué dans les entrées : {row["path"]!r}')
        seen.add(row['path'])
        current.append(row)

    # An error entry without a hash is a failed enumeration of a folder, not the
    # disappearance of everything it contained: no removal may be published.
    blocked = any(item['kind'] == 'error' and not item['sha256'] for item in current)

    previous = _load(directory)
    same_root = previous is not None and previous['root']['key'] == key
    previous_entries = previous['entries'] if same_root else []
    previous_root_id = previous['root']['id'] if same_root else ''

    if not complete:
        return {'written': False, 'needs_rescan': True, 'root_id': previous_root_id,
                'removals_blocked': blocked, 'counts': _counts([]), 'entries': 0}
    if not current and previous_entries:
        return {'written': False, 'needs_rescan': True, 'root_id': previous_root_id,
                'removals_blocked': blocked, 'counts': _counts(previous_entries),
                'entries': len(previous_entries)}

    rows, counts, ask_rescan = _classify(previous_entries, current, version,
                                         block_removals=blocked)
    needs_rescan = ask_rescan or previous is None or not same_root or not previous['complete']
    root_id = previous_root_id or str(uuid.uuid4())
    payload = {
        'format': FORMAT,
        'schema': SCHEMA,
        'root': {'id': root_id, 'key': key, 'path': str(root_path)},
        'reader_version': version,
        'generated_at': _now(),
        'complete': True,
        'needs_rescan': needs_rescan,
        'removals_blocked': blocked,
        'last_manifest': _manifest_summary(directory),
        'counts': counts,
        'entries': rows,
    }
    _write_json(directory / REFERENCES_NAME, payload)
    return {'written': True, 'needs_rescan': needs_rescan, 'root_id': root_id,
            'removals_blocked': blocked, 'counts': counts, 'entries': len(rows)}
