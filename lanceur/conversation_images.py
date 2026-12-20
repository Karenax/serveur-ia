"""Private, serialized image jobs for Kiara Conversations."""
from base64 import b64encode
from contextlib import closing
from http.client import HTTPConnection, HTTPException
import json
import hashlib
import logging
from pathlib import Path
import re
import secrets
import sqlite3
import struct
import threading
import time
from urllib.parse import urlencode
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from kiara_shared.file_lock import locked
from kiara_shared.http import json_body
from kiara_shared.request_ids import validate_request_id

IMAGE_SCHEMA = """
CREATE TABLE IF NOT EXISTS image_jobs (
    id TEXT PRIMARY KEY, owner TEXT NOT NULL, conversation TEXT NOT NULL,
    request TEXT NOT NULL, prompt TEXT NOT NULL, seed INTEGER NOT NULL,
    created REAL NOT NULL, started REAL, state TEXT NOT NULL, png BLOB,
    UNIQUE (owner, request)
);
CREATE INDEX IF NOT EXISTS image_jobs_owner_chat
    ON image_jobs (owner, conversation, created);
CREATE UNIQUE INDEX IF NOT EXISTS image_jobs_running
    ON image_jobs (state) WHERE state = 'running';
"""

ROUTE = '/v1/conversation-images'
DIFFUSION_MODEL = 'qwen_image_2.1_int8_convrot.safetensors'
TEXT_ENCODER = 'qwen3vl_8b_int8_convrot.safetensors'
VAE = 'qwen_image_2.1_vae_bf16.safetensors'
PNG_LIMIT = 2 * 1024 * 1024
RECONCILE_AFTER = 30
LOG = logging.getLogger(__name__)


class EngineError(Exception):
    def __init__(self, status):
        self.status = status


class QueueFull(Exception):
    pass


class ImageMissing(Exception):
    pass


def workflow(prompt, seed, prefix):
    return {
        '1': {'class_type': 'UNETLoader', 'inputs': {'unet_name': DIFFUSION_MODEL, 'weight_dtype': 'default'}},
        '2': {'class_type': 'TextEncodeQwenImage21', 'inputs': {
            'clip': ['3', 0], 'prompt': prompt, 'negative_prompt': '', 'resolution': 512}},
        '3': {'class_type': 'CLIPLoader', 'inputs': {'clip_name': TEXT_ENCODER, 'type': 'qwen_image', 'device': 'default'}},
        '4': {'class_type': 'VAELoader', 'inputs': {'vae_name': VAE}},
        '5': {'class_type': 'KSampler', 'inputs': {
            'seed': seed, 'steps': 25, 'cfg': 1, 'sampler_name': 'euler', 'scheduler': 'simple',
            'denoise': 1, 'model': ['1', 0], 'positive': ['2', 0], 'negative': ['2', 1],
            'latent_image': ['2', 2]}},
        '6': {'class_type': 'VAEDecode', 'inputs': {'samples': ['5', 0], 'vae': ['4', 0]}},
        '7': {'class_type': 'SaveImage', 'inputs': {'images': ['6', 0], 'filename_prefix': prefix}},
    }


IMAGE_REQUEST = re.compile(
    r"^\s*(?:kiara[, ]+)?(?:(?:s['’]il te plaît|stp|please)[, ]+)?"
    r"(?:(?:(?:peux|pourrais)[ -]tu\s+(?:me\s+)?)?"
    r"(?:g[ée]n[éèe]re(?:r)?|cr[ée]e(?:r)?|fais|faire|dessine(?:r)?|produis|produire|generate|create|draw|make)"
    r"(?:[ -](?:moi|me))?|je (?:voudrais|souhaite|veux)|j['’]aimerais)"
    r"\s+(?:une?|an?|the)\s+(?:image|illustration|photo|photographie|dessin|picture|photograph)"
    r"(?:\s*:\s*|\s+(?:(?:de|du|des|avec|représentant|montrant|of|showing)\s+|d['’])?)(?P<prompt>.+)$",
    re.IGNORECASE | re.DOTALL,
)


def image_request(messages):
    if not isinstance(messages, list) or not messages:
        return None
    last = messages[-1]
    if not isinstance(last, dict) or last.get('role') != 'user':
        return None
    text = last.get('content')
    if not isinstance(text, str) or '[[kiara-personal' in text or '\n--- Fichier joint :' in text:
        return None
    match = IMAGE_REQUEST.fullmatch(text.strip())
    return match['prompt'].strip() if match else None


def chat_image_reply(handler, store, conversation, turn, prompt):
    validate_request_id(turn)
    if turn != handler.headers.get('X-Qwen-Request') or not isinstance(conversation, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', conversation):
        raise ValueError('Identité de conversation ou d’envoi invalide.')
    request = str(uuid5(NAMESPACE_URL, 'kiara:conversation-image:' + turn))
    try:
        with store.lock:
            if not handler.access_valid():
                return handler.respond(403, {'error': {'message': 'Accès désactivé.'}})
            if store.images is None:
                return handler.respond(503, {'error': {'message': 'La création d’images est indisponible.'}})
            state = store.images.create_from_chat(handler.identity, conversation, request, prompt)
    except QueueFull:
        return handler.respond(429, {'error': {'message': 'La file est pleine. Réessayez après une génération.'}})
    except sqlite3.Error:
        return handler.respond(503, {'error': {'message': 'La création d’images est indisponible. Réessayez plus tard.'}})
    content = {
        'queued': 'Votre image a été mise en file de création avec Qwen Image 2.1.',
        'running': 'La création de votre image avec Qwen Image 2.1 est en cours.',
        'ready': 'Votre image est disponible.',
        'failed': 'La création de votre image a échoué.',
    }[state]
    content += ' Ouvrez **Créer une image** dans cette conversation pour suivre le rendu, afficher le résultat ou réessayer.'
    return handler.respond(200, {'id': 'chatcmpl-' + turn, 'object': 'chat.completion', 'choices': [
        {'index': 0, 'message': {'role': 'assistant', 'content': content}, 'finish_reason': 'stop'}]})


class ConversationImages:
    @classmethod
    def configured(cls, home, valid_owner):
        path = Path(home) / 'conversation-images.json'
        try:
            config = json.loads(path.read_text(encoding='utf-8-sig'))
        except FileNotFoundError:
            return None
        port = config.get('comfy_port') if isinstance(config, dict) else None
        if type(port) is not int or not 1024 <= port <= 65535:
            raise ValueError('Port local du générateur d’images invalide.')
        output = config.get('comfy_output_dir')
        if output is not None and (not isinstance(output, str) or not Path(output).is_absolute()):
            raise ValueError('Le dossier de sortie ComfyUI doit être absolu.')
        return cls(home, port, valid_owner, output=output, discover_output=True)

    def __init__(self, home, port, valid_owner, *, output=None, discover_output=False):
        self.path = Path(home) / 'conversation-images.sqlite3'
        self.worker_lock = self.path.with_suffix('.worker')
        self.port = port
        self.valid_owner = valid_owner
        self.output = Path(output) if output is not None else None
        self.discover_output = discover_output
        self.next_cleanup = 0
        with self.db() as db:
            db.executescript(IMAGE_SCHEMA)
            db.execute('CREATE TABLE IF NOT EXISTS image_output_receipts (id TEXT PRIMARY KEY, digest TEXT NOT NULL)')
            if self.output or self.discover_output:
                # Adopt retained outputs produced before cleanup receipts existed.
                for identity, png in db.execute("SELECT id,png FROM image_jobs WHERE state='ready' AND png IS NOT NULL"):
                    db.execute('INSERT OR IGNORE INTO image_output_receipts VALUES (?,?)',
                               (identity, hashlib.sha256(png).hexdigest()))
        self.wake = threading.Event()
        self.stopped = threading.Event()
        self.worker = threading.Thread(target=self.run, name='kiara-conversation-images', daemon=True)
        self.worker.start()

    def db(self):
        db = sqlite3.connect(self.path, isolation_level=None, timeout=8)
        db.row_factory = sqlite3.Row
        return closing(db)

    def close(self):
        self.stopped.set()
        self.wake.set()

    def create_from_chat(self, owner, conversation, request, prompt):
        self.access(owner, {'action': 'create', 'conversation': conversation,
                            'request': request, 'prompt': prompt})
        with self.db() as db:
            return db.execute('SELECT state FROM image_jobs WHERE owner=? AND request=?',
                              (owner, request)).fetchone()['state']

    def access(self, owner, body):
        if not isinstance(body, dict):
            raise ValueError('Demande d’image invalide.')
        action = body.get('action')
        conversation = body.get('conversation')
        fields = {'list': set(), 'create': {'prompt', 'request'}, 'image': {'id'}}
        if (not isinstance(action, str) or action not in fields
                or set(body) != {'action', 'conversation'} | fields[action]
                or not isinstance(conversation, str) or not 1 <= len(conversation) <= 80):
            raise ValueError('Demande d’image invalide.')
        if action == 'create':
            prompt = body['prompt'].strip() if isinstance(body['prompt'], str) else ''
            if not 1 <= len(prompt) <= 1200 or '\0' in prompt:
                raise ValueError('Saisissez une description de 1 à 1 200 caractères.')
            request = body['request']
            if not isinstance(request, str) or len(request) != 36 or str(UUID(request)) != request:
                raise ValueError('Identifiant de demande invalide.')
            with self.db() as db, db:
                db.execute('BEGIN IMMEDIATE')
                existing = db.execute(
                    'SELECT conversation,prompt FROM image_jobs WHERE owner=? AND request=?',
                    (owner, request)).fetchone()
                if existing and (existing['conversation'], existing['prompt']) != (conversation, prompt):
                    raise ValueError('Cette demande a déjà été utilisée.')
                if existing is None:
                    active = db.execute(
                        "SELECT owner FROM image_jobs WHERE state IN ('queued','running')").fetchall()
                    if len(active) >= 12 or sum(row['owner'] == owner for row in active) >= 4:
                        raise QueueFull
                    db.execute("""INSERT INTO image_jobs (id,owner,conversation,request,prompt,seed,created,state)
                                  VALUES (?,?,?,?,?,?,?,'queued')""",
                               (str(uuid4()), owner, conversation, request, prompt, secrets.randbits(32), time.time()))
            self.wake.set()
        if action == 'image':
            with self.db() as db:
                row = db.execute("SELECT png FROM image_jobs WHERE owner=? AND conversation=? AND id=? AND state='ready'",
                                 (owner, conversation, body['id'] if isinstance(body['id'], str) else '')).fetchone()
            if row is None:
                raise ImageMissing
            return {'png': b64encode(row['png']).decode('ascii')}
        with self.db() as db:
            jobs = db.execute("""SELECT id,prompt,state FROM image_jobs WHERE owner=? AND conversation=?
                                 ORDER BY created DESC LIMIT 20""", (owner, conversation)).fetchall()
        return {'jobs': [dict(job) for job in jobs]}

    def engine(self, path, *, payload=None, binary=False):
        connection = HTTPConnection('127.0.0.1', self.port, timeout=5)
        try:
            data = json.dumps(payload).encode('utf-8') if payload is not None else None
            connection.request('POST' if data is not None else 'GET', path, body=data,
                               headers={'Content-Type': 'application/json'} if data is not None else {})
            with connection.getresponse() as response:
                if response.status != 200:
                    raise EngineError(response.status)
                limit = PNG_LIMIT if binary else 1024 * 1024
                raw = response.read(limit + 1)
                if len(raw) > limit:
                    raise ValueError('Réponse ComfyUI trop volumineuse.')
                if binary:
                    if (len(raw) < 33 or raw[:8] != b'\x89PNG\r\n\x1a\n' or raw[12:16] != b'IHDR'
                            or struct.unpack('>II', raw[16:24]) != (512, 512)):
                        raise ValueError('Image ComfyUI invalide.')
                    return raw
                return json.loads(raw) if raw else {}
        finally:
            connection.close()

    def finish(self, job, png=None):
        with self.db() as db, db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('UPDATE image_jobs SET state=?,png=? WHERE id=? AND state=?',
                       ('ready' if png else 'failed', png, job['id'], 'running'))
            if png and (self.output or self.discover_output):
                db.execute('INSERT OR REPLACE INTO image_output_receipts VALUES (?,?)',
                           (job['id'], hashlib.sha256(png).hexdigest()))
            db.execute("""DELETE FROM image_jobs WHERE owner=? AND state IN ('ready','failed') AND (
                           created < ? OR id IN (
                               SELECT id FROM image_jobs WHERE owner=? AND state IN ('ready','failed')
                               ORDER BY created DESC LIMIT -1 OFFSET 50))""",
                       (job['owner'], time.time() - 30 * 86400, job['owner']))
            waiting = db.execute("SELECT 1 FROM image_jobs WHERE state='queued' LIMIT 1").fetchone()
        if waiting is None:
            try:
                self.engine('/free', payload={'unload_models': True, 'free_memory': True})
            except (OSError, HTTPException, EngineError, ValueError):
                LOG.debug('Libération de la VRAM ComfyUI indisponible.', exc_info=True)

    def clean_outputs(self):
        if time.monotonic() < self.next_cleanup or not (self.output or self.discover_output):
            return
        self.next_cleanup = time.monotonic() + 300
        with self.db() as db:
            db.execute("DELETE FROM image_jobs WHERE state IN ('ready','failed') AND created < ?",
                       (time.time() - 30 * 86400,))
            receipts = dict(db.execute('SELECT id,digest FROM image_output_receipts'))
        if not receipts:
            return
        output = self.output
        if output is None:
            argv = self.engine('/system_stats')['system']['argv']
            if not isinstance(argv, list) or not argv:
                raise ValueError('Lancement ComfyUI non reconnu.')
            if '--output-directory' in argv:
                output = Path(argv[argv.index('--output-directory') + 1])
            else:
                base = (Path(argv[argv.index('--base-directory') + 1]) if '--base-directory' in argv
                        else Path(argv[0]).parent)
                output = base / 'output'
        if not output.is_absolute() or output.resolve(strict=True) != output or not output.is_dir():
            raise ValueError('Vérifiez le dossier de sortie ComfyUI.')
        # Only remove the exact UUID-named bytes already committed to Kiara.
        # A running render, another program's files and redirected paths are left alone.
        with self.db() as db:
            pending = set(receipts)
            for path in output.iterdir():
                match = re.fullmatch(r'kiara-([a-f0-9-]{36})_[0-9]+_\.png', path.name)
                if not match or match[1] not in receipts:
                    continue
                if (path.resolve(strict=True) != path or not path.is_file() or path.stat().st_size > PNG_LIMIT
                        or hashlib.sha256(path.read_bytes()).hexdigest() != receipts[match[1]]):
                    pending.discard(match[1])
                else:
                    path.unlink()
            db.executemany('DELETE FROM image_output_receipts WHERE id=?', ((key,) for key in pending))

    def reconcile(self, job):
        result = self.engine('/history/' + job['id']).get(job['id'])
        if result is not None:
            images = result.get('outputs', {}).get('7', {}).get('images', [])
            if len(images) != 1 or result.get('status', {}).get('status_str') != 'success':
                self.finish(job)
                return
            image = images[0]
            filename = image.get('filename', '')
            if (not filename.startswith('kiara-' + job['id'] + '_') or not filename.endswith('.png')
                    or '/' in filename or '\\' in filename or image.get('subfolder') != ''
                    or image.get('type') != 'output'):
                self.finish(job)
                return
            try:
                png = self.engine('/view?' + urlencode({'filename': filename, 'type': 'output'}), binary=True)
            except ValueError:
                self.finish(job)
                return
            except EngineError as error:
                if error.status == 404:
                    self.finish(job)
                    return
                raise
            self.finish(job, png)
            return
        if time.time() - job['started'] >= RECONCILE_AFTER:
            queue = self.engine('/queue')
            if not queue['queue_running'] and not queue['queue_pending']:
                # Check once more after observing idle: the render may have just completed.
                if job['id'] not in self.engine('/history/' + job['id']):
                    self.finish(job)

    def advance(self):
        # The same data directory may be opened by two Kiara processes.
        # Hold the shared lock from reservation through the upstream submission.
        with locked(self.worker_lock), self.db() as db:
            running = db.execute("SELECT * FROM image_jobs WHERE state='running'").fetchone()
            if running is not None:
                self.reconcile(running)
                return True
            job = db.execute("SELECT * FROM image_jobs WHERE state='queued' ORDER BY created,rowid LIMIT 1").fetchone()
            if job is None:
                return False
            if not self.valid_owner(job['owner']):
                db.execute("DELETE FROM image_jobs WHERE id=?", (job['id'],))
                return True
            queue = self.engine('/queue')
            if queue['queue_running'] or queue['queue_pending']:
                return True
            db.execute("UPDATE image_jobs SET state='running',started=? WHERE id=?", (time.time(), job['id']))
            try:
                # The id is committed before the POST. Recovery polls this id even
                # if the response was lost, and never repeats the submission.
                self.engine('/prompt', payload={'prompt_id': job['id'], 'prompt': workflow(
                    job['prompt'], job['seed'], 'kiara-' + job['id'])})
            except EngineError as error:
                if 400 <= error.status < 500:
                    self.finish(job)
                else:
                    raise
            return True

    def run(self):
        while not self.stopped.is_set():
            self.wake.clear()
            try:
                with locked(self.worker_lock):
                    self.clean_outputs()
            except (OSError, sqlite3.Error, HTTPException, EngineError, ValueError, KeyError, IndexError, TypeError):
                LOG.warning('Nettoyage des sorties ComfyUI à reprendre.', exc_info=True)
            try:
                wait = 1 if self.advance() else 5
            except (OSError, sqlite3.Error, HTTPException, EngineError, ValueError, KeyError, TypeError):
                LOG.debug('Moteur d’images temporairement indisponible.', exc_info=True)
                wait = 3
            self.wake.wait(wait)


def handle(handler, store):
    if not handler.authorized():
        return
    if store.images is None:
        return handler.respond(404, {'error': {'message': 'La création d’images est indisponible.'}})
    try:
        body = json_body(handler, 8192)
        with store.lock:
            if not handler.access_valid():
                return handler.respond(403, {'error': {'message': 'Accès désactivé.'}})
            result = store.images.access(handler.identity, body)
    except QueueFull:
        return handler.respond(429, {'error': {'message': 'La file est pleine. Réessayez après une génération.'}})
    except ImageMissing:
        return handler.respond(404, {'error': {'message': 'Cette image est indisponible.'}})
    except ValueError as error:
        return handler.respond(400, {'error': {'message': str(error)}})
    except sqlite3.Error:
        return handler.respond(503, {'error': {'message': 'La création d’images est indisponible. Réessayez plus tard.'}})
    return handler.respond(200, result)
