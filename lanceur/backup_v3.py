"""File-backed ``FREDBACKUP3`` bundles for large Kiara states (20 GiB/account).

The legacy envelope keeps one Fernet-encrypted JSON document in memory, so a
Workspace of tens of gigabytes or an 80 GiB Hermes tree cannot be captured that
way. This module only adds a transport layer:

* ``metadata.json`` is a small, bounded JSON document holding the existing
  configuration payloads plus canonical pointers to every other entry. It never
  contains a filesystem path: entries are selected by name only.
* the conversation media envelope keeps its own existing limits and travels as
  an independent JSON entry;
* personal-files metadata travels as one JSON entry, while each stored file is
  carried as its own streamed ``personal-files/`` blob entry, so no personal file
  is ever loaded whole into memory;
* the Workspace snapshot and every Hermes file are independent entries;
* :func:`backup_stream.write_archive` authenticates and encrypts each entry in a
  bounded stream, and :func:`backup_stream.read_archive` extracts to a private
  staging directory.

A read validates the pointer manifest against the extracted entries (exact name
set, kind, byte size and SHA-256) before building Path-backed internal objects.
Formats 1/2 never pass through here, so they can never inject a ``Path``.
"""
from __future__ import annotations

import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil

import backup_stream
from backup_stream import MAX_LOGICAL_BYTES, read_archive, stream_hash, write_archive
from personal_files_backup import (FORMAT_V3 as PERSONAL_FORMAT_V3, IDENTITY,
                                   IDS, MAX_V3_BYTES, MAX_V3_OWNER_BYTES,
                                   PATHS_KEY, PERSONAL_PREFIX, ROOT_KEY,
                                   snapshot_document)

FORMAT = 3
META_NAME = 'metadata.json'
WORKSPACE_NAME = 'workspace.sqlite3'
MEDIA_NAME = 'conversation_media.json'
PERSONAL_NAME = 'personal_files.json'
HERMES_PREFIX = 'hermes/'
MAX_META = 4 * 1024 * 1024
# The conversation media envelope and the personal-files document are read with
# this bound; writing them must accept the same bound, not the small metadata
# one, otherwise a legitimate capture is refused on the way out.
MAX_DOCUMENT = 300 * 1024 * 1024
MAX_ENTRIES = backup_stream.MAX_ENTRIES
HEX64 = re.compile(r'^[0-9a-f]{64}$')
KINDS = frozenset({'file', 'sqlite', 'registry', 'dpapi'})
SPECIAL = frozenset({WORKSPACE_NAME, MEDIA_NAME, PERSONAL_NAME})
EXTRA_KEYS = frozenset({'derniers-reglages-valides.json', 'appareils-activite.json',
                        'sauvegardes-planification.json'})
SECURITY_KEYS = frozenset({'revocations.json', 'installation_id'})
WINDOWS_RESERVED = re.compile(r'(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?', re.I)


class BundleError(ValueError):
    """A v3 bundle is malformed, incomplete or differs from its manifest."""


def _canonical_name(name):
    if not isinstance(name, str) or not 1 <= len(name) <= 700 or '\\' in name:
        raise BundleError('Nom d’entrée de sauvegarde invalide.')
    path = PurePosixPath(name)
    parts = path.parts
    if (not parts or path.is_absolute() or path.as_posix() != name or
            any(part in ('.', '..') or part.endswith((' ', '.')) or
                WINDOWS_RESERVED.fullmatch(part) or
                re.search(r'[<>:"|?*\x00-\x1f]', part) for part in parts)):
        raise BundleError('Nom d’entrée de sauvegarde invalide.')
    return parts


def _canonical_json(value):
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True,
                          separators=(',', ':'), allow_nan=False).encode('utf-8')
    except (TypeError, ValueError):
        raise BundleError('Contenu de sauvegarde non sérialisable.') from None


def _write_json(path, value, limit=MAX_META):
    raw = _canonical_json(value)
    if len(raw) > limit:
        raise BundleError('Métadonnées de sauvegarde trop volumineuses.')
    with Path(path).open('wb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    return Path(path)


def _read_json(path, limit=MAX_META):
    path = Path(path)
    if path.stat().st_size > limit:
        raise BundleError('Métadonnées de sauvegarde trop volumineuses.')
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, UnicodeError, ValueError):
        raise BundleError('Métadonnées de sauvegarde illisibles.') from None


def _personal_parts(name):
    """Strictly parse ``personal-files/<owner>/<file>/<version>``."""
    if not name.startswith(PERSONAL_PREFIX):
        raise BundleError('Entrée de sauvegarde inattendue.')
    parts = name[len(PERSONAL_PREFIX):].split('/')
    if (len(parts) != 3 or not IDENTITY.fullmatch(parts[0])
            or not IDS.fullmatch(parts[1]) or not IDS.fullmatch(parts[2])):
        raise BundleError('Entrée de fichier personnel invalide.')
    return parts


def _expected_kind(name):
    if name == WORKSPACE_NAME:
        return 'sqlite'
    if name in (MEDIA_NAME, PERSONAL_NAME):
        return 'file'
    if name.startswith(PERSONAL_PREFIX):
        _personal_parts(name)
        return 'file'
    raise BundleError('Entrée de sauvegarde inattendue.')


def _require_space(directory, needed):
    free = shutil.disk_usage(directory).free
    if free < needed:
        raise OSError(28, 'Espace disque insuffisant pour la sauvegarde.')


def clean_staging(base):
    """Remove leftover private extraction/work folders from a previous run."""
    base = Path(base)
    try:
        for child in base.iterdir():
            if child.name.startswith((backup_stream.STAGING_PREFIX, 'travail-')):
                shutil.rmtree(child, ignore_errors=True)
    except OSError:
        pass


def write_bundle(path, password, package, extras, security, created_at,
                 server_version, staging_dir, agent=None):
    """Write a v3 bundle from a streamed capture and return a small summary.

    ``package['files']`` uses ``Path`` for ``workspace`` and a
    ``hermes_backup.FilePackage`` for ``hermes``. The caller keeps ownership of
    the captured files; this function only reads them.
    """
    target = Path(path).absolute()
    staging = Path(staging_dir).absolute()
    staging.mkdir(parents=True, exist_ok=True)
    files = package['files']
    small = {name: value for name, value in files.items()
             if name not in ('workspace', 'hermes', 'conversation_media', 'personal_files')}
    if not isinstance(files.get('workspace'), Path):
        raise BundleError('Instantané Workspace fichier attendu.')
    entries = {WORKSPACE_NAME: Path(files['workspace'])}
    hermes = files.get('hermes')
    if hermes is not None:
        from hermes_backup import FilePackage
        if not isinstance(hermes, FilePackage):
            raise BundleError('Instantané Hermes fichier attendu.')
        for name, entry in hermes.files.items():
            entries[HERMES_PREFIX + name] = Path(entry.path)
    for source, name in (('conversation_media', MEDIA_NAME),):
        if source in files:
            entries[name] = _write_json(staging / name, files[source],
                                        limit=MAX_DOCUMENT)
    if 'personal_files' in files:
        from personal_files_backup import validate_snapshot
        personal = files['personal_files']
        if not isinstance(personal, dict):
            raise BundleError('Instantané des fichiers personnels invalide.')
        document = snapshot_document(personal)
        entries[PERSONAL_NAME] = _write_json(staging / PERSONAL_NAME, document,
                                             limit=MAX_DOCUMENT)
        if document.get('format') == PERSONAL_FORMAT_V3:
            validate_snapshot(personal, set(document.get('owners', {})))
            paths = personal.get(PATHS_KEY)
            if not isinstance(paths, dict):
                raise BundleError('Blobs des fichiers personnels absents.')
            for name, source in paths.items():
                _personal_parts(name)
                if name in entries:
                    raise BundleError('Entrées de sauvegarde en double.')
                source = Path(source)
                if not source.is_file():
                    raise BundleError('Blob de fichier personnel introuvable.')
                entries[name] = source
    pointers = []
    total = 0
    for name, source in entries.items():
        _canonical_name(name)
        size, digest = stream_hash(source)
        total += size
        if total > MAX_LOGICAL_BYTES:
            raise BundleError('Sauvegarde logique trop volumineuse.')
        pointers.append({'name': name, 'kind': _expected_kind(name) if (name in SPECIAL or name.startswith(PERSONAL_PREFIX)) else _hermes_kind(name),
                         'bytes': size, 'sha256': digest})
    document = {'format': FORMAT, 'created_at': created_at,
                'server_version': server_version,
                'package': {'version': 1, 'files': small},
                'extras': extras, 'security': security, 'agent': agent,
                'entries': pointers}
    entries[META_NAME] = _write_json(staging / META_NAME, document)
    size, digest = stream_hash(entries[META_NAME])
    if size > MAX_META:
        raise BundleError('Métadonnées de sauvegarde trop volumineuses.')
    _require_space(target.parent, total + size + 64 * 1024 * 1024)
    metadata = {'format': FORMAT}
    result = write_archive(target, password, metadata, entries)
    return {'format': FORMAT, 'file': str(target), 'archive_id': result['archive_id'],
            'entries': len(entries), 'bytes': total + size,
            'metadata_bytes': size, 'sha256': digest}


def _hermes_kind(name):
    if not name.startswith(HERMES_PREFIX):
        raise BundleError('Entrée de sauvegarde inattendue.')
    relative = name[len(HERMES_PREFIX):]
    suffix = PurePosixPath(relative).suffix
    if not relative:
        raise BundleError('Entrée Hermes invalide.')
    if relative == 'fred-integration.db':
        return 'registry'
    if suffix == '.dpapi':
        return 'dpapi'
    if suffix in ('.db', '.sqlite3'):
        return 'sqlite'
    return 'file'


def _validate_pointers(document, extracted):
    if (not isinstance(document, dict) or
            set(document) != {'format', 'created_at', 'server_version', 'package',
                              'extras', 'security', 'agent', 'entries'}):
        raise BundleError('Métadonnées de sauvegarde invalides.')
    if document.get('format') != FORMAT:
        raise BundleError('Métadonnées de sauvegarde invalides.')
    for key in ('created_at', 'server_version'):
        if not isinstance(document.get(key), str) or len(document[key]) > 64:
            raise BundleError('Métadonnées de sauvegarde invalides.')
    agent = document.get('agent')
    if agent is not None:
        if (not isinstance(agent, dict) or set(agent) != {'size', 'sha256'}
                or type(agent.get('size')) is not int or agent['size'] <= 0
                or not isinstance(agent.get('sha256'), str) or not HEX64.fullmatch(agent['sha256'])):
            raise BundleError('Empreinte de l’archive Agent invalide.')
    package = document.get('package')
    if (not isinstance(package, dict) or set(package) != {'version', 'files'} or
            package.get('version') != 1 or not isinstance(package.get('files'), dict)):
        raise BundleError('Métadonnées de sauvegarde invalides.')
    if not isinstance(document.get('extras'), dict) or not isinstance(document.get('security'), dict):
        raise BundleError('Métadonnées de sauvegarde invalides.')
    if set(document['extras']) - EXTRA_KEYS or set(document['security']) - SECURITY_KEYS:
        raise BundleError('Configuration supplémentaire inconnue.')
    pointers = document.get('entries')
    if not isinstance(pointers, list) or not 1 <= len(pointers) <= MAX_ENTRIES:
        raise BundleError('Liste des entrées de sauvegarde invalide.')
    expected = {}
    folded = set()
    personal_total = 0
    personal_owners = {}
    for pointer in pointers:
        if not isinstance(pointer, dict) or set(pointer) != {'name', 'kind', 'bytes', 'sha256'}:
            raise BundleError('Entrée de sauvegarde invalide.')
        name = pointer['name']
        _canonical_name(name)
        if name.casefold() in folded:
            raise BundleError('Entrées de sauvegarde en double.')
        folded.add(name.casefold())
        personal_parts = None
        if name in SPECIAL:
            if name in expected:
                raise BundleError('Entrées de sauvegarde en double.')
            if pointer['kind'] != _expected_kind(name):
                raise BundleError('Type d’entrée de sauvegarde invalide.')
        elif name.startswith(HERMES_PREFIX):
            if pointer['kind'] != _hermes_kind(name):
                raise BundleError('Type d’entrée Hermes invalide.')
        elif name.startswith(PERSONAL_PREFIX):
            personal_parts = _personal_parts(name)
            if pointer['kind'] != 'file':
                raise BundleError('Type d’entrée de sauvegarde invalide.')
        else:
            raise BundleError('Entrée de sauvegarde inattendue.')
        if type(pointer['bytes']) is not int or not 0 <= pointer['bytes'] <= MAX_LOGICAL_BYTES:
            raise BundleError('Taille d’entrée de sauvegarde invalide.')
        if not isinstance(pointer['sha256'], str) or not HEX64.fullmatch(pointer['sha256']):
            raise BundleError('Empreinte d’entrée de sauvegarde invalide.')
        if personal_parts is not None:
            personal_total += pointer['bytes']
            owner = personal_parts[0]
            personal_owners[owner] = personal_owners.get(owner, 0) + pointer['bytes']
            if personal_owners[owner] > MAX_V3_OWNER_BYTES:
                raise BundleError('Fichiers personnels d’un compte trop volumineux.')
            if personal_total > MAX_V3_BYTES:
                raise BundleError('Fichiers personnels trop volumineux pour la sauvegarde.')
        expected[name] = pointer
    if WORKSPACE_NAME not in expected:
        raise BundleError('Instantané Workspace absent de la sauvegarde.')
    if PERSONAL_NAME not in expected and any(
            name.startswith(PERSONAL_PREFIX) for name in expected):
        raise BundleError('Entrées de fichiers personnels sans instantané.')
    if META_NAME not in extracted:
        raise BundleError('Métadonnées de sauvegarde absentes.')
    if set(extracted) != set(expected) | {META_NAME}:
        raise BundleError('Entrées de sauvegarde incohérentes.')
    total = 0
    for name, pointer in expected.items():
        path = extracted[name]
        size, digest = stream_hash(path)
        if size != pointer['bytes'] or digest != pointer['sha256']:
            raise BundleError('Intégrité d’entrée de sauvegarde invalide.')
        total += size
        if total > MAX_LOGICAL_BYTES:
            raise BundleError('Sauvegarde logique trop volumineuse.')
    return expected


def read_bundle(path, password, staging_dir):
    """Validate and extract a v3 bundle; return Path-backed internal objects."""
    staging = Path(staging_dir).absolute()
    staging.mkdir(parents=True, exist_ok=True)
    metadata, extracted = read_archive(path, password, staging)
    metadata_path = extracted.get(META_NAME)
    if metadata_path is not None:
        folder = metadata_path.parent
    else:
        folder = next(iter(extracted.values())).parent if extracted else None
    try:
        if metadata != {'format': FORMAT}:
            raise BundleError('Métadonnées de sauvegarde invalides.')
        if META_NAME not in extracted:
            raise BundleError('Métadonnées de sauvegarde absentes.')
        document = _read_json(extracted[META_NAME])
        pointers = _validate_pointers(document, extracted)
        package = {'version': 1, 'files': dict(document['package']['files'])}
        if set(package['files']) & {'workspace', 'hermes', 'conversation_media', 'personal_files'}:
            raise BundleError('Entrée de sauvegarde en double.')
        package['files']['workspace'] = extracted[WORKSPACE_NAME]
        if MEDIA_NAME in pointers:
            package['files']['conversation_media'] = _read_json(
                extracted[MEDIA_NAME], limit=MAX_DOCUMENT)
        if PERSONAL_NAME in pointers:
            personal = _read_json(extracted[PERSONAL_NAME], limit=MAX_DOCUMENT)
            if not isinstance(personal, dict):
                raise BundleError('Instantané des fichiers personnels invalide.')
            if personal.get('format') == PERSONAL_FORMAT_V3:
                if folder is None:
                    raise BundleError('Entrées de fichiers personnels absentes.')
                paths = {name: path for name, path in extracted.items()
                         if name.startswith(PERSONAL_PREFIX)}
                expected = {name for name in pointers if name.startswith(PERSONAL_PREFIX)}
                if set(paths) != expected:
                    raise BundleError('Entrées de fichiers personnels incohérentes.')
                personal = dict(personal)
                personal[PATHS_KEY] = paths
                personal[ROOT_KEY] = folder
                from personal_files_backup import validate_snapshot
                validate_snapshot(personal, set(personal.get('owners', {})))
            elif any(name.startswith(PERSONAL_PREFIX) for name in extracted):
                raise BundleError('Entrées de fichiers personnels inattendues.')
            package['files']['personal_files'] = personal
        hermes_entries = {name: pointer for name, pointer in pointers.items()
                          if name.startswith(HERMES_PREFIX)}
        if hermes_entries:
            from hermes_backup import FileEntry, FilePackage
            root = extracted[next(iter(hermes_entries))].parent
            files = {}
            for name in sorted(hermes_entries):
                relative = name[len(HERMES_PREFIX):]
                pointer = hermes_entries[name]
                files[relative] = FileEntry(relative, extracted[name], pointer['kind'],
                                            pointer['bytes'], pointer['sha256'])
            package['files']['hermes'] = FilePackage(root, files)
        return {'format': FORMAT, 'created_at': document['created_at'],
                'server_version': document['server_version'], 'package': package,
                'extras': document['extras'], 'security': document['security'],
                'agent': document.get('agent'),
                'staging': str(folder) if folder else ''}
    except BaseException:
        if folder is not None:
            shutil.rmtree(folder, ignore_errors=True)
        raise
