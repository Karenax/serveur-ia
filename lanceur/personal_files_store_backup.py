"""Backup and restoration of Kiara personal files, delegated to the store owner.

This module is the implementation side of the bridge documented in
``personal_files_backup``. ``StoreBackup(service)`` reads and writes the exact
on-disk layout owned by ``PersonalFiles`` (``donnees-clients/<id>/
fichiers-personnels``) but never rebuilds its rules: the snapshot is taken from
the live database and blobs, and a restoration publishes a prepared tree with
reversible per-account swaps.

Key properties
--------------
* The owner list always comes from the validated access registry. Only 16
  hexadecimal identifiers are accepted; an archived or suspended account is
  captured even though ``PersonalFiles.valid_owner`` keeps it out of the user
  API.
* The service's own lock is reused. It is never combined with the controller,
  WireGuard, remote, accounts or Workspace locks.
* Every captured version is checked against its path, its size and its SHA-256.
  Links, junctions and reparse points are refused. Temporary uploads and
  quarantined/rejected entries are excluded and only counted.
* The declared snapshot volume is bounded by ``MAX_PERSONAL_BYTES`` and checked
  again against the real bytes read from disk, versions and trash included.
* A restoration is staged under ``<data>/securite/`` (outside the live tree),
  then swapped per account. A durable journal records every step and the prior
  state. It is only discarded after ``restore_commit``; a crash rolls back
  unless the global restoration journal confirms the commit.

No third-party dependency is used. All public methods return JSON-compatible
values so the portable encrypted archive can transport them untouched.
"""
from __future__ import annotations

import base64
import hashlib
import json
import math
import os
import re
import secrets
import shutil
import sqlite3
import stat
import time
from contextlib import closing
from pathlib import Path

from personal_files_backup import (FORMAT, FORMAT_V3, MAX_OWNERS, MAX_PERSONAL_BYTES,
                                   MAX_V3_BYTES, MAX_V3_OWNER_BYTES, PATHS_KEY, ROOT_KEY,
                                   blob_name)

IDENTITY = re.compile(r'^[0-9a-f]{16}$')
IDS = re.compile(r'^[0-9a-f]{32}$')
HEX64 = re.compile(r'^[0-9a-f]{64}$')
TOKEN = re.compile(r'^[0-9a-f]{32}$')

FILE_ATTRIBUTE_REPARSE_POINT = getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400)
MARKER = '.restauration-fichiers-personnels'

SCHEMA = """
    CREATE TABLE IF NOT EXISTS files (
        id TEXT PRIMARY KEY, parent TEXT, name TEXT NOT NULL,
        kind TEXT NOT NULL, version TEXT, size INTEGER NOT NULL DEFAULT 0,
        sha256 TEXT, media_type TEXT NOT NULL DEFAULT 'application/octet-stream',
        created REAL NOT NULL, updated REAL NOT NULL, trashed REAL,
        trash_batch TEXT, state TEXT NOT NULL DEFAULT 'ready');
    CREATE INDEX IF NOT EXISTS files_parent ON files(parent, trashed);
    CREATE UNIQUE INDEX IF NOT EXISTS files_live_name
        ON files(COALESCE(parent,''), name COLLATE NOCASE) WHERE trashed IS NULL;
    CREATE TABLE IF NOT EXISTS versions (
        id TEXT PRIMARY KEY, file_id TEXT NOT NULL, size INTEGER NOT NULL,
        sha256 TEXT NOT NULL, blob TEXT NOT NULL, created REAL NOT NULL);
    CREATE INDEX IF NOT EXISTS versions_file ON versions(file_id, created);
    CREATE TABLE IF NOT EXISTS rejections (
        id TEXT PRIMARY KEY, name TEXT, reason TEXT NOT NULL, created REAL NOT NULL);
"""

FILE_FIELDS = ('id', 'parent', 'name', 'kind', 'version', 'size', 'sha256',
               'media_type', 'created', 'updated', 'trashed', 'trash_batch', 'state')
VERSION_FIELDS = ('id', 'file_id', 'size', 'sha256', 'blob', 'created')
FILE_COLUMNS = ','.join(FILE_FIELDS)
VERSION_COLUMNS = ','.join(VERSION_FIELDS)
FILE_MARKS = ','.join('?' * len(FILE_FIELDS))
VERSION_MARKS = ','.join('?' * len(VERSION_FIELDS))


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'),
                      allow_nan=False).encode('utf-8')


def _number(value, name):
    if type(value) not in (int, float) or isinstance(value, bool) or not math.isfinite(value):
        raise ValueError('Instantané des fichiers personnels invalide (' + name + ').')
    return value


class StoreBackup:
    """Snapshot and restore the state owned by a ``PersonalFiles`` instance."""

    def __init__(self, service):
        self.service = service
        self.home = Path(service.home)
        self._recovered = False

    # --------------------------------------------------------------- public API
    def backup_snapshot(self, owner_ids, staging=None):
        """Capture the authentic state of every requested account.

        Without ``staging`` the legacy JSON envelope is returned unchanged.
        With ``staging`` the blobs are copied once into immutable files under
        ``personal-files/<owner>/<file>/<version>`` and the envelope carries
        metadata and path references only: no personal content stays in memory.
        """
        owners = self._owners(owner_ids)
        with self.service.lock:
            self._recover_once()
            if staging is None:
                envelope = self._snapshot(owners)
            else:
                envelope = self._snapshot_v3(owners, Path(staging).absolute())
        return envelope

    def restore_validate(self, envelope, owner_ids):
        """Read-only validation against the restored access registry."""
        owners = self._owners(owner_ids)
        views = self._validate_envelope(envelope, owners)
        return {'owners': sorted(views),
                'bytes': sum(view['bytes'] for view in views.values())}

    def restore_prepare(self, envelope, owner_ids):
        """Stage every byte outside the live tree and return a durable plan."""
        owners = self._owners(owner_ids)
        with self.service.lock:
            self.restore_recover()
            views = self._validate_envelope(envelope, owners)
            total = sum(view['bytes'] for view in views.values())
            try:
                free = shutil.disk_usage(self.home).free
            except OSError:
                free = None
            if free is not None and free < total * 2 + 16 * 1024 * 1024:
                raise ValueError('Espace disque insuffisant pour restaurer les fichiers personnels.')
            token = secrets.token_hex(16)
            token_dir = self._token_dir(token)
            self._make_private(token_dir)
            try:
                self._stage(token_dir, views)
                journal = {
                    'version': 1, 'token': token, 'state': 'prepared',
                    'created': time.time(), 'total': sum(view['bytes'] for view in views.values()),
                    'owners': {owner: {'phase': 'pending', 'previous': False}
                               for owner in sorted(views)},
                }
                self._write_journal(token_dir, journal)
            except BaseException:
                shutil.rmtree(token_dir, ignore_errors=True)
                raise
        return {'format': FORMAT, 'token': token, 'owners': sorted(views)}

    def restore_apply(self, plan):
        """Publish the staged content per account, reversibly."""
        with self.service.lock:
            token, token_dir, journal = self._load_plan(plan)
            if journal['state'] not in ('prepared', 'applying', 'failed'):
                raise ValueError('Restauration des fichiers personnels déjà terminée.')
            journal['state'] = 'applying'
            self._write_journal(token_dir, journal)
            try:
                for owner in sorted(journal['owners']):
                    self._apply_owner(owner, journal, token_dir)
                journal['state'] = 'applied'
                self._write_journal(token_dir, journal)
            except BaseException:
                journal['state'] = 'failed'
                try:
                    self._write_journal(token_dir, journal)
                finally:
                    raise
            return {'state': 'applied', 'owners': sorted(journal['owners'])}

    def restore_cancel(self, plan):
        """Discard a prepared plan or return to the state before apply."""
        if plan is None:
            return None
        with self.service.lock:
            token, token_dir, journal = self._load_plan(plan)
            if journal['state'] == 'committed':
                return {'state': 'committed'}
            if journal['state'] == 'prepared' and not self._needs_rollback(token_dir, journal):
                journal['state'] = 'cancelled'
                self._write_journal(token_dir, journal)
                shutil.rmtree(token_dir, ignore_errors=True)
                return {'state': 'cancelled'}
            self._rollback(token_dir, journal)
            return {'state': 'cancelled'}

    def restore_commit(self, plan):
        """Finish a successful apply: the restored content becomes final."""
        with self.service.lock:
            token, token_dir, journal = self._load_plan(plan)
            if journal['state'] == 'committed':
                self._cleanup(token_dir)
                return {'state': 'committed'}
            if journal['state'] not in ('prepared', 'applied'):
                raise ValueError('Restauration des fichiers personnels incomplète ; retour requis.')
            journal['state'] = 'committed'
            self._write_journal(token_dir, journal)
            self._strip_markers(token_dir, journal)
            self._cleanup(token_dir)
            return {'state': 'committed'}

    def restore_recover(self):
        """Resolve interrupted swaps at startup, before accepting requests.

        The commit is only trusted when the global restoration journal already
        records ``completed``. Every other state is rolled back to the prior
        content, and an unreadable journal is never discarded silently.
        """
        with self.service.lock:
            root = self._staging_root()
            if not root.is_dir():
                self._recovered = True
                return {'recovered': 0, 'committed': 0}
            rolled = committed = 0
            for token_dir in sorted(p for p in root.iterdir() if p.is_dir()):
                journal_path = token_dir / 'journal.json'
                if not journal_path.is_file():
                    if (token_dir / 'previous').exists() or (token_dir / 'discarded').exists():
                        raise RuntimeError('Restauration des fichiers personnels illisible ; '
                                           'démarrage refusé et contenu conservé.')
                    shutil.rmtree(token_dir, ignore_errors=True)
                    continue
                journal = self._read_journal(token_dir)
                state = journal.get('state')
                if state in ('prepared', 'cancelled'):
                    if state == 'prepared' and self._needs_rollback(token_dir, journal):
                        self._rollback(token_dir, journal)
                        rolled += 1
                    else:
                        self._cleanup(token_dir)
                elif state == 'committed':
                    self._cleanup(token_dir)
                    committed += 1
                elif state in ('applied', 'applying', 'failed'):
                    if state in ('applied', 'applying') and self._global_committed():
                        journal['state'] = 'committed'
                        self._write_journal(token_dir, journal)
                        self._strip_markers(token_dir, journal)
                        self._cleanup(token_dir)
                        committed += 1
                    else:
                        self._rollback(token_dir, journal)
                        rolled += 1
                elif state in ('recovery', 'recovery_failed'):
                    self._rollback(token_dir, journal)
                    rolled += 1
                else:
                    raise RuntimeError('Journal de fichiers personnels invalide ; '
                                       'démarrage refusé et contenu conservé.')
            self._recovered = True
            return {'recovered': rolled, 'committed': committed}

    # ---------------------------------------------------------------- snapshot
    def _snapshot(self, owners):
        table = {}
        bundle = {}
        excluded = {'temporary': 0, 'blocked': 0, 'links': 0}
        total = 0
        for owner in sorted(owners):
            files, versions, ignored, bytes_used = self._capture_owner(owner)
            for key in excluded:
                excluded[key] += ignored[key]
            total += bytes_used
            if total > MAX_PERSONAL_BYTES:
                raise ValueError('Fichiers personnels trop volumineux pour la sauvegarde.')
            meta = {'files': files,
                    'versions': [{key: version[key] for key in VERSION_FIELDS}
                                 for version in versions]}
            table[owner] = {
                'identity': owner,
                'fingerprint': hashlib.sha256(_canonical(meta)).hexdigest(),
                'revision': self._revision(files, versions),
                'bytes': bytes_used,
                'counts': self._counts(files, versions),
            }
            packed = []
            for version in versions:
                path = version['_path']
                if self._digest(path) != version['sha256']:
                    raise ValueError('Fichier personnel stocké altéré (empreinte).')
                raw = path.read_bytes()
                if len(raw) != version['size']:
                    raise ValueError('Fichier personnel stocké altéré (lecture).')
                entry = {key: version[key] for key in VERSION_FIELDS}
                entry['data'] = self._encode(raw)
                packed.append(entry)
            bundle[owner] = {'files': files, 'versions': packed}
        return {'format': FORMAT, 'owners': table,
                'bundle': {'version': 1, 'owners': bundle}, 'excluded': excluded}

    def _snapshot_v3(self, owners, staging):
        """Copy every blob once to staging and keep only metadata in the envelope."""
        if not staging.is_dir():
            raise ValueError('Dossier de préparation des fichiers personnels absent.')
        root = staging / 'personal-files'
        if root.exists():
            raise ValueError('Préparation des fichiers personnels déjà présente.')
        root.mkdir()
        table = {}
        bundle = {}
        paths = {}
        excluded = {'temporary': 0, 'blocked': 0, 'links': 0}
        total = 0
        try:
            for owner in sorted(owners):
                files, versions, ignored, bytes_used = self._capture_owner(owner)
                for key in excluded:
                    excluded[key] += ignored[key]
                if bytes_used > MAX_V3_OWNER_BYTES:
                    raise ValueError('Fichiers personnels d’un compte trop volumineux pour la sauvegarde.')
                total += bytes_used
                if total > MAX_V3_BYTES:
                    raise ValueError('Fichiers personnels trop volumineux pour la sauvegarde.')
                meta = {'files': files,
                        'versions': [{key: version[key] for key in VERSION_FIELDS}
                                     for version in versions]}
                table[owner] = {
                    'identity': owner,
                    'fingerprint': hashlib.sha256(_canonical(meta)).hexdigest(),
                    'revision': self._revision(files, versions),
                    'bytes': bytes_used,
                    'counts': self._counts(files, versions),
                }
                owner_root = root / owner
                packed = []
                for version in versions:
                    entry = {key: version[key] for key in VERSION_FIELDS}
                    target = owner_root / version['file_id'] / version['blob']
                    target.parent.mkdir(parents=True, exist_ok=True)
                    self._copy_verified(version['_path'], target, version['size'],
                                        version['sha256'])
                    paths[blob_name(owner, version['file_id'], version['blob'])] = target
                    packed.append(entry)
                bundle[owner] = {'files': files, 'versions': packed}
        except BaseException:
            shutil.rmtree(root, ignore_errors=True)
            raise
        return {'format': FORMAT_V3, 'owners': table,
                'bundle': {'version': 2, 'owners': bundle}, 'excluded': excluded,
                PATHS_KEY: paths, ROOT_KEY: staging}

    def _capture_owner(self, owner):
        personal = self._personal(owner)
        ignored = {'temporary': 0, 'blocked': 0, 'links': 0}
        if not personal.exists():
            return [], [], ignored, 0
        self._no_links(personal)
        if not personal.is_dir():
            raise ValueError('Le dossier personnel est invalide.')
        temp = personal / 'temp'
        if temp.is_dir():
            for entry in temp.iterdir():
                if self._reparse(entry):
                    ignored['links'] += 1
                else:
                    ignored['temporary'] += 1
        blobs = personal / 'blobs'
        self._scan_links(blobs, ignored)
        db_path = personal / 'index.sqlite3'
        if not db_path.is_file():
            if blobs.is_dir() and any(blobs.iterdir()):
                raise ValueError('Index des fichiers personnels absent.')
            return [], [], ignored, 0
        with closing(sqlite3.connect(str(db_path), timeout=15, isolation_level=None)) as db:
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA query_only=ON')
            db.execute('BEGIN')
            try:
                files = [dict(row) for row in
                         db.execute('SELECT ' + FILE_COLUMNS + ' FROM files ORDER BY id')]
                versions = [dict(row) for row in
                            db.execute('SELECT ' + VERSION_COLUMNS + ' FROM versions '
                                       'ORDER BY file_id, created, id')]
                try:
                    ignored['blocked'] += db.execute('SELECT COUNT(*) FROM rejections').fetchone()[0]
                except sqlite3.DatabaseError:
                    pass
            finally:
                db.rollback()
        files, versions, blocked = self._exclude_blocked(files, versions)
        ignored['blocked'] += blocked
        self._validate_rows(files, versions)
        versions = self._references(personal, versions)
        bytes_used = sum(version['size'] for version in versions)
        if bytes_used > MAX_V3_BYTES:
            raise ValueError('Fichiers personnels trop volumineux pour la sauvegarde.')
        return files, versions, ignored, bytes_used

    def _references(self, personal, versions):
        """Resolve and size-check every blob without reading its content."""
        root = personal / 'blobs'
        resolved = []
        for version in versions:
            path = root / version['file_id'] / version['blob']
            self._within(path, root)
            self._no_links(path)
            if not path.is_file():
                raise ValueError('Fichier personnel stocké introuvable ou altéré.')
            if path.stat().st_size != version['size']:
                raise ValueError('Fichier personnel stocké altéré (taille).')
            entry = {key: version[key] for key in VERSION_FIELDS}
            entry['_path'] = path
            resolved.append(entry)
        return resolved

    def _copy_verified(self, source, target, size, sha256):
        """Stream one blob into staging and verify its exact size and digest."""
        if target.exists():
            raise ValueError('Blob de fichier personnel déjà préparé.')
        digest = hashlib.sha256()
        written = 0
        with open(source, 'rb') as reader, open(target, 'xb') as writer:
            while block := reader.read(256 * 1024):
                written += len(block)
                if written > size:
                    raise ValueError('Fichier personnel stocké altéré (lecture).')
                digest.update(block)
                writer.write(block)
            writer.flush()
            os.fsync(writer.fileno())
        if written != size or digest.hexdigest() != sha256:
            raise ValueError('Fichier personnel stocké altéré (empreinte).')

    @staticmethod
    def _exclude_blocked(files, versions):
        blocked = {row['id'] for row in files if row.get('state', 'ready') != 'ready'}
        if not blocked:
            return files, versions, 0
        children = {}
        for row in files:
            children.setdefault(row.get('parent'), []).append(row['id'])
        pending = list(blocked)
        while pending:
            current = pending.pop()
            for child in children.get(current, ()):
                if child not in blocked:
                    blocked.add(child)
                    pending.append(child)
        files = [row for row in files if row['id'] not in blocked]
        versions = [row for row in versions if row['file_id'] not in blocked]
        return files, versions, len(blocked)

    def _scan_links(self, blobs, ignored):
        if not blobs.is_dir():
            return
        for folder in blobs.iterdir():
            if self._reparse(folder):
                ignored['links'] += 1
                continue
            if folder.is_dir():
                for entry in folder.iterdir():
                    if self._reparse(entry):
                        ignored['links'] += 1

    # -------------------------------------------------------------- validation
    def _validate_envelope(self, envelope, owners):
        if not isinstance(envelope, dict):
            raise ValueError('Instantané des fichiers personnels invalide.')
        if envelope.get('format') == FORMAT:
            if set(envelope) != {'format', 'owners', 'bundle', 'excluded'}:
                raise ValueError('Instantané des fichiers personnels invalide.')
            return self._validate_legacy_envelope(envelope, owners)
        if envelope.get('format') == FORMAT_V3:
            return self._validate_v3_envelope(envelope, owners)
        raise ValueError('Version des fichiers personnels non prise en charge.')

    def _metadata(self, table, owners):
        if not isinstance(owners, set) or len(owners) > MAX_OWNERS:
            raise ValueError('Instantané des fichiers personnels invalide (propriétaires).')
        if not isinstance(table, dict) or len(table) > MAX_OWNERS:
            raise ValueError('Instantané des fichiers personnels invalide (propriétaires).')
        if not set(table) <= owners:
            raise ValueError('Fichiers personnels rattachés à un accès absent de la sauvegarde.')

    @staticmethod
    def _excluded(excluded):
        if not isinstance(excluded, dict) or set(excluded) != {'temporary', 'blocked', 'links'}:
            raise ValueError('Exclusions des fichiers personnels invalides.')
        for name in excluded:
            if type(excluded[name]) is not int or excluded[name] < 0:
                raise ValueError('Exclusions des fichiers personnels invalides.')

    @staticmethod
    def _metadata_row(owner, metadata):
        if not isinstance(owner, str) or not IDENTITY.fullmatch(owner):
            raise ValueError('Identifiant de dossier personnel invalide.')
        if not isinstance(metadata, dict) or set(metadata) != {
                'identity', 'fingerprint', 'revision', 'bytes', 'counts'}:
            raise ValueError('Instantané des fichiers personnels invalide (métadonnées).')
        if metadata['identity'] != owner:
            raise ValueError('Rattachement des fichiers personnels incohérent.')
        if not isinstance(metadata['fingerprint'], str) or not HEX64.fullmatch(metadata['fingerprint']):
            raise ValueError('Empreinte des fichiers personnels invalide.')
        if type(metadata['revision']) is not int or metadata['revision'] < 0:
            raise ValueError('Instantané des fichiers personnels invalide (révision).')
        if type(metadata['bytes']) is not int or metadata['bytes'] < 0:
            raise ValueError('Instantané des fichiers personnels invalide (taille).')
        counts = metadata['counts']
        if not isinstance(counts, dict) or set(counts) != {'active', 'versions', 'trash'}:
            raise ValueError('Décompte des fichiers personnels invalide.')
        for name in counts:
            if type(counts[name]) is not int or counts[name] < 0:
                raise ValueError('Décompte des fichiers personnels invalide.')

    def _finish_owner(self, owner, metadata, view, total, limit):
        files = self._validate_files(view['files'])
        versions = self._validate_versions(view['versions'], files)
        self._validate_rows(files, versions)
        used = sum(version['size'] for version in versions)
        total += used
        if used > MAX_V3_OWNER_BYTES:
            raise ValueError('Fichiers personnels d’un compte trop volumineux pour la sauvegarde.')
        if total > limit:
            raise ValueError('Fichiers personnels trop volumineux pour la sauvegarde.')
        if used != metadata['bytes']:
            raise ValueError('Taille des fichiers personnels incohérente.')
        if self._counts(files, versions) != metadata['counts']:
            raise ValueError('Décompte des fichiers personnels incohérent.')
        if self._revision(files, versions) != metadata['revision']:
            raise ValueError('Révision des fichiers personnels incohérente.')
        fingerprint = hashlib.sha256(_canonical({
            'files': files, 'versions': [{key: version[key] for key in VERSION_FIELDS}
                                          for version in versions]})).hexdigest()
        if fingerprint != metadata['fingerprint']:
            raise ValueError('Empreinte des fichiers personnels incohérente.')
        return files, versions, used, total

    def _validate_legacy_envelope(self, envelope, owners):
        self._metadata(envelope.get('owners'), owners)
        table = envelope.get('owners')
        bundle = envelope.get('bundle')
        if not isinstance(bundle, dict) or set(bundle) != {'version', 'owners'} or bundle.get('version') != 1:
            raise ValueError('Contenu des fichiers personnels invalide.')
        views = bundle.get('owners')
        if not isinstance(views, dict) or set(views) != set(table):
            raise ValueError('Contenu des fichiers personnels incohérent.')
        self._excluded(envelope.get('excluded'))
        total = 0
        result = {}
        for owner, metadata in table.items():
            self._metadata_row(owner, metadata)
            view = views[owner]
            if not isinstance(view, dict) or set(view) != {'files', 'versions'}:
                raise ValueError('Contenu des fichiers personnels invalide.')
            files, versions, used, total = self._finish_owner(
                owner, metadata, view, total, MAX_PERSONAL_BYTES)
            result[owner] = {'files': files, 'versions': versions, 'bytes': used}
        return result

    def _validate_v3_envelope(self, envelope, owners):
        allowed = {'format', 'owners', 'bundle', 'excluded', PATHS_KEY, ROOT_KEY}
        if set(envelope) != allowed:
            raise ValueError('Instantané des fichiers personnels invalide.')
        self._metadata(envelope.get('owners'), owners)
        table = envelope.get('owners')
        bundle = envelope.get('bundle')
        if not isinstance(bundle, dict) or set(bundle) != {'version', 'owners'} or bundle.get('version') != 2:
            raise ValueError('Contenu des fichiers personnels invalide.')
        views = bundle.get('owners')
        if not isinstance(views, dict) or set(views) != set(table):
            raise ValueError('Contenu des fichiers personnels incohérent.')
        self._excluded(envelope.get('excluded'))
        paths = envelope.get(PATHS_KEY)
        root = envelope.get(ROOT_KEY)
        if not isinstance(paths, dict) or not isinstance(root, os.PathLike):
            raise ValueError('Blobs des fichiers personnels invalides.')
        root = Path(root)
        self._within(root, self.home)
        self._no_links(root)
        total = 0
        result = {}
        expected = set()
        for owner, metadata in table.items():
            self._metadata_row(owner, metadata)
            view = views[owner]
            if not isinstance(view, dict) or set(view) != {'files', 'versions'}:
                raise ValueError('Contenu des fichiers personnels invalide.')
            files, versions, used, total = self._finish_owner(
                owner, metadata, view, total, MAX_V3_BYTES)
            for version in versions:
                name = blob_name(owner, version['file_id'], version['blob'])
                if name in expected:
                    raise ValueError('Blob de version dupliqué.')
                path = paths.get(name)
                if not isinstance(path, os.PathLike):
                    raise ValueError('Chemin de blob personnel non authentifié.')
                path = Path(path)
                self._within(path, root)
                self._no_links(path)
                if not path.is_file() or path.stat().st_size != version['size']:
                    raise ValueError('Fichier personnel sauvegardé altéré (taille).')
                if self._digest(path) != version['sha256']:
                    raise ValueError('Fichier personnel sauvegardé altéré (empreinte).')
                version['_path'] = path
                expected.add(name)
            result[owner] = {'files': files, 'versions': versions, 'bytes': used}
        if set(paths) != expected:
            raise ValueError('Blobs des fichiers personnels incohérents.')
        return result

    def _validate_files(self, rows):
        if not isinstance(rows, list) or len(rows) > 1000000:
            raise ValueError('Liste des fichiers personnels invalide.')
        files = []
        for row in rows:
            if not isinstance(row, dict) or set(row) != set(FILE_FIELDS):
                raise ValueError('Métadonnées de fichier personnel invalides.')
            files.append({key: row[key] for key in FILE_FIELDS})
        return files

    def _validate_versions(self, rows, files):
        if not isinstance(rows, list):
            raise ValueError('Versions des fichiers personnels invalides.')
        versions = []
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError('Version de fichier personnel invalide.')
            legacy = set(row) == set(VERSION_FIELDS) | {'data'}
            current = set(row) == set(VERSION_FIELDS)
            if not (legacy or current):
                raise ValueError('Version de fichier personnel invalide.')
            entry = {key: row[key] for key in VERSION_FIELDS}
            if type(entry['size']) is not int or entry['size'] < 0:
                raise ValueError('Taille de version invalide.')
            if legacy:
                try:
                    raw = base64.b64decode(row['data'], validate=True)
                except (TypeError, ValueError):
                    raise ValueError('Contenu de fichier personnel invalide.') from None
                if len(raw) != entry['size'] or hashlib.sha256(raw).hexdigest() != entry['sha256']:
                    raise ValueError('Empreinte de version incohérente.')
                entry['_data'] = raw
            versions.append(entry)
        return versions

    def _validate_rows(self, files, versions):
        from personal_files import valid_name  # lazy: avoids an import cycle
        by_id = {}
        for row in files:
            item = row['id']
            if not isinstance(item, str) or not IDS.fullmatch(item):
                raise ValueError('Identifiant de fichier personnel invalide.')
            if item in by_id:
                raise ValueError('Identifiant de fichier personnel dupliqué.')
            if row['kind'] not in ('file', 'folder'):
                raise ValueError('Type de fichier personnel invalide.')
            valid_name(row['name'])
            _number(row['created'], 'date de création')
            _number(row['updated'], 'date de modification')
            if row['trashed'] is not None:
                _number(row['trashed'], 'date de corbeille')
            if (row['trashed'] is None) != (row['trash_batch'] is None):
                raise ValueError('État de corbeille incohérent.')
            if row['state'] != 'ready':
                raise ValueError('État de fichier personnel invalide.')
            by_id[item] = row
        for row in files:
            parent = row['parent']
            if parent is not None:
                if not isinstance(parent, str) or not IDS.fullmatch(parent):
                    raise ValueError('Dossier parent invalide.')
                if parent not in by_id:
                    raise ValueError('Dossier parent manquant.')
                if by_id[parent]['kind'] != 'folder':
                    raise ValueError('Dossier parent invalide.')
                if parent == row['id']:
                    raise ValueError('Arborescence de dossiers invalide.')
        live = set()
        for row in files:
            if row['trashed'] is not None:
                continue
            key = ((row['parent'] or ''), row['name'].casefold())
            if key in live:
                raise ValueError('Deux fichiers personnels portent le même nom.')
            live.add(key)
        for row in files:
            trail = []
            current = row['parent']
            while current is not None:
                if current in trail:
                    raise ValueError('Arborescence de dossiers invalide.')
                trail.append(current)
                current = by_id[current]['parent']
            if len(trail) + 1 > 32:
                raise ValueError('Arborescence de dossiers trop profonde.')
        version_by_id = {}
        for row in versions:
            item = row['id']
            if not isinstance(item, str) or not IDS.fullmatch(item):
                raise ValueError('Identifiant de version invalide.')
            if item in version_by_id:
                raise ValueError('Identifiant de version dupliqué.')
            if not isinstance(row['blob'], str) or not IDS.fullmatch(row['blob']):
                raise ValueError('Blob de version invalide.')
            if type(row['size']) is not int or row['size'] < 0:
                raise ValueError('Taille de version invalide.')
            if not isinstance(row['sha256'], str) or not HEX64.fullmatch(row['sha256']):
                raise ValueError('Empreinte de version invalide.')
            _number(row['created'], 'date de version')
            file_row = by_id.get(row['file_id'])
            if file_row is None:
                raise ValueError('Version rattachée à un fichier absent.')
            if file_row['kind'] != 'file':
                raise ValueError('Version rattachée à un dossier.')
            version_by_id[item] = row
        for row in files:
            if row['kind'] == 'file':
                if not isinstance(row['version'], str) or not IDS.fullmatch(row['version']):
                    raise ValueError('Version courante invalide.')
                current = version_by_id.get(row['version'])
                if current is None or current['file_id'] != row['id']:
                    raise ValueError('Version courante absente.')
                if type(row['size']) is not int or row['size'] != current['size']:
                    raise ValueError('Taille du fichier incohérente.')
                if row['sha256'] != current['sha256']:
                    raise ValueError('Empreinte du fichier incohérente.')
                if not isinstance(row['media_type'], str):
                    raise ValueError('Type de média invalide.')
            else:
                if row['version'] not in (None, ''):
                    raise ValueError('Dossier avec une version.')
                if row['size'] not in (0, None) or row['sha256'] not in (None, ''):
                    raise ValueError('Dossier avec un contenu.')

    # ---------------------------------------------------------------- staging
    def _stage(self, token_dir, views):
        owners_dir = token_dir / 'owners'
        for owner, view in sorted(views.items()):
            personal = owners_dir / owner / 'fichiers-personnels'
            blobs = personal / 'blobs'
            personal.mkdir(parents=True)
            self._apply_acl(personal)
            (personal / 'temp').mkdir()
            blobs.mkdir()
            for version in view['versions']:
                folder = blobs / version['file_id']
                folder.mkdir(exist_ok=True)
                target = folder / version['blob']
                self._within(target, blobs)
                if '_path' in version:
                    self._copy_verified(version['_path'], target, version['size'],
                                        version['sha256'])
                else:
                    with open(target, 'xb') as handle:
                        handle.write(version['_data'])
                        handle.flush()
                        os.fsync(handle.fileno())
                if target.stat().st_size != version['size'] or self._digest(target) != version['sha256']:
                    raise ValueError('Écriture de la version restaurée incohérente.')
            with closing(sqlite3.connect(str(personal / 'index.sqlite3'), timeout=15)) as db:
                db.executescript(SCHEMA)
                db.executemany('INSERT INTO files (' + FILE_COLUMNS + ') VALUES (' + FILE_MARKS + ')',
                               [tuple(row[key] for key in FILE_FIELDS) for row in view['files']])
                db.executemany('INSERT INTO versions (' + VERSION_COLUMNS + ') VALUES (' + VERSION_MARKS + ')',
                               [tuple(row[key] for key in VERSION_FIELDS) for row in view['versions']])
                db.commit()
            (personal / MARKER).write_text(token_dir.name, encoding='utf-8')

    def _apply_owner(self, owner, journal, token_dir):
        state = journal['owners'][owner]
        live = self._personal(owner)
        previous = token_dir / 'previous' / owner / 'fichiers-personnels'
        staged = token_dir / 'owners' / owner / 'fichiers-personnels'
        if state.get('phase') == 'applied':
            return
        live.parent.mkdir(parents=True, exist_ok=True)
        if not staged.exists() and self._restored(live, token_dir):
            state['phase'] = 'applied'
            state['previous'] = bool(state.get('previous') or previous.is_dir())
            self._write_journal(token_dir, journal)
            return
        if not state.get('previous'):
            if live.exists():
                self._no_links(live)
                if not live.is_dir():
                    raise ValueError('Le dossier personnel est invalide.')
                previous.parent.mkdir(parents=True, exist_ok=True)
                if previous.exists():
                    raise RuntimeError('Point de retour déjà présent.')
                self._move(live, previous)
                state['previous'] = True
                self._write_journal(token_dir, journal)
        if not staged.is_dir():
            raise ValueError('Contenu préparé introuvable.')
        if live.exists():
            raise RuntimeError('Dossier personnel déjà présent pendant la publication.')
        self._move(staged, live)
        state['phase'] = 'applied'
        self._write_journal(token_dir, journal)

    def _rollback(self, token_dir, journal):
        journal['state'] = 'recovery'
        try:
            self._write_journal(token_dir, journal)
            for owner in reversed(sorted(journal['owners'])):
                state = journal['owners'][owner]
                live = self._personal(owner)
                previous = token_dir / 'previous' / owner / 'fichiers-personnels'
                restored = self._restored(live, token_dir)
                if previous.is_dir():
                    if live.exists():
                        if not restored:
                            raise RuntimeError('Dossier personnel inattendu pendant le retour.')
                        discard = token_dir / 'discarded' / owner / 'fichiers-personnels'
                        discard.parent.mkdir(parents=True, exist_ok=True)
                        if discard.exists():
                            shutil.rmtree(discard, ignore_errors=True)
                        self._move(live, discard)
                    live.parent.mkdir(parents=True, exist_ok=True)
                    self._move(previous, live)
                elif state.get('previous'):
                    if restored:
                        raise RuntimeError('Point de retour des fichiers personnels manquant.')
                    # The prior content was already put back before a crash.
                elif restored and live.exists():
                    discard = token_dir / 'discarded' / owner / 'fichiers-personnels'
                    discard.parent.mkdir(parents=True, exist_ok=True)
                    if discard.exists():
                        shutil.rmtree(discard, ignore_errors=True)
                    self._move(live, discard)
                state['phase'] = 'pending'
                state['previous'] = False
                journal['state'] = 'recovery'
                self._write_journal(token_dir, journal)
            journal['state'] = 'cancelled'
            self._write_journal(token_dir, journal)
            shutil.rmtree(token_dir, ignore_errors=True)
        except BaseException:
            journal['state'] = 'recovery_failed'
            try:
                self._write_journal(token_dir, journal)
            finally:
                raise RuntimeError('Retour des fichiers personnels incomplet ; '
                                   'contenu conservé et vérification requise.')

    def _cleanup(self, token_dir):
        shutil.rmtree(token_dir, ignore_errors=True)

    def _restored(self, live, token_dir):
        """True when ``live`` is the content published by this restoration."""
        if not live.is_dir():
            return False
        try:
            return (live / MARKER).read_text(encoding='utf-8').strip() == token_dir.name
        except (OSError, UnicodeError):
            return False

    def _needs_rollback(self, token_dir, journal):
        if (token_dir / 'previous').exists() or (token_dir / 'discarded').exists():
            return True
        return any(self._restored(self._personal(owner), token_dir)
                   for owner in journal.get('owners', {}))

    def _strip_markers(self, token_dir, journal):
        for owner in journal.get('owners', {}):
            marker = self._personal(owner) / MARKER
            try:
                if marker.read_text(encoding='utf-8').strip() == token_dir.name:
                    marker.unlink()
            except (OSError, UnicodeError):
                continue

    # ---------------------------------------------------------------- journal
    def _token_dir(self, token):
        if not isinstance(token, str) or not TOKEN.fullmatch(token):
            raise ValueError('Plan de restauration des fichiers personnels invalide.')
        root = self._staging_root()
        path = root / token
        self._within(path, root)
        return path

    def _staging_root(self):
        root = self.home / 'securite' / 'fichiers-personnels-restauration'
        self._within(root, self.home)
        self._no_links(root)
        return root

    def _make_private(self, path):
        path.mkdir(parents=True, exist_ok=True)
        self._no_links(path)
        self._apply_acl(path)

    def _journal_path(self, token_dir):
        return token_dir / 'journal.json'

    def _read_journal(self, token_dir):
        path = self._journal_path(token_dir)
        if not path.is_file():
            raise ValueError('Journal de restauration des fichiers personnels absent.')
        try:
            with open(path, 'r', encoding='utf-8') as handle:
                journal = json.load(handle)
        except (OSError, ValueError):
            raise ValueError('Journal de restauration des fichiers personnels illisible.') from None
        if (not isinstance(journal, dict) or journal.get('token') != token_dir.name
                or not isinstance(journal.get('owners'), dict)
                or journal.get('state') not in
                ('prepared', 'applying', 'applied', 'failed', 'recovery',
                 'recovery_failed', 'cancelled', 'committed')):
            raise ValueError('Journal de restauration des fichiers personnels invalide.')
        return journal

    def _write_journal(self, token_dir, journal):
        path = self._journal_path(token_dir)
        temporary = path.with_suffix('.json.tmp')
        with open(temporary, 'w', encoding='utf-8') as handle:
            json.dump(journal, handle, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)

    def _load_plan(self, plan):
        if not isinstance(plan, dict) or set(plan) != {'format', 'token', 'owners'}:
            raise ValueError('Plan de restauration des fichiers personnels invalide.')
        if plan.get('format') != FORMAT or not isinstance(plan.get('owners'), list):
            raise ValueError('Plan de restauration des fichiers personnels invalide.')
        token_dir = self._token_dir(plan['token'])
        if not token_dir.is_dir():
            raise ValueError('Restauration des fichiers personnels introuvable.')
        journal = self._read_journal(token_dir)
        if sorted(plan['owners']) != sorted(journal['owners']):
            raise ValueError('Plan de restauration des fichiers personnels incohérent.')
        return plan['token'], token_dir, journal

    def _global_committed(self):
        path = self.home / 'securite' / 'restauration.json'
        try:
            with open(path, 'r', encoding='utf-8') as handle:
                state = json.load(handle)
        except (OSError, ValueError):
            return False
        return isinstance(state, dict) and state.get('state') == 'completed'

    def _recover_once(self):
        if self._recovered:
            return
        self.restore_recover()

    # ---------------------------------------------------------------- helpers
    def _owners(self, owner_ids):
        if owner_ids is None or isinstance(owner_ids, (str, bytes)):
            raise ValueError('Liste des propriétaires personnels invalide.')
        owners = set(owner_ids)
        if len(owners) > MAX_OWNERS:
            raise ValueError('Instantané des fichiers personnels invalide (propriétaires).')
        for owner in owners:
            if not isinstance(owner, str) or not IDENTITY.fullmatch(owner):
                raise ValueError('Identifiant de dossier personnel invalide.')
        return owners

    def _personal(self, owner):
        if not isinstance(owner, str) or not IDENTITY.fullmatch(owner):
            raise ValueError('Identifiant de dossier personnel invalide.')
        personal = self.home / 'donnees-clients' / owner / 'fichiers-personnels'
        self._within(personal, self.home / 'donnees-clients')
        return personal

    @staticmethod
    def _counts(files, versions):
        return {'active': sum(1 for row in files
                              if row['kind'] == 'file' and row['trashed'] is None),
                'versions': len(versions),
                'trash': sum(1 for row in files if row['trashed'] is not None)}

    @staticmethod
    def _revision(files, versions):
        stamps = [row['updated'] for row in files] + [row['created'] for row in versions]
        if not stamps:
            return 0
        return max(0, int(round(max(stamps) * 1000)))

    @staticmethod
    def _encode(raw):
        return base64.b64encode(raw).decode('ascii')

    @staticmethod
    def _digest(path):
        digest = hashlib.sha256()
        with open(path, 'rb') as handle:
            while block := handle.read(256 * 1024):
                digest.update(block)
        return digest.hexdigest()

    @staticmethod
    def _move(source, target):
        if target.exists():
            raise RuntimeError('Destination de restauration déjà occupée.')
        os.rename(source, target)

    @staticmethod
    def _reparse(path):
        try:
            info = os.lstat(path)
        except FileNotFoundError:
            return False
        if stat.S_ISLNK(info.st_mode):
            return True
        return bool(getattr(info, 'st_file_attributes', 0) & FILE_ATTRIBUTE_REPARSE_POINT)

    def _no_links(self, path):
        current = Path(path)
        stop = self.home
        while True:
            if self._reparse(current):
                raise ValueError('Les liens et jonctions sont refusés dans Mes fichiers.')
            if current == stop or current.parent == current:
                return
            current = current.parent

    @staticmethod
    def _within(path, root):
        try:
            value = os.path.abspath(str(path))
            boundary = os.path.abspath(str(root))
        except (TypeError, ValueError):
            raise ValueError('Chemin des fichiers personnels invalide.') from None
        if os.path.commonpath([value, boundary]) != boundary:
            raise ValueError('Chemin des fichiers personnels hors du dossier autorisé.')

    def _apply_acl(self, path):
        callback = getattr(self.service, 'acl', None)
        if callback is None:
            from personal_files import default_acl
            callback = default_acl
        callback(path)
