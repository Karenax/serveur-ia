"""Streaming, authenticated archives for Kiara private data (``FREDBACKUP3``).

The legacy envelopes (``FREDBACKUP2`` and ``QWENBACKUP1``) hold one encrypted
JSON document, so a multi-gigabyte snapshot would have to be materialised in
memory. This module keeps the same passphrase contract (``backup_crypto.cipher``)
but writes a bounded stream:

* header ``b"FREDBACKUP3"``, a random 16-byte salt, a random 16-byte archive
  identity and the encrypted manifest;
* one independently encrypted manifest that lists every entry name, kind, byte
  size and SHA-256, plus the global counts;
* one self-contained record per entry chunk, with at most ``MAX_FRAME`` bytes of
  plaintext per record. Each record is encrypted with its own Fernet token
  derived from the archive salt, and its plaintext begins with the archive
  identity, the entry index and the record index, so a record cannot be moved,
  duplicated, reordered or grafted from another archive;
* an authenticated end marker followed by a strict end-of-file check.

Reading never holds the archive or a whole entry in memory: only one bounded
record (4 MiB) is decrypted at a time, and files are written to a dedicated
private staging directory. Metadata travels inside the manifest, is bounded by
``MAX_METADATA`` (the legacy per-file metadata cap) and is never interpreted as
a path; entry names alone select files, and they are validated against traversal,
Windows device names, duplicates and case collisions.

No third-party dependency is used beyond the existing ``cryptography`` package.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import stat
import struct
from pathlib import Path, PurePosixPath

from backup_crypto import cipher
from cryptography.fernet import InvalidToken

HEADER = b'FREDBACKUP3'
FORMAT = 3
RECORD_MAGIC = b'R'
END_MAGIC = b'E'
RECORD_PREFIX = HEADER + RECORD_MAGIC
END_PREFIX = HEADER + END_MAGIC
SALT_BYTES = 16
ARCHIVE_ID_BYTES = 16
MAX_FRAME = 4 * 1024 * 1024
MAX_MANIFEST = 4 * 1024 * 1024
MAX_METADATA = 64 * 1024
# A manifest entry always carries the fixed keys, one name character and a
# 64-hex digest. Derive the entry cap from the manifest bound so the declared
# number of files can never exceed what the authenticated manifest can carry.
MIN_ENTRY_BYTES = len('{"bytes":0,"kind":"file","name":"a","sha256":"' + '0' * 64 + '"}')
MAX_ENTRIES = MAX_MANIFEST // MIN_ENTRY_BYTES
MAX_NAME = 700
# Four accounts may hold 80 GiB of logical data, but one archive also carries
# SQLite pages, WAL-free rebuilds, indexes and Hermes logs that the logical
# quota does not count. Keep a wide physical margin above the logical volume.
MAX_LOGICAL_BYTES = 256 * 1024 * 1024 * 1024
# Fernet adds version/timestamp/IV/HMAC and AES-CBC padding, then base64url:
# count 80 bytes before encoding so bounded frames always fit.
FERNET_OVERHEAD = 80
# Fernet returns a base64url token, so the wire length grows by one third.
MAX_RECORD_PLAINTEXT = len(RECORD_PREFIX) + ARCHIVE_ID_BYTES + 8 + MAX_FRAME
MAX_TOKEN = (MAX_RECORD_PLAINTEXT + FERNET_OVERHEAD) * 4 // 3 + 8
MAX_MANIFEST_TOKEN = (MAX_MANIFEST + FERNET_OVERHEAD) * 4 // 3 + 8
# Records are counted per entry: each entry rounds its own byte count up to a
# whole frame (and an empty entry still needs one record). The worst case is
# therefore the global rounding plus up to one extra record per entry.
MAX_RECORDS = -(-MAX_LOGICAL_BYTES // MAX_FRAME) + MAX_ENTRIES
# Physical archive bound: every record adds its binding prefix, Fernet overhead,
# base64 expansion, the 5-byte wire frame and 8 bytes of token slack, plus the
# manifest, the end marker and the fixed header. The next integrator imports
# this constant instead of duplicating a rounded gigabyte figure.
MAX_WIRE_BYTES = (
    (MAX_LOGICAL_BYTES + MAX_RECORDS * (len(RECORD_PREFIX) + ARCHIVE_ID_BYTES + 8 + FERNET_OVERHEAD)) * 4 // 3
    + MAX_RECORDS * 13
    + MAX_MANIFEST_TOKEN
    + MAX_TOKEN
    + len(HEADER) + SALT_BYTES + ARCHIVE_ID_BYTES + 4
)
CHUNK = 1024 * 1024
KINDS = frozenset({'file', 'sqlite'})
WINDOWS_RESERVED = re.compile(r'(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?', re.I)
HEX64 = re.compile(r'^[0-9a-f]{64}$')
STAGING_PREFIX = '.fredbackup3-'


def _private_directory(path):
    from wg_crypto import private_directory
    private_directory(Path(path))


def _linked(path):
    return path.is_symlink() or (hasattr(path, 'is_junction') and path.is_junction())


def _fsync_directory(path):
    # Windows has no directory handle suitable for fsync; the file fsync and the
    # atomic replace are the durability boundary there.
    try:
        descriptor = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(descriptor)
    except OSError:
        pass
    finally:
        os.close(descriptor)


def require_free_space(path, needed, message='Espace disque insuffisant pour la sauvegarde.'):
    """Refuse a write only when the real free space is lower than ``needed``."""
    if type(needed) is not int or needed < 0:
        raise ValueError('Volume de sauvegarde invalide.')
    try:
        free = shutil.disk_usage(str(path)).free
    except OSError:
        return
    if free < needed:
        raise ValueError(message)


def _remove_staging(folder, base):
    """Remove only our own ``.fredbackup3-*`` folder inside the caller's base."""
    try:
        if (folder.parent.resolve() == Path(base).resolve() and
                folder.name.startswith(STAGING_PREFIX) and
                folder.resolve() != Path(base).resolve()):
            shutil.rmtree(folder, ignore_errors=True)
    except OSError:
        pass



def _read_exact(stream, length, message='Sauvegarde tronquée.'):
    chunks = []
    remaining = length
    while remaining:
        block = stream.read(min(remaining, CHUNK))
        if not block:
            raise ValueError(message)
        chunks.append(block)
        remaining -= len(block)
    return b''.join(chunks)


def stream_hash(path, *, limit=MAX_LOGICAL_BYTES, chunk=CHUNK):
    """Return ``(bytes, sha256 hex)`` reading at most ``chunk`` bytes at a time."""
    digest = hashlib.sha256()
    size = 0
    with Path(path).open('rb') as stream:
        while True:
            block = stream.read(chunk)
            if not block:
                break
            size += len(block)
            if size > limit:
                raise ValueError('Flux de sauvegarde trop volumineux.')
            digest.update(block)
    return size, digest.hexdigest()


def copy_stream(source, destination, *, limit=MAX_LOGICAL_BYTES, chunk=CHUNK):
    """Copy ``source`` to ``destination`` with a bounded buffer; return the size."""
    size = 0
    with Path(source).open('rb') as incoming, Path(destination).open('wb') as outgoing:
        while True:
            block = incoming.read(chunk)
            if not block:
                break
            size += len(block)
            if size > limit:
                raise ValueError('Flux de sauvegarde trop volumineux.')
            outgoing.write(block)
        outgoing.flush()
        os.fsync(outgoing.fileno())
    return size


def _parts(name):
    if not isinstance(name, str) or not 1 <= len(name) <= MAX_NAME or '\\' in name:
        raise ValueError('Nom de fichier de sauvegarde invalide.')
    path = PurePosixPath(name)
    components = path.parts
    if (not components or path.is_absolute() or path.as_posix() != name or
            any(part in ('.', '..') or part.endswith((' ', '.')) or
                WINDOWS_RESERVED.fullmatch(part) or
                re.search(r'[<>:"|?*\x00-\x1f]', part) for part in components)):
        raise ValueError('Nom de fichier de sauvegarde invalide.')
    return components


def _target(base, name):
    """Build a checked path under ``base`` for an already validated name."""
    base = Path(base).absolute()
    path = base
    for component in _parts(name):
        path = path / component
        if _linked(path):
            raise ValueError('Lien de fichiers interdit dans la sauvegarde.')
    if not path.resolve().is_relative_to(base.resolve()):
        raise ValueError('Chemin de sauvegarde hors du dossier de restauration.')
    return path


def _canonical_metadata(metadata):
    if not isinstance(metadata, dict) or any(not isinstance(key, str) for key in metadata):
        raise ValueError('Métadonnées de sauvegarde invalides.')
    try:
        raw = json.dumps(metadata, ensure_ascii=False, sort_keys=True,
                         separators=(',', ':'), allow_nan=False).encode('utf-8')
    except (TypeError, ValueError):
        raise ValueError('Métadonnées de sauvegarde invalides.') from None
    if len(raw) > MAX_METADATA:
        raise ValueError('Métadonnées de sauvegarde trop volumineuses.')
    return raw


def _expected_records(size):
    return max(1, -(-size // MAX_FRAME))


def _frame(stream, token_cipher, plaintext):
    token = token_cipher.encrypt(plaintext)
    if len(token) > MAX_TOKEN:
        raise ValueError('Trame de sauvegarde trop volumineuse.')
    stream.write(RECORD_MAGIC + struct.pack('>I', len(token)) + token)


def _end_frame(stream, token_cipher, plaintext):
    token = token_cipher.encrypt(plaintext)
    if len(token) > MAX_TOKEN:
        raise ValueError('Marqueur de fin de sauvegarde trop volumineux.')
    stream.write(END_MAGIC + struct.pack('>I', len(token)) + token)


def _read_frame(stream, token_cipher, archive_id, entry_index, record_index):
    magic = stream.read(1)
    if not magic:
        raise ValueError('Sauvegarde tronquée.')
    if magic != RECORD_MAGIC:
        raise ValueError('Sauvegarde tronquée ou trame invalide.')
    raw_length = stream.read(4)
    if len(raw_length) != 4:
        raise ValueError('Sauvegarde tronquée.')
    length = struct.unpack('>I', raw_length)[0]
    if not FERNET_OVERHEAD < length <= MAX_TOKEN:
        raise ValueError('Trame de sauvegarde invalide.')
    token = _read_exact(stream, length)
    try:
        plaintext = token_cipher.decrypt(token)
    except InvalidToken:
        raise ValueError('Sauvegarde invalide ou phrase incorrecte.') from None
    prefix = len(RECORD_PREFIX) + ARCHIVE_ID_BYTES
    if len(plaintext) < prefix + 8 or plaintext[:len(RECORD_PREFIX)] != RECORD_PREFIX:
        raise ValueError('Trame de sauvegarde invalide.')
    if plaintext[len(RECORD_PREFIX):prefix] != archive_id:
        raise ValueError('Trame de sauvegarde provenant d’une autre archive.')
    found_entry, found_record = struct.unpack('>II', plaintext[prefix:prefix + 8])
    if (found_entry, found_record) != (entry_index, record_index):
        raise ValueError('Ordre des trames de sauvegarde invalide.')
    return plaintext[prefix + 8:]


def _read_end(stream, token_cipher, archive_id, total_records):
    magic = stream.read(1)
    if not magic:
        raise ValueError('Sauvegarde tronquée.')
    if magic != END_MAGIC:
        raise ValueError('Sauvegarde tronquée ou trame invalide.')
    raw_length = stream.read(4)
    if len(raw_length) != 4:
        raise ValueError('Sauvegarde tronquée.')
    length = struct.unpack('>I', raw_length)[0]
    if not FERNET_OVERHEAD < length <= MAX_TOKEN:
        raise ValueError('Trame de sauvegarde invalide.')
    token = _read_exact(stream, length)
    try:
        plaintext = token_cipher.decrypt(token)
    except InvalidToken:
        raise ValueError('Sauvegarde invalide ou phrase incorrecte.') from None
    prefix = len(END_PREFIX) + ARCHIVE_ID_BYTES
    if len(plaintext) != prefix + 4 or plaintext[:len(END_PREFIX)] != END_PREFIX:
        raise ValueError('Marqueur de fin de sauvegarde invalide.')
    if plaintext[len(END_PREFIX):prefix] != archive_id:
        raise ValueError('Marqueur de fin provenant d’une autre archive.')
    if struct.unpack('>I', plaintext[prefix:])[0] != total_records:
        raise ValueError('Marqueur de fin de sauvegarde invalide.')
    if stream.read(1):
        raise ValueError('Données après la fin de la sauvegarde.')


def _manifest_entries(entries):
    if not isinstance(entries, dict) or len(entries) > MAX_ENTRIES:
        raise ValueError('Liste des fichiers de sauvegarde invalide.')
    prepared = []
    folded = set()
    total_bytes = 0
    total_records = 0
    for name, source in entries.items():
        _parts(name)
        if name.casefold() in folded:
            raise ValueError('Noms de fichiers de sauvegarde en double.')
        folded.add(name.casefold())
        source = Path(source)
        try:
            metadata = source.lstat()
        except OSError:
            raise ValueError('Fichier de sauvegarde introuvable.') from None
        if not stat.S_ISREG(metadata.st_mode) or _linked(source):
            raise ValueError('Fichier de sauvegarde non régulier ou lié.')
        size, digest = stream_hash(source)
        total_bytes += size
        if total_bytes > MAX_LOGICAL_BYTES:
            raise ValueError('Sauvegarde logique trop volumineuse.')
        records = _expected_records(size)
        total_records += records
        prepared.append({'name': name, 'kind': 'file', 'bytes': size,
                         'sha256': digest, 'source': source, 'records': records})
    return prepared, total_bytes, total_records


def write_archive(path, password, metadata, entries):
    """Write a ``FREDBACKUP3`` archive and return a small JSON-compatible summary.

    ``entries`` maps a portable entry name to a local regular file. Files are
    read twice in bounded chunks: once to build the authenticated manifest, once
    to emit the records. A file modified in between is refused.
    """
    target = Path(path).absolute()
    metadata_raw = _canonical_metadata(metadata)
    salt = secrets.token_bytes(SALT_BYTES)
    archive_id = secrets.token_bytes(ARCHIVE_ID_BYTES)
    token_cipher = cipher(password, salt)
    prepared, total_bytes, total_records = _manifest_entries(entries)
    if not prepared:
        raise ValueError('Aucun fichier à sauvegarder.')
    manifest = {
        'format': FORMAT,
        'archive_id': archive_id.hex(),
        'metadata': metadata,
        'total_bytes': total_bytes,
        'total_records': total_records,
        'entries': [{key: entry[key] for key in ('name', 'kind', 'bytes', 'sha256')}
                    for entry in prepared],
    }
    document = json.dumps(manifest, ensure_ascii=False, sort_keys=True,
                          separators=(',', ':'), allow_nan=False).encode('utf-8')
    if len(document) > MAX_MANIFEST:
        raise ValueError('Manifeste de sauvegarde trop volumineux.')
    manifest_token = token_cipher.encrypt(document)
    target.parent.mkdir(parents=True, exist_ok=True)
    if _linked(target) or _linked(target.parent):
        raise ValueError('Chemin de sauvegarde non sûr.')
    frame_bytes = sum(
        (entry['bytes'] + entry['records'] * (len(RECORD_PREFIX) + ARCHIVE_ID_BYTES + 8 + FERNET_OVERHEAD)) * 4 // 3
        + entry['records'] * 13 for entry in prepared)
    require_free_space(
        target.parent,
        len(HEADER) + SALT_BYTES + ARCHIVE_ID_BYTES + 4 + len(manifest_token) + frame_bytes + MAX_TOKEN)
    temporary = target.with_name('.' + target.name + '.tmp-' + secrets.token_hex(6))
    written = 0
    try:
        with temporary.open('wb') as stream:
            stream.write(HEADER + salt + archive_id + struct.pack('>I', len(manifest_token)))
            stream.write(manifest_token)
            for entry_position, entry in enumerate(prepared):
                source = entry['source']
                digest = hashlib.sha256()
                size = 0
                with source.open('rb') as incoming:
                    for record in range(entry['records']):
                        block = incoming.read(MAX_FRAME)
                        if not block and record < entry['records'] - 1:
                            raise ValueError('Fichier modifié pendant la sauvegarde ; réessayez.')
                        digest.update(block)
                        size += len(block)
                        _frame(stream, token_cipher,
                               RECORD_PREFIX + archive_id +
                               struct.pack('>II', entry_position, record) + block)
                        written += len(block)
                    if incoming.read(1):
                        raise ValueError('Fichier modifié pendant la sauvegarde ; réessayez.')
                if size != entry['bytes'] or digest.hexdigest() != entry['sha256']:
                    raise ValueError('Fichier modifié pendant la sauvegarde ; réessayez.')
            _end_frame(stream, token_cipher,
                       END_PREFIX + archive_id + struct.pack('>I', total_records))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
        _fsync_directory(target.parent)
    finally:
        temporary.unlink(missing_ok=True)
    return {'format': FORMAT, 'file': str(target), 'archive_id': archive_id.hex(),
            'entries': len(prepared), 'bytes': written, 'records': total_records,
            'metadata_bytes': len(metadata_raw)}


def _validate_manifest(document, archive_id):
    if not isinstance(document, dict) or set(document) != {
            'format', 'archive_id', 'metadata', 'total_bytes', 'total_records', 'entries'}:
        raise ValueError('Manifeste de sauvegarde invalide.')
    if document.get('format') != FORMAT or document.get('archive_id') != archive_id.hex():
        raise ValueError('Manifeste de sauvegarde invalide.')
    _canonical_metadata(document.get('metadata'))
    if type(document.get('total_bytes')) is not int or not 0 <= document['total_bytes'] <= MAX_LOGICAL_BYTES:
        raise ValueError('Manifeste de sauvegarde invalide.')
    if type(document.get('total_records')) is not int or not 0 < document['total_records'] <= MAX_RECORDS:
        raise ValueError('Manifeste de sauvegarde invalide.')
    entries = document.get('entries')
    if not isinstance(entries, list) or not 1 <= len(entries) <= MAX_ENTRIES:
        raise ValueError('Manifeste de sauvegarde invalide.')
    folded = set()
    total_bytes = 0
    total_records = 0
    clean = []
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {'name', 'kind', 'bytes', 'sha256'}:
            raise ValueError('Entrée de manifeste de sauvegarde invalide.')
        name = entry['name']
        _parts(name)
        if name.casefold() in folded:
            raise ValueError('Noms de fichiers de sauvegarde en double.')
        folded.add(name.casefold())
        if entry['kind'] not in KINDS:
            raise ValueError('Type de fichier de sauvegarde invalide.')
        size = entry['bytes']
        if type(size) is not int or not 0 <= size <= MAX_LOGICAL_BYTES:
            raise ValueError('Taille de fichier de sauvegarde invalide.')
        if not isinstance(entry['sha256'], str) or not HEX64.fullmatch(entry['sha256']):
            raise ValueError('Empreinte de fichier de sauvegarde invalide.')
        total_bytes += size
        total_records += _expected_records(size)
        clean.append(entry)
    if total_bytes != document['total_bytes'] or total_records != document['total_records']:
        raise ValueError('Manifeste de sauvegarde incohérent.')
    if total_bytes > MAX_LOGICAL_BYTES:
        raise ValueError('Sauvegarde logique trop volumineuse.')
    return clean, total_records


def read_archive(path, password, staging_dir):
    """Validate and extract an archive; return ``(metadata, {name: Path})``.

    Every entry is written under a dedicated private ``.fredbackup3-*``
    directory created inside ``staging_dir``. The caller owns that directory
    after a successful return. On any error the partial directory is removed.
    """
    source = Path(path).absolute()
    staging_base = Path(staging_dir).absolute()
    try:
        size = source.stat().st_size
    except OSError:
        raise ValueError('Sauvegarde introuvable.') from None
    if size > MAX_WIRE_BYTES:
        raise ValueError('Archive de sauvegarde trop volumineuse.')
    staging_base.mkdir(parents=True, exist_ok=True)
    if _linked(staging_base) or _linked(source):
        raise ValueError('Chemin de restauration non sûr.')
    folder = staging_base / (STAGING_PREFIX + secrets.token_hex(8))
    created = False
    try:
        with source.open('rb') as stream:
            if _read_exact(stream, len(HEADER), 'Format de sauvegarde invalide.') != HEADER:
                raise ValueError('Format de sauvegarde invalide.')
            salt = _read_exact(stream, SALT_BYTES)
            archive_id = _read_exact(stream, ARCHIVE_ID_BYTES)
            raw_length = _read_exact(stream, 4)
            length = struct.unpack('>I', raw_length)[0]
            if not 0 < length <= MAX_MANIFEST_TOKEN:
                raise ValueError('Manifeste de sauvegarde invalide.')
            manifest_token = _read_exact(stream, length)
            try:
                document = json.loads(cipher(password, salt).decrypt(manifest_token))
            except (InvalidToken, ValueError, UnicodeError, TypeError):
                raise ValueError('Sauvegarde invalide ou phrase incorrecte.') from None
            entries, total_records = _validate_manifest(document, archive_id)
            metadata = document['metadata']
            token_cipher = cipher(password, salt)
            require_free_space(staging_base, sum(entry['bytes'] for entry in entries),
                               'Espace disque insuffisant pour restaurer la sauvegarde.')
            _private_directory(folder)
            created = True
            extracted = {}
            record_index = 0
            for entry_index, entry in enumerate(entries):
                destination = _target(folder, entry['name'])
                destination.parent.mkdir(parents=True, exist_ok=True)
                digest = hashlib.sha256()
                size = 0
                with destination.open('wb') as outgoing:
                    for record_index_in_entry in range(_expected_records(entry['bytes'])):
                        payload = _read_frame(stream, token_cipher, archive_id,
                                              entry_index, record_index_in_entry)
                        expected = min(MAX_FRAME, entry['bytes'] - size)
                        if len(payload) != expected:
                            raise ValueError('Taille de trame de sauvegarde invalide.')
                        digest.update(payload)
                        size += len(payload)
                        outgoing.write(payload)
                        record_index += 1
                    outgoing.flush()
                    os.fsync(outgoing.fileno())
                if size != entry['bytes'] or digest.hexdigest() != entry['sha256']:
                    raise ValueError('Intégrité de fichier de sauvegarde invalide.')
                extracted[entry['name']] = destination
            _read_end(stream, token_cipher, archive_id, total_records)
            if record_index != total_records:
                raise ValueError('Sauvegarde tronquée.')
        _fsync_directory(folder)
        return metadata, extracted
    except BaseException:
        if created:
            _remove_staging(folder, staging_base)
        raise
