"""Portable snapshots of Kiara's dedicated Hermes state, never personal Hermes.

The caller must quiesce Kiara runs and the Hermes gateway while collecting files,
and close the gateway and integration databases before restoring. Archives are
plaintext mappings intended ONLY for Kiara's existing encrypted backup envelope.
"""
from __future__ import annotations

import base64
from contextlib import closing
import hashlib
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import shutil
import sqlite3
import stat
import tempfile
import time

from backup_stream import MAX_LOGICAL_BYTES, copy_stream, require_free_space, stream_hash
from wg_crypto import private_directory, protect

MAX_FILE = 144 * 1024 * 1024
MAX_TOTAL = 144 * 1024 * 1024
MAX_FILES = 8192
# The file-backed format streams records and no longer needs the legacy 144 MiB
# ceiling; align each file and the multi-account root total with the physical
# archive bound instead of a lower figure that would truncate large log roots.
MAX_STREAM_TOTAL = MAX_LOGICAL_BYTES
MAX_STREAM_FILE = MAX_LOGICAL_BYTES
EXPORT_PREFIX = '.hermes-fred-export-'
ROOT_FILES = frozenset({'config.yaml', '.no-bundled-skills', 'SOUL.md', 'profile.yaml',
                        'active_profile', 'integration.sqlite3', 'accounts.sqlite3', 'secrets.dpapi',
                        'registry.sqlite3', 'integration.json', 'gateway-config.json', 'fred-integration.db', 'runs_idempotency.db'})
PROFILE_FILES = frozenset({'config.yaml', '.no-bundled-skills', 'profile.yaml',
                           'SOUL.md', 'AGENTS.md', 'state.db', 'projects.db'})
PROFILE_DIRS = frozenset({'memories', 'sessions', 'skills', 'plans', 'workspace'})
PROFILE_RE = re.compile(r'fred-([a-f0-9]{16})')
WINDOWS_RESERVED = re.compile(r'(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?', re.I)


def _parts(name):
    if not isinstance(name, str) or len(name) > 700 or '\\' in name:
        raise ValueError('Chemin de sauvegarde Hermes invalide.')
    path = PurePosixPath(name)
    parts = path.parts
    if (not parts or path.is_absolute() or path.as_posix() != name or
            any(p in ('.', '..') or p.endswith((' ', '.')) or WINDOWS_RESERVED.fullmatch(p) or
                re.search(r'[<>:"|?*\x00-\x1f]', p) for p in parts)):
        raise ValueError('Chemin de sauvegarde Hermes invalide.')
    return parts


def _allowed(name, owners, root_files):
    parts = _parts(name)
    if len(parts) == 1:
        return parts[0] in root_files
    if len(parts) < 3 or parts[0] != 'profiles':
        return False
    match = PROFILE_RE.fullmatch(parts[1])
    if not match or match[1] not in owners:
        return False
    return (len(parts) == 3 and parts[2] in PROFILE_FILES) or (len(parts) > 3 and parts[2] in PROFILE_DIRS)


def _linked(path):
    return path.is_symlink() or (hasattr(path, 'is_junction') and path.is_junction())


def _remove_stage(path, parent):
    if path.resolve().parent != parent.resolve() or not path.name.startswith('.hermes-fred-restore-') or _linked(path):
        raise ValueError('Répertoire temporaire Hermes hors du périmètre prévu.')
    shutil.rmtree(path)


def _checked(root, name):
    path = root
    for component in _parts(name):
        path = path / component
        if _linked(path):
            raise ValueError('Lien de fichiers interdit dans la sauvegarde Hermes.')
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError('Chemin hors de l’espace Hermes Kiara.')
    return path


SECRET_COLUMNS = (('hermes_bindings', 'secrets'), ('hermes_settings', 'secret'))


def _rewrap(db, decrypt):
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for table, column in SECRET_COLUMNS:
        if table not in tables: continue
        columns = {r[1] for r in db.execute('PRAGMA table_info(' + table + ')')}
        if column not in columns: raise ValueError('Schéma des secrets Hermes incompatible.')
        for identity, raw in db.execute('SELECT rowid,' + column + ' FROM ' + table).fetchall():
            if raw is None: continue
            if not isinstance(raw, bytes) or not 1 <= len(raw) <= 65536:
                raise ValueError('Secret Hermes sauvegardé invalide.')
            db.execute('UPDATE ' + table + ' SET ' + column + '=? WHERE rowid=?',
                       (protect(raw, decrypt=decrypt), identity))
    if not decrypt and 'agent_runs' in tables:
        columns = {r[1] for r in db.execute('PRAGMA table_info(agent_runs)')}
        if 'state' in columns:
            db.execute("UPDATE agent_runs SET state='interrupted' WHERE state NOT IN ('completed','failed','cancelled','interrupted')")


def _snapshot(path):
    """SQLite's backup API includes committed WAL data without copying sidecars."""
    started = time.monotonic()
    def progress(status, remaining, total):
        if time.monotonic() - started > 10:
            raise ValueError('Base Hermes occupée ; réessayez la sauvegarde.')
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=5)) as source:
        with closing(sqlite3.connect(':memory:')) as destination:
            source.backup(destination, pages=256, progress=progress, sleep=.05)
            if destination.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                raise ValueError('Base Hermes endommagée ; sauvegarde refusée.')
            if path.name == 'fred-integration.db': _rewrap(destination, decrypt=True)
            destination.commit()
            destination.execute('VACUUM')
            raw = destination.serialize()
            # A standalone snapshot must not depend on a WAL sidecar.
            return raw[:18] + b'\x01\x01' + raw[20:]


def _validate_database(raw, owners=None, registry=False):
    if not raw.startswith(b'SQLite format 3\x00'):
        raise ValueError('Base Hermes sauvegardée invalide.')
    with closing(sqlite3.connect(':memory:')) as db:
        try:
            db.deserialize(raw)
            if db.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                raise ValueError('Base Hermes sauvegardée endommagée.')
            if registry:
                for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
                    if not re.fullmatch('[a-zA-Z0-9_]+', table): raise ValueError('Schéma Hermes invalide.')
                    columns = {r[1] for r in db.execute('PRAGMA table_info(' + table + ')')}
                    if 'owner' in columns:
                        identities = {r[0] for r in db.execute('SELECT DISTINCT owner FROM ' + table)}
                        if identities - owners: raise ValueError('Registre Hermes contenant un accès inconnu.')
                tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                for table, column in SECRET_COLUMNS:
                    if table in tables:
                        for (secret,) in db.execute('SELECT ' + column + ' FROM ' + table):
                            if secret is not None and (not isinstance(secret, bytes) or not 1 <= len(secret) <= 65536):
                                raise ValueError('Secret Hermes sauvegardé invalide.')
        except sqlite3.Error:
            raise ValueError('Base Hermes sauvegardée invalide.') from None


class FileEntry:
    """One staged file of a file-backed Hermes package."""

    __slots__ = ('name', 'path', 'kind', 'size', 'sha256')

    def __init__(self, name, path, kind, size, sha256):
        self.name = name
        self.path = Path(path)
        self.kind = kind
        self.size = size
        self.sha256 = sha256


class FilePackage:
    """Explicitly typed, Path-backed Hermes package for the streaming format."""

    version = 2

    def __init__(self, root, files):
        self.root = Path(root)
        self.files = dict(files)

    def __len__(self):
        return len(self.files)

    def summary(self):
        return {'files': len(self.files), 'bytes': sum(entry.size for entry in self.files.values())}


def _snapshot_to(source, destination):
    """Write a standalone SQLite snapshot to ``destination`` without buffering it."""
    started = time.monotonic()
    def progress(status, remaining, total):
        if time.monotonic() - started > 10:
            raise ValueError('Base Hermes occupée ; réessayez la sauvegarde.')
    with closing(sqlite3.connect(source.resolve().as_uri() + '?mode=ro', uri=True, timeout=5)) as db:
        with closing(sqlite3.connect(destination)) as out:
            db.backup(out, pages=256, progress=progress, sleep=.05)
            if out.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                raise ValueError('Base Hermes endommagée ; sauvegarde refusée.')
            if source.name == 'fred-integration.db': _rewrap(out, decrypt=True)
            out.commit()
            out.execute('PRAGMA secure_delete=ON')
            out.execute('VACUUM')
    for suffix in ('-wal', '-shm'):
        Path(str(destination) + suffix).unlink(missing_ok=True)
    with Path(destination).open('r+b') as stream:
        stream.seek(18); stream.write(b'\x01\x01'); stream.flush(); os.fsync(stream.fileno())


def _validate_database_file(path, owners=None, registry=False):
    try:
        with closing(sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True, timeout=5)) as db:
            if db.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                raise ValueError('Base Hermes sauvegardée endommagée.')
            if not registry:
                return
            for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
                if not re.fullmatch('[a-zA-Z0-9_]+', table): raise ValueError('Schéma Hermes invalide.')
                columns = {r[1] for r in db.execute('PRAGMA table_info(' + table + ')')}
                if 'owner' in columns:
                    identities = {r[0] for r in db.execute('SELECT DISTINCT owner FROM ' + table)}
                    if identities - owners: raise ValueError('Registre Hermes contenant un accès inconnu.')
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            for table, column in SECRET_COLUMNS:
                if table in tables:
                    for (secret,) in db.execute('SELECT ' + column + ' FROM ' + table):
                        if secret is not None and (not isinstance(secret, bytes) or not 1 <= len(secret) <= 65536):
                            raise ValueError('Secret Hermes sauvegardé invalide.')
    except sqlite3.Error:
        raise ValueError('Base Hermes sauvegardée invalide.') from None


class HermesBackup:
    def __init__(self, root, root_files=ROOT_FILES):
        self.root = Path(root).absolute()
        # This deliberately cannot be pointed at ~/.hermes or the installation.
        if self.root.name != 'hermes-fred' or _linked(self.root):
            raise ValueError('La sauvegarde doit cibler la racine dédiée hermes-fred.')
        self.root_files = frozenset(root_files)
        if any(len(_parts(name)) != 1 for name in self.root_files):
            raise ValueError('Liste de fichiers racine Hermes invalide.')

    @staticmethod
    def _owners(owners):
        owners = set(owners)
        if len(owners) > 10000 or any(not isinstance(o, str) or not re.fullmatch('[a-f0-9]{16}', o) for o in owners):
            raise ValueError('Identités Kiara de sauvegarde invalides.')
        return owners

    def _candidates(self, owners):
        _checked(self.root, 'config.yaml')
        candidates = [name for name in sorted(self.root_files) if (self.root / name).exists()]
        for owner in sorted(owners):
            directory = _checked(self.root, 'profiles/fred-' + owner)
            if not directory.exists():
                continue
            for current, directories, names in os.walk(directory, followlinks=False):
                for child in list(directories):
                    child_path = Path(current) / child
                    if _linked(child_path):
                        raise ValueError('Lien interdit dans un profil Hermes Kiara.')
                    relative = child_path.relative_to(directory)
                    if relative.parts[0] not in PROFILE_DIRS:
                        directories.remove(child)
                for name in names:
                    relative = (Path(current) / name).relative_to(self.root).as_posix()
                    if _allowed(relative, owners, self.root_files):
                        candidates.append(relative)
        return candidates

    def export(self, owners):
        owners = self._owners(owners); files = {}; total = 0
        if not self.root.exists():
            return {'version': 1, 'files': files}
        for name in self._candidates(owners):
            path = _checked(self.root, name)
            metadata = path.stat()
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > MAX_FILE:
                raise ValueError('Fichier Hermes trop volumineux ou non régulier.')
            if path.suffix in ('.db', '.sqlite3'):
                raw = _snapshot(path); kind = 'registry' if path.name == 'fred-integration.db' else 'sqlite'
            else:
                raw = path.read_bytes(); kind = 'dpapi' if path.suffix == '.dpapi' else 'file'
                after = path.stat()
                if (metadata.st_size, metadata.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                    raise ValueError('Profil Hermes modifié pendant la sauvegarde ; réessayez.')
                if kind == 'dpapi': raw = protect(raw, decrypt=True)
            total += len(raw)
            if len(raw) > MAX_FILE or total > MAX_TOTAL or len(files) >= MAX_FILES:
                raise ValueError('Limite de sauvegarde Hermes atteinte (144 Mo).')
            files[name] = {'kind': kind, 'sha256': hashlib.sha256(raw).hexdigest(),
                           'bytes': len(raw), 'data': base64.b64encode(raw).decode('ascii')}
        return {'version': 1, 'files': files}

    def export_to(self, staging_dir, owners):
        """Stream a file-backed package into a dedicated private staging folder."""
        owners = self._owners(owners)
        staging = Path(staging_dir).absolute()
        staging.mkdir(parents=True, exist_ok=True)
        root = staging / (EXPORT_PREFIX + secrets.token_hex(8))
        private_directory(root)
        try:
            entries = {}; total = 0
            candidates = self._candidates(owners) if self.root.exists() else []
            for name in candidates:
                source = _checked(self.root, name)
                metadata = source.stat()
                if not stat.S_ISREG(metadata.st_mode) or _linked(source) or metadata.st_size > MAX_STREAM_FILE:
                    raise ValueError('Fichier Hermes trop volumineux ou non régulier.')
                target = _checked(root, name)
                target.parent.mkdir(parents=True, exist_ok=True)
                require_free_space(target.parent, metadata.st_size,
                                   'Espace disque insuffisant pour la sauvegarde Hermes.')
                if source.suffix in ('.db', '.sqlite3'):
                    _snapshot_to(source, target)
                    kind = 'registry' if source.name == 'fred-integration.db' else 'sqlite'
                else:
                    kind = 'dpapi' if source.suffix == '.dpapi' else 'file'
                    if kind == 'dpapi':
                        if metadata.st_size > MAX_FILE:
                            raise ValueError('Secret Hermes trop volumineux.')
                        raw = source.read_bytes()
                        after = source.stat()
                        if (metadata.st_size, metadata.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                            raise ValueError('Profil Hermes modifié pendant la sauvegarde ; réessayez.')
                        with target.open('wb') as stream:
                            stream.write(protect(raw, decrypt=True)); stream.flush(); os.fsync(stream.fileno())
                    else:
                        copy_stream(source, target, limit=MAX_STREAM_FILE)
                size, digest = stream_hash(target)
                total += size
                if size > MAX_STREAM_FILE or total > MAX_STREAM_TOTAL or len(entries) >= MAX_FILES:
                    raise ValueError('Limite de sauvegarde Hermes atteinte (%d Go).' % (MAX_STREAM_TOTAL // 1024 ** 3))
                entries[name] = FileEntry(name, target, kind, size, digest)
            return FilePackage(root, entries)
        except BaseException:
            shutil.rmtree(root, ignore_errors=True)
            raise

    def validate_files(self, package, owners):
        """Validate a file-backed package without loading its files in memory."""
        owners = self._owners(owners)
        if (not isinstance(package, FilePackage) or package.version != 2 or
                len(package.files) > MAX_FILES or _linked(package.root) or not package.root.is_dir()):
            raise ValueError('Sauvegarde Hermes invalide.')
        validated = {}; total = 0; folded = set()
        for name, entry in package.files.items():
            if not _allowed(name, owners, self.root_files) or name.casefold() in folded:
                raise ValueError('Fichier Hermes absent du périmètre Kiara.')
            folded.add(name.casefold())
            if not isinstance(entry, FileEntry) or entry.name != name:
                raise ValueError('Fichier Hermes sauvegardé invalide.')
            suffix = PurePosixPath(name).suffix
            kind = ('registry' if name == 'fred-integration.db' else 'dpapi' if suffix == '.dpapi' else
                    'sqlite' if suffix in ('.db', '.sqlite3') else 'file')
            if entry.kind != kind:
                raise ValueError('Type de fichier Hermes sauvegardé invalide.')
            target = _checked(package.root, name)
            if _linked(entry.path) or not entry.path.is_file() or entry.path.resolve() != target.resolve():
                raise ValueError('Fichier Hermes sauvegardé hors du dossier prévu.')
            size = entry.path.stat().st_size
            if type(entry.size) is not int or size != entry.size or size > MAX_STREAM_FILE:
                raise ValueError('Fichier Hermes sauvegardé invalide.')
            if kind == 'dpapi' and size > MAX_FILE:
                raise ValueError('Secret Hermes sauvegardé invalide.')
            total += size
            if total > MAX_STREAM_TOTAL:
                raise ValueError('Limite de sauvegarde Hermes atteinte (%d Go).' % (MAX_STREAM_TOTAL // 1024 ** 3))
            if stream_hash(entry.path)[1] != entry.sha256:
                raise ValueError('Intégrité de fichier Hermes sauvegardé invalide.')
            if kind in ('sqlite', 'registry'):
                _validate_database_file(entry.path, owners, registry=kind == 'registry')
            validated[name] = FileEntry(name, entry.path, kind, size, entry.sha256)
        return FilePackage(package.root, validated)

    def restore_files(self, package, owners):
        """Install a validated file-backed package, replacing a closed root."""
        validated = self.validate_files(package, owners)
        self.root.parent.mkdir(parents=True, exist_ok=True)
        if _linked(self.root) or self.root.resolve() == self.root.parent.resolve():
            raise ValueError('Racine de restauration Hermes invalide.')
        stage = Path(tempfile.mkdtemp(prefix='.hermes-fred-restore-', dir=self.root.parent))
        previous = self.root.parent / (stage.name + '-previous')
        try:
            private_directory(stage)
            total = 0
            require_free_space(stage, sum(entry.size for entry in validated.files.values()),
                               'Espace disque insuffisant pour restaurer Hermes.')
            for name, entry in sorted(validated.files.items()):
                target = _checked(stage, name)
                target.parent.mkdir(parents=True, exist_ok=True)
                if entry.kind == 'registry':
                    copy_stream(entry.path, target, limit=MAX_STREAM_FILE)
                    with closing(sqlite3.connect(target)) as db:
                        _rewrap(db, decrypt=False)
                        db.execute('PRAGMA secure_delete=ON'); db.commit(); db.execute('VACUUM')
                elif entry.kind == 'dpapi':
                    raw = entry.path.read_bytes()
                    with target.open('wb') as stream:
                        stream.write(protect(raw)); stream.flush(); os.fsync(stream.fileno())
                else:
                    copy_stream(entry.path, target, limit=MAX_STREAM_FILE)
                total += entry.size
            if self.root.exists(): os.replace(self.root, previous)
            try: os.replace(stage, self.root)
            except BaseException:
                if previous.exists(): os.replace(previous, self.root)
                raise
            if previous.exists(): _remove_stage(previous, self.root.parent)
        finally:
            if stage.exists(): _remove_stage(stage, self.root.parent)
        return {'files': len(validated.files), 'bytes': total}

    def validate(self, package, owners):
        owners = self._owners(owners)
        if (not isinstance(package, dict) or set(package) != {'version', 'files'} or package.get('version') != 1 or
                not isinstance(package.get('files'), dict) or len(package['files']) > MAX_FILES):
            raise ValueError('Sauvegarde Hermes invalide.')
        decoded = {}; total = 0; folded = set()
        for name, value in package['files'].items():
            if not _allowed(name, owners, self.root_files) or name.casefold() in folded:
                raise ValueError('Fichier Hermes absent du périmètre Kiara.')
            folded.add(name.casefold())
            if (not isinstance(value, dict) or set(value) != {'kind', 'sha256', 'bytes', 'data'} or
                    type(value.get('bytes')) is not int or not 0 <= value['bytes'] <= MAX_FILE or
                    not isinstance(value.get('data'), str) or len(value['data']) > (MAX_FILE * 4 // 3 + 4)):
                raise ValueError('Fichier Hermes sauvegardé invalide.')
            suffix = PurePosixPath(name).suffix
            kind = ('registry' if name == 'fred-integration.db' else 'dpapi' if suffix == '.dpapi' else
                    'sqlite' if suffix in ('.db', '.sqlite3') else 'file')
            if value.get('kind') != kind:
                raise ValueError('Type de fichier Hermes sauvegardé invalide.')
            try: raw = base64.b64decode(value['data'], validate=True)
            except (ValueError, TypeError): raise ValueError('Encodage de fichier Hermes invalide.') from None
            total += len(raw)
            if (len(raw) != value['bytes'] or total > MAX_TOTAL or
                    hashlib.sha256(raw).hexdigest() != value.get('sha256')):
                raise ValueError('Intégrité de fichier Hermes sauvegardé invalide.')
            if kind in ('sqlite', 'registry'):
                _validate_database(raw, owners, registry=kind == 'registry')
            decoded[name] = raw
        return decoded

    def restore(self, package, owners):
        """Replace a CLOSED dedicated root; rollback journal is owned by Kiara."""
        decoded = self.validate(package, owners)
        self.root.parent.mkdir(parents=True, exist_ok=True)
        if _linked(self.root) or self.root.resolve() == self.root.parent.resolve():
            raise ValueError('Racine de restauration Hermes invalide.')
        stage = Path(tempfile.mkdtemp(prefix='.hermes-fred-restore-', dir=self.root.parent))
        previous = self.root.parent / (stage.name + '-previous')
        try:
            private_directory(stage)
            for name, raw in decoded.items():
                path = _checked(stage, name)
                path.parent.mkdir(parents=True, exist_ok=True)
                kind = package['files'][name]['kind']
                if kind == 'registry':
                    with closing(sqlite3.connect(':memory:')) as db:
                        db.deserialize(raw); _rewrap(db, decrypt=False); db.commit(); raw = db.serialize()
                path.write_bytes(protect(raw) if kind == 'dpapi' else raw)
            if self.root.exists(): os.replace(self.root, previous)
            try: os.replace(stage, self.root)
            except BaseException:
                if previous.exists(): os.replace(previous, self.root)
                raise
            if previous.exists(): _remove_stage(previous, self.root.parent)
        finally:
            if stage.exists(): _remove_stage(stage, self.root.parent)
        return {'files': len(decoded), 'bytes': sum(map(len, decoded.values()))}
