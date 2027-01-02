"""Index one project folder into the Canon Brain, one source per document version.

The folder reading itself belongs to :mod:`project_folder_corpus`, which owns the
resumable extraction cache, and the durable per-file identity belongs to
:mod:`project_folder_references`, which owns ``references.json``. This module is
the only place that turns that reading into canonical Brain rows:

* a ``Source`` per indexable document version, ``resolved`` and attached to the
  selected Brain project, with ``origin_kind`` ``project_folder`` and the ERP
  ownership declared in ``source_metadata``;
* one ``body_text`` artifact whose indexed text starts with the relative path, so
  a citation always shows where the passage came from;
* one evidence projection queued through :mod:`app.services.projections`, then
  processed by EG2 in a single bounded call.

``sync_folder`` is deliberately synchronous: it is meant to run on a worker
thread, outside any event loop, and it drives the asynchronous projection with
``asyncio.run``.

Identity rules:

* the canonical ``Source.sha256`` is a digest of the provenance (owner, ERP
  project, stable file id), the relative path, the digest of the extracted text
  and the real file digest, so two identical files in different folders or
  accounts never collide, a rename never reuses an old identity, while the real
  digest stays in ``source_metadata["sha256"]``;
* the virtual ``original_uri`` never contains an absolute path;
* an unchanged file that is already indexed performs no work at all, and an
  unchanged file whose projection is pending, failed or obsolete is retried
  without rescanning its text;
* a modified, moved or replaced file gets a new ``Source`` version; the previous
  source is marked ``superseded`` with a non-resolved status, its artifacts are
  marked ``superseded`` and its projections are set ``obsolete`` so EG2 forgets
  them. A failed external purge stays ``obsolete`` and is retried on the next
  pass.

Safety rules:

* only sources whose metadata declares this origin, this ERP project and this
  owner are ever read or changed; no other source or account is touched;
* a folder enumeration that failed or was blocked never publishes a removal;
* CAD drawings, empty readings, duplicates and unsupported formats are never
  indexed;
* ``validate`` is called before reading the folder, before any canonical
  mutation and before EG2, and its failure aborts the pass;
* once a complete pass has left no failed projection, the derived packed search
  cache of this project is caught up through ``memory.prepare_search`` when the
  engine offers it, so an older index never waits for the first recall; this
  optional cache is best effort, while a ``validate`` failure still aborts;
* after an entirely successful pass, extraction caches that no longer match any
  file of the complete manifest are pruned, strictly inside the private
  ``documents`` cache, never through a link or junction, and only when their
  payload is valid; the synthesis lock is taken without waiting, so a concurrent
  summary is never disturbed;
* the returned summary only contains counts, never document text or paths.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import stat
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from app.models import MemoryProjection, Source, SourceArtifact
from app.services import projections

from . import project_folder_corpus, project_folder_references

ORIGIN_KIND = 'project_folder'
SOURCE_TYPE = 'document'
ARTIFACT_KIND = 'body_text'
PURPOSE = 'evidence'
INDEXABLE = frozenset({'read', 'partial'})

_DIGEST = re.compile(r'[0-9a-f]{64}\Z')
_CACHE_NAME = re.compile(r'([0-9a-f]{64})(\.[A-Za-z0-9]{1,12})?\.v([0-9]+)\.json\Z')
_PREFIX = re.compile(r'[0-9a-f]{2}\Z')
_REPARSE_ATTRIBUTE = getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400)
_URI_LIMIT = 1024

logger = logging.getLogger(__name__)


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _text_sha(text):
    """Digest of the extracted text, part of the indexed version identity."""
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _derived_sha(owner_id, erp_id, file_id, real_sha, relative_path, text_sha):
    """Canonical digest: unique per provenance, path and extracted-text version."""
    material = '\x00'.join((ORIGIN_KIND, owner_id, erp_id, file_id, real_sha,
                            relative_path, text_sha))
    return hashlib.sha256(material.encode('utf-8')).hexdigest()


def _legacy_sha(owner_id, erp_id, file_id, real_sha):
    """Previous identity, only used to adopt rows indexed before the path joined it."""
    material = '\x00'.join((ORIGIN_KIND, owner_id, erp_id, file_id, real_sha))
    return hashlib.sha256(material.encode('utf-8')).hexdigest()


def _matches(source, item, owner_id, erp_id):
    """Whether an existing source already holds this exact version and path."""
    metadata = source.source_metadata or {}
    if metadata.get('sha256') != item['sha256']:
        return False
    if metadata.get('relative_path') != item['path']:
        return False
    if metadata.get('status') != item['status']:
        return False
    derived = _derived_sha(owner_id, erp_id, item['file_id'], item['sha256'],
                           item['path'], item['text_sha'])
    if source.sha256 == derived:
        return True
    # Rows indexed before the path and text digest entered the identity stay
    # valid in place: they are adopted, never duplicated.
    return (metadata.get('text_sha256') is None
            and source.sha256 == _legacy_sha(owner_id, erp_id, item['file_id'],
                                             item['sha256']))


def _outside(entry):
    """Whether the row is a folder/file left out of the enforced perimeter."""
    return entry.get('kind') == 'outside' or entry.get('status') == 'outside'


def _virtual_uri(erp_id, relative_path):
    uri = f'project-folder://{quote(erp_id, safe="")}/{quote(relative_path, safe="/")}'
    if len(uri) > _URI_LIMIT:
        digest = hashlib.sha256(relative_path.encode('utf-8')).hexdigest()
        uri = f'project-folder://{quote(erp_id, safe="")}/{digest}'
    return uri


def _text(value):
    return value if isinstance(value, str) else ''


def _is_current(source):
    metadata = source.source_metadata if isinstance(source.source_metadata, dict) else {}
    return source.status == 'resolved' and not metadata.get('superseded')


def _error(entry):
    return entry.get('kind') == 'error' or entry.get('status') == 'error'


def _artifact_content(source):
    """Indexed body text of one source version, exactly as EG2 received it."""
    for artifact in source.artifacts:
        if artifact.kind == ARTIFACT_KIND and not (artifact.content_json or {}).get('superseded'):
            return artifact.content_text or ''
    return None


def _unreadable_newer(entry, source):
    """A confirmed new digest seen through an unreadable pass retires the old one.

    Only a valid digest that differs from the last one read proves that the file
    changed: an interrupted inventory or a missing hash keeps the previous
    version as the only trace and never concludes a removal.
    """
    metadata = source.source_metadata if isinstance(source.source_metadata, dict) else {}
    digest = _text(entry.get('sha256'))
    known = _text(metadata.get('sha256'))
    if not _DIGEST.match(digest) or not _DIGEST.match(known):
        return False
    return digest != known


def _eg2_missing(brain_id, source, rows, memory):
    """Whether an all-indexed projection is absent from the live EG2 index."""
    verify = getattr(memory, 'projection_present', None)
    if not callable(verify):
        return False
    content = _artifact_content(source)
    if content is None:
        return False
    return not all(row.external_ref and verify(brain_id, row.external_ref, source.id, content)
                   for row in rows)


def _check_projection(db, brain_id, source, plan, memory):
    """Queue a retry, or a reprojection when the index lost an indexed row."""
    rows = _projection_rows(db, brain_id, source.id)
    if not rows or any(row.status != 'indexed' for row in rows):
        plan['retry'].append(source)
    elif _eg2_missing(brain_id, source, rows, memory):
        plan['reindex'].append(source)


def _indexable(entry):
    if entry.get('kind') != SOURCE_TYPE:
        return False
    if entry.get('status') not in INDEXABLE:
        return False
    if entry.get('duplicate_of'):
        return False
    if not _DIGEST.match(_text(entry.get('sha256'))):
        return False
    text = entry.get('text')
    return isinstance(text, str) and bool(text.strip())


def _manifest_complete(cache):
    try:
        payload = json.loads((cache / project_folder_references.MANIFEST_NAME).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return False
    return isinstance(payload, dict) and payload.get('phase') == 'complete'


def _references(cache):
    payload = project_folder_references._load(cache)
    if payload is None:
        raise RuntimeError('Références de dossier absentes ou invalides')
    return payload


def _desired(entries, references):
    """Return the indexable rows and the skip counts of one reading."""
    by_path = {row['path']: row for row in references['entries']}
    items = []
    skipped = {'cad': 0, 'empty': 0, 'duplicate': 0, 'unsupported': 0, 'error': 0, 'other': 0}
    moved = 0
    for entry in entries:
        if entry.get('kind') == 'error' or entry.get('status') == 'error':
            skipped['error'] += 1
            continue
        if entry.get('kind') == 'cad' or entry.get('status') == 'cad':
            skipped['cad'] += 1
            continue
        if entry.get('status') == 'empty':
            skipped['empty'] += 1
            continue
        if entry.get('duplicate_of'):
            skipped['duplicate'] += 1
            continue
        if _outside(entry):
            skipped['other'] += 1
            continue
        if entry.get('kind') != SOURCE_TYPE:
            skipped['other'] += 1
            continue
        if entry.get('status') not in INDEXABLE or not _DIGEST.match(_text(entry.get('sha256'))):
            skipped['unsupported'] += 1
            continue
        text = entry.get('text')
        if not isinstance(text, str) or not text.strip():
            skipped['empty'] += 1
            continue
        row = by_path.get(entry['path'])
        if row is None:
            raise RuntimeError(f'Référence absente pour {entry["path"]!r}')
        if row.get('change') == 'moved':
            moved += 1
        items.append({'file_id': row['id'], 'path': entry['path'], 'sha256': entry['sha256'],
                      'mtime_ns': entry['mtime_ns'], 'status': entry['status'], 'text': text,
                      'text_sha': _text_sha(text)})
    items.sort(key=lambda item: item['path'])
    return items, skipped, moved


def _managed(db, brain_id, erp_id, owner_id):
    """Group only this origin's sources of this project and owner by file id."""
    found = {}
    rows = db.query(Source).filter(Source.project_id == brain_id).order_by(Source.id).all()
    for source in rows:
        metadata = source.source_metadata if isinstance(source.source_metadata, dict) else {}
        if metadata.get('origin_kind') != ORIGIN_KIND:
            continue
        if metadata.get('erp_project_id') != erp_id:
            continue
        if metadata.get('owner_id') != owner_id:
            continue
        file_id = metadata.get('file_id')
        if not isinstance(file_id, str) or not file_id:
            continue
        found.setdefault(file_id, []).append(source)
    return found


def _projection_rows(db, brain_id, source_id):
    return (db.query(MemoryProjection)
            .filter_by(project_id=brain_id, purpose=PURPOSE, source_id=source_id)
            .order_by(MemoryProjection.id).all())


def _plan(db, brain_id, managed, desired, present, complete, erp_id, owner_id, memory):
    """Decide, without writing, which sources are created, retired or retried."""
    wanted = {item['file_id']: item for item in desired}
    plan = {'retire': [], 'retry': [], 'reindex': [], 'create': [], 'revive': [], 'unchanged': 0,
            'created': 0, 'replaced': 0, 'revived': 0, 'superseded': 0, 'purge_retry': 0}
    retired = set()

    def retire(source):
        if source.id not in retired:
            retired.add(source.id)
            plan['retire'].append(source)

    by_path = {}
    for candidates in managed.values():
        for source in candidates:
            if _is_current(source):
                metadata = source.source_metadata or {}
                by_path.setdefault(metadata.get('relative_path'), []).append(source)

    for file_id in sorted(wanted):
        item = wanted[file_id]
        candidates = managed.get(file_id, [])
        currents = [source for source in candidates if _is_current(source)]
        match = None
        for source in currents:
            if _matches(source, item, owner_id, erp_id):
                match = source
                break
        for source in currents:
            if source is not match:
                retire(source)
        # A cache reset changes the stable file ids: a leftover version of the
        # same path from this exact provenance is still retired, never duplicated.
        seen_ids = {source.id for source in candidates}
        strays = [source for source in by_path.get(item['path'], []) if source.id not in seen_ids]
        for source in strays:
            retire(source)
        if match is None:
            # A file restored with the exact same version, path and extracted
            # text it had before removal reuses its superseded source: the
            # canonical digest identifies that version, so a second row could
            # never be created.
            for source in candidates:
                if _is_current(source) or not _matches(source, item, owner_id, erp_id):
                    continue
                plan['revive'].append((source, item))
                plan['revived'] += 1
                plan['unchanged'] += 1
                _check_projection(db, brain_id, source, plan, memory)
                break
            else:
                plan['create'].append(item)
                if currents or strays:
                    plan['replaced'] += 1
                else:
                    plan['created'] += 1
            continue
        plan['unchanged'] += 1
        _check_projection(db, brain_id, match, plan, memory)

    for file_id in sorted(managed):
        if file_id in wanted:
            continue
        for source in managed[file_id]:
            if _is_current(source):
                metadata = source.source_metadata or {}
                entry = present.get(metadata.get('relative_path'))
                if entry is None:
                    if complete:
                        retire(source)
                    else:
                        _check_projection(db, brain_id, source, plan, memory)
                elif _error(entry):
                    if _unreadable_newer(entry, source):
                        retire(source)
                    else:
                        # Missing hash or unchanged digest: keep the last known
                        # version as the trace, never publish a removal.
                        _check_projection(db, brain_id, source, plan, memory)
                elif not _indexable(entry):
                    retire(source)

    # A version already superseded keeps its own file id: its failed external
    # purge must still be retried on every pass, even while a current version of
    # the same file exists.
    revived = {source.id for source, _item in plan['revive']}
    for candidates in managed.values():
        for source in candidates:
            if source.id in retired or source.id in revived or _is_current(source):
                continue
            if any(row.status != 'forgotten' for row in _projection_rows(db, brain_id, source.id)):
                retire(source)

    for source in plan['retire']:
        if _is_current(source):
            plan['superseded'] += 1
        else:
            plan['purge_retry'] += 1
    return plan


def _supersede(source, now):
    """Remove one source version from the canonical recall, in place."""
    metadata = dict(source.source_metadata or {})
    metadata['superseded'] = True
    metadata['superseded_at'] = now
    source.source_metadata = metadata
    source.status = 'discarded'
    for artifact in source.artifacts:
        details = dict(artifact.content_json or {})
        details['superseded'] = True
        artifact.content_json = details


def _revive(source, item, now, erp_id, owner_id):
    """Restore a superseded version, realigning every pointer on the current path."""
    metadata = dict(source.source_metadata or {})
    metadata.pop('superseded', None)
    metadata.pop('superseded_at', None)
    metadata['restored_at'] = now
    metadata['relative_path'] = item['path']
    metadata['filename'] = item['path'].rsplit('/', 1)[-1]
    metadata['subject'] = item['path']
    metadata['mtime_ns'] = item['mtime_ns']
    metadata['sha256'] = item['sha256']
    metadata['text_sha256'] = item['text_sha']
    metadata['status'] = item['status']
    source.source_metadata = metadata
    source.status = 'resolved'
    source.original_uri = _virtual_uri(erp_id, item['path'])
    # A row indexed before the path and text digest entered the identity is
    # upgraded in place instead of being duplicated.
    source.sha256 = _derived_sha(owner_id, erp_id, item['file_id'], item['sha256'],
                                item['path'], item['text_sha'])
    for artifact in source.artifacts:
        details = dict(artifact.content_json or {})
        details.pop('superseded', None)
        if artifact.kind == ARTIFACT_KIND:
            details.update({'relative_path': item['path'], 'sha256': item['sha256'],
                            'text_sha256': item['text_sha'], 'status': item['status'],
                            'mtime_ns': item['mtime_ns']})
            artifact.content_text = f"{item['path']}\n\n{item['text']}"
        artifact.content_json = details


def _create(db, brain_id, erp_id, owner_id, item, now):
    """Create one canonical source version and queue its evidence projection."""
    metadata = {
        'origin_kind': ORIGIN_KIND,
        'erp_project_id': erp_id,
        'brain_project_id': brain_id,
        'owner_id': owner_id,
        'relative_path': item['path'],
        'file_id': item['file_id'],
        'filename': item['path'].rsplit('/', 1)[-1],
        'subject': item['path'],
        'mtime_ns': item['mtime_ns'],
        'sha256': item['sha256'],
        'text_sha256': item['text_sha'],
        'status': item['status'],
        'indexed_at': now,
    }
    source = Source(project_id=brain_id, source_type=SOURCE_TYPE, status='resolved',
                    original_uri=_virtual_uri(erp_id, item['path']),
                    sha256=_derived_sha(owner_id, erp_id, item['file_id'], item['sha256'],
                                        item['path'], item['text_sha']),
                    source_metadata=metadata)
    db.add(source)
    db.flush()
    details = {
        'origin_kind': ORIGIN_KIND,
        'erp_project_id': erp_id,
        'brain_project_id': brain_id,
        'owner_id': owner_id,
        'relative_path': item['path'],
        'file_id': item['file_id'],
        'mtime_ns': item['mtime_ns'],
        'sha256': item['sha256'],
        'text_sha256': item['text_sha'],
        'status': item['status'],
    }
    db.add(SourceArtifact(source_id=source.id, kind=ARTIFACT_KIND,
                          content_text=f"{item['path']}\n\n{item['text']}",
                          content_json=details))
    db.flush()
    projection = projections.enqueue(db, brain_id, PURPOSE, source_id=source.id)
    return source, projection.id


def _apply(db, brain_id, plan, erp_id, owner_id):
    """Apply the plan and return the projection ids that EG2 must process."""
    now = _now()
    ids = []
    for source in plan['retire']:
        _supersede(source, now)
        for row in _projection_rows(db, brain_id, source.id):
            if row.status == 'forgotten':
                continue
            row.status = 'obsolete'
            ids.append(row.id)
    for source, item in plan['revive']:
        _revive(source, item, now, erp_id, owner_id)
    # An indexed row absent from the live index is requeued as pending: EG2
    # reprojects it from the stored artifact, without rescanning the document.
    for source in plan['reindex']:
        for row in _projection_rows(db, brain_id, source.id):
            row.status = 'pending'
            row.last_error = 'Projection EG2 absente de l’index : reprojection'
            ids.append(row.id)
    for source in plan['retry']:
        projection = projections.enqueue(db, brain_id, PURPOSE, source_id=source.id)
        if projection is not None and projection.id:
            ids.append(projection.id)
    for item in plan['create']:
        _source, projection_id = _create(db, brain_id, erp_id, owner_id, item, now)
        ids.append(projection_id)
    unique = list(dict.fromkeys(ids))
    return unique


def _empty_projection_counts():
    return {'indexed': 0, 'failed': 0, 'forgotten': 0}


def _migrate_search(memory, brain_id, summary, validate):
    """Catch this project's packed search cache up, best effort.

    An index built before packed vectors existed keeps its JSON column readable
    but slower; catching it up here, at the end of a clean complete pass, keeps
    that migration off the first user query. The cache is derived and optional:
    only the one project of this pass is touched, and a failure is logged without
    any document text so the recall path keeps its own fallback.
    """
    migrate = getattr(memory, 'prepare_search', None)
    if not callable(migrate):
        return
    if not summary['complete'] or summary['projections'].get('failed'):
        return
    validate()
    try:
        migrate(brain_id)
    except Exception as error:  # optional cache: recall still catches up on read
        logger.warning('Migration de recherche EG2 différée (%s)', type(error).__name__)


def _linked(path):
    """Whether an entry is a symbolic link or a junction, never followed."""
    info = path.lstat()
    return (stat.S_ISLNK(info.st_mode)
            or bool(getattr(info, 'st_file_attributes', 0) & _REPARSE_ATTRIBUTE))


def _cache_suffix(path):
    """Normalize a document suffix exactly as :func:`corpus._cache_path` does."""
    suffix = project_folder_references._suffix(path)
    return suffix if suffix and project_folder_corpus._SUFFIX.match(suffix) else ''


def _manifest_cache_keys(cache):
    """Return the (sha256, suffix) keys of the complete manifest, or ``None``.

    Only a manifest written at the end of a full reading describes the whole
    folder; anything unreadable or malformed makes the caller abstain instead of
    guessing which cache files became useless.
    """
    try:
        payload = json.loads((cache / project_folder_references.MANIFEST_NAME)
                             .read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if not isinstance(payload, dict) or payload.get('phase') != 'complete':
        return None
    entries = payload.get('entries')
    if not isinstance(entries, list):
        return None
    keys = set()
    for entry in entries:
        if not isinstance(entry, dict):
            return None
        path = entry.get('path')
        if not isinstance(path, str):
            return None
        digest = _text(entry.get('sha256')).lower()
        if not _DIGEST.match(digest):
            # A row without a usable digest never produced an extraction cache.
            continue
        keys.add((digest, _cache_suffix(path)))
    return keys


def _valid_cache_payload(path, digest, suffix):
    """Whether one cache file is a readable, current payload for its own name."""
    try:
        payload = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return False
    if not isinstance(payload, dict):
        return False
    if payload.get('version') != project_folder_corpus.CACHE_VERSION:
        return False
    if _text(payload.get('sha256')).lower() != digest:
        return False
    stored = payload.get('suffix')
    stored = stored.lower() if isinstance(stored, str) else ''
    if stored != suffix:
        return False
    if payload.get('status') not in project_folder_corpus.CACHEABLE_STATUSES:
        return False
    return isinstance(payload.get('text'), str)


def _stale_cache_files(documents, keys):
    """List removable extraction caches, or ``None`` when abstaining.

    Only the exact ``documents/<sha[:2]>/<sha256><suffix>.v<version>.json`` layout
    is inspected: unknown files, foreign folders and other versions are kept. A
    link, junction or unreadable entry anywhere in that private tree makes the
    whole cleanup abstain, so nothing outside it can ever be deleted.
    """
    try:
        if _linked(documents):
            return None
        if not documents.is_dir():
            return []
        folders = list(documents.iterdir())
    except FileNotFoundError:
        return []
    except OSError:
        return None
    stale = []
    for folder in folders:
        try:
            if _linked(folder):
                return None
            if not folder.is_dir():
                continue
            items = list(folder.iterdir())
        except FileNotFoundError:
            continue
        except OSError:
            return None
        if not _PREFIX.match(folder.name):
            continue
        for item in items:
            try:
                if _linked(item):
                    return None
                if not item.is_file():
                    continue
            except FileNotFoundError:
                continue
            except OSError:
                return None
            match = _CACHE_NAME.match(item.name)
            if match is None or int(match.group(3)) != project_folder_corpus.CACHE_VERSION:
                continue
            digest, suffix = match.group(1), (match.group(2) or '').lower()
            if digest[:2] != folder.name or (digest, suffix) in keys:
                continue
            if not _valid_cache_payload(item, digest, suffix):
                return None
            stale.append(item)
    return stale


def _prune_extraction_caches(cache, summary, erp_id, validate):
    """Delete extraction caches no longer referenced by the complete manifest.

    Runs only after an entirely clean pass. The synthesis lock is taken without
    waiting and released immediately: a concurrent summary keeps its snapshot,
    and the next pass will retry. Rights are revalidated right before deleting,
    and the manifest is reread under the lock so a cache referenced meanwhile is
    never removed. Returns the number of deleted files, or ``None`` when the
    cleanup abstained.
    """
    if not summary.get('complete') or summary.get('removals_blocked'):
        return None
    if summary.get('skipped_error'):
        return None
    if summary.get('projections', {}).get('failed'):
        return None
    store = Path(cache)
    documents = store / 'documents'
    keys = _manifest_cache_keys(store)
    if keys is None:
        return None
    stale = _stale_cache_files(documents, keys)
    if stale is None:
        return None
    if not stale:
        return 0
    validate()
    # Lock order: the caller already holds the affair lock, this pass only adds
    # the synthesis lock at the very end, after every database write. The
    # summary thread takes that second lock alone, so no cycle can block.
    from . import project_folder_schedule as schedule
    try:
        with schedule._named_lock('synthese-' + erp_id):
            keys = _manifest_cache_keys(store)
            if keys is None:
                return None
            stale = _stale_cache_files(documents, keys)
            if stale is None:
                return None
            removed = 0
            for path in stale:
                try:
                    path.unlink()
                    removed += 1
                except FileNotFoundError:
                    continue
                except OSError as error:
                    # Never mask a rights error: it is reported, without ever
                    # touching a source document.
                    logger.warning('Cache d’extraction non supprimé (%s)',
                                   type(error).__name__)
            return removed
    except (schedule.LockBusy, schedule.Skip):
        return None
    except OSError as error:
        logger.warning('Nettoyage des caches d’extraction différé (%s)',
                       type(error).__name__)
        return None


def _prune_embeddings(memory):
    """Drop stale embedding cache once, best effort, when passages were removed."""
    prune = getattr(memory, 'prune_embedding_cache', None)
    if not callable(prune):
        return
    try:
        prune()
    except Exception as error:  # derived cache: the next pass retries
        logger.warning('Purge du cache d’embeddings différée (%s)', type(error).__name__)



def sync_folder(*, erp_id: str, brain_id: str, owner_id: str, root: Path, cache: Path,
                brain_factory, memory, validate):
    """Synchronize one folder into the Canon Brain; synchronous, worker-thread only.

    The reading is delegated to :func:`project_folder_corpus.read_folder` and the
    per-file identity to ``references.json``. ``validate`` is called before the
    reading, before the canonical mutation and before EG2; it must raise when the
    caller lost access. The returned dict only contains counts.
    """
    for name, value in (('erp_id', erp_id), ('brain_id', brain_id), ('owner_id', owner_id)):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f'Identifiant invalide : {name}')
    if not callable(validate):
        raise TypeError('validate doit être appelable')
    if not callable(brain_factory):
        raise TypeError('brain_factory doit être appelable')
    if memory is None:
        raise TypeError('memory est requis pour la projection EG2')
    root_path = Path(root)

    validate()
    entries = list(project_folder_corpus.read_folder(root_path, Path(cache)))
    store = Path(cache).resolve()
    references = _references(store)
    blocked = bool(references.get('removals_blocked'))
    complete = bool(references.get('complete')) and not blocked and _manifest_complete(store)

    desired, skipped, moved = _desired(entries, references)
    present = {entry['path']: entry for entry in entries}

    summary = {
        'erp_project_id': erp_id,
        'brain_project_id': brain_id,
        'owner_id': owner_id,
        'files': sum(1 for entry in entries if not _outside(entry)),
        'complete': complete,
        'removals_blocked': blocked,
        'indexed_created': 0,
        'indexed_replaced': 0,
        'indexed_revived': 0,
        'indexed_unchanged': 0,
        'indexed_retried': 0,
        'superseded': 0,
        'purge_retried': 0,
        'moved': moved,
        'skipped_cad': skipped['cad'],
        'skipped_empty': skipped['empty'],
        'skipped_duplicate': skipped['duplicate'],
        'skipped_unsupported': skipped['unsupported'],
        'skipped_error': skipped['error'],
        'skipped_other': skipped['other'],
        'projections': _empty_projection_counts(),
    }

    with brain_factory() as db:
        managed = _managed(db, brain_id, erp_id, owner_id)
        plan = _plan(db, brain_id, managed, desired, present, complete, erp_id, owner_id,
                     memory)

        validate()
        projection_ids = _apply(db, brain_id, plan, erp_id, owner_id)
        db.commit()

        summary['indexed_created'] = plan['created']
        summary['indexed_replaced'] = plan['replaced']
        summary['indexed_revived'] = plan['revived']
        summary['indexed_unchanged'] = plan['unchanged']
        summary['indexed_retried'] = len(plan['retry']) + len(plan['reindex'])
        summary['superseded'] = plan['superseded']
        summary['purge_retried'] = plan['purge_retry']

        if projection_ids:
            validate()
            summary['projections'] = asyncio.run(projections.process(
                db, memory, project_id=brain_id, projection_ids=projection_ids,
                limit=len(projection_ids)))
            db.commit()

    _migrate_search(memory, brain_id, summary, validate)
    if _prune_extraction_caches(store, summary, erp_id, validate) is not None:
        if summary['projections'].get('forgotten'):
            # Passages were forgotten: the derived embedding cache is refreshed
            # once for the whole project, never file by file.
            _prune_embeddings(memory)
    return summary
