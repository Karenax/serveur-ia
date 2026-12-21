"""Private per-account file storage for Kiara ("Mes fichiers").

The service is independent from the HTTP surface: the Windows client, the private
web portal and the backup procedure consume the same methods. Every operation
derives the owner from the authenticated access; no caller-supplied owner is
accepted. Display names are metadata only, so blobs are located from immutable
identifiers and never from a user name.

Uploads are written to a private temporary area, scanned, then published in one
replace. A failure, an interrupted transfer or a concurrent edit leaves the
previous version untouched.
"""

from __future__ import annotations

import hashlib
import os
import re
import secrets
import shutil
import sqlite3
import stat
import subprocess
import threading
import time
from contextlib import closing
from pathlib import Path

MAX_NAME = 255
OWNER = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,119}\Z')
IDS = re.compile(r'[0-9a-f]{32}\Z')
FORBIDDEN_NAME = set('<>:"/\\|?*')
RESERVED_NAMES = {
    'CON', 'PRN', 'AUX', 'NUL',
    *(f'COM{i}' for i in range(1, 10)),
    *(f'LPT{i}' for i in range(1, 10)),
}
CHUNK = 256 * 1024
FILE_ATTRIBUTE_REPARSE_POINT = getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400)


class PersonalFileError(ValueError):
    """Base error, also a ``ValueError`` so chat adapters fail closed."""


class Denied(PersonalFileError):
    """The access is suspended, expired or revoked."""


class FileMissing(PersonalFileError):
    """Unknown, trashed or already purged item."""


class NameConflict(PersonalFileError):
    def __init__(self, item=None):
        self.item = item
        super().__init__('Un fichier ou un dossier porte déjà ce nom.')


class VersionConflict(PersonalFileError):
    def __init__(self, current=None):
        self.current = current
        super().__init__('Le fichier a changé depuis son chargement. Rechargez-le avant de recommencer.')


class QuotaExceeded(PersonalFileError):
    def __init__(self, usage=None):
        self.usage = usage
        super().__init__('Le quota de Mes fichiers est atteint.')


class CapacityExceeded(PersonalFileError):
    def __init__(self):
        super().__init__('L’espace réservé aux fichiers personnels est plein sur le serveur.')


class PayloadTooLarge(PersonalFileError):
    def __init__(self, maximum):
        super().__init__(f'Fichier trop volumineux (maximum {maximum} octets).')


class IncompleteTransfer(PersonalFileError):
    def __init__(self):
        super().__init__('Transfert incomplet : aucun fichier n’a été publié.')


class ScanBlocked(PersonalFileError):
    def __init__(self, reference=''):
        self.reference = reference
        super().__init__('Le fichier a été bloqué par le contrôle antivirus.')


class ScanUnavailable(PersonalFileError):
    def __init__(self, reference=''):
        self.reference = reference
        super().__init__('Le contrôle antivirus est indisponible : le fichier n’a pas été publié.')


class IntegrityFailure(PersonalFileError):
    def __init__(self):
        super().__init__('Le fichier stocké est altéré ou incomplet.')


class Busy(PersonalFileError):
    def __init__(self):
        super().__init__('Trop de transferts simultanés. Réessayez dans un instant.')


def valid_name(name):
    """Windows-safe display name, independent from the stored blob name."""
    if not isinstance(name, str) or not 1 <= len(name) <= MAX_NAME:
        raise ValueError('Nom de fichier attendu, entre 1 et 255 caractères.')
    if name in ('.', '..') or any(ord(c) < 32 or ord(c) == 127 for c in name):
        raise ValueError('Ce nom contient des caractères interdits.')
    if any(c in FORBIDDEN_NAME for c in name):
        raise ValueError('Ce nom contient des caractères interdits : < > : " / \\ | ? *.')
    if name != name.rstrip(' .'):
        raise ValueError('Un nom ne peut pas se terminer par un espace ou un point.')
    if name.split('.')[0].upper() in RESERVED_NAMES:
        raise ValueError('Ce nom est réservé par Windows.')
    return name


def _is_reparse(path):
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return False
    if stat.S_ISLNK(info.st_mode):
        return True
    return bool(getattr(info, 'st_file_attributes', 0) & FILE_ATTRIBUTE_REPARSE_POINT)


def _no_links(path):
    """Refuse links and junctions anywhere below the account directory."""
    current = path
    while True:
        if _is_reparse(current):
            raise ValueError('Les liens et jonctions sont refusés dans Mes fichiers.')
        if current.name == 'donnees-clients' or current.parent == current:
            return
        current = current.parent


def _windows_sid():
    try:
        done = subprocess.run(
            ['whoami', '/user', '/fo', 'csv', '/nh'], capture_output=True, text=True,
            timeout=15, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        value = done.stdout.strip().strip('"').rsplit(',', 1)[-1].strip().strip('"')
        if done.returncode == 0 and re.fullmatch(r'S-\d-(?:\d+-)+\d+', value):
            return value
    except (OSError, subprocess.SubprocessError):
        pass
    return None


_ACL_LOCK = threading.Lock()
_ACL_SID = None


def default_acl(path):
    """Restrict a personal directory to its Windows owner, SYSTEM and admins."""
    if os.name != 'nt':
        try:
            os.chmod(path, 0o700)
        except OSError:
            pass
        return
    global _ACL_SID
    with _ACL_LOCK:
        if _ACL_SID is None:
            _ACL_SID = _windows_sid()
        sid = _ACL_SID
    if not sid:
        raise ValueError('Impossible de déterminer le propriétaire du dossier personnel.')
    done = subprocess.run(
        ['icacls', str(path), '/inheritance:r', '/grant:r',
         f'*{sid}:(OI)(CI)F', '*S-1-5-18:(OI)(CI)F', '*S-1-5-32-544:(OI)(CI)F',
         '/T', '/C', '/Q'],
        capture_output=True, text=True, timeout=60,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if done.returncode != 0:
        raise ValueError('Impossible d’appliquer les droits privés au dossier personnel.')


class DefenderScanner:
    """Microsoft Defender command-line scan.

    Microsoft documents exit code 2 as ambiguous: it can mean a detected threat
    or an analysis error. A plain code 0 can also follow a remediation when
    ``-DisableRemediation`` is absent. This scanner always asks Defender not to
    remediate, and only reports a real detection when the output carries a
    usable threat line. Everything else, including a timeout, a missing engine
    or an unreadable result, is ``indeterminate`` and is never published.
    """

    CLEAN = 0
    THREAT = 2
    EVIDENCE = re.compile(r'''
        ^ \s* threat \s+ information
      | \b(?:found|detected|détecté|trouvé) \s+ [1-9] \d* \s+
            (?:threats?|menaces?|malwares?|vir(?:us|uses)|trojans?|troyens?)
      | \b(?:threat|menace|malware|virus|trojan|troyen)\b [^\n]{0,40}
            \b(?:found|detected|détecté|trouvé)\b
    ''', re.IGNORECASE | re.VERBOSE | re.MULTILINE)
    REMEDIATION = re.compile(
        r'(?i)\b(?:remediat\w*|remédiat\w*|quarantin\w*|déplac\w*|supprim\w*)\b')

    def __init__(self, executable=None, timeout=180):
        self.executable = executable
        self.timeout = timeout

    def find(self):
        if self.executable:
            return self.executable
        if os.name != 'nt':
            return None
        candidates = [Path(os.environ.get('ProgramFiles', r'C:\Program Files'))
                      / 'Windows Defender' / 'MpCmdRun.exe']
        platform = Path(os.environ.get('ProgramData', r'C:\ProgramData')) \
            / 'Microsoft' / 'Windows Defender' / 'Platform'
        try:
            versions = sorted((p for p in platform.iterdir() if p.is_dir()),
                              key=lambda p: p.name, reverse=True)
        except OSError:
            versions = []
        candidates.extend(v / 'MpCmdRun.exe' for v in versions)
        return next((str(p) for p in candidates if p.is_file()), None)

    def scan(self, path):
        executable = self.find()
        if not executable:
            return 'indeterminate'
        try:
            done = subprocess.run(
                [executable, '-Scan', '-ScanType', '3', '-File', str(path),
                 '-DisableRemediation'],
                capture_output=True, text=True, timeout=self.timeout,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except (OSError, subprocess.SubprocessError):
            return 'indeterminate'
        output = (done.stdout or '') + '\n' + (done.stderr or '')
        evidence = bool(self.EVIDENCE.search(output))
        remediated = bool(self.REMEDIATION.search(output))
        if done.returncode == self.CLEAN:
            # A remediation, or any threat line, makes the nominal code unsafe.
            if remediated or evidence:
                return 'infected' if evidence else 'indeterminate'
            return 'clean'
        if done.returncode == self.THREAT:
            # Code 2 alone is ambiguous: only an explicit threat line counts.
            return 'infected' if evidence else 'indeterminate'
        return 'indeterminate'


class PersonalFiles:
    # Align with the private-space policy already applied to Projects:
    # 20 GiB per access and 80 GiB for the whole server. A single file has no
    # distinct ceiling: it is bounded by these quotas, not by an extra limit.
    CAPACITY_BYTES = 80 * 1024 ** 3
    QUOTA_BYTES = 20 * 1024 ** 3
    MAX_VERSIONS = 0
    TRASH_DAYS = 30
    MAX_DEPTH = 32
    CONCURRENT_UPLOADS = 2

    def __init__(self, home, valid_owner=None, *, scanner=None, acl=None,
                 quota_bytes=QUOTA_BYTES, max_file_bytes=None,
                 max_versions=MAX_VERSIONS, trash_days=TRASH_DAYS,
                 max_depth=MAX_DEPTH, max_concurrent_uploads=CONCURRENT_UPLOADS,
                 capacity_bytes=CAPACITY_BYTES):
        self.home = Path(home)
        self.valid_owner = valid_owner
        self.scanner = scanner
        self.acl = acl
        self.quota_bytes = quota_bytes
        self.max_file_bytes = max_file_bytes
        self.max_versions = max_versions
        self.trash_days = trash_days
        self.max_depth = max_depth
        self.max_concurrent_uploads = max_concurrent_uploads
        self.capacity_bytes = capacity_bytes
        self.lock = threading.RLock()
        self._locks = {}
        self._ready = set()
        self._active = {}
        self._reserved_bytes = 0
        self._backup_service = None
        self._next_trash_cleanup = 0
        # Resolve interrupted restoration journals before requests are accepted.
        # Recovery only uses the owner ids recorded in the journal, so a revoked
        # account is neither queried through valid_owner nor modified.
        self.restore_recover()

    # ------------------------------------------------------------------ storage
    def _check_owner(self, owner):
        if (not isinstance(owner, str) or not OWNER.fullmatch(owner)
                or owner.upper() in RESERVED_NAMES):
            raise Denied('Accès Kiara refusé.')
        if self.valid_owner is not None and not self.valid_owner(owner):
            raise Denied('Accès Kiara désactivé.')

    def _owner_lock(self, owner):
        with self.lock:
            return self._locks.setdefault(owner, threading.RLock())

    def root(self, owner):
        self._check_owner(owner)
        base = self.home / 'donnees-clients' / owner
        personal = base / 'fichiers-personnels'
        with self._owner_lock(owner):
            if owner in self._ready and personal.is_dir():
                return personal
            _no_links(personal)
            if personal.exists() and not personal.is_dir():
                raise ValueError('Le dossier personnel est invalide.')
            created = []
            first = not (personal / 'index.sqlite3').exists()
            # The private ACL is applied before the blob and temporary areas
            # exist, so no deposited byte can be inherited with broader rights.
            for path in (base, personal):
                if path.exists() and not path.is_dir():
                    raise ValueError('Le dossier personnel est invalide.')
                if not path.exists():
                    path.mkdir(mode=0o700, parents=path is base, exist_ok=True)
                    created.append(path)
            if created or first:
                (self.acl or default_acl)(personal)
            for path in (personal / 'blobs', personal / 'temp'):
                if path.exists() and not path.is_dir():
                    raise ValueError('Le dossier personnel est invalide.')
                if not path.exists():
                    path.mkdir(mode=0o700, exist_ok=True)
                    created.append(path)
            self._schema(personal)
            self._clean_temp(personal)
            self._ready.add(owner)
            return personal

    def _clean_temp(self, personal):
        cutoff = time.time() - 86400
        try:
            entries = list((personal / 'temp').iterdir())
        except OSError:
            return
        for entry in entries:
            try:
                if entry.is_file() and entry.stat().st_mtime < cutoff:
                    entry.unlink()
            except OSError:
                pass

    def _schema(self, personal):
        with closing(sqlite3.connect(personal / 'index.sqlite3', isolation_level=None, timeout=15)) as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('PRAGMA foreign_keys=ON')
            db.executescript("""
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
            """)

    def _db(self, owner):
        personal = self.root(owner)
        db = sqlite3.connect(personal / 'index.sqlite3', isolation_level=None, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        return closing(db)

    def _root_path(self, owner):
        return self.root(owner) / 'blobs'

    # ----------------------------------------------------------------- metadata
    @staticmethod
    def _revision(row):
        return row['version'] if row['kind'] == 'file' else f"{row['updated']:.6f}"

    def _public(self, row):
        return {'id': row['id'], 'parent': row['parent'], 'name': row['name'],
                'kind': row['kind'], 'version': row['version'], 'size': row['size'],
                'sha256': row['sha256'],
                'media_type': row['media_type'] if row['kind'] == 'file' else '',
                'created': row['created'], 'updated': row['updated'],
                'trashed': row['trashed'], 'revision': self._revision(row)}

    def _row(self, db, item_id):
        if not isinstance(item_id, str) or not IDS.fullmatch(item_id):
            raise FileMissing()
        row = db.execute('SELECT * FROM files WHERE id=? AND trashed IS NULL', (item_id,)).fetchone()
        if row is None:
            raise FileMissing()
        return row

    def _browse(self, db, folder):
        trail = []
        current = folder
        seen = set()
        while current is not None:
            if current in seen or len(trail) > self.max_depth:
                raise ValueError('Arborescence de dossiers invalide.')
            seen.add(current)
            row = self._row(db, current)
            if row['kind'] != 'folder':
                raise ValueError('Ce fichier n’est pas un dossier.')
            trail.append({'id': row['id'], 'name': row['name']})
            current = row['parent']
        trail.reverse()
        return trail

    def usage(self, owner):
        self._check_owner(owner)
        with self._db(owner) as db:
            used = db.execute('SELECT COALESCE(SUM(size),0) FROM versions').fetchone()[0]
            files = db.execute("SELECT COUNT(*) FROM files WHERE kind='file' AND trashed IS NULL").fetchone()[0]
            trash = db.execute("SELECT COUNT(*) FROM files WHERE trashed IS NOT NULL").fetchone()[0]
        return {'used': used, 'quota': self.quota_bytes, 'files': files, 'trash': trash}

    def list(self, owner, folder=None, *, trash=False):
        self._check_owner(owner)
        with self._db(owner) as db:
            if trash:
                rows = db.execute('SELECT * FROM files WHERE trashed IS NOT NULL '
                                  'ORDER BY kind DESC, name COLLATE NOCASE').fetchall()
                return {'folder': None, 'path': [], 'items': [self._public(r) for r in rows],
                        'usage': self.usage(owner)}
            trail = self._browse(db, folder) if folder else []
            rows = db.execute(
                'SELECT * FROM files WHERE COALESCE(parent,\'\')=? AND trashed IS NULL '
                'ORDER BY kind DESC, name COLLATE NOCASE', (folder or '',)).fetchall()
            return {'folder': folder, 'path': trail,
                    'items': [self._public(r) for r in rows], 'usage': self.usage(owner)}

    def manifest(self, owner):
        """Stable identities and digests for the encrypted backup procedure."""
        self._check_owner(owner)
        with self._db(owner) as db:
            rows = db.execute(
                'SELECT f.id,f.parent,f.name,f.kind,f.trashed,v.id AS version,v.size AS size,'
                'v.sha256 AS sha256,v.created AS version_created,v.blob AS blob '
                'FROM files f LEFT JOIN versions v ON v.file_id=f.id ORDER BY f.id, v.created').fetchall()
        return [{k: row[k] for k in row.keys()} for row in rows]

    # -------------------------------------------------------------- folder tree
    def _parent_ok(self, db, parent):
        if parent is None:
            return
        row = self._row(db, parent)
        if row['kind'] != 'folder':
            raise ValueError('Le dossier de destination est invalide.')

    def _duplicate(self, db, parent, name, *, exclude=None):
        row = db.execute(
            'SELECT * FROM files WHERE COALESCE(parent,\'\')=? AND name=? COLLATE NOCASE '
            'AND trashed IS NULL AND id<>?',
            (parent or '', name, exclude or '')).fetchone()
        return row

    def _touch(self, db, item_id, **fields):
        fields['updated'] = time.time()
        todo = ', '.join(f'{key}=?' for key in fields)
        db.execute(f'UPDATE files SET {todo} WHERE id=?', (*fields.values(), item_id))

    def create_folder(self, owner, parent, name):
        self._check_owner(owner)
        name = valid_name(name)
        with self._db(owner) as db, db:
            db.execute('BEGIN IMMEDIATE')
            self._parent_ok(db, parent)
            if parent is not None:
                depth = len(self._browse(db, parent))
                if depth >= self.max_depth:
                    raise ValueError('Profondeur maximale de dossiers atteinte.')
            if self._duplicate(db, parent, name):
                raise NameConflict()
            now = time.time()
            item_id = secrets.token_hex(16)
            db.execute('INSERT INTO files (id,parent,name,kind,created,updated) '
                       'VALUES (?,?,?,?,?,?)', (item_id, parent, name, 'folder', now, now))
            return self._public(self._row(db, item_id))

    def rename(self, owner, item_id, name, *, expected=None):
        self._check_owner(owner)
        name = valid_name(name)
        with self._db(owner) as db, db:
            db.execute('BEGIN IMMEDIATE')
            row = self._row(db, item_id)
            if expected not in (None, self._revision(row)):
                raise VersionConflict(self._revision(row))
            if self._duplicate(db, row['parent'], name, exclude=item_id):
                raise NameConflict()
            self._touch(db, item_id, name=name)
            return self._public(self._row(db, item_id))

    def move(self, owner, item_id, parent, *, expected=None):
        self._check_owner(owner)
        with self._db(owner) as db, db:
            db.execute('BEGIN IMMEDIATE')
            row = self._row(db, item_id)
            if expected not in (None, self._revision(row)):
                raise VersionConflict(self._revision(row))
            self._parent_ok(db, parent)
            if parent is not None:
                if parent == item_id:
                    raise ValueError('Un dossier ne peut pas être déplacé dans lui-même.')
                descendant = db.execute(
                    'WITH RECURSIVE sub(id) AS (SELECT id FROM files WHERE id=? UNION ALL '
                    'SELECT f.id FROM files f JOIN sub ON f.parent=sub.id) '
                    'SELECT 1 FROM sub WHERE id=?', (item_id, parent)).fetchone()
                if descendant:
                    raise ValueError('Un dossier ne peut pas être déplacé dans son contenu.')
                if len(self._browse(db, parent)) + self._depth(db, item_id) > self.max_depth:
                    raise ValueError('Profondeur maximale de dossiers atteinte.')
            if self._duplicate(db, parent, row['name'], exclude=item_id):
                raise NameConflict()
            self._touch(db, item_id, parent=parent)
            return self._public(self._row(db, item_id))

    def _depth(self, db, item_id):
        rows = db.execute(
            'WITH RECURSIVE sub(id,depth) AS (SELECT id,1 FROM files WHERE id=? UNION ALL '
            'SELECT f.id, sub.depth+1 FROM files f JOIN sub ON f.parent=sub.id) '
            'SELECT MAX(depth) FROM sub', (item_id,)).fetchone()
        return rows[0] or 1

    # ------------------------------------------------------------------ trash
    def _batch(self, db, item_id):
        rows = db.execute(
            'WITH RECURSIVE sub(id) AS (SELECT id FROM files WHERE id=? UNION ALL '
            'SELECT f.id FROM files f JOIN sub ON f.parent=sub.id) SELECT id FROM sub',
            (item_id,)).fetchall()
        return [row['id'] for row in rows]

    def trash(self, owner, item_id, *, expected=None):
        self._check_owner(owner)
        with self._db(owner) as db, db:
            db.execute('BEGIN IMMEDIATE')
            row = self._row(db, item_id)
            if expected not in (None, self._revision(row)):
                raise VersionConflict(self._revision(row))
            ids = [row[0] for row in db.execute(
                'WITH RECURSIVE live(id) AS (SELECT ? UNION ALL '
                'SELECT f.id FROM files f JOIN live ON f.parent=live.id WHERE f.trashed IS NULL) '
                'SELECT id FROM live', (item_id,))]
            now = time.time()
            batch = secrets.token_hex(16)
            db.executemany('UPDATE files SET trashed=?, trash_batch=? WHERE id=?',
                           ((now, batch, value) for value in ids))
            return {'message': 'Placé dans la corbeille.', 'batch': batch, 'items': len(ids)}

    def restore(self, owner, item_id):
        self._check_owner(owner)
        self.expire_trash(owner)
        with self._db(owner) as db, db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM files WHERE id=? AND trashed IS NOT NULL',
                             (item_id,)).fetchone()
            if row is None:
                raise FileMissing()
            batch = row['trash_batch']
            rows = db.execute('SELECT * FROM files WHERE trash_batch=?', (batch,)).fetchall()
            restored = {item['id'] for item in rows}
            for item in rows:
                parent = item['parent']
                if parent is not None and parent not in restored:
                    live = db.execute('SELECT 1 FROM files WHERE id=? AND trashed IS NULL',
                                      (parent,)).fetchone()
                    if live is None:
                        raise FileMissing()
                if parent is None or parent not in restored:
                    if self._duplicate(db, parent, item['name'], exclude=item['id']):
                        raise NameConflict(self._public(item))
            db.executemany('UPDATE files SET trashed=NULL, trash_batch=NULL WHERE id=?',
                           ((value,) for value in restored))
            return {'message': 'Élément restauré.', 'items': len(restored)}

    def _purge_ids(self, db, ids):
        versions = []
        for start in range(0, len(ids), 500):
            batch = ids[start:start + 500]
            versions.extend(db.execute(
                'SELECT * FROM versions WHERE file_id IN (%s)' % ','.join('?' * len(batch)), batch))
        db.executemany('DELETE FROM versions WHERE id=?', ((row['id'],) for row in versions))
        db.executemany('DELETE FROM files WHERE id=?', ((item,) for item in ids))
        return versions

    def purge(self, owner, item_id):
        self._check_owner(owner)
        with self._db(owner) as db, db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM files WHERE id=?', (item_id,)).fetchone()
            if row is None:
                raise FileMissing()
            ids = self._batch(db, item_id)
            versions = self._purge_ids(db, ids)
        self._remove_blobs(owner, versions)
        return {'message': 'Suppression définitive effectuée.', 'items': len(ids)}

    def empty_trash(self, owner):
        self._check_owner(owner)
        with self._db(owner) as db, db:
            db.execute('BEGIN IMMEDIATE')
            rows = db.execute('SELECT id FROM files WHERE trashed IS NOT NULL').fetchall()
            ids = [row['id'] for row in rows]
            versions = self._purge_ids(db, ids) if ids else []
        self._remove_blobs(owner, versions)
        return {'message': 'Corbeille vidée.', 'items': len(ids)}

    def expire_trash(self, owner):
        self._check_owner(owner)
        if not self.trash_days:
            return {'message': 'Conservation de la corbeille illimitée.', 'items': 0}
        cutoff = time.time() - self.trash_days * 86400
        with self._db(owner) as db, db:
            db.execute('BEGIN IMMEDIATE')
            rows = db.execute('SELECT id FROM files WHERE trashed IS NOT NULL AND trashed<?',
                              (cutoff,)).fetchall()
            ids = [row['id'] for row in rows]
            versions = self._purge_ids(db, ids) if ids else []
        self._remove_blobs(owner, versions)
        return {'message': 'Corbeille expirée nettoyée.', 'items': len(ids)}

    def maintain_trash(self, owners):
        if not self.trash_days or time.monotonic() < self._next_trash_cleanup:
            return
        self._next_trash_cleanup = time.monotonic() + 3600
        for owner in owners():
            index = self.home / 'donnees-clients' / owner / 'fichiers-personnels' / 'index.sqlite3'
            _no_links(index)
            if index.is_file():
                self.expire_trash(owner)

    def _remove_blobs(self, owner, versions):
        blobs = self._root_path(owner)
        for row in versions:
            target = (blobs / row['file_id'] / row['blob']).resolve()
            if blobs.resolve() in target.parents:
                try:
                    target.unlink()
                except FileNotFoundError:
                    pass
            try:
                (blobs / row['file_id']).rmdir()
            except OSError:
                pass

    # ---------------------------------------------------------------- transfers
    def _stored_bytes(self):
        accounts = self.home / 'donnees-clients'
        _no_links(accounts)
        if not accounts.is_dir():
            return 0
        total = 0
        for account in accounts.iterdir():
            if not OWNER.fullmatch(account.name) or _is_reparse(account) or not account.is_dir():
                continue
            index = account / 'fichiers-personnels' / 'index.sqlite3'
            _no_links(index)
            if index.is_file():
                with closing(sqlite3.connect(index.resolve().as_uri() + '?mode=ro', uri=True)) as db:
                    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='versions'").fetchone():
                        total += db.execute('SELECT COALESCE(SUM(size),0) FROM versions').fetchone()[0]
        return total

    def _reserve(self, owner, length):
        with self.lock:
            active = self._active.get(owner, 0)
            if active >= self.max_concurrent_uploads:
                raise Busy()
            if self._stored_bytes() + self._reserved_bytes + length > self.capacity_bytes:
                raise CapacityExceeded()
            # The configured capacities must also be available on the real volume.
            # Already stored bytes are reflected by free space; pending transfers
            # are not written yet, so they are added to the requirement.
            try:
                free = shutil.disk_usage(str(self.home)).free
            except OSError:
                free = None
            if free is not None and free < self._reserved_bytes + length:
                raise CapacityExceeded()
            self._active[owner] = active + 1
            self._reserved_bytes += length

    def _release(self, owner, length):
        with self.lock:
            self._reserved_bytes -= length
            active = self._active.get(owner, 1) - 1
            if active:
                self._active[owner] = active
            else:
                self._active.pop(owner, None)

    def _verdict(self, path):
        scanner = self.scanner
        if scanner is None:
            scanner = self.scanner = DefenderScanner()
        try:
            value = scanner.scan(path)
        except Exception:  # noqa: BLE001 - an injected engine must fail closed
            return 'indeterminate'
        return value if value in ('clean', 'infected', 'indeterminate') else 'indeterminate'

    def _reject(self, owner, reference, name, reason):
        with self._db(owner) as db:
            db.execute('INSERT OR REPLACE INTO rejections (id,name,reason,created) VALUES (?,?,?,?)',
                       (reference, name, reason, time.time()))

    @staticmethod
    def _digest(path):
        digest = hashlib.sha256()
        with open(path, 'rb') as handle:
            while block := handle.read(CHUNK):
                digest.update(block)
        return digest.hexdigest()

    def _write(self, stream, length, target, guard=None):
        digest = hashlib.sha256()
        written = 0
        try:
            with open(target, 'xb') as handle:
                while written < length:
                    if guard is not None and not guard():
                        raise Denied('Accès Kiara désactivé.')
                    block = stream.read(min(CHUNK, length - written))
                    if not block:
                        raise IncompleteTransfer()
                    digest.update(block)
                    handle.write(block)
                    written += len(block)
                handle.flush()
                os.fsync(handle.fileno())
        except BaseException:
            try:
                target.unlink()
            except FileNotFoundError:
                pass
            raise
        if written != length:
            try:
                target.unlink()
            except FileNotFoundError:
                pass
            raise IncompleteTransfer()
        return digest.hexdigest()

    def upload(self, owner, parent, name, stream, length, *, expected=None,
               replace=False, guard=None):
        self._check_owner(owner)
        name = valid_name(name)
        if type(length) is not int or length < 0:
            raise IncompleteTransfer()
        if self.max_file_bytes is not None and length > self.max_file_bytes:
            raise PayloadTooLarge(self.max_file_bytes)
        self._reserve(owner, length)
        transfer = secrets.token_hex(16)
        temporary = None
        published = None
        try:
            personal = self.root(owner)
            temporary = personal / 'temp' / (transfer + '.part')
            with self._db(owner) as db:
                db.execute('BEGIN IMMEDIATE')
                self._parent_ok(db, parent)
                existing = self._duplicate(db, parent, name)
                if existing is not None:
                    if existing['kind'] != 'file':
                        raise NameConflict(self._public(existing))
                    if not replace:
                        raise NameConflict(self._public(existing))
                    if expected != existing['version']:
                        raise VersionConflict(existing['version'])
                elif replace and expected:
                    raise VersionConflict()
                used = db.execute('SELECT COALESCE(SUM(size),0) FROM versions').fetchone()[0]
                if used + length > self.quota_bytes:
                    raise QuotaExceeded({'used': used, 'quota': self.quota_bytes})
                file_id = existing['id'] if existing is not None else secrets.token_hex(16)
                previous = existing['version'] if existing is not None else None
            digest = self._write(stream, length, temporary, guard)
            verdict = self._verdict(temporary)
            if verdict == 'infected':
                temporary.unlink(missing_ok=True)
                self._reject(owner, transfer, name, 'threat')
                raise ScanBlocked(transfer)
            if verdict != 'clean':
                temporary.unlink(missing_ok=True)
                self._reject(owner, transfer, name, 'indeterminate')
                raise ScanUnavailable(transfer)
            self._check_owner(owner)
            if guard is not None and not guard():
                temporary.unlink(missing_ok=True)
                raise Denied('Accès Kiara désactivé.')
            # The scanner must not have altered the exact bytes it accepted.
            if self._digest(temporary) != digest:
                temporary.unlink(missing_ok=True)
                raise IntegrityFailure()
            version = secrets.token_hex(16)
            folder = personal / 'blobs' / file_id
            # Re-walk the whole chain up to the account root before publishing.
            _no_links(folder)
            folder.mkdir(mode=0o700, exist_ok=True)
            _no_links(folder)
            blob = folder / version
            _no_links(blob)
            os.replace(temporary, blob)
            published = blob
            now = time.time()
            pruned = []
            committed = False
            try:
                with self._db(owner) as db, db:
                    db.execute('BEGIN IMMEDIATE')
                    self._browse(db, parent)
                    if existing is not None:
                        current = self._row(db, file_id)
                        if current['version'] != previous or current['parent'] != parent or current['name'] != name:
                            raise VersionConflict(current['version'])
                    else:
                        if self._duplicate(db, parent, name):
                            raise NameConflict()
                    used = db.execute('SELECT COALESCE(SUM(size),0) FROM versions').fetchone()[0]
                    if used + length > self.quota_bytes:
                        raise QuotaExceeded()
                    db.execute('INSERT INTO versions (id,file_id,size,sha256,blob,created) '
                               'VALUES (?,?,?,?,?,?)',
                               (version, file_id, length, digest, version, now))
                    if existing is not None:
                        db.execute('UPDATE files SET version=?,size=?,sha256=?,updated=? WHERE id=?',
                                   (version, length, digest, now, file_id))
                    else:
                        db.execute('INSERT INTO files (id,parent,name,kind,version,size,sha256,'
                                   'created,updated) VALUES (?,?,?,?,?,?,?,?,?)',
                                   (file_id, parent, name, 'file', version, length, digest, now, now))
                    pruned = self._prune_versions(db, file_id)
                    item = self._public(self._row(db, file_id))
                committed = True
            finally:
                if not committed:
                    published.unlink(missing_ok=True)
                    try:
                        folder.rmdir()
                    except OSError:
                        pass  # Another version can still own this directory.
            self._remove_blobs(owner, pruned)
            return item
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
            self._release(owner, length)

    def _prune_versions(self, db, file_id):
        if not self.max_versions:
            return []
        rows = db.execute('SELECT * FROM versions WHERE file_id=? '
                          'ORDER BY created DESC, rowid DESC', (file_id,)).fetchall()
        removed = rows[self.max_versions:]
        for row in removed:
            db.execute('DELETE FROM versions WHERE id=?', (row['id'],))
        return removed

    def open_version(self, owner, item_id, version=None):
        self._check_owner(owner)
        with self._db(owner) as db:
            row = self._row(db, item_id)
            if row['kind'] != 'file':
                raise FileMissing()
            wanted = version or row['version']
            if not isinstance(wanted, str) or not IDS.fullmatch(wanted):
                raise FileMissing()
            record = db.execute('SELECT * FROM versions WHERE id=? AND file_id=?',
                                (wanted, item_id)).fetchone()
        if record is None:
            raise FileMissing()
        blob = self._root_path(owner) / item_id / record['blob']
        try:
            _no_links(blob)
        except ValueError:
            raise Denied('Les liens et jonctions sont refusés dans Mes fichiers.') from None
        if not blob.is_file():
            raise FileMissing()
        if blob.stat().st_size != record['size']:
            raise IntegrityFailure()
        if self._digest(blob) != record['sha256']:
            raise IntegrityFailure()
        return {'path': blob, 'size': record['size'], 'sha256': record['sha256'],
                'name': row['name'], 'version': record['id'], 'file_id': row['id']}

    # ------------------------------------------------------- attachments (lot 3)
    def _version_row(self, db, reference):
        """Accept an immutable version id, or ``<item_id>-<version_id>``."""
        if not isinstance(reference, str):
            raise FileMissing()
        item_id, version = None, reference
        if '-' in reference:
            head, separator, tail = reference.partition('-')
            if not separator or not IDS.fullmatch(head) or not IDS.fullmatch(tail):
                raise FileMissing()
            item_id, version = head, tail
        elif not IDS.fullmatch(reference):
            raise FileMissing()
        row = db.execute(
            'SELECT v.id AS version, v.file_id, v.size, v.sha256, v.blob, '
            'v.created AS version_created, f.name, f.media_type, f.trashed, f.state '
            'FROM versions v JOIN files f ON f.id=v.file_id WHERE v.id=?',
            (version,)).fetchone()
        if row is None:
            if item_id is not None:
                raise FileMissing()
            # Legacy single id: a current item identity may still be supplied.
            legacy = db.execute('SELECT * FROM files WHERE id=? AND kind=? AND trashed IS NULL',
                                (reference, 'file')).fetchone()
            if legacy is None or not legacy['version']:
                raise FileMissing()
            row = self._version_row(db, legacy['id'] + '-' + legacy['version'])
        if item_id is not None and row['file_id'] != item_id:
            raise FileMissing()
        return row

    @staticmethod
    def _attachment(row):
        if row['trashed'] is not None:
            raise Denied('Ce fichier est dans la corbeille. Restaurez-le dans Mes fichiers.')
        if row['state'] != 'ready':
            raise Denied('Ce fichier a été bloqué par le contrôle antivirus.')
        reference = row['file_id'] + '-' + row['version']
        return {'name': row['name'], 'reference': reference,
                'version': row['version'], 'item_id': row['file_id'],
                'file_id': row['file_id'], 'size': row['size'],
                'size_bytes': row['size'], 'sha256': row['sha256'],
                'content_type': row['media_type'], 'media_type': row['media_type'],
                'scan': 'clean', 'version_created': row['version_created']}

    def resolve(self, owner, reference):
        """Return attachment metadata; the caller's exact reference is kept."""
        self._check_owner(owner)
        with self._db(owner) as db:
            record = self._attachment(self._version_row(db, reference))
        record['reference'] = reference
        return record

    def read(self, owner, reference, max_bytes=None):
        """Return the bytes of one version, bounded before any file is read."""
        self._check_owner(owner)
        if max_bytes is not None and (type(max_bytes) is not int or max_bytes < 0):
            raise ValueError('Limite de lecture invalide.')
        with self._db(owner) as db:
            attachment = self._attachment(self._version_row(db, reference))
        if max_bytes is not None and attachment['size'] > max_bytes:
            raise Denied('Ce fichier dépasse la limite de lecture dans Conversations.')
        record = self.open_version(owner, attachment['file_id'], attachment['version'])
        with open(record['path'], 'rb') as handle:
            raw = handle.read(record['size'])
        if len(raw) != record['size']:
            raise IntegrityFailure()
        return raw

    def search(self, owner, name):
        """Exact name match, only in this account; several results mean ambiguity."""
        self._check_owner(owner)
        if not isinstance(name, str) or not 1 <= len(name) <= MAX_NAME:
            raise ValueError('Nom de fichier attendu.')
        wanted = name.casefold()
        with self._db(owner) as db:
            rows = db.execute(
                'SELECT v.id AS version, v.file_id, v.size, v.sha256, v.blob, '
                'v.created AS version_created, f.name, f.media_type, f.trashed, f.state '
                'FROM files f JOIN versions v ON v.id=f.version '
                'WHERE f.kind=? AND f.trashed IS NULL ORDER BY f.name',
                ('file',)).fetchall()
        return [self._attachment(row) for row in rows
                if row['name'].casefold() == wanted]

    # -------------------------------------------------------- backup (lot 4)
    def _backup_store(self):
        store = getattr(self, '_backup_service', None)
        if store is None:
            from personal_files_store_backup import StoreBackup
            store = self._backup_service = StoreBackup(self)
        return store

    def backup_snapshot(self, owner_ids):
        return self._backup_store().backup_snapshot(owner_ids)

    def restore_validate(self, envelope, owner_ids):
        return self._backup_store().restore_validate(envelope, owner_ids)

    def restore_prepare(self, envelope, owner_ids):
        return self._backup_store().restore_prepare(envelope, owner_ids)

    def restore_apply(self, plan):
        return self._backup_store().restore_apply(plan)

    def restore_cancel(self, plan):
        return self._backup_store().restore_cancel(plan)

    def restore_commit(self, plan):
        return self._backup_store().restore_commit(plan)

    def restore_recover(self):
        return self._backup_store().restore_recover()
