"""Server-side verified backups, durable schedules and encrypted portable archives.

Only the administrative loopback API calls this module. Passwords never enter
the JSON catalogue: automation uses the Windows user's DPAPI vault. The archive
itself is independent of that vault and can be recovered with its phrase.
"""
from __future__ import annotations

import base64
import copy
from contextlib import contextmanager
import datetime as dt
import errno
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import struct
import tempfile
import threading
import time

from cryptography.fernet import InvalidToken
import backup_v3
from backup_stream import MAX_WIRE_BYTES, stream_hash
from backup_retention import recover as recover_retention, remove as remove_retained_archive
from core import read_json, write_json
from operations import FILES, VERSION, cipher, registered_profile_ids
from personal_files_backup import PersonalFilesBackup, snapshot_counts, validate_snapshot
from wg_crypto import private_directory, protect

HEADER = b'FREDBACKUP2'
LEGACY_HEADER = b'QWENBACKUP1'
STREAM_HEADER = b'FREDBACKUP3'
MAX_ARCHIVE = 400 * 1024 * 1024
# The streamed format bounds its own wire size; reuse that exact bound instead
# of a duplicated rounded gigabyte figure.
MAX_STREAM_ARCHIVE = MAX_WIRE_BYTES
# Below this physical Workspace + Hermes volume the small, byte-compatible v2
# envelope is kept. Above it the normal route switches to streaming.
V3_THRESHOLD = 128 * 1024 * 1024
MAX_JSON = 4 * 1024 * 1024
EXTRA_FILES = ('derniers-reglages-valides.json', 'appareils-activite.json')
DEFAULT_RETENTION = {'daily': 3, 'weekly': 0, 'monthly': 0}
RECOVERY_LIMIT_HOURS = 48
RECOVERY_WARNING_HOURS = 36
# A failed automatic backup gets exactly one later attempt; the normal schedule
# is never moved by it.
RETRY_DELAY = 30 * 60
# Keep a short history of safe failure summaries beside the catalogue.
MAX_DIAGNOSTICS = 3
EXCLUDED = ['Modèles, caches et binaires reconstructibles',
            'Choix du runtime HTTP Strata propre à ce serveur',
            'Choix du Python du lanceur propre à ce serveur',
            'Réglages et brouillons des clients non synchronisés',
            'Clé Android de signature : récupération séparée',
            'Sessions en cours et état des processus',
            'Dépôts temporaires et fichiers bloqués des fichiers personnels',
            'Liens et jonctions des fichiers personnels']
MANAGED_NAME = re.compile(r'^fred-\d{8}-\d{6}-[0-9a-f]{24}\.qwenbackup$')


class _IncompleteArchive(ValueError):
    """A recorded archive or its required companion does not match the catalogue."""


def _project_backup_status(controller):
    """Read only the standalone Projets backup marker, without disclosing paths."""
    data = getattr(getattr(controller, 'agent_service', None), 'data', None)
    if not data:
        return {'state': 'unavailable'}
    marker = Path(data) / 'storage' / 'backup-status.json'
    try:
        with marker.open('rb') as stream:
            raw = stream.read(65537)
        if len(raw) > 65536:
            raise ValueError('Marqueur trop volumineux')
        value = json.loads(raw)
        if not isinstance(value, dict):
            raise ValueError('Marqueur invalide')
        result = {'state': 'recorded', 'status': value.get('status') if value.get('status') in ('verified', 'verification_failed') else 'unknown'}
        for key in ('created_at', 'verified_at'):
            candidate = value.get(key)
            if isinstance(candidate, str) and len(candidate) <= 64:
                try:
                    dt.datetime.fromisoformat(candidate.replace('Z', '+00:00'))
                except ValueError:
                    continue
                result[key] = candidate
        return result
    except FileNotFoundError:
        return {'state': 'none'}
    except (OSError, ValueError, TypeError, UnicodeError):
        return {'state': 'unavailable'}


def _iso(timestamp):
    return dt.datetime.fromtimestamp(timestamp).astimezone().isoformat(timespec='seconds') if timestamp else ''


def _recovery_point(timestamp, now):
    if timestamp is None:
        return {'state': 'missing'}
    age = (now - timestamp) / 3600
    if age >= RECOVERY_LIMIT_HOURS:
        state = 'overdue'
    elif age >= RECOVERY_WARNING_HOURS:
        state = 'warning'
    else:
        state = 'current'
    return {'state': state, 'created_at': _iso(timestamp)}


def _recovery_window(catalog, secondary_destination, requires_projects, now):
    """Derive the recovery points from the ordered catalogue, without accessing the destination."""
    local = secondary = None
    destination = Path(secondary_destination) if secondary_destination else None
    for record in catalog:
        # A file missing from a readable local folder no longer feeds a recovery point.
        if record.get('available') is False:
            continue
        stamp = record['timestamp']
        if record.get('verified') is not True or not 0 < stamp <= now:
            continue
        if requires_projects and not (record.get('agent') or {}).get('file'):
            continue
        if local is None:
            local = stamp
        if destination is None:
            break
        copy_record = record.get('secondary') or {}
        if copy_record.get('status') == 'copied' and copy_record.get('file'):
            copied = Path(copy_record['file'])
            source = Path(record['file'])
            if copied.parent == destination and copied.name == source.name and copied != source:
                secondary = stamp
                break
    return {'limit_hours': RECOVERY_LIMIT_HOURS, 'local': _recovery_point(local, now),
            'secondary': _recovery_point(secondary, now) if destination is not None else None}


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def _atomic_bytes(path, raw):
    path = Path(path)
    descriptor, name = tempfile.mkstemp(prefix=path.name + '.', suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(descriptor, 'wb') as stream:
            stream.write(raw); stream.flush(); os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name): os.unlink(name)


def _hash_file(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''): digest.update(block)
    return digest.hexdigest()


def _workspace_table_counts(db, counts):
    for table in ('projects', 'documents', 'memories', 'conversations', 'jobs', 'client_histories', 'policies'):
        counts[table] = db.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0]
    counts['document_original_bytes'] = db.execute('SELECT COALESCE(SUM(length(original)),0) FROM documents').fetchone()[0]
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for table in ('document_sources', 'notifications', 'notification_preferences', 'notification_subscriptions', 'personal_memories', 'knowledge_exclusions'):
        if table in tables:
            counts[table] = db.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0]


def _workspace_counts(path, counts):
    from contextlib import closing
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True)) as db:
        _workspace_table_counts(db, counts)


def _read_json_checked(path, limit=MAX_JSON):
    path = Path(path)
    if path.stat().st_size > limit: raise ValueError('Configuration de sauvegarde trop volumineuse.')
    try: return json.loads(path.read_text(encoding='utf-8-sig'))
    except (ValueError, UnicodeError): raise ValueError('Configuration à sauvegarder illisible.') from None


def _message(error):
    # Never persist a raw exception: paths, tokens and JSON values may be in it.
    if isinstance(error, OSError) and error.errno == errno.ENOSPC:
        return 'Espace disque insuffisant. La dernière sauvegarde valide est conservée.'
    if isinstance(error, PermissionError): return 'Destination inaccessible : vérifier les droits du compte serveur.'
    if isinstance(error, InvalidToken): return 'Sauvegarde invalide ou phrase incorrecte.'
    return 'Sauvegarde non achevée. Vérifier la destination, la phrase et les données ; les sauvegardes précédentes sont conservées.'


def _diagnostic(error, phase):
    """Safe failure summary: phase, exception type and source line only.

    The exception message and its arguments may hold paths, tokens or private
    values, so they never reach the persisted job.
    """
    kind = type(error).__name__
    if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,63}', kind): kind = 'Exception'
    file = ''; line = 0
    frame = error.__traceback__
    while frame is not None and frame.tb_next is not None:
        frame = frame.tb_next
    if frame is not None:
        try: candidate = os.path.basename(frame.tb_frame.f_code.co_filename)
        except (AttributeError, TypeError): candidate = ''
        if (isinstance(candidate, str) and 0 < len(candidate) <= 128
                and not any(ord(char) < 32 or ord(char) == 127 for char in candidate)):
            file = candidate
        if type(frame.tb_lineno) is int and frame.tb_lineno > 0:
            line = frame.tb_lineno
    return {'phase': phase if isinstance(phase, str) and len(phase) <= 32 else '',
            'type': kind, 'file': file, 'line': line}


def _kept_diagnostics(value):
    """Keep the three most recent safe failure summaries read from the catalogue.

    Entries are rebuilt from the filtered fields only, so a tampered file can
    never smuggle a message, a path or a raw exception back into the history.
    """
    if not isinstance(value, list):
        return []
    kept = []
    for item in value:
        if not isinstance(item, dict):
            continue
        created = item.get('created')
        phase = item.get('phase')
        kind = item.get('type')
        file = item.get('file')
        line = item.get('line')
        if type(created) not in (int, float) or not math.isfinite(created) or created <= 0:
            continue
        if not isinstance(phase, str) or len(phase) > 32:
            continue
        if not isinstance(kind, str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,63}', kind):
            continue
        if not isinstance(file, str) or len(file) > 128 or any(ord(char) < 32 or ord(char) == 127 for char in file):
            continue
        if type(line) is not int or line < 0:
            continue
        kept.append({'created': created, 'created_at': _iso(created), 'phase': phase,
                     'type': kind, 'file': file, 'line': line})
    return kept[-MAX_DIAGNOSTICS:]


def _retry_state(value):
    """Normalise the single automatic retry persisted with the catalogue."""
    due = value.get('due') if isinstance(value, dict) else 0
    attempted = value.get('attempted') is True if isinstance(value, dict) else False
    if type(due) not in (int, float) or not 0 <= due <= 10 ** 12: due = 0
    return {'due': 0 if attempted else due, 'attempted': attempted}


def _manifest(package, extras, security):
    items = {**{'files/' + k: v for k, v in package['files'].items()},
             **{'extras/' + k: v for k, v in extras.items()},
             **{'security/' + k: v for k, v in security.items()}}
    return {name: {'bytes': len(_canonical(value)), 'sha256': hashlib.sha256(_canonical(value)).hexdigest()}
            for name, value in sorted(items.items())}


class BackupManager:
    def __init__(self, controller):
        self.controller = controller
        self.home = Path(controller.home)
        self.directory = self.home / 'sauvegardes'
        private_directory(self.directory)
        self.staging = self.directory / 'staging'
        private_directory(self.staging)
        backup_v3.clean_staging(self.staging)
        self.force_v3 = False
        self.v3_threshold = V3_THRESHOLD
        # Each inspection owns its private extraction, keyed by archive digest.
        # A thread remembers which extraction it created so a plain
        # ``release_extraction()`` never removes another reader's staging.
        self._extractions = {}
        self._extraction_local = threading.local()
        self.path = self.directory / 'catalogue.json'
        self.secret_path = self.directory / 'automatisation.dpapi'
        self.personal = PersonalFilesBackup(controller)
        self.personal.recover_pending()
        self.lock = threading.RLock()
        self.gate = threading.Lock()
        self.exclusive_owner = None
        self.closed = threading.Event()
        self.thread = None
        self.last_retry_check = 0
        default = {'version': 1, 'config': {'enabled': False, 'time': '03:00', 'frequency': 'daily',
                   'weekday': 0, 'destination': str(self.directory.resolve()), 'secondary_destination': '',
                   'retention': copy.deepcopy(DEFAULT_RETENTION)}, 'catalog': [], 'next_due': 0,
                   'last_success': 0, 'last_error': '', 'retry_due': 0,
                   'auto_retry': {'due': 0, 'attempted': False},
                   'diagnostics': [],
                   'job': {'state': 'idle', 'phase': '', 'message': ''}}
        self.data = read_json(self.path, default)
        if not isinstance(self.data, dict) or self.data.get('version') != 1:
            raise ValueError('Catalogue de sauvegardes illisible ; conserver le fichier pour récupération.')
        self.data = {**default, **self.data}
        if not isinstance(self.data['catalog'], list) or not isinstance(self.data['config'], dict):
            raise ValueError('Catalogue de sauvegardes invalide.')
        self.data['auto_retry'] = _retry_state(self.data.get('auto_retry'))
        self.data['diagnostics'] = _kept_diagnostics(self.data.get('diagnostics'))
        if self.data['job'].get('state') == 'running':
            self.data['job'].update(state='failed', phase='interrupted', finished_at=_iso(time.time()),
                                    message='Sauvegarde interrompue par l’arrêt du serveur ; prochaine tentative à l’horaire prévu.',
                                    diagnostic={'phase': 'interrupted', 'type': 'InterruptedError',
                                                'file': '', 'line': 0})
            self.data['job'].pop('result', None)
            self._note_diagnostic(self.data['job']['diagnostic'])
            self.data['last_error'] = self.data['job']['message']
            if self.data['job'].get('kind') == 'automatic' and self.data['config']['enabled']:
                self.data['next_due'] = self.next_due(self.data['config'], time.time())
                self._schedule_retry(time.time())
        # Retire the former five-minute retry, including one persisted before upgrade.
        self.data['retry_due'] = 0
        recover_retention(self)
        # A completed atomic archive can precede the catalogue update after a power failure.
        self._reconcile()
        self._save()

    def _save(self):
        write_json(self.path, self.data)

    def _note_diagnostic(self, diagnostic, now=None):
        """Append a filtered failure summary and keep only the last three.

        The history survives restarts and later successes; only the phase, the
        exception type and its source line are retained, never the message.
        """
        now = time.time() if now is None else now
        entry = {'created': now, 'created_at': _iso(now),
                 'phase': diagnostic.get('phase', ''), 'type': diagnostic.get('type', 'Exception'),
                 'file': diagnostic.get('file', ''), 'line': diagnostic.get('line', 0)}
        with self.lock:
            self.data['diagnostics'] = _kept_diagnostics([*self.data.get('diagnostics', []), entry])

    def _reset_retry(self):
        """Drop a pending or consumed retry after a success or a reconfiguration."""
        self.data['auto_retry'] = {'due': 0, 'attempted': False}

    def _schedule_retry(self, now):
        """Arm the single retry; a failure of that retry never arms another."""
        if self.data['auto_retry'].get('attempted'):
            self.data['auto_retry']['due'] = 0
            return False
        self.data['auto_retry']['due'] = now + RETRY_DELAY
        return True

    # -- file-backed (v3) helpers -------------------------------------------
    def _new_staging(self, tag):
        path = self.staging / ('travail-' + tag + '-' + secrets.token_hex(8))
        private_directory(path)
        return path

    def _cleanup_staging(self, path):
        if path is not None:
            shutil.rmtree(path, ignore_errors=True)

    def release_extraction(self, digest=None):
        """Drop one private plaintext extraction, never someone else's.

        With no ``digest`` only the extraction created by the calling thread is
        released; a caller that knows the digest (a worker restoring a preview)
        passes it explicitly. Other readers keep their own staging untouched.
        """
        if digest is None:
            digest = getattr(self._extraction_local, 'digest', None)
        if digest is None:
            return
        staging = self._extractions.pop(digest, None)
        if getattr(self._extraction_local, 'digest', None) == digest:
            self._extraction_local.digest = None
        if staging is not None:
            self._cleanup_staging(staging)

    def _keep_extraction(self, digest, staging, result):
        # Replacing a previous extraction of this same thread is safe; another
        # thread's extraction stays registered and usable.
        self.release_extraction()
        self._extractions[digest] = staging
        self._extraction_local.digest = digest
        result['extraction'] = digest

    def _stream_volume(self):
        """Physical size of the state that v2 would have to hold in memory."""
        total = 0
        workspace = self.controller.remote.workspace
        path = Path(workspace.path)
        for candidate in (path, Path(str(path) + '-wal'), Path(str(path) + '-shm')):
            try:
                total += candidate.stat().st_size
            except OSError:
                pass
        root = self.home / 'hermes-fred'
        if root.exists():
            for current, _directories, names in os.walk(root):
                for name in names:
                    try:
                        total += (Path(current) / name).lstat().st_size
                    except OSError:
                        pass
        personal_root = self.home / 'donnees-clients'
        if personal_root.exists():
            for current, _directories, names in os.walk(personal_root):
                for name in names:
                    try:
                        total += (Path(current) / name).lstat().st_size
                    except OSError:
                        pass
        return total

    def _use_v3(self):
        return bool(self.force_v3 or self._stream_volume() >= self.v3_threshold)

    def _capture_streamed(self, staging=None, assume_quiesced=False):
        """Capture the same state as ``_capture`` but keep large parts on disk."""
        c = self.controller
        staging = Path(staging or self._new_staging('capture'))
        from contextlib import nullcontext
        from kiara_shared.file_lock import locked
        quiesce = (nullcontext() if assume_quiesced else
                   c.operations.hermes_snapshot())
        with locked(c.home / 'conversation-images.worker'), quiesce, c.lock, c.wireguard.lock, c.remote.lock, c.remote.accounts.lock, c.remote.workspace.lock:
            files = {name: _read_json_checked(self.home / name) for name in FILES if (self.home / name).exists()}
            registered = registered_profile_ids(files)
            if c.wireguard.vault_path.exists(): files['vault'] = c.wireguard.vault()
            saved = c.wireguard.directory / 'profils-restaures.dpapi'
            profiles = json.loads(protect(saved.read_bytes(), decrypt=True)) if saved.exists() else {}
            if not isinstance(profiles, dict): raise ValueError('Registre des profils personnels illisible.')
            profiles = {identity: profile for identity, profile in profiles.items() if identity in registered}
            signing = c.wireguard.directory / 'signature.dpapi'
            if signing.exists(): files['signing_seed'] = base64.b64encode(protect(signing.read_bytes(), decrypt=True)).decode()
            clients = self.home / 'clients'
            if clients.exists():
                for path in clients.iterdir():
                    if not re.fullmatch(r'[0-9a-f]{16}', path.stem): continue
                    if path.stem not in registered: continue
                    if path.suffix == '.fred-android': profiles[path.stem] = _read_json_checked(path, 65536)
                    elif path.suffix == '.exe' and path.stat().st_size >= 16:
                        try:
                            stream = path.open('rb')
                        except PermissionError:
                            if path.stem in profiles: continue
                            raise
                        with stream:
                            stream.seek(-16, 2); footer = stream.read(16)
                            if footer[4:] != b'QWENPROFILE1': continue
                            size = struct.unpack('<I', footer[:4])[0]
                            if not 0 < size <= 65536 or size + 16 > path.stat().st_size:
                                raise ValueError('Profil personnel à sauvegarder invalide.')
                            stream.seek(-16 - size, 2); profiles[path.stem] = json.loads(stream.read(size))
            files['profiles'] = profiles
            workspace_path = staging / backup_v3.WORKSPACE_NAME
            private_directory(staging)
            c.remote.workspace.backup_to(workspace_path)
            files['workspace'] = workspace_path
            hermes = c.operations.hermes_export_to(staging, registered)
            if hermes is not None: files['hermes'] = hermes
            from conversation_media_backup import capture as capture_media
            files['conversation_media'] = capture_media(self.home, registered)
            personal = self.personal.capture(registered, staging=staging)
            if personal is not None: files['personal_files'] = personal
            web_key = self.home / 'recherche-web.dpapi'
            if web_key.exists(): files['web_key'] = base64.b64encode(protect(web_key.read_bytes(), decrypt=True)).decode()
            extras = {name: _read_json_checked(self.home / name) for name in EXTRA_FILES if name not in FILES and (self.home / name).exists()}
            extras['sauvegardes-planification.json'] = copy.deepcopy(self.data['config'])
            security = {}
            ledger = self.home / 'securite' / 'revocations.json'
            if ledger.exists(): security['revocations.json'] = _read_json_checked(ledger)
            from server_state import installation_id
            security['installation_id'] = installation_id(self.home)
            if 'acces-distants.json' in files:
                from device_fingerprints import DeviceFingerprints
                files['acces-distants.json'] = DeviceFingerprints(files['acces-distants.json']).portable()
        return {'version': 1, 'files': files}, extras, security

    def _mark_unavailable(self, now):
        """Flag catalogued local archives that are gone from a readable folder.

        The record is history: it stays in the catalogue and is only marked
        unavailable. An unreadable or disconnected folder proves nothing, so it
        never changes a record. A folder that no longer exists on a readable
        volume is different from an offline volume: its archives are gone, and
        so is the whole pair when its Agent companion is missing.
        """
        # A pending retention journal must keep matching its catalogue record
        # byte for byte; the availability index is recomputed after recovery.
        if (self.directory / 'retention-en-cours.json').exists():
            return

        def state(folder):
            try:
                with os.scandir(folder):
                    return 'present'
            except FileNotFoundError:
                # The folder vanished. Only a readable volume proves it is really
                # absent: a disconnected drive raises here too on some systems.
                try:
                    with os.scandir(folder.anchor or folder):
                        return 'removed'
                except OSError:
                    return 'unknown'
            except OSError:
                return 'unknown'

        readable = {}
        for record in self.data['catalog']:
            try:
                path = Path(record['file'])
            except (KeyError, TypeError, ValueError):
                continue
            if not path.is_absolute() or not path.name.lower().endswith('.qwenbackup'):
                continue
            folder = path.parent
            if folder not in readable:
                readable[folder] = state(folder)
            if readable[folder] == 'unknown':
                continue
            try:
                present = path.is_file()
            except OSError:
                continue
            if present:
                agent = record.get('agent')
                companion = None
                if isinstance(agent, dict) and agent.get('file'):
                    try:
                        candidate = Path(agent['file'])
                    except (TypeError, ValueError):
                        candidate = None
                    # Only a companion stored beside the archive can be judged
                    # from this readable folder; another location proves nothing.
                    if candidate is not None and candidate.is_absolute() and candidate.parent == folder:
                        companion = candidate
                if companion is not None:
                    try:
                        complete = companion.is_file()
                    except OSError:
                        continue
                    if not complete:
                        record['available'] = False
                        record.setdefault('missing_since', _iso(now))
                        continue
                record['available'] = True
                record.pop('missing_since', None)
            else:
                record['available'] = False
                record.setdefault('missing_since', _iso(now))

    def _reconcile(self):
        warning = 'La recherche d’archives absentes du catalogue est incomplète. Vérifiez l’accès du compte serveur au dossier, puis redémarrez le serveur.'
        self.data['reconcile_warning'] = ''
        self._mark_unavailable(time.time())
        destination = Path(self.data['config']['destination'])
        if not destination.is_dir():
            self.data['reconcile_warning'] = warning
            return
        known = {record.get('file') for record in self.data['catalog']}
        try:
            for name in os.listdir(destination):
                if not name.lower().endswith('.qwenbackup'): continue
                path = destination / name
                try:
                    resolved = str(path.resolve())
                    if resolved in known: continue
                    with path.open('rb') as stream: header = stream.read(11)
                    stat = path.stat()
                    if header not in (HEADER, LEGACY_HEADER, STREAM_HEADER): continue
                    limit = MAX_STREAM_ARCHIVE if header == STREAM_HEADER else MAX_ARCHIVE
                    if stat.st_size > limit: continue
                    identity = path.stem.rsplit('-', 1)[1] if MANAGED_NAME.fullmatch(path.name) else hashlib.sha256(resolved.encode()).hexdigest()[:24]
                    # Hashing a 20 GiB streamed archive at every startup would
                    # be prohibitive; it stays unverified until an explicit
                    # inspection publishes its digest.
                    digest = '' if header == STREAM_HEADER else _hash_file(path)
                    self.data['catalog'].append({'id': identity, 'file': resolved,
                        'timestamp': stat.st_mtime, 'created_at': _iso(stat.st_mtime), 'kind': 'recovered', 'protected': True,
                        'version': 3 if header == STREAM_HEADER else 2 if header == HEADER else 1,
                        'size': stat.st_size, 'sha256': digest, 'verified': False,
                        'summary': {'included': [], 'excluded': EXCLUDED, 'counts': {}},
                        'secondary': {'status': 'disabled', 'file': '', 'attempts': 0, 'error': ''}})
                except OSError:
                    self.data['reconcile_warning'] = warning
        except OSError:
            self.data['reconcile_warning'] = warning

    @staticmethod
    def next_due(config, now):
        hour, minute = map(int, config['time'].split(':'))
        current = dt.datetime.fromtimestamp(now)
        due = current.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if config['frequency'] == 'weekly':
            due += dt.timedelta(days=(config['weekday'] - due.weekday()) % 7)
            if due.timestamp() <= now: due += dt.timedelta(days=7)
        elif due.timestamp() <= now: due += dt.timedelta(days=1)
        return due.timestamp()

    def status(self):
        with self.lock:
            result = copy.deepcopy(self.data)
        result['config']['secret_configured'] = self.secret_path.exists()
        result['next_run'] = _iso(result.pop('next_due', 0)) if result['config']['enabled'] else ''
        result['last_success'] = _iso(result['last_success'])
        result.pop('retry_due', None)
        result.pop('auto_retry', None)
        # Failure diagnostics stay in the catalogue for the administrator only.
        result.pop('diagnostics', None)
        # Missing local archives stay in the catalogue as history but leave the active list.
        result['catalog'] = sorted((record for record in result['catalog'] if record.get('available') is not False),
                                   key=lambda r: r['timestamp'], reverse=True)
        result['recovery_window'] = _recovery_window(
            result['catalog'], result['config'].get('secondary_destination'),
            getattr(self.controller, 'agent_service', None) is not None, time.time(),
        )
        from restore_evidence import status as restoration_status
        result['last_restore_verification'] = restoration_status(self.directory, result['catalog'])
        result['project_backup'] = _project_backup_status(self.controller)
        result['personal_files'] = self.personal.diagnostics()
        result['recovery_phrase_required'] = result['config']['enabled'] and not self.secret_path.exists()
        result['server_required'] = True
        result['busy'] = self.gate.locked()
        return result

    def configure(self, data):
        if not isinstance(data, dict): raise ValueError('Paramètres de sauvegarde attendus.')
        with self.lock:
            if (self.gate.locked() or getattr(self.controller.remote, 'maintenance', False)) and self.exclusive_owner != threading.get_ident():
                raise ValueError('Attendre la sauvegarde en cours avant de modifier sa programmation.')
            cfg = copy.deepcopy(self.data['config'])
            for name in ('enabled', 'time', 'frequency', 'weekday', 'destination', 'secondary_destination', 'retention'):
                if name in data: cfg[name] = copy.deepcopy(data[name])
            if type(cfg['enabled']) is not bool: raise ValueError('Activation de sauvegarde invalide.')
            if not isinstance(cfg['time'], str) or not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', cfg['time']):
                raise ValueError('Heure de sauvegarde attendue au format HH:MM.')
            if cfg['frequency'] not in ('daily', 'weekly') or type(cfg['weekday']) is not int or not 0 <= cfg['weekday'] <= 6:
                raise ValueError('Fréquence de sauvegarde invalide.')
            if not isinstance(cfg['retention'], dict) or set(cfg['retention']) != set(DEFAULT_RETENTION):
                raise ValueError('Conservation quotidienne, hebdomadaire et mensuelle attendue.')
            if any(type(value) is not int or not 0 <= value <= 365 for value in cfg['retention'].values()):
                raise ValueError('Conservation attendue entre 0 et 365 points par catégorie.')
            for name in ('destination', 'secondary_destination'):
                if not isinstance(cfg[name], str) or len(cfg[name]) > 2048: raise ValueError('Destination de sauvegarde invalide.')
                if not cfg[name] and name == 'secondary_destination': continue
                target = Path(cfg[name])
                if not target.is_absolute(): raise ValueError('Choisir un dossier de sauvegarde avec un chemin absolu.')
                cfg[name] = str(target.resolve())
            if cfg['secondary_destination'] and cfg['secondary_destination'] == cfg['destination']:
                raise ValueError('La seconde copie nécessite un dossier différent.')
            password = data.get('password')
            if password:
                cipher(password, b'\x00' * 16)  # Same recovery-phrase limits as the portable format.
            if cfg['enabled'] and not password and not self.secret_path.exists():
                raise ValueError('Définir une phrase de récupération avant d’activer les sauvegardes automatiques.')
            # The encrypted second copy may target a disconnected NAS. It is retried later.
            private_directory(Path(cfg['destination']))
            previous_secret = self.secret_path.read_bytes() if self.secret_path.exists() else None
            try:
                if password: _atomic_bytes(self.secret_path, protect(password.encode('utf-8')))
                previous = self.data
                self.data = {**self.data, 'config': cfg,
                             'next_due': self.next_due(cfg, time.time()) if cfg['enabled'] else 0,
                             'retry_due': 0, 'auto_retry': {'due': 0, 'attempted': False}}
                self._save()
            except Exception:
                if 'previous' in locals(): self.data = previous
                if previous_secret is None: self.secret_path.unlink(missing_ok=True)
                else: _atomic_bytes(self.secret_path, previous_secret)
                raise
        return self.status()

    def _capture(self):
        c = self.controller
        # The image worker can consult access rights while holding its file lock.
        from kiara_shared.file_lock import locked
        with locked(c.home / 'conversation-images.worker'), c.operations.hermes_snapshot(), c.lock, c.wireguard.lock, c.remote.lock, c.remote.accounts.lock, c.remote.workspace.lock:
            files = {name: _read_json_checked(self.home / name) for name in FILES if (self.home / name).exists()}
            registered = registered_profile_ids(files)
            if c.wireguard.vault_path.exists(): files['vault'] = c.wireguard.vault()
            saved = c.wireguard.directory / 'profils-restaures.dpapi'
            profiles = json.loads(protect(saved.read_bytes(), decrypt=True)) if saved.exists() else {}
            if not isinstance(profiles, dict): raise ValueError('Registre des profils personnels illisible.')
            profiles = {identity: profile for identity, profile in profiles.items() if identity in registered}
            signing = c.wireguard.directory / 'signature.dpapi'
            if signing.exists(): files['signing_seed'] = base64.b64encode(protect(signing.read_bytes(), decrypt=True)).decode()
            clients = self.home / 'clients'
            if clients.exists():
                for path in clients.iterdir():
                    if not re.fullmatch(r'[0-9a-f]{16}', path.stem): continue
                    if path.stem not in registered: continue
                    if path.suffix == '.fred-android': profiles[path.stem] = _read_json_checked(path, 65536)
                    elif path.suffix == '.exe' and path.stat().st_size >= 16:
                        try:
                            stream = path.open('rb')
                        except PermissionError:
                            # Restored profiles are also checked against the live access
                            # registry and vault before an archive can be accepted.
                            if path.stem in profiles: continue
                            raise
                        with stream:
                            stream.seek(-16, 2); footer = stream.read(16)
                            if footer[4:] != b'QWENPROFILE1': continue
                            size = struct.unpack('<I', footer[:4])[0]
                            if not 0 < size <= 65536 or size + 16 > path.stat().st_size:
                                raise ValueError('Profil personnel à sauvegarder invalide.')
                            stream.seek(-16 - size, 2); profiles[path.stem] = json.loads(stream.read(size))
            files['profiles'] = profiles
            files['workspace'] = c.remote.workspace.backup()
            hermes = c.operations.hermes_export(registered)
            if hermes is not None: files['hermes'] = hermes
            from conversation_media_backup import capture as capture_media
            files['conversation_media'] = capture_media(self.home, registered)
            personal = self.personal.capture(registered)
            if personal is not None: files['personal_files'] = personal
            web_key = self.home / 'recherche-web.dpapi'
            if web_key.exists(): files['web_key'] = base64.b64encode(protect(web_key.read_bytes(), decrypt=True)).decode()
            extras = {name: _read_json_checked(self.home / name) for name in EXTRA_FILES if name not in FILES and (self.home / name).exists()}
            # Portable policy, never the machine-bound DPAPI secret or running-job catalogue.
            extras['sauvegardes-planification.json'] = copy.deepcopy(self.data['config'])
            security = {}
            ledger = self.home / 'securite' / 'revocations.json'
            if ledger.exists(): security['revocations.json'] = _read_json_checked(ledger)
            from server_state import installation_id
            security['installation_id'] = installation_id(self.home)
            if 'acces-distants.json' in files:
                from device_fingerprints import DeviceFingerprints
                files['acces-distants.json'] = DeviceFingerprints(files['acces-distants.json']).portable()
        return {'version': 1, 'files': files}, extras, security

    def _summary(self, package, extras, security, version, created_at='', streamed=False):
        from restoration import validate_package
        validate_package(self.controller, package, streamed=streamed)
        if 'revocations.json' in security:
            from devices import Revocations
            Revocations.validate(security['revocations.json'])
        if 'installation_id' in security and (not isinstance(security['installation_id'], str) or not re.fullmatch('[0-9a-f]{32}', security['installation_id'])):
            raise ValueError('Origine de sauvegarde invalide.')
        if 'derniers-reglages-valides.json' in extras:
            from core import validate
            validate(extras['derniers-reglages-valides.json'])
        activity = extras.get('appareils-activite.json', {})
        if not isinstance(activity, dict) or len(activity) > 10000 or any(not isinstance(key, str) or not re.fullmatch('[0-9a-f]{16}', key) or not isinstance(value, dict) for key, value in activity.items()):
            raise ValueError('Activité des appareils sauvegardée invalide.')
        policy = extras.get('sauvegardes-planification.json')
        if policy is not None:
            if (not isinstance(policy, dict) or type(policy.get('enabled')) is not bool
                or not isinstance(policy.get('time'), str) or not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', policy['time'])
                or policy.get('frequency') not in ('daily', 'weekly')
                or type(policy.get('weekday')) is not int or not 0 <= policy['weekday'] <= 6
                or not isinstance(policy.get('retention'), dict) or set(policy['retention']) != set(DEFAULT_RETENTION)
                or any(type(value) is not int or not 0 <= value <= 365 for value in policy['retention'].values())):
                raise ValueError('Programmation sauvegardée invalide.')
        files = package['files']
        if streamed:
            from hermes_backup import FilePackage
            if not isinstance(files.get('workspace'), Path):
                raise ValueError('Instantané Workspace fichier attendu.')
            if 'hermes' in files and not isinstance(files['hermes'], FilePackage):
                raise ValueError('Instantané Hermes fichier attendu.')
        else:
            # Formats 1/2 are JSON only: never accept internal Path-backed objects.
            if 'workspace' in files and not isinstance(files['workspace'], str):
                raise ValueError('Contenu de sauvegarde invalide.')
            if 'hermes' in files and not isinstance(files['hermes'], dict):
                raise ValueError('Contenu de sauvegarde invalide.')
        counts = {'profiles': len(files.get('profiles', {})), 'accounts': len(files.get('comptes.json', []))}
        if 'conversation_media' in files:
            counts['conversation_images'] = len(files['conversation_media']['images'])
            counts['conversation_diagrams'] = len(files['conversation_media']['diagrams'])
        if 'personal_files' in files:
            validate_snapshot(files['personal_files'], registered_profile_ids(files))
            counts.update(snapshot_counts(files['personal_files']))
        if 'hermes' in files:
            if streamed:
                counts['hermes_files'] = len(files['hermes'].files)
                counts['hermes_profiles'] = len({name.split('/')[1] for name in files['hermes'].files if name.startswith('profiles/')})
            else:
                counts['hermes_files'] = len(files['hermes']['files'])
                counts['hermes_profiles'] = len({name.split('/')[1] for name in files['hermes']['files'] if name.startswith('profiles/')})
        if 'workspace' in files:
            access = files.get('acces-distants.json', {})
            owners = {r['id'] for r in access.get('clients', []) + access.get('deleted_clients', [])}
            if streamed:
                _workspace_counts(Path(files['workspace']), counts)
            else:
                raw = self.controller.remote.workspace.validate_backup(files['workspace'], owners)
                memory = sqlite3.connect(':memory:')
                try:
                    memory.deserialize(raw)
                    _workspace_table_counts(memory, counts)
                finally: memory.close()
        # Profiles are secrets. Validate correlation but expose only their number.
        from profiles import validate_access, match, public_key
        if 'acces-distants.json' in files:
            access = validate_access(files['acces-distants.json'])
            records = {r['id']: r for r in access['clients'] + access.get('deleted_clients', [])}
            server_key = files.get('wireguard.json', {}).get('public_key')
            for identity, profile in files.get('profiles', {}).items():
                if identity not in records: raise ValueError('Profil sauvegardé sans destinataire enregistré.')
                psk = files.get('vault', {}).get('peers', {}).get(identity)
                if psk is None: raise ValueError('Clé partagée absente du coffre sauvegardé.')
                match(records[identity], profile, server_key, psk)
            if files.get('vault') and server_key and public_key(files['vault']['private_key']) != server_key:
                raise ValueError('Coffre incompatible avec la configuration WireGuard.')
        return {'version': version, 'created_at': created_at, 'counts': counts,
                'included': sorted(list(files) + list(extras)), 'excluded': copy.deepcopy(EXCLUDED),
                'revocation_ledger': 'revocations.json' in security, 'verified': True,
                'effects': ['Restauration complète des données du serveur',
                            'Accès distant désactivé et sessions invalidées',
                            'Tâches en attente : relance manuelle nécessaire',
                            'Révocations actuelles conservées ; programmation restaurée désactivée']}

    def _decode(self, blob, password, key=None):
        if len(blob) > MAX_ARCHIVE or len(blob) < 28: raise ValueError('Sauvegarde trop volumineuse ou tronquée.')
        version = 2 if blob.startswith(HEADER) else 1 if blob.startswith(LEGACY_HEADER) else 0
        if not version: raise ValueError('Format de sauvegarde invalide.')
        try:
            document = json.loads((key or cipher(password, blob[11:27])).decrypt(blob[27:]))
        except (InvalidToken, ValueError, UnicodeError, TypeError):
            raise ValueError('Sauvegarde invalide ou phrase incorrecte.') from None
        if not isinstance(document, dict): raise ValueError('Contenu de sauvegarde invalide.')
        if version == 2:
            package = document.get('package'); extras = document.get('extras', {}); security = document.get('security', {})
            if document.get('version') != 2 or not isinstance(extras, dict) or not isinstance(security, dict):
                raise ValueError('Contenu de sauvegarde invalide.')
            if set(extras) - set(EXTRA_FILES + ('sauvegardes-planification.json',)) or set(security) - {'revocations.json', 'installation_id'}:
                raise ValueError('Configuration supplémentaire inconnue.')
        else: package = document; extras = {}; security = {}
        if not isinstance(package, dict) or package.get('version') != 1 or not isinstance(package.get('files'), dict):
            raise ValueError('Contenu de sauvegarde invalide.')
        if set(package['files']) - set(FILES + ['vault', 'profiles', 'signing_seed', 'workspace', 'web_key', 'hermes', 'personal_files', 'conversation_media']):
            raise ValueError('Fichier de sauvegarde inconnu.')
        if version == 2 and document.get('manifest') != _manifest(package, extras, security):
            raise ValueError('Manifeste de sauvegarde endommagé.')
        summary = self._summary(package, extras, security, version, document.get('created_at', ''))
        if 'agent' in document and version == 2:
            agent = document['agent']
            if (not isinstance(agent, dict) or set(agent) != {'size', 'sha256'}
                    or type(agent['size']) is not int or agent['size'] <= 0
                    or not isinstance(agent['sha256'], str) or len(agent['sha256']) != 64
                    or any(char not in '0123456789abcdef' for char in agent['sha256'])):
                raise ValueError('Empreinte de l’archive Agent invalide.')
            summary['agent'] = agent
        return {'summary': summary, 'package': package, 'extras': extras, 'security': security}

    def _selection(self, data):
        if not isinstance(data, dict): raise ValueError('Sauvegarde à sélectionner.')
        if data.get('id'):
            with self.lock:
                record = next((r for r in self.data['catalog'] if r.get('id') == data['id']), None)
                if record is None: raise ValueError('Sauvegarde absente du catalogue.')
                return Path(record['file']), copy.deepcopy(record)
        if not isinstance(data.get('file'), str) or not data['file']: raise ValueError('Choisir un fichier de sauvegarde.')
        path = Path(data['file'])
        if not path.is_absolute(): raise ValueError('Chemin de sauvegarde absolu attendu.')
        return path, None

    def resolve(self, data):
        return self._selection(data)[0]

    def inspect(self, data):
        path, selected = self._selection(data)
        self.release_extraction()
        try:
            result = self._inspect_path(path, data, selected)
        except (OSError, _IncompleteArchive) as primary_error:
            if selected is None:
                raise
            secondary = selected.get('secondary') or {}
            if secondary.get('status') != 'copied' or not secondary.get('file'):
                if isinstance(primary_error, OSError):
                    raise ValueError('Archive principale inaccessible. Aucune copie secondaire enregistrée.') from None
                raise
            alternate = Path(secondary['file'])
            if (not alternate.is_absolute() or alternate.name != path.name or alternate == path
                    or (secondary.get('destination') and alternate.parent != Path(secondary['destination']))
                    or not re.fullmatch('[0-9a-f]{64}', selected.get('sha256') or '')
                    or type(selected.get('size')) is not int):
                raise ValueError('Référence de copie secondaire incomplète dans le catalogue.') from None
            try:
                # The returned paths identify the pair actually checked. Keep the primary catalogue intact.
                return self._inspect_path(alternate, data, selected)
            except OSError:
                raise ValueError('Archive principale et copie secondaire inaccessibles. Vérifiez leurs emplacements.') from None
        resolved = result['summary']['file']
        # Adoption is explicit: recovered archives are never retention candidates before verification.
        with self.lock:
            record = next((r for r in self.data['catalog'] if r.get('file') == resolved), None)
            if record:
                record.update(verified=True, summary=result['summary'], sha256=result['summary']['sha256'])
                if result['summary'].get('agent'):
                    record['agent'] = dict(result['summary']['agent'])
                self._save()
        return result

    def _decode_v3(self, path, password, staging):
        size = Path(path).stat().st_size
        if size > MAX_STREAM_ARCHIVE:
            raise ValueError('Archive de sauvegarde trop volumineuse.')
        # Fernet/base64 grows the wire by one third: the plaintext extraction is
        # about three quarters of the archive size, not a multiple of it.
        needed = size * 3 // 4 + 128 * 1024 * 1024
        if shutil.disk_usage(staging).free < needed:
            raise OSError(errno.ENOSPC, 'Lecture de sauvegarde')
        result = backup_v3.read_bundle(path, password, staging)
        result['summary'] = self._summary(
            result['package'], result['extras'], result['security'], 3,
            result.get('created_at', ''), streamed=True)
        if result.get('agent') is not None:
            result['summary']['agent'] = dict(result['agent'])
        return result

    def _inspect_v3(self, path, data, selected):
        try:
            size = Path(path).stat().st_size
        except OSError:
            raise ValueError('Sauvegarde introuvable.') from None
        if size > MAX_STREAM_ARCHIVE:
            raise ValueError('Archive de sauvegarde trop volumineuse.')
        staging = self._new_staging('inspect')
        try:
            result = self._decode_v3(path, self.resolve_password(data), staging)
            size, digest = stream_hash(path, limit=MAX_WIRE_BYTES)
            if selected and ((selected.get('sha256') and selected['sha256'] != digest)
                             or (selected.get('size') is not None and selected['size'] != size)):
                raise _IncompleteArchive('L’archive ne correspond pas à l’empreinte ou à la taille du catalogue.')
            agent = result['summary'].get('agent')
            if agent is not None:
                companion = path.with_suffix('.kiara-agent')
                if (not companion.is_file() or companion.stat().st_size != agent['size']
                        or _hash_file(companion) != agent['sha256']):
                    raise _IncompleteArchive('Archive Agent associée absente ou endommagée.')
                agent['file'] = str(companion.resolve())
            result['summary'].update(file=str(path.resolve()), size=size, sha256=digest)
            self._keep_extraction(digest, staging, result)
            return result
        except BaseException:
            self._cleanup_staging(staging)
            raise

    def _inspect_path(self, path, data, selected):
        with path.open('rb') as stream:
            header = stream.read(11)
        if header == STREAM_HEADER:
            return self._inspect_v3(path, data, selected)
        if header not in (HEADER, LEGACY_HEADER):
            raise ValueError('Format de sauvegarde invalide.')
        # Bind the validated plaintext and public fingerprint to the same immutable bytes.
        with path.open('rb') as stream:
            size = os.fstat(stream.fileno()).st_size
            if size > MAX_ARCHIVE: raise ValueError('Sauvegarde trop volumineuse.')
            # BufferedReader allocates the requested size before shrinking it:
            # reading the 400 MiB limit inflated even a small archive's RSS.
            blob = stream.read(size + 1)
            if len(blob) != size: raise ValueError('Sauvegarde modifiée pendant sa lecture ; réessayez.')
        if len(blob) > MAX_ARCHIVE: raise ValueError('Sauvegarde trop volumineuse.')
        result = self._decode(blob, self.resolve_password(data))
        digest = hashlib.sha256(blob).hexdigest()
        if selected and ((selected.get('sha256') and selected['sha256'] != digest)
                         or (selected.get('size') is not None and selected['size'] != len(blob))):
            raise _IncompleteArchive('L’archive ne correspond pas à l’empreinte ou à la taille du catalogue.')
        agent = result['summary'].get('agent')
        if agent is not None:
            companion = path.with_suffix('.kiara-agent')
            if (not companion.is_file() or companion.stat().st_size != agent['size']
                    or _hash_file(companion) != agent['sha256']):
                raise _IncompleteArchive('Archive Agent associée absente ou endommagée.')
            agent['file'] = str(companion.resolve())
        result['summary'].update(file=str(path.resolve()), size=len(blob), sha256=digest)
        return result

    def archive_digest(self, path):
        """SHA-256 of an archive, refusing a streamed file above its wire bound."""
        path = Path(path)
        try:
            with path.open('rb') as stream:
                header = stream.read(len(STREAM_HEADER))
            if header == STREAM_HEADER:
                return stream_hash(path, limit=MAX_WIRE_BYTES)[1]
            size = path.stat().st_size
        except OSError:
            raise ValueError('Sauvegarde introuvable.') from None
        if size > MAX_ARCHIVE:
            raise ValueError('Sauvegarde trop volumineuse.')
        return _hash_file(path)

    def resolve_password(self, data):
        """Internal only; callers must never include this result in an API response."""
        password = data.get('password') if isinstance(data, dict) else data
        if password: return password
        try: return protect(self.secret_path.read_bytes(), decrypt=True).decode('utf-8')
        except (OSError, UnicodeError): raise ValueError('Saisir la phrase de récupération de cette sauvegarde.') from None

    def setup_automatic(self):
        """Explicit operator setup; the response contains a private path, never the phrase."""
        recovery = self.directory / 'phrase-recuperation.txt'
        private_directory(self.directory)
        existing = self.resolve_password(None) if self.secret_path.exists() else None
        if recovery.exists():
            if recovery.stat().st_size > 8192: raise ValueError('Fichier de récupération trop volumineux.')
            password = recovery.read_text(encoding='utf-8')
            cipher(password, b'\x00' * 16)
            if existing is not None and not hmac.compare_digest(password.encode(), existing.encode()):
                raise ValueError('La phrase de récupération enregistrée ne correspond pas au secret automatique ; vérifier les fichiers avant activation.')
        else:
            password = existing if existing is not None else secrets.token_urlsafe(36)
            _atomic_bytes(recovery, password.encode('utf-8'))
        result = self.configure({'enabled': True, 'password': password})
        result['recovery_file'] = str(recovery.resolve())
        result['message'] = 'Sauvegardes automatiques activées. Conserver une copie indépendante du fichier de récupération privé.'
        return result

    @contextmanager
    def exclusive(self):
        """Coordinate a restoration with manual and scheduled backup workers."""
        if not self.gate.acquire(blocking=False): raise ValueError('Une opération de sauvegarde est déjà en cours.')
        self.exclusive_owner = threading.get_ident()
        try: yield
        finally:
            self.exclusive_owner = None
            self.gate.release()

    def register_legacy(self, file, kind='rollback', protected=True, password=None):
        path = Path(file).resolve()
        if not path.is_file(): raise ValueError('Point de retour introuvable ou trop volumineux.')
        with path.open('rb') as stream:
            header = stream.read(11)
        if header == STREAM_HEADER:
            if path.stat().st_size > MAX_STREAM_ARCHIVE:
                raise ValueError('Point de retour introuvable ou trop volumineux.')
            if password:
                staging = self._new_staging('register')
                try:
                    summary = self._decode_v3(path, self.resolve_password(password), staging)['summary']
                finally:
                    self._cleanup_staging(staging)
            else:
                summary = {'counts': {}, 'included': [], 'excluded': copy.deepcopy(EXCLUDED)}
            version = 3
        else:
            if path.stat().st_size > MAX_ARCHIVE: raise ValueError('Point de retour introuvable ou trop volumineux.')
            summary = self._decode(path.read_bytes(), self.resolve_password(password))['summary'] if password else {
                'counts': {}, 'included': [], 'excluded': copy.deepcopy(EXCLUDED)}
            version = 2 if header == HEADER else 1
        timestamp = path.stat().st_mtime
        record = {'id': hashlib.sha256(str(path).encode()).hexdigest()[:24], 'file': str(path),
                  'timestamp': timestamp, 'created_at': _iso(timestamp), 'kind': kind, 'protected': bool(protected),
                  'version': version, 'size': path.stat().st_size, 'sha256': _hash_file(path), 'verified': bool(password),
                  'summary': summary, 'secondary': {'status': 'disabled', 'file': '', 'attempts': 0, 'error': ''}}
        with self.lock:
            self.data['catalog'] = [r for r in self.data['catalog'] if r['file'] != str(path)] + [record]
            self._save()
        return copy.deepcopy(record)

    def _phase(self, phase, message):
        with self.lock:
            if self.data['job'].get('state') == 'running':
                self.data['job'].update(phase=phase, message=message)
                self._save()

    def _create(self, password, kind='manual', protected=False):
        if kind not in ('manual', 'automatic', 'rollback', 'pre_restore'): raise ValueError('Type de sauvegarde invalide.')
        if self._use_v3():
            return self._create_v3(password, kind, protected)
        salt = secrets.token_bytes(16); key = cipher(password, salt)
        self._phase('snapshot', 'Instantané cohérent des données et des réglages.')
        package, extras, security = self._capture()
        timestamp = time.time()
        created = _iso(timestamp)
        summary = self._summary(package, extras, security, 2, created)
        document = {'version': 2, 'server_version': VERSION, 'created_at': created,
                    'package': package, 'extras': extras, 'security': security,
                    'manifest': _manifest(package, extras, security)}
        raw = _canonical(document)
        if 'personal_files' in package['files'] and len(raw) + 64 > MAX_ARCHIVE:
            raise ValueError('Fichiers personnels trop volumineux pour la sauvegarde.')
        with self.lock: destination = Path(self.data['config']['destination'])
        private_directory(destination)
        if shutil.disk_usage(destination).free < len(raw) * 2 + 1024 * 1024:
            raise OSError(errno.ENOSPC, 'Sauvegarde')
        identity = secrets.token_hex(12)
        target = destination / ('fred-' + dt.datetime.fromtimestamp(timestamp).strftime('%Y%m%d-%H%M%S') + '-' + identity + '.qwenbackup')
        agent = getattr(self.controller, 'agent_service', None)
        companion = target.with_suffix('.kiara-agent') if agent is not None else None
        temporary = target.with_suffix('.verification.tmp')
        agent_metadata = None
        try:
            if companion is not None:
                self._phase('agent', 'Sauvegarde et vérification des données Projets.')
                agent.backup_archive(companion, password)
                agent_metadata = {'size': companion.stat().st_size, 'sha256': _hash_file(companion)}
                document['agent'] = agent_metadata
                raw = _canonical(document)
            self._phase('encrypt', 'Chiffrement de l’archive portable.')
            blob = HEADER + salt + key.encrypt(raw)
            if len(blob) > MAX_ARCHIVE: raise ValueError('Sauvegarde trop volumineuse.')
            blob_size = len(blob)
            digest = hashlib.sha256(blob).hexdigest()
            _atomic_bytes(temporary, blob)
            # Verification decrypts a fresh immutable archive. Release the
            # original plaintext and ciphertext before that second traversal.
            del blob, raw, document, package, extras, security
            self._phase('verify', 'Vérification du chiffrement, du manifeste et de la base SQLite.')
            self._decode(temporary.read_bytes(), password, key=key)
            if _hash_file(temporary) != digest: raise ValueError('Archive modifiée pendant sa vérification.')
            os.replace(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)
            if companion is not None and not target.exists() and companion.is_file():
                companion.unlink(missing_ok=True)
        record = {'id': identity, 'file': str(target.resolve()), 'timestamp': timestamp, 'created_at': created,
                  'kind': kind, 'protected': bool(protected or kind in ('rollback', 'pre_restore')), 'version': 2,
                  'size': blob_size, 'sha256': digest, 'verified': True, 'summary': summary,
                  'secondary': {'status': 'disabled', 'file': '', 'attempts': 0, 'error': ''}}
        if agent_metadata is not None:
            record['agent'] = {'file': str(companion), **agent_metadata}
        with self.lock:
            secondary = self.data['config']['secondary_destination']
            if secondary: record['secondary'].update(status='pending', next_retry=0, destination=secondary)
            self.data['catalog'].append(record)
            self.data.update(last_success=timestamp, last_error='')
            self._save()
        if secondary:
            self._phase('copy', 'Création de la seconde copie chiffrée.')
            self._copy(record)
        self._phase('retention', 'Conservation des points vérifiés et des points de retour.')
        self.prune()
        return {'id': identity, 'file': str(target.resolve()), 'message': 'Sauvegarde chiffrée créée et vérifiée.',
                **({'agent': copy.deepcopy(record['agent'])} if companion is not None else {}),
                'secondary': copy.deepcopy(record['secondary'])}

    def _require_stream_space(self, destination):
        """Reserve the capture, the encrypted wire copy and an install margin."""
        volume = self._stream_volume()
        margin = 1024 * 1024 * 1024
        # Fernet + base64: the archive on the wire is one third larger than the
        # captured plaintext, plus the authenticated frame overhead.
        wire = volume * 4 // 3 + 64 * 1024 * 1024
        home_free = shutil.disk_usage(self.directory).free
        if Path(destination).anchor.casefold() == self.directory.anchor.casefold():
            if home_free < volume + wire + margin:
                raise OSError(errno.ENOSPC, 'Sauvegarde')
            return
        if home_free < volume + margin or shutil.disk_usage(destination).free < wire + margin:
            raise OSError(errno.ENOSPC, 'Sauvegarde')

    def _create_v3(self, password, kind='manual', protected=False, target=None,
                   register=True, assume_quiesced=False):
        """Create a file-backed archive without materialising the state in RAM."""
        if kind not in ('manual', 'automatic', 'rollback', 'pre_restore'):
            raise ValueError('Type de sauvegarde invalide.')
        with self.lock:
            configured = Path(self.data['config']['destination'])
        if target is not None:
            target = Path(target)
            if not target.is_absolute():
                raise ValueError('Chemin de sauvegarde absolu attendu.')
            destination = target.parent
        else:
            destination = configured
        private_directory(destination)
        timestamp = time.time()
        created = _iso(timestamp)
        staging = self._new_staging('v3')
        agent = getattr(self.controller, 'agent_service', None) if register else None
        companion = None
        temporary = None
        try:
            self._require_stream_space(destination)
            self._phase('snapshot', 'Instantané cohérent des données et des réglages.')
            package, extras, security = self._capture_streamed(
                staging=staging, assume_quiesced=assume_quiesced)
            summary = self._summary(package, extras, security, 3, created, streamed=True)
            identity = secrets.token_hex(12)
            if target is None:
                target = destination / ('fred-' + dt.datetime.fromtimestamp(timestamp).strftime('%Y%m%d-%H%M%S') + '-' + identity + '.qwenbackup')
            else:
                target = Path(target)
                if not target.is_absolute():
                    raise ValueError('Chemin de sauvegarde absolu attendu.')
                target.parent.mkdir(parents=True, exist_ok=True)
            companion = target.with_suffix('.kiara-agent') if agent is not None else None
            temporary = target.with_suffix('.verification.tmp')
            agent_metadata = None
            if companion is not None:
                self._phase('agent', 'Sauvegarde et vérification des données Projets.')
                agent.backup_archive(companion, password)
                agent_metadata = {'size': companion.stat().st_size, 'sha256': _hash_file(companion)}
                summary['agent'] = agent_metadata
            self._phase('encrypt', 'Chiffrement en flux de l’archive portable.')
            backup_v3.write_bundle(temporary, password, package, extras, security,
                                   created, VERSION, staging, agent=agent_metadata)
            del package, extras, security
            size = temporary.stat().st_size
            if size > MAX_STREAM_ARCHIVE:
                raise ValueError('Sauvegarde trop volumineuse.')
            # The plaintext capture has served its purpose: free it before the
            # verification extracts the archive again into private staging.
            self._cleanup_staging(staging)
            staging = None
            self._phase('verify', 'Vérification du chiffrement, du manifeste et de la base SQLite.')
            verify = self._new_staging('verify')
            try:
                decoded = self._decode_v3(temporary, password, verify)
                self._summary(decoded['package'], decoded['extras'], decoded['security'],
                              3, created, streamed=True)
            finally:
                self._cleanup_staging(verify)
            size, digest = stream_hash(temporary, limit=MAX_WIRE_BYTES)
            os.replace(temporary, target)
        finally:
            self._cleanup_staging(staging)
            if temporary is not None:
                temporary.unlink(missing_ok=True)
            if companion is not None and not target.exists():
                companion.unlink(missing_ok=True)
        record = {'id': identity, 'file': str(target.resolve()), 'timestamp': timestamp,
                  'created_at': created, 'kind': kind,
                  'protected': bool(protected or kind in ('rollback', 'pre_restore')),
                  'version': 3, 'size': size, 'sha256': digest, 'verified': True,
                  'summary': summary,
                  'secondary': {'status': 'disabled', 'file': '', 'attempts': 0, 'error': ''}}
        if agent_metadata is not None:
            record['agent'] = {'file': str(companion), **agent_metadata}
        if not register:
            return {'file': str(target.resolve()), 'sha256': digest, 'size': size,
                    'created_at': created, 'identity': identity, 'summary': summary}
        with self.lock:
            secondary = self.data['config']['secondary_destination']
            if secondary: record['secondary'].update(status='pending', next_retry=0, destination=secondary)
            self.data['catalog'].append(record)
            self.data.update(last_success=timestamp, last_error='')
            self._save()
        if secondary:
            self._phase('copy', 'Création de la seconde copie chiffrée.')
            self._copy(record)
        self._phase('retention', 'Conservation des points vérifiés et des points de retour.')
        self.prune()
        return {'id': identity, 'file': str(target.resolve()),
                'message': 'Sauvegarde chiffrée créée et vérifiée en flux.',
                **({'agent': copy.deepcopy(record['agent'])} if companion is not None else {}),
                'secondary': copy.deepcopy(record['secondary'])}

    def create_rollback(self, password=None):
        """Write a portable v3 return point for the current state.

        The archive uses a fresh recovery phrase which the caller stores in the
        small DPAPI recovery descriptor; the archive itself remains independent.
        """
        phrase = password or secrets.token_urlsafe(36)
        target = self.directory / 'retour-restauration.qwenbackup'
        temporary = target.with_suffix('.tmp-' + secrets.token_hex(6))
        try:
            info = self._create_v3(phrase, 'pre_restore', protected=True,
                                   target=temporary, register=False, assume_quiesced=True)
            os.replace(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)
        return {'file': str(target.resolve()), 'sha256': info['sha256'],
                'size': info['size'], 'created_at': info['created_at'],
                'password': phrase, 'summary': info['summary']}

    def register_rollback(self, info, kind='pre_restore'):
        """Catalogue an already-created portable return point without re-reading it."""
        path = Path(info['file']).resolve()
        timestamp = time.time()
        record = {'id': hashlib.sha256(str(path).encode()).hexdigest()[:24], 'file': str(path),
                  'timestamp': timestamp, 'created_at': info.get('created_at') or _iso(timestamp),
                  'kind': kind, 'protected': True, 'version': 3,
                  'size': info['size'], 'sha256': info['sha256'], 'verified': True,
                  'summary': info.get('summary') or {'counts': {}, 'included': [],
                                                     'excluded': copy.deepcopy(EXCLUDED)},
                  'secondary': {'status': 'disabled', 'file': '', 'attempts': 0, 'error': ''}}
        with self.lock:
            self.data['catalog'] = [r for r in self.data['catalog'] if r.get('file') != str(path)] + [record]
            self._save()
        return copy.deepcopy(record)

    def publication_pending(self):
        publication = getattr(self.controller.remote, 'publication', None)
        return publication is not None and publication.pending()

    def create(self, password, kind='manual', protected=False):
        if getattr(self.controller.remote, 'maintenance', False): raise ValueError('Serveur en maintenance ; sauvegarde suspendue.')
        if not self.gate.acquire(blocking=False): raise ValueError('Une opération de sauvegarde est déjà en cours.')
        try:
            if self.publication_pending(): raise ValueError('Mise à jour de Kiara ; sauvegarde suspendue.')
            return self._create(password, kind, protected)
        except Exception as error: raise ValueError(_message(error)) from None
        finally: self.gate.release()

    def start(self, data):
        if self.closed.is_set(): raise ValueError('Le service de sauvegardes est arrêté.')
        if getattr(self.controller.remote, 'maintenance', False): raise ValueError('Serveur en maintenance ; sauvegarde suspendue.')
        if not isinstance(data, dict): raise ValueError('Paramètres de sauvegarde attendus.')
        password = self.resolve_password(data)
        cipher(password, b'\x00' * 16)
        if not self.gate.acquire(blocking=False): raise ValueError('Une opération de sauvegarde est déjà en cours.')
        try:
            if self.publication_pending(): raise ValueError('Mise à jour de Kiara ; sauvegarde suspendue.')
            with self.lock:
                kind = data.get('kind', 'manual')
                retry = bool(data.get('retry'))
                # An automatic start from outside the retry path opens a fresh
                # episode: the budget of a previous one no longer applies.
                if kind == 'automatic' and not retry:
                    self._reset_retry()
                self.data['job'] = {'id': secrets.token_hex(12), 'state': 'running', 'phase': 'waiting',
                    'message': 'Sauvegarde démarrée côté serveur.', 'started_at': _iso(time.time()),
                    'finished_at': '', 'kind': kind, 'retry': retry}
                self._save()
            self.thread = threading.Thread(target=self._worker, args=(password, kind, bool(data.get('protected', False))),
                                           name='fred-backup', daemon=True)
            self.thread.start()
        except Exception:
            self.gate.release(); raise
        return self.status()

    def _worker(self, password, kind, protected):
        try:
            result = self._create(password, kind, protected)
            with self.lock:
                self.data['job'].update(state='succeeded', phase='complete', message=result['message'], result=result, finished_at=_iso(time.time()))
                self.data['job'].pop('diagnostic', None)
                self.data['retry_due'] = 0
                if kind == 'automatic': self._reset_retry()
                self._save()
        except Exception as error:
            with self.lock:
                message = _message(error)
                phase = self.data['job'].get('phase') or 'failed'
                self.data['job'].update(state='failed', phase='failed', message=message, finished_at=_iso(time.time()),
                                        diagnostic=_diagnostic(error, phase))
                # A failed job never carries the result of a previous success.
                self.data['job'].pop('result', None)
                self._note_diagnostic(self.data['job']['diagnostic'])
                self.data['last_error'] = message
                if kind == 'automatic':
                    self.data['retry_due'] = 0
                    self._schedule_retry(time.time())
                self._save()
        finally:
            password = None
            self.gate.release()

    def _copy(self, record):
        secondary = record['secondary']
        secondary['attempts'] += 1
        source = Path(record['file'])
        destination = Path(secondary['destination'])
        target = destination / source.name
        temporary = target.with_suffix('.copy.tmp')
        try:
            # No plaintext is written on the NAS. Failure cannot invalidate the local archive.
            destination.mkdir(parents=True, exist_ok=True)
            if _hash_file(source) != record['sha256']: raise ValueError('Archive source endommagée.')
            agent = record.get('agent')
            if agent:
                agent_source = Path(agent['file'])
                if agent_source != source.with_suffix('.kiara-agent') or _hash_file(agent_source) != agent['sha256']:
                    raise ValueError('Archive Agent source endommagée.')
                if shutil.disk_usage(destination).free < record['size'] + agent['size'] + 1024 * 1024:
                    raise OSError(errno.ENOSPC, 'Seconde copie')
                agent_target = target.with_suffix('.kiara-agent')
                agent_temp = agent_target.with_suffix('.agent-copy.tmp')
                try:
                    with agent_source.open('rb') as reader, agent_temp.open('wb') as writer:
                        shutil.copyfileobj(reader, writer, 1024 * 1024)
                        writer.flush(); os.fsync(writer.fileno())
                    if _hash_file(agent_temp) != agent['sha256'] or agent_temp.stat().st_size != agent['size']:
                        raise ValueError('Seconde copie Agent endommagée.')
                    os.replace(agent_temp, agent_target)
                finally:
                    agent_temp.unlink(missing_ok=True)
            if shutil.disk_usage(destination).free < record['size'] + 1024 * 1024: raise OSError(errno.ENOSPC, 'Seconde copie')
            with source.open('rb') as reader, temporary.open('wb') as writer:
                shutil.copyfileobj(reader, writer, 1024 * 1024); writer.flush(); os.fsync(writer.fileno())
            if _hash_file(temporary) != record['sha256'] or temporary.stat().st_size != record['size']:
                raise ValueError('Seconde copie endommagée.')
            os.replace(temporary, target)
            secondary.update(status='copied', file=str(target.resolve()), error='', next_retry=0)
        except Exception:
            secondary.update(status='error', error='Seconde copie non réalisée. La sauvegarde locale reste valide.',
                             next_retry=time.time() + min(3600, 60 * 2 ** min(secondary['attempts'], 6)))
        finally:
            try: temporary.unlink(missing_ok=True)
            except OSError: pass
            with self.lock: self._save()

    def prune(self):
        with self.lock:
            if not recover_retention(self):
                self._save()
                return []
            candidates = sorted([r for r in self.data['catalog'] if r.get('verified') and r.get('kind') == 'automatic'
                                 and r.get('available') is not False],
                                key=lambda r: r['timestamp'], reverse=True)
            if not candidates: return []
            keep = {candidates[0]['id']}
            rules = self.data['config']['retention']
            for category, count in rules.items():
                buckets = []
                for record in candidates:
                    stamp = dt.datetime.fromtimestamp(record['timestamp'])
                    bucket = stamp.strftime('%Y-%m-%d') if category == 'daily' else stamp.strftime('%G-%V') if category == 'weekly' else stamp.strftime('%Y-%m')
                    if bucket not in buckets and len(buckets) < count:
                        buckets.append(bucket); keep.add(record['id'])
            removed = []
            previous_error = self.data.get('last_error', '')
            def incomplete():
                if not self.data.get('last_error'):
                    self.data['last_error'] = 'Nettoyage incomplet : une archive ou sa copie est manquante, inaccessible ou modifiée.'
            for record in candidates:
                if record['id'] in keep or record.get('protected'): continue
                # A failed copy remains eligible for retries; never delete its sole source.
                if record.get('secondary', {}).get('status') in ('pending', 'error'): continue
                path = Path(record['file'])
                if not MANAGED_NAME.fullmatch(path.name): continue
                try:
                    if not path.is_file() or _hash_file(path) != record['sha256']:
                        incomplete(); continue
                    secondary = record.get('secondary', {})
                    second_path = Path(secondary['file']) if secondary.get('file') else None
                    if secondary.get('status') == 'copied' and not second_path:
                        incomplete(); continue
                    if second_path and (second_path.name != path.name or not MANAGED_NAME.fullmatch(second_path.name)):
                        incomplete(); continue
                    if second_path and (not second_path.is_file() or path.samefile(second_path) or _hash_file(second_path) != record['sha256']):
                        incomplete(); continue
                    agent = record.get('agent')
                    companions = []
                    if agent:
                        primary = path.with_suffix('.kiara-agent')
                        if Path(agent['file']) != primary:
                            incomplete(); continue
                        companions = [primary] + ([second_path.with_suffix('.kiara-agent')] if second_path else [])
                        if any(not p.is_file() or _hash_file(p) != agent['sha256'] for p in companions):
                            incomplete(); continue
                    if not remove_retained_archive(self, record): break
                    removed.append(record['id'])
                    if self.data.get('retention_warning'): break
                except (OSError, ValueError, KeyError, TypeError):
                    incomplete()
            if removed or self.data.get('last_error', '') != previous_error: self._save()
            return removed

    def tick(self, now=None):
        if self.closed.is_set(): return False
        if getattr(self.controller.remote, 'maintenance', False) or self.publication_pending(): return False
        now = time.time() if now is None else now
        if self.gate.locked(): return False
        with self.lock:
            cfg = copy.deepcopy(self.data['config'])
            due = self.data['next_due']
            retry = copy.deepcopy(self.data['auto_retry'])
        if cfg['enabled'] and due and now >= due:
            # A new scheduled run is a fresh episode. Reset the budget before
            # reading the DPAPI secret so a failed read cannot leave a stale
            # retry armed for the previous episode.
            with self.lock:
                self.data['retry_due'] = 0
                self._reset_retry()
                self._save()
            try:
                password = protect(self.secret_path.read_bytes(), decrypt=True).decode('utf-8')
                with self.lock:
                    self.data['next_due'] = self.next_due(cfg, now)
                    self._save()
                self.start({'password': password, 'kind': 'automatic'})
                return True
            except Exception as error:
                if self.publication_pending():
                    with self.lock:
                        self.data['next_due'] = due
                        self._save()
                    return False
                with self.lock:
                    self.data['last_error'] = 'Sauvegarde automatique indisponible : vérifier la phrase protégée et la destination.'
                    self.data['retry_due'] = 0
                    self.data['next_due'] = self.next_due(cfg, now)
                    self.data['job'] = {**self.data.get('job', {}), 'state': 'failed', 'phase': 'start',
                                        'kind': 'automatic', 'retry': False,
                                        'message': self.data['last_error'], 'finished_at': _iso(now),
                                        'diagnostic': _diagnostic(error, 'start')}
                    self.data['job'].pop('result', None)
                    self._note_diagnostic(self.data['job']['diagnostic'], now)
                    self._schedule_retry(now)
                    self._save()
                return False
        # The single retry runs thirty minutes after a failure and survives a
        # restart. It is consumed before starting, so a crash cannot re-arm it,
        # and it never moves the normal schedule.
        if cfg['enabled'] and retry['due'] and now >= retry['due']:
            try:
                password = protect(self.secret_path.read_bytes(), decrypt=True).decode('utf-8')
                with self.lock:
                    self.data['auto_retry'] = {'due': 0, 'attempted': True}
                    self._save()
                self.start({'password': password, 'kind': 'automatic', 'retry': True})
                return True
            except Exception as error:
                with self.lock:
                    self.data['auto_retry'] = {'due': 0, 'attempted': True}
                    self.data['last_error'] = 'Sauvegarde automatique indisponible : vérifier la phrase protégée et la destination.'
                    self.data['job'] = {**self.data.get('job', {}), 'state': 'failed', 'phase': 'start',
                                        'kind': 'automatic', 'retry': True,
                                        'message': self.data['last_error'], 'finished_at': _iso(now),
                                        'diagnostic': _diagnostic(error, 'start')}
                    self.data['job'].pop('result', None)
                    self._note_diagnostic(self.data['job']['diagnostic'], now)
                    self._save()
                return False
        if now - self.last_retry_check < 30: return False
        self.last_retry_check = now
        if not self.gate.acquire(blocking=False): return False
        if self.publication_pending():
            self.gate.release()
            return False
        try:
            with self.lock:
                pending = [r for r in self.data['catalog'] if r.get('verified') and r.get('available') is not False
                           and r.get('secondary', {}).get('status') in ('pending', 'error')
                           and r['secondary'].get('next_retry', 0) <= now]
            if pending:
                self.thread = threading.Thread(target=self._retry_copy, args=(pending[0],), name='fred-backup-copy', daemon=True)
                self.thread.start()
                return True
        except Exception:
            self.gate.release(); raise
        if not pending: self.gate.release()
        return False

    def _retry_copy(self, record):
        try: self._copy(record); self.prune()
        finally: self.gate.release()

    def close(self, timeout=10):
        self.closed.set()
        if self.thread and self.thread is not threading.current_thread(): self.thread.join(timeout)
        for digest in list(self._extractions):
            self.release_extraction(digest)
        backup_v3.clean_staging(self.staging)

