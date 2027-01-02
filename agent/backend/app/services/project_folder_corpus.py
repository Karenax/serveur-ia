"""Read a project folder into deterministic provenance rows with a resumable cache.

The module composes two sibling services that are built independently:
``project_folder_inventory`` enumerates the folder and ``project_folder_reader``
extracts one document. This module owns ordering, the private recovery cache and
the inventory/reading evidence files.

Extraction needs no process of its own: ``project_folder_reader.extract_file``
already hands the file to the confined document sandbox, which runs the parser in
a bounded subprocess with its own timeout.

Every document is submitted to the pool before the first result is consumed, so
a slow file at the head of the reading order cannot leave the other workers
idle: only the emission is ordered, by waiting on each future in path order.

Nothing is ever written inside the folder being read: the cache lives outside
``root`` and every write goes through an atomic replacement, retried briefly when
Windows refuses the replacement because another reader still holds the file.

On Windows the resolved folder is handed to the inventory and to the path guard
in extended-length form (``\\\\?\\C:\\...`` or ``\\\\?\\UNC\\server\\share``), so
files beyond ``MAX_PATH`` stay reachable. The rewrite is a prefix substitution
on an absolute path: it never resolves, joins or derives components, and an
argument already extended is kept untouched.
"""
from __future__ import annotations

import hashlib
import json
import ntpath
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from importlib import import_module
from pathlib import Path
import re
import stat
import time
import uuid

CACHE_VERSION = 3  # V3 completes empty PDF pages with local OCR before caching.
DEFAULT_WORKERS = 6
PROGRESS_EVERY = 1
REPLACE_ATTEMPTS = 6
REPLACE_BACKOFF_SECONDS = 0.02

KINDS = frozenset({'document', 'cad', 'media', 'archive', 'temporary',
                   'unsupported', 'error', 'duplicate', 'outside'})
READER_STATUSES = frozenset({'read', 'partial', 'empty', 'unsupported', 'error', 'cad'})
# Classified documents (a CAD drawing, an unsupported format) are cached like an
# extraction: their verdict only depends on the content fingerprint and the
# suffix, so an unchanged file must not be rescanned by every pass.
CACHEABLE_STATUSES = frozenset({'read', 'partial', 'empty', 'cad', 'unsupported'})
# A classification never carries content: the text is forced empty, in the
# emitted row and in the cache, whatever the reader returned.
TEXTLESS_STATUSES = frozenset({'cad', 'unsupported'})

FIELDS = ('path', 'size', 'kind', 'sha256', 'duplicate_of', 'reason', 'mtime_ns')
_DIGEST = re.compile(r'[0-9a-f]{64}\Z')
_DRIVE = re.compile(r'[A-Za-z]:')
_SUFFIX = re.compile(r'\.[A-Za-z0-9]{1,12}\Z')
_HASH_CHUNK = 1024 * 1024
_EXTENDED = '\\\\?\\'
_EXTENDED_UNC = '\\\\?\\UNC\\'
_DEVICE = '\\\\.\\'
_REPARSE_ATTRIBUTE = getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400)


def _dependencies():
    """Return the live inventory and reader modules of this package."""
    package = __package__ or 'backend.app.services'
    return (import_module(f'{package}.project_folder_inventory'),
            import_module(f'{package}.project_folder_reader'))


def _integer_setting(name, default):
    raw = os.environ.get(name, '').strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value > 0 else default


def _workers():
    """Parallel readers; the operator may raise it, it is never silently capped."""
    return max(1, _integer_setting('KIARA_PROJECT_FOLDER_WORKERS', DEFAULT_WORKERS))


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _windows():
    """Whether the Win32 extended-length path form applies here."""
    return os.name == 'nt'


def _comparable(path):
    """Return the lexical form used for containment checks.

    Extended (``\\\\?\\``) and device (``\\\\.\\``) prefixes are removed and
    separators unified, so a normal and an extended spelling of the same folder
    compare equal. Only the text of the given path is used: nothing is
    resolved, joined or derived.
    """
    text = os.fspath(path).replace('\\', '/')
    lowered = text.lower()
    if lowered.startswith('//?/unc/'):
        text = '//' + text[len('//?/UNC/'):]
    elif text.startswith('//?/'):
        text = text[len('//?/'):]
    elif text.startswith('//./'):
        text = text[len('//./'):]
    text = re.sub(r'/+', '/', text)
    text = text.rstrip('/') or text
    return text.lower() if _windows() else text


def _within(child, parent):
    """True when ``child`` is ``parent`` or below it, extended forms tolerated."""
    child_text = _comparable(child)
    parent_text = _comparable(parent)
    if child_text == parent_text:
        return True
    if not parent_text.endswith('/'):
        parent_text += '/'
    return child_text.startswith(parent_text)


def _extended(path):
    """Return ``path`` in Win32 extended-length form, ready for long paths.

    The conversion is a prefix rewrite of an absolute path, never a per-component
    resolution: junctions and symbolic links are left for the guards to refuse.
    An argument already extended (or already a device path) is returned as is, so
    the call is idempotent.
    """
    if not _windows():
        return Path(path)
    text = os.fspath(path)
    if text[:4].upper() == _EXTENDED or text[:4] == _DEVICE:
        return Path(text)
    text = ntpath.abspath(text)
    if text.startswith('\\\\'):
        return Path(_EXTENDED_UNC + text[2:])
    return Path(_EXTENDED + text)


def _refuse_linked_root(path):
    """Refuse a symbolic link or a junction as the folder to read."""
    try:
        info = path.lstat()
    except OSError:
        return  # An absent folder is reported by the caller as such.
    if stat.S_ISLNK(info.st_mode) or (
            getattr(info, 'st_file_attributes', 0) & _REPARSE_ATTRIBUTE):
        raise ValueError(f'Dossier lu refusé : lien ou point d’analyse ({path})')


def _is_directory(base, extended):
    """A folder exists if either its plain or its extended spelling reaches it."""
    for candidate in (base, extended):
        try:
            if candidate.is_dir():
                return True
        except OSError:
            continue
    return False


def _as_int(value):
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _normalize_row(raw):
    """Validate one inventory entry; contract violations are explicit errors."""
    if not isinstance(raw, dict):
        raise ValueError('Entrée d’inventaire invalide : objet attendu')
    path = raw.get('path')
    if not isinstance(path, str) or not path.strip():
        raise ValueError('Entrée d’inventaire invalide : chemin absent')
    if path != path.strip() or '\\' in path or '\x00' in path:
        raise ValueError(f'Entrée d’inventaire invalide : chemin non POSIX {path!r}')
    parts = path.split('/')
    if (path.startswith('/') or _DRIVE.match(path) or path.endswith('/')
            or any(part in ('', '.', '..') for part in parts)):
        raise ValueError(f'Entrée d’inventaire invalide : chemin non relatif {path!r}')
    kind = raw.get('kind')
    if kind not in KINDS:
        raise ValueError(f'Entrée d’inventaire invalide : type inconnu {kind!r} ({path!r})')
    sha256 = raw.get('sha256')
    sha256 = '' if sha256 is None else str(sha256).strip().lower()
    duplicate_of = raw.get('duplicate_of')
    duplicate_of = '' if duplicate_of is None else str(duplicate_of)
    reason = raw.get('reason')
    return {
        'path': path,
        'size': _as_int(raw.get('size')),
        'kind': kind,
        'sha256': sha256,
        'duplicate_of': duplicate_of,
        'reason': '' if reason is None else str(reason),
        'mtime_ns': _as_int(raw.get('mtime_ns')),
    }


def _entry(row, *, status, text='', pages=0, reason=None):
    entry = {field: row[field] for field in FIELDS}
    entry['reason'] = row['reason'] if reason is None else reason
    entry['status'] = status
    entry['text'] = text
    entry['pages'] = pages
    return entry


def _without_text(entry):
    return {key: value for key, value in entry.items() if key != 'text'}


def _is_sharing_violation(exc):
    """Windows reports a file still open elsewhere as WinError 5 or 32.

    ``winerror`` is authoritative when present: Windows rebuilds a plain
    ``OSError(28, ..., 28)`` as a ``PermissionError``, so the exception class
    alone would wrongly retry an out-of-space failure.
    """
    winerror = getattr(exc, 'winerror', None)
    if winerror is not None:
        return winerror in (5, 32)
    return getattr(exc, 'errno', None) in (13, 32)


def _replace(temporary, path):
    """Atomically move ``temporary`` over ``path``, retrying sharing violations.

    A concurrent reader of ``progress.json`` may still hold the target for a few
    milliseconds; the replacement is retried with a short exponential backoff
    instead of failing the whole reading.
    """
    for attempt in range(1, REPLACE_ATTEMPTS + 1):
        try:
            os.replace(temporary, path)
            return
        except OSError as exc:
            if attempt == REPLACE_ATTEMPTS or not _is_sharing_violation(exc):
                raise
            time.sleep(REPLACE_BACKOFF_SECONDS * (2 ** (attempt - 1)))


def _write_json(path, payload):
    """Replace ``path`` atomically with ``payload`` (never inside the read folder).

    The temporary file is named after its own UUID only, in the same directory:
    the documents and page caches live under deep folders, and reusing the final
    name here pushed the temporary path past the Windows ``MAX_PATH`` limit while
    the final path itself stayed reachable.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f'.{uuid.uuid4().hex}.tmp')
    try:
        with temporary.open('w', encoding='utf-8', newline='\n') as handle:
            json.dump(payload, handle, ensure_ascii=False, sort_keys=False)
            handle.flush()
            os.fsync(handle.fileno())
        _replace(temporary, path)
    except BaseException:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise


def _cache_path(store, sha256, suffix):
    suffix = suffix.lower() if suffix and _SUFFIX.match(suffix) else ''
    return store / 'documents' / sha256[:2] / f'{sha256}{suffix}.v{CACHE_VERSION}.json'


def _cache_payload(sha256, suffix, result):
    return {
        'version': CACHE_VERSION,
        'sha256': sha256,
        'suffix': suffix,
        'status': result['status'],
        'text': '' if result['status'] in TEXTLESS_STATUSES else result['text'],
        'reason': result['reason'],
        'pages': result['pages'],
        'stored_at': _now(),
    }


def _load_cached(path, sha256):
    """Return a previously successful extraction or classification for this fingerprint."""
    try:
        payload = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if not isinstance(payload, dict) or payload.get('version') != CACHE_VERSION:
        return None
    if str(payload.get('sha256', '')).lower() != sha256:
        return None
    status = payload.get('status')
    if status not in CACHEABLE_STATUSES:
        return None
    text = payload.get('text')
    if not isinstance(text, str):
        return None
    reason = payload.get('reason')
    if status in TEXTLESS_STATUSES:
        text = ''
    return {'status': status, 'text': text, 'pages': _as_int(payload.get('pages')),
            'reason': '' if reason is None else str(reason)}


def _sanitize_result(result):
    """Normalize a reader result and refuse unknown statuses explicitly."""
    if not isinstance(result, dict):
        raise ValueError('Réponse du lecteur invalide : objet attendu')
    status = result.get('status')
    reason = result.get('reason')
    reason = '' if reason is None else str(reason)
    text = result.get('text')
    if text is None:
        text = ''
    if not isinstance(text, str):
        raise ValueError('Réponse du lecteur invalide : texte attendu')
    pages = max(0, _as_int(result.get('pages')))
    if status not in READER_STATUSES:
        return {'status': 'error', 'text': '', 'pages': 0,
                'reason': f'Statut de lecture inconnu : {status!r}'}
    if status == 'error':
        # A failed reading carries no content: never surface or cache any text.
        return {'status': 'error', 'text': '', 'pages': 0,
                'reason': reason or 'Lecture en erreur sans motif'}
    if status in TEXTLESS_STATUSES:
        # A classification is a verdict on the file, not its content.
        return {'status': status, 'text': '', 'pages': pages, 'reason': reason}
    return {'status': status, 'text': text, 'pages': pages, 'reason': reason}


def _sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        while True:
            chunk = handle.read(_HASH_CHUNK)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _validate_target(root, row):
    """Revalidate the relative path through the inventory guard before use.

    ``root`` is the extended-length folder, so the guard enumerates the real
    components; the containment check tolerates a resolved path that comes back
    in the plain spelling.
    """
    inventory_module, _reader = _dependencies()
    try:
        candidate = Path(inventory_module.safe_file(root, row['path']))
    except Exception as exc:
        raise RuntimeError(f'Fichier refusé par l’inventaire : {exc}') from exc
    resolved = candidate.resolve(strict=True)
    if not _within(resolved, root):
        raise RuntimeError('Fichier hors du dossier lu')
    if not resolved.is_file():
        raise RuntimeError('Fichier absent ou illisible')
    return resolved


def _extract(path):
    """Extract one document through the reader's own confined sandbox.

    ``extract_file`` already runs the parser in a bounded subprocess, so no
    second process is spawned here.
    """
    _inventory, reader = _dependencies()
    return reader.extract_file(Path(path))


def _ocr_module():
    """Return the sibling OCR completion module (deferred import)."""
    return import_module(f'{__package__ or "backend.app.services"}.project_folder_ocr')


def _references_module():
    """Return the sibling durable references module (deferred import)."""
    return import_module(f'{__package__ or "backend.app.services"}.project_folder_references')


def _read_document(row, root, store):
    """Return the merged entry for one document, using or filling the cache."""
    sha256 = row['sha256']
    if not _DIGEST.match(sha256):
        return _entry(row, status='error', pages=0,
                      reason='Empreinte absente ou invalide ; lecture non tentée')
    suffix = Path(row['path']).suffix
    cached = _load_cached(_cache_path(store, sha256, suffix), sha256)
    if cached is not None:
        return _entry(row, status=cached['status'], text=cached['text'],
                      pages=cached['pages'], reason=cached['reason'])
    path = _validate_target(root, row)
    before = path.stat()
    if row['size'] and before.st_size != row['size']:
        return _entry(row, status='error', pages=0,
                      reason='Taille différente de l’inventaire ; fichier peut-être modifié')
    if _sha256(path) != sha256:
        return _entry(row, status='error', pages=0,
                      reason='Empreinte différente de l’inventaire ; fichier peut-être modifié')
    result = _sanitize_result(_extract(path))
    after = path.stat()
    if (after.st_size, after.st_mtime_ns) != (before.st_size, before.st_mtime_ns):
        return _entry(row, status='error', pages=0,
                      reason='Fichier modifié pendant l’extraction ; résultat écarté')
    ocr_unavailable = False
    if result['status'] in ('empty', 'partial'):
        completed = _ocr_module().complete(path, result, sha256, root=root)
        ocr_unavailable = bool(completed.get('ocr_unavailable'))
        result = _sanitize_result(completed)
        final = path.stat()
        if (final.st_size, final.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            return _entry(row, status='error', pages=0,
                          reason='Fichier modifié pendant l’OCR ; résultat écarté')
    if result['status'] in CACHEABLE_STATUSES and not ocr_unavailable:
        _write_json(_cache_path(store, sha256, suffix),
                    _cache_payload(sha256, suffix, result))
    return _entry(row, status=result['status'], text=result['text'],
                  pages=result['pages'], reason=result['reason'])


def _document_entry(row, root, store):
    try:
        return _read_document(row, root, store)
    except Exception as exc:
        return _entry(row, status='error', pages=0, reason=f'{type(exc).__name__}: {exc}')


def _counts(entries):
    counts = {}
    for entry in entries:
        counts[entry['status']] = counts.get(entry['status'], 0) + 1
    return counts


def _write_manifest(store, root, total, entries, phase):
    _write_json(store / 'manifest.json', {
        'version': CACHE_VERSION,
        'root': str(root),
        'phase': phase,
        'generated_at': _now(),
        'total': total,
        'counts': _counts(entries),
        'entries': [_without_text(entry) for entry in entries],
    })


def _write_progress(store, root, phase, done, total, counts):
    _write_json(store / 'progress.json', {
        'version': CACHE_VERSION,
        'root': str(root),
        'phase': phase,
        'done': done,
        'total': total,
        'counts': counts,
        'updated_at': _now(),
    })


def read_folder(root: Path, cache: Path, *, progress=None):
    """Yield one row per file of ``root``, deterministic, cache-resumable.

    ``progress`` is called as ``progress(index, total, row)`` for every emitted
    row, with ``row`` stripped of its text. Nothing is written inside ``root``.
    """
    if progress is not None and not callable(progress):
        raise TypeError('progress doit être appelable ou None')
    raw = Path(root)
    _refuse_linked_root(raw)
    base = raw.resolve()
    scan = _extended(base)
    if not _is_directory(base, scan):
        raise ValueError(f'Dossier introuvable : {root}')
    store = Path(cache).resolve()
    if _within(store, base):
        raise ValueError('Le cache ne peut pas être écrit dans le dossier lu')
    store.mkdir(parents=True, exist_ok=True)

    inventory_module, _reader = _dependencies()
    rows = [_normalize_row(item) for item in inventory_module.inventory(scan)]
    rows.sort(key=lambda item: item['path'])
    seen = set()
    for row in rows:
        if row['path'] in seen:
            raise ValueError(f'Chemin dupliqué dans l’inventaire : {row["path"]!r}')
        seen.add(row['path'])

    total = len(rows)
    inventory_entries = [_entry(row, status=row['kind'], pages=0) for row in rows]
    _write_manifest(store, base, total, inventory_entries, 'inventory')
    counts = {}
    _write_progress(store, base, 'reading', 0, total, counts)

    workers = _workers()
    emitted = []
    pending = {}
    executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix='project-folder')
    try:
        # Submit every document first: the pool is fed by the queue, not by the
        # reading order, so a slow head file cannot starve the other workers
        # while cheaper later files wait for a free slot. Only the emission is
        # ordered, by consuming the futures in path order.
        for index, row in enumerate(rows):
            if row['kind'] == 'document':
                pending[index] = executor.submit(_document_entry, row, scan, store)
        for index, row in enumerate(rows):
            future = pending.pop(index, None)
            if future is not None:
                entry = future.result()
            else:
                entry = _entry(row, status=row['kind'], pages=0)
            emitted.append(entry)
            counts[entry['status']] = counts.get(entry['status'], 0) + 1
            if progress is not None:
                progress(index + 1, total, _without_text(entry))
            if (index + 1) % PROGRESS_EVERY == 0:
                _write_progress(store, base, 'reading', index + 1, total, counts)
            yield entry
    finally:
        for future in pending.values():
            future.cancel()

        executor.shutdown(wait=True, cancel_futures=True)
        complete = len(emitted) == total
        _write_manifest(store, base, total, emitted, 'complete' if complete else 'partial')
        if complete:
            _write_progress(store, base, 'done', total, total, _counts(emitted))
            # The durable references are written once, at the very end of a
            # complete reading: a partial pass leaves the previous state intact.
            _references_module().update_references(store, base, emitted, CACHE_VERSION)
        else:
            _write_progress(store, base, 'partial', len(emitted), total, _counts(emitted))
