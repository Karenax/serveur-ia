"""Private per-client files, automatically materialized from Kiara's committed state.

The shared database retains transactional authority. Each dedicated directory is
a consistent standalone client database plus readable exports, never an input
that can silently overwrite live conversations or access permissions.

Projection is streamed end to end: source rows are read in bounded batches,
aggregates are written progressively, fingerprints are computed while writing and
the per-client SQLite image is built on disk. Large accounts are therefore handled
without ever holding the account content in memory. The derived exports duplicate
the transaction database, its JSON views and the original files, so no logical
quota is applied to them: only physical disk capacity and write errors bound them.
"""
import atexit
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import struct
import tempfile
import threading
import time
from core import read_json
from device_fingerprints import DeviceFingerprints
from wg_crypto import private_directory, protect

TABLES = ('client_histories', 'history_prefixes', 'projects', 'documents', 'chunks', 'memories',
          'policies', 'conversations', 'jobs', 'events', 'document_index',
          'document_sources', 'notifications', 'notification_preferences',
          'notification_subscriptions', 'notification_deliveries',
          'personal_memories', 'knowledge_exclusions', 'assistant_items', 'assistant_commands')

CHUNK = 1024 * 1024
BATCH_ROWS = 200
BATCH_BYTES = 8 * 1024 * 1024
SPACE_MARGIN = 32 * 1024 * 1024


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False).encode('utf-8')


def compact(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def checksum(raw): return hashlib.sha256(raw).hexdigest()


def hash_file(path):
    """Fingerprint a file without loading it, for bounded memory use."""
    digest = hashlib.sha256(); size = 0
    with open(path, 'rb') as stream:
        while True:
            block = stream.read(CHUNK)
            if not block: break
            digest.update(block); size += len(block)
    return size, digest.hexdigest()


def atomic(path, raw):
    descriptor, name = tempfile.mkstemp(prefix='.' + path.name + '-', suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(descriptor, 'wb') as stream:
            stream.write(raw); stream.flush(); os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name): os.unlink(name)


def _skip(text, index):
    while index < len(text) and text[index] in ' \t\r\n': index += 1
    return index


def _message_array(text):
    """Inner JSON of a stored message list, consumed without parsing it whole."""
    stripped = text.strip()
    if not stripped.startswith('[') or not stripped.endswith(']'):
        raise ValueError('Préfixe d’historique client invalide.')
    return stripped[1:-1].strip()


def conversation_stream(conversation, prefix=None):
    """One conversation object, messages written one at a time."""
    def generate():
        yield b'{'
        first = True
        for key, value in conversation.items():
            yield (b'\n    ' if first else b',\n    ') + compact(key) + b': '
            first = False
            if key == 'messages':
                yield b'['
                first_message = True
                inner = _message_array(prefix) if prefix else ''
                if inner:
                    yield inner.encode('utf-8'); first_message = False
                for message in value:
                    yield (b'\n      ' if first_message else b',\n      ') + compact(message)
                    first_message = False
                yield b']' if first_message else b'\n    ]'
            else:
                yield compact(value)
        yield b'\n  }'
    return generate()


def _conversations_value(text, index, decoder, prefix_for):
    yield b'['
    index = _skip(text, index + 1)
    first = True
    while index < len(text) and text[index] != ']':
        conversation, index = decoder.raw_decode(text, index)
        prefix = prefix_for(conversation.get('id')) if prefix_for else None
        yield b'\n    ' if first else b',\n    '
        first = False
        yield from conversation_stream(conversation, prefix)
        index = _skip(text, index)
        if index < len(text) and text[index] == ',':
            index = _skip(text, index + 1)
    yield b']' if first else b'\n  ]'
    return _skip(text, index + 1)


def history_value_stream(raw, prefix_for):
    """History object rebuilt progressively, prefixes fetched one at a time."""
    decoder = json.JSONDecoder()
    text = raw if isinstance(raw, str) else raw.decode('utf-8')
    index = _skip(text, 0)
    if index >= len(text) or text[index] != '{':
        raise ValueError('Historique client illisible.')
    yield b'{'
    index = _skip(text, index + 1)
    first = True
    while index < len(text) and text[index] != '}':
        key, index = decoder.raw_decode(text, index)
        index = _skip(text, index)
        if index >= len(text) or text[index] != ':':
            raise ValueError('Historique client illisible.')
        index = _skip(text, index + 1)
        yield (b'' if first else b',\n    ') + compact(key) + b': '
        first = False
        if key == 'conversations' and index < len(text) and text[index] == '[':
            index = yield from _conversations_value(text, index, decoder, prefix_for)
        else:
            value, index = decoder.raw_decode(text, index)
            yield compact(value)
        index = _skip(text, index)
        if index < len(text) and text[index] == ',':
            index = _skip(text, index + 1)
    yield b'\n  }'


def history_stream(history, prefix_for):
    def generate():
        yield b'{'
        first = True
        for key in history.keys():
            if key == 'history': continue
            yield (b'\n  ' if first else b',\n  ') + compact(key) + b': ' + compact(history[key])
            first = False
        if not first: yield b','
        yield b'\n  "history": '
        yield from history_value_stream(history['history'], prefix_for)
        yield b'\n}'
    return generate()


def history_conversations(raw):
    """Yield history conversations one at a time, keeping only one in memory."""
    decoder = json.JSONDecoder()
    text = raw if isinstance(raw, str) else raw.decode('utf-8')
    index = _skip(text, 0)
    if index >= len(text) or text[index] != '{': return
    index = _skip(text, index + 1)
    while index < len(text) and text[index] != '}':
        key, index = decoder.raw_decode(text, index)
        index = _skip(text, index)
        if index >= len(text) or text[index] != ':': return
        index = _skip(text, index + 1)
        if key == 'conversations' and index < len(text) and text[index] == '[':
            index = _skip(text, index + 1)
            while index < len(text) and text[index] != ']':
                conversation, index = decoder.raw_decode(text, index)
                yield conversation
                index = _skip(text, index)
                if index < len(text) and text[index] == ',':
                    index = _skip(text, index + 1)
            return
        _, index = decoder.raw_decode(text, index)
        index = _skip(text, index)
        if index < len(text) and text[index] == ',':
            index = _skip(text, index + 1)


def object_stream(pairs):
    """JSON object whose array values are consumed progressively."""
    def generate():
        yield b'{'
        first = True
        for key, value in pairs:
            yield (b'\n  ' if first else b',\n  ') + compact(key) + b': '
            first = False
            if callable(value):
                first_item = True
                yield b'['
                for item in value():
                    yield (b'\n    ' if first_item else b',\n    ') + compact(item)
                    first_item = False
                yield b']' if first_item else b'\n  ]'
            else:
                yield compact(value)
        yield b'\n}'
    return generate()


def _row_bytes(row):
    total = 0
    for value in row:
        if isinstance(value, (bytes, bytearray, memoryview)): total += len(value)
        elif isinstance(value, str): total += len(value)
        else: total += 8
    return total


class Projection:
    """Atomic per-file publication: staging and streaming hashes."""

    def __init__(self, storage, directory, previous):
        self.storage = storage; self.directory = Path(directory); self.previous = previous
        self.hashes = dict(previous.get('files') or {})
        self.files = {}; self.total = 0
        self.counts = {}; self.conversations = 0

    def path(self, name):
        path = self.storage.safe(self.directory / name)
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def emit(self, name, chunks):
        path = self.path(name)
        descriptor, temporary = tempfile.mkstemp(prefix='.' + path.name + '-', suffix='.tmp', dir=path.parent)
        digest = hashlib.sha256(); size = 0
        try:
            with os.fdopen(descriptor, 'wb') as stream:
                for chunk in chunks:
                    if not chunk: continue
                    stream.write(chunk); digest.update(chunk); size += len(chunk)
                stream.flush(); os.fsync(stream.fileno())
            self.accept(name, Path(temporary), size, digest.hexdigest())
            temporary = None
        finally:
            if temporary and os.path.exists(temporary): os.unlink(temporary)

    def emit_database(self, name, build):
        path = self.path(name)
        descriptor, temporary = tempfile.mkstemp(prefix='.' + path.name + '-', suffix='.tmp', dir=path.parent)
        os.close(descriptor)
        try:
            build(Path(temporary))
            handle = os.open(temporary, os.O_RDWR)
            try: os.fsync(handle)
            finally: os.close(handle)
            size, digest = hash_file(temporary)
            self.accept(name, Path(temporary), size, digest)
            temporary = None
        finally:
            if temporary:
                for suffix in ('', '-journal', '-wal', '-shm'):
                    Path(temporary + suffix).unlink(missing_ok=True)

    def intact(self, name, path, digest):
        # Never trust size and modification time: a file altered in place can keep both.
        try: return path.is_file() and hash_file(path)[1] == digest
        except OSError: return False

    def accept(self, name, temporary, size, digest):
        path = self.path(name)
        self.total += size
        self.files[name] = digest
        if self.hashes.get(name) == digest and self.intact(name, path, digest):
            os.unlink(temporary)
            return
        if shutil.disk_usage(path.parent).free < size + SPACE_MARGIN:
            raise OSError('Espace disque insuffisant pour le dossier client.')
        os.replace(temporary, path)

    def manifest(self, identity, snapshot):
        return {'version': 1, 'id': identity, 'updated': time.time(), 'signature': snapshot['_signature'],
            'generation': snapshot['generation'], 'files': dict(self.files),
            'bytes': self.total,
            'counts': dict(self.counts), 'conversations_exportees': self.conversations,
            'mode': 'synchronized_files', 'transaction_database': str(self.storage.workspace.path.resolve())}


class ClientStorage:
    def __init__(self, store):
        self.store = store; self.workspace = store.workspace
        self.root = store.home / 'donnees-clients'
        self.lock = threading.RLock(); self.gate = threading.Lock()
        self.dirty = threading.Event(); self.dirty.set()
        self.halt = threading.Event(); self.thread = None
        self.states = {}; self.error = ''; self.last_sync = None
        self.observed = {}
        self.pending_owners = None
        self.verified_at = {}
        self.workspace.storage_changed = self.changed
        atexit.register(self.close)

    def changed(self, owner=None):
        with self.lock:
            if owner is None: self.pending_owners = None
            elif self.pending_owners is not None: self.pending_owners.add(owner)
            self.dirty.set()

    def directory(self, identity):
        if not isinstance(identity, str) or not re.fullmatch('[0-9a-f]{16}', identity):
            raise ValueError('Identifiant du dossier client invalide.')
        path = self.root / identity
        self.safe(path)
        return path

    def safe(self, path):
        # Reject junctions/symlinks at every component, including the managed root.
        path = Path(path)
        try: relative = path.relative_to(self.root)
        except ValueError: raise ValueError('Chemin hors du stockage des clients.')
        if any(part in ('.', '..') for part in relative.parts) or not path.resolve().is_relative_to(self.root.resolve()):
            raise ValueError('Chemin hors du stockage des clients.')
        current = self.root
        for part in ('', *relative.parts):
            if part: current = current / part
            if current.is_symlink() or (current.exists() and getattr(current.lstat(), 'st_file_attributes', 0) & 0x400):
                raise ValueError('Lien de dossier interdit dans le stockage client.')
        return path

    def start(self):
        if self.thread and self.thread.is_alive(): return
        self.halt.clear()
        self.thread = threading.Thread(target=self.run, daemon=True, name='fred-client-storage')
        self.thread.start()

    def close(self):
        self.halt.set()
        if self.thread and self.thread is not threading.current_thread(): self.thread.join(timeout=2)

    def run(self):
        next_sync = 0
        while not self.halt.wait(.5):
            if self.workspace.maintenance: continue
            if self.dirty.is_set() or time.monotonic() >= next_sync:
                next_sync = time.monotonic() + 15
                try: self.synchronize(incremental=True)
                except (OSError, ValueError, sqlite3.Error):
                    with self.lock: self.error = 'Dossiers clients en attente : vérifier les droits et l’espace disque.'
                    self.halt.wait(2)

    def profile(self, record, saved, fingerprints=None):
        identity = record['id']; profile = saved.get(identity)
        if profile is None:
            path = self.store.home / 'clients' / (identity + '.fred-android')
            if path.is_file():
                if path.stat().st_size > 65536: raise ValueError('Profil trop volumineux.')
                profile = read_json(path)
            else:
                path = path.with_suffix('.exe')
                if path.is_file() and path.stat().st_size >= 16:
                    with path.open('rb') as stream:
                        stream.seek(-16, 2); footer = stream.read(16)
                        if footer[4:] == b'QWENPROFILE1':
                            length = struct.unpack('<I', footer[:4])[0]
                            if not 0 < length <= 65536 or length + 16 > path.stat().st_size:
                                raise ValueError('Profil personnel invalide.')
                            stream.seek(-16 - length, 2); profile = json.loads(stream.read(length))
        if profile is not None:
            from profiles import match
            match(record, profile, fingerprints=fingerprints)
            profile = {**profile, 'client_name': record['name']}
        return profile

    def generation(self):
        return read_json(self.store.home / 'securite/generation.json')['id']

    def signature(self, token, epoch, metadata, profile):
        """Revision token plus process instance: a restart always refreshes once."""
        return checksum(encoded([list(token), self.workspace.instance, epoch, checksum(encoded(metadata)),
            checksum(encoded(profile)) if profile is not None else None]))

    def snapshot(self, *, incremental=False, pending=None):
        # Same lock order as backup/restoration: access registry, then workspace.
        with self.store.lock, self.workspace.db() as db:
            registry = read_json(self.store.path)
            fingerprints = DeviceFingerprints(registry)
            records = [(c, False) for c in registry['clients']] + [(c, True) for c in registry.get('deleted_clients', [])]
            revoked = self.store.revocations.snapshot()['revocations']
            from server_state import generation
            epoch = generation(self.store.home)['id']
            path = self.store.home / 'wireguard-prive/profils-restaures.dpapi'
            saved = json.loads(protect(path.read_bytes(), decrypt=True)) if path.is_file() else {}
            if not isinstance(saved, dict): raise ValueError('Registre des profils illisible.')
            result = []
            reset_id = db.execute("SELECT value FROM settings WHERE key='history_reset_id'").fetchone()[0]
            for client, archived in records:
                identity = client['id']
                metadata = self.store._public_device(client, revoked)
                metadata['archived'] = archived
                metadata.pop('storage', None)
                profile_file = self.store.home/'clients'/(identity+'.exe')
                profile_stamp = profile_file.stat().st_mtime_ns if profile_file.is_file() else 0
                token = (self.workspace.full_revision,self.workspace.owner_revisions.get(identity,0),
                         epoch,reset_id,checksum(encoded(metadata)),profile_stamp,path.stat().st_mtime_ns if path.is_file() else 0)
                if (incremental and pending is not None and identity not in pending and self.observed.get(identity)==token
                        and time.monotonic()-self.verified_at.get(identity,0)<300):
                    continue
                self.directory(identity)
                profile = self.profile(client, saved, fingerprints)
                result.append({'client': metadata, 'generation': epoch, 'profile': profile, '_revision': token,
                    '_signature': self.signature(token, epoch, metadata, profile)})
            return result

    def preflight(self, snapshot):
        """Check physical capacity before any replacement, leaving the old projection intact."""
        source = sqlite3.connect(self.workspace.path, timeout=20)
        try: used = self.workspace.usage(source, snapshot['client']['id'])
        finally: source.close()
        # The new projection duplicates the transaction data while the old one stays
        # on disk until replacement: require the estimated footprint plus a margin.
        needed = used * 2 + SPACE_MARGIN
        base = self.root if self.root.exists() else self.store.home
        if shutil.disk_usage(base).free < needed:
            raise OSError('Espace disque insuffisant pour publier le dossier client.')

    def build(self, snapshot, projection):
        identity = snapshot['client']['id']; client = snapshot['client']
        from workspace import DEFAULT_LIMITS
        source = sqlite3.connect(self.workspace.path, timeout=20)
        try:
            source.row_factory = sqlite3.Row
            source.execute('PRAGMA query_only=ON')
            def rows(table):
                for row in source.execute('SELECT * FROM ' + table + ' WHERE owner=? ORDER BY rowid', (identity,)):
                    yield dict(row)
            counts = {table: source.execute('SELECT COUNT(*) FROM ' + table + ' WHERE owner=?', (identity,)).fetchone()[0]
                      for table in TABLES}
            projection.emit('client.json', [encoded(client)])
            policy_row = source.execute('SELECT settings FROM policies WHERE owner=?', (identity,)).fetchone()
            policy = json.loads(policy_row['settings']) if policy_row else {}
            projection.emit('configuration.json', object_stream([
                ('client', client),
                ('limites', {key: policy.get(key, value) for key, value in DEFAULT_LIMITS.items()}),
                ('preferences_notifications', lambda: rows('notification_preferences')),
                ('abonnements', lambda: rows('notification_subscriptions')),
                ('configuration_locale', 'Les réglages et brouillons non synchronisés restent sur l’appareil.')]))
            history = source.execute('SELECT * FROM client_histories WHERE owner=?', (identity,)).fetchone()
            if history is None:
                history = {'owner': identity, 'revision': 0, 'updated': None,
                           'history': '{"conversations":[],"currentId":""}'}
                raw_history = history['history']
            else:
                raw_history = history['history']
            def prefix_for(conversation_id):
                row = source.execute('SELECT messages FROM history_prefixes WHERE owner=? AND conversation=?',
                                     (identity, conversation_id)).fetchone()
                return row['messages'] if row else None
            projection.emit('historique.json', history_stream(history, prefix_for))
            for name, tables in [('memoires.json', ('memories', 'personal_memories')),
                ('assistant.json', ('assistant_items', 'assistant_commands')),
                ('notifications.json', ('notifications', 'notification_deliveries')),
                ('evenements.json', ('events',)),
                ('references.json', ('document_sources', 'document_index', 'knowledge_exclusions'))]:
                projection.emit(name, object_stream([(table, (lambda t=table: rows(t))) for table in tables]))
            for project in rows('projects'):
                projection.emit('projets/' + project['id'] + '/projet.json', [encoded(project)])
            for document in rows('documents'):
                prefix = 'projets/' + document['project'] + '/documents/' + document['id'] + '/'
                projection.emit(prefix + 'document.json', [encoded({k: v for k, v in document.items()
                    if k not in ('original', 'text')})])
                projection.emit(prefix + 'contenu.txt', [document['text'].encode('utf-8')])
                if document['original'] is not None:
                    extension = document['kind'] if document['kind'] in ('pdf', 'docx', 'md', 'txt') else 'bin'
                    projection.emit(prefix + 'original.' + extension, [document['original']])
            present = {row[0] for row in source.execute('SELECT id FROM conversations WHERE owner=?', (identity,))}
            conversations = 0
            for conversation in rows('conversations'):
                payload = {**conversation, 'messages': json.loads(conversation['messages'])}
                projection.emit('conversations/' + checksum(conversation['id'].encode()) + '.json',
                                conversation_stream(payload))
                conversations += 1
            for conversation in history_conversations(raw_history):
                if conversation['id'] in present: continue
                projection.emit('conversations/' + checksum(conversation['id'].encode()) + '.json',
                                conversation_stream(conversation))
                conversations += 1
            job_ids = [row['id'] for row in source.execute('SELECT id FROM jobs WHERE owner=? ORDER BY rowid', (identity,))]
            keys = sorted(['history_reset_id', 'assistant-memory:' + identity, 'command-journal-floor:' + identity]
                          + ['job_attempt:' + job for job in job_ids])
            settings = []
            for key in keys:
                row = source.execute('SELECT key,value FROM settings WHERE key=?', (key,)).fetchone()
                if row: settings.append({'key': row['key'], 'value': row['value']})
            projection.emit_database('donnees.sqlite3', lambda path: self.database(source, identity, path, settings))
            if snapshot['profile'] is not None:
                projection.emit('profil-connexion.dpapi', [protect(encoded(snapshot['profile']))])
            projection.counts = counts; projection.conversations = conversations
        finally: source.close()

    @staticmethod
    def database(source, identity, path, settings):
        """Standalone owner database, filled row by row straight onto the disk."""
        from workspace import initialize_database
        db = sqlite3.connect(path)
        try:
            initialize_database(db)
            for table in TABLES:
                batch = []; pending = 0; names = None
                def flush():
                    nonlocal batch, pending
                    if not batch: return
                    db.executemany('INSERT INTO ' + table + '(' + ','.join(names) + ') VALUES('
                                   + ','.join('?' for _ in names) + ')', batch)
                    batch = []; pending = 0
                for row in source.execute('SELECT * FROM ' + table + ' WHERE owner=? ORDER BY rowid', (identity,)):
                    if names is None: names = list(row.keys())
                    values = tuple(row)
                    batch.append(values); pending += _row_bytes(values)
                    if len(batch) >= BATCH_ROWS or pending >= BATCH_BYTES: flush()
                flush()
            for row in settings:
                db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (row['key'], row['value']))
            db.commit()
        finally: db.close()

    def verify(self, directory, previous):
        files = previous.get('files') or {}
        if not files: return False
        for name, expected in files.items():
            try: path = self.safe(directory / name)
            except ValueError: return False
            if not path.is_file() or hash_file(path)[1] != expected: return False
        return True

    def publish(self, snapshot):
        identity = snapshot['client']['id']; directory = self.directory(identity)
        previous = read_json(directory / 'dossier.json', {})
        if previous.get('signature') == snapshot['_signature'] and self.verify(directory, previous):
            with self.lock: self.states[identity] = self.summary(identity, previous)
            return True
        if self.workspace.maintenance or self.generation() != snapshot['generation']:
            self.changed(); return False
        self.preflight(snapshot)
        self.safe(self.root)
        if not self.root.exists(): private_directory(self.root)
        if not directory.exists(): private_directory(directory)
        projection = Projection(self, directory, previous)
        self.build(snapshot, projection)
        if self.workspace.maintenance or self.generation() != snapshot['generation']:
            self.changed(); return False
        # Remove only files listed in our previous manifest; preserve operator files.
        for name in previous.get('files', {}).keys() - projection.files.keys():
            path = self.safe(directory / name)
            if path.is_file(): path.unlink()
        manifest = projection.manifest(identity, snapshot)
        atomic(directory / 'dossier.json', encoded(manifest))
        with self.lock: self.states[identity] = self.summary(identity, manifest)
        return True

    def summary(self, identity, manifest):
        return {'path': str(self.directory(identity).resolve()), 'database': str((self.directory(identity) / 'donnees.sqlite3').resolve()),
            'updated': manifest.get('updated'), 'bytes': manifest.get('bytes', 0), 'counts': manifest.get('counts', {}),
            'conversations': manifest.get('conversations_exportees', 0),
            'status': 'ready' if manifest else 'pending'}

    def client_status(self, identity):
        with self.lock:
            result = dict(self.states.get(identity) or self.summary(identity, {}))
            return result

    def status(self):
        with self.lock:
            return {'root': str(self.root.resolve()), 'transaction_database': str(self.workspace.path.resolve()),
                'clients': dict(self.states), 'last_sync': self.last_sync, 'error': self.error,
                'mode': 'synchronized_files',
                'automatic': bool(self.thread and self.thread.is_alive())}

    def synchronize(self, *, incremental=False):
        with self.gate:
            if self.workspace.maintenance: raise ValueError('Serveur en maintenance.')
            with self.lock:
                pending = None if self.pending_owners is None else set(self.pending_owners)
                self.pending_owners = set(); self.dirty.clear()
            snapshots = self.snapshot(incremental=incremental,pending=pending)
            failed = False
            for snapshot in snapshots:
                if self.workspace.maintenance: return self.status()
                identity = snapshot['client']['id']
                try:
                    if not self.publish(snapshot): return self.status()
                    self.observed[identity] = snapshot['_revision']
                    self.verified_at[identity] = time.monotonic()
                except (OSError,ValueError,sqlite3.Error) as error:
                    if not incremental: raise
                    failed = True
                    message = 'Schéma du dossier client incompatible ; synchronisation à reprendre.' if isinstance(error,sqlite3.Error) else 'Dossier client en attente : vérifier les droits et le stockage.'
                    with self.lock:self.states[identity] = {**self.summary(identity,{}),'status':'error','error':message}
                    self.changed(identity)
            with self.lock:
                self.last_sync = time.time(); self.error = 'Certains dossiers clients attendent une synchronisation.' if failed else ''
            return self.status()
