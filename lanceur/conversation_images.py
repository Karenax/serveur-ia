"""Private, serialized image jobs for Kiara Conversations."""
from base64 import b64decode, b64encode
from contextlib import closing
from http.client import HTTPConnection, HTTPException
import io
import json
import hashlib
import logging
import math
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
    created REAL NOT NULL, started REAL, state TEXT NOT NULL,
    settings TEXT NOT NULL DEFAULT '{}', png BLOB,
    UNIQUE (owner, request)
);
CREATE INDEX IF NOT EXISTS image_jobs_owner_chat
    ON image_jobs (owner, conversation, created);
CREATE UNIQUE INDEX IF NOT EXISTS image_jobs_running
    ON image_jobs (state) WHERE state = 'running';
"""

ROUTE = '/v1/conversation-images'
MODEL_NAME = 'Qwen Image 2.1'
DIFFUSION_MODEL = 'qwen_image_2.1_int8_convrot.safetensors'
TEXT_ENCODER = 'qwen3vl_8b_int8_convrot.safetensors'
VAE = 'qwen_image_2.1_vae_bf16.safetensors'
PNG_LIMIT = 20 * 1024 * 1024  # 2048 x 2048 RGBA PNG.
JPEG_LIMIT = 2 * 1024 * 1024  # Encoded source image accepted from a client.
MAX_SOURCE_SIDE = 1536  # Source images are read by the text encoder at this size.
REQUEST_LIMIT = 3 * 1024 * 1024  # JSON body carrying a base64 JPEG source.
MEDIA_BUDGET = 400 * 1024**2  # Reading limit for historical media archives.
# New renders stop earlier: the backup itself caps the archived media JSON at
# 300 MiB, so keep room for its container and settings.
ADMISSION_BUDGET = 280 * 1024**2
RECONCILE_AFTER = 30
CATALOG_RETRY = 60
LOG = logging.getLogger(__name__)

DEFAULT_SETTINGS = {
    'negative_prompt': '', 'width': 512, 'height': 512, 'steps': 25, 'cfg': 1,
    'sampler_name': 'euler', 'scheduler': 'simple', 'denoise': 1, 'seed': None,
    'cache_device': 'auto', 'cache_dtype': 'default',
}
# Mirror of the native ComfyUI 0.47.0 options, used only when the local engine
# cannot be queried; the installed nodes stay the reference allowlist.
DEFAULT_SAMPLERS = (
    'euler', 'euler_cfg_pp', 'euler_ancestral', 'euler_ancestral_cfg_pp', 'heun',
    'heunpp2', 'exp_heun_2_x0', 'exp_heun_2_x0_sde', 'dpm_2', 'dpm_2_ancestral',
    'lms', 'dpm_fast', 'dpm_adaptive', 'dpmpp_2s_ancestral', 'dpmpp_2s_ancestral_cfg_pp',
    'dpmpp_sde', 'dpmpp_sde_gpu', 'dpmpp_2m', 'dpmpp_2m_cfg_pp', 'dpmpp_2m_sde',
    'dpmpp_2m_sde_gpu', 'dpmpp_2m_sde_heun', 'dpmpp_2m_sde_heun_gpu', 'dpmpp_3m_sde',
    'dpmpp_3m_sde_gpu', 'ddpm', 'lcm', 'ipndm', 'ipndm_v', 'deis', 'cfgpp_ud10_ab',
    'res_multistep', 'res_multistep_cfg_pp', 'res_multistep_ancestral',
    'res_multistep_ancestral_cfg_pp', 'gradient_estimation', 'gradient_estimation_cfg_pp',
    'er_sde', 'seeds_2', 'seeds_3', 'sa_solver', 'sa_solver_pece', 'ddim', 'uni_pc',
    'uni_pc_bh2',
)
DEFAULT_SCHEDULERS = (
    'simple', 'sgm_uniform', 'karras', 'exponential', 'ddim_uniform', 'beta', 'normal',
    'linear_quadratic', 'kl_optimal',
)
CACHE_DEVICES = ('auto', 'gpu', 'cpu', 'off')
CACHE_DTYPES = ('default', 'int8', 'int4')


class EngineError(Exception):
    def __init__(self, status):
        self.status = status


class QueueFull(Exception):
    pass


class MediaBudget(Exception):
    pass


class ImageMissing(Exception):
    pass


def _is_int(value):
    return type(value) is int


def _is_number(value):
    # ints are exact and unbounded; isfinite() would overflow on 10**1000
    # before the caller's range check can reject it.
    if type(value) is int:
        return True
    return type(value) is float and math.isfinite(value)


def _encoded_size(size):
    """Media are archived as base64: 4 bytes per 3 payload bytes."""
    return 4 * ((size + 2) // 3)


def _png_bound(width, height):
    """Conservative 8-bit RGBA PNG ceiling, used to reserve one pending job.

    Raw scanlines can only grow by deflate framing, so a 1 % + 16 KiB margin
    keeps the backup budget valid without reserving PNG_LIMIT for a small
    image. The renderer still enforces PNG_LIMIT when reading the image.
    """
    raw = height * (1 + 4 * width)
    return min(PNG_LIMIT, raw + raw // 100 + 16 * 1024)


def _reserved_bytes(settings):
    width, height = settings.get('width'), settings.get('height')
    if type(width) is not int or type(height) is not int or not (
            0 < width <= 2048 and 0 < height <= 2048):
        return _encoded_size(PNG_LIMIT)
    return _encoded_size(_png_bound(width, height))


# Frame headers that carry the image size. DHT (C4), JPG (C8) and DAC (CC)
# share the range but are not frame headers.
JPEG_FRAME_MARKERS = frozenset({0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                                0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF})


def _jpeg_dimensions(data):
    """Return (width, height) from the first SOF segment without decoding pixels.

    Marker segments are walked with bounds checks on the length fields, so a
    truncated or incoherent stream raises here instead of reaching the decoder.
    """
    position, size = 2, len(data)
    while position < size:
        if data[position] != 0xFF:
            raise ValueError('malformed')
        while position < size and data[position] == 0xFF:
            position += 1
        if position >= size:
            raise ValueError('malformed')
        marker = data[position]
        position += 1
        if marker == 0xD9:  # End of image before any frame header.
            raise ValueError('malformed')
        if marker == 0x01 or 0xD0 <= marker <= 0xD7:  # Standalone markers.
            continue
        if position + 2 > size:
            raise ValueError('malformed')
        length = (data[position] << 8) | data[position + 1]
        if length < 2 or position + length > size:
            raise ValueError('malformed')
        if marker in JPEG_FRAME_MARKERS:
            if length < 8:
                raise ValueError('malformed')
            height = (data[position + 3] << 8) | data[position + 4]
            width = (data[position + 5] << 8) | data[position + 6]
            if not width or not height:
                raise ValueError('malformed')
            return width, height
        if marker == 0xDA:  # Scan data before any frame header.
            raise ValueError('malformed')
        position += length
    raise ValueError('malformed')


def validate_jpeg(data):
    """Accept a complete JPEG of at most 1536 px per side; never decode more."""
    if not data or len(data) > JPEG_LIMIT or data[:2] != b'\xff\xd8' or data[-2:] != b'\xff\xd9':
        raise ValueError('L’image source doit être un JPEG de 2 Mio au plus.')
    try:
        width, height = _jpeg_dimensions(data)
    except ValueError:
        raise ValueError('Le fichier choisi n’est pas une image JPEG valide.') from None
    # Check the declared size before handing bytes to any pixel decoder.
    if width > MAX_SOURCE_SIDE or height > MAX_SOURCE_SIDE:
        raise ValueError('L’image source ne doit pas dépasser 1 536 pixels de côté.')
    try:
        from PIL import Image
    except ImportError:  # Pillow is optional: the frame header already bounds the payload.
        return
    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.format != 'JPEG':
                raise ValueError('format')
            if image.width > MAX_SOURCE_SIDE or image.height > MAX_SOURCE_SIDE:
                raise ValueError('dimensions')
            image.load()
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise ValueError('Le fichier choisi n’est pas une image JPEG valide.') from None


def decode_source(source):
    """Validate the optional JSON source and return (bytes, suffix)."""
    if not isinstance(source, dict) or len(source) != 1:
        raise ValueError('Image source invalide.')
    if 'jpeg' in source:
        value = source['jpeg']
        if not isinstance(value, str):
            raise ValueError('Image source invalide.')
        try:
            data = b64decode(value, validate=True)
        except (ValueError, TypeError):
            raise ValueError('Image source invalide.') from None
        validate_jpeg(data)
        return data, 'jpg'
    if 'id' in source:
        value = source['id']
        if not isinstance(value, str) or len(value) != 36 or str(UUID(value)) != value:
            raise ValueError('Image source invalide.')
        return value, 'id'
    raise ValueError('Image source invalide.')



def normalize_settings(raw, catalog=None):
    """Return the complete, typed settings for a Qwen Image 2.1 job."""
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ValueError('Réglages d’image invalides.')
    unknown = set(raw) - set(DEFAULT_SETTINGS)
    if unknown:
        raise ValueError('Réglage d’image inconnu : ' + ', '.join(sorted(unknown)) + '.')
    settings = dict(DEFAULT_SETTINGS)
    settings.update((key, raw[key]) for key in DEFAULT_SETTINGS if key in raw)
    prompt = settings['negative_prompt']
    if not isinstance(prompt, str) or len(prompt) > 1200 or '\0' in prompt:
        raise ValueError('Le prompt négatif doit faire 0 à 1 200 caractères.')
    for key in ('width', 'height'):
        value = settings[key]
        if not _is_int(value) or not 256 <= value <= 2048 or value % 32:
            raise ValueError('Largeur et hauteur doivent être des multiples de 32 entre 256 et 2 048 pixels.')
    if settings['width'] * settings['height'] > 2048**2:
        raise ValueError('L’image ne doit pas dépasser 2 048 × 2 048 pixels.')
    if not _is_int(settings['steps']) or not 1 <= settings['steps'] <= 100:
        raise ValueError('Le nombre d’étapes doit être un entier entre 1 et 100.')
    if not _is_number(settings['cfg']) or not 1 <= settings['cfg'] <= 20:
        raise ValueError('La valeur CFG doit être un nombre entre 1 et 20.')
    if not _is_number(settings['denoise']) or not 0.05 <= settings['denoise'] <= 1:
        raise ValueError('Le débruitage doit être un nombre entre 0,05 et 1.')
    seed = settings['seed']
    if seed is not None and (not _is_int(seed) or not 0 <= seed <= 2**32 - 1):
        raise ValueError('La graine doit être vide ou un entier entre 0 et 4 294 967 295.')
    samplers = catalog['samplers'] if catalog else DEFAULT_SAMPLERS
    schedulers = catalog['schedulers'] if catalog else DEFAULT_SCHEDULERS
    if settings['sampler_name'] not in samplers:
        raise ValueError('Échantillonneur inconnu de ce moteur d’images.')
    if settings['scheduler'] not in schedulers:
        raise ValueError('Ordonnanceur inconnu de ce moteur d’images.')
    if settings['cache_device'] not in CACHE_DEVICES:
        raise ValueError('Emplacement du cache inconnu.')
    if settings['cache_dtype'] not in CACHE_DTYPES:
        raise ValueError('Précision du cache inconnue.')
    return settings


def encode_settings(settings):
    return json.dumps(settings, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def stored_settings(value):
    """Decode a persisted row, tolerating jobs saved before settings existed."""
    try:
        raw = json.loads(value or '{}')
    except (TypeError, ValueError):
        raw = {}
    if not isinstance(raw, dict):
        raw = {}
    settings = dict(DEFAULT_SETTINGS)
    for key in DEFAULT_SETTINGS:
        if key in raw:
            settings[key] = raw[key]
    if 'seed' not in raw:
        settings['seed'] = None
    return settings


def job_record(row):
    return {'id': row['id'], 'prompt': row['prompt'], 'state': row['state'],
            'settings': stored_settings(row['settings']), 'seed': row['seed'],
            'mode': row['mode'] if 'mode' in row.keys() else 'create'}


def migrate_schema(db):
    """Apply the additive settings column to a database created before it.

    Two Kiara processes can open the same file at once: the read-then-alter
    window is serialized by an immediate write transaction so the loser sees
    the committed column instead of raising 'duplicate column name'.
    """
    db.executescript(IMAGE_SCHEMA)
    if db.in_transaction:
        # executescript() commits implicitly in legacy mode; never leave one.
        db.execute('COMMIT')
    db.execute('BEGIN IMMEDIATE')
    try:
        columns = {row[1] for row in db.execute('PRAGMA table_info(image_jobs)')}
        for column, ddl in (('settings', "TEXT NOT NULL DEFAULT '{}'"),
                            ('mode', "TEXT NOT NULL DEFAULT 'create'"),
                            ('source_digest', 'TEXT')):
            if column not in columns:
                db.execute(f'ALTER TABLE image_jobs ADD COLUMN {column} {ddl}')
        db.execute('COMMIT')
    except BaseException:
        db.execute('ROLLBACK')
        raise


def workflow(prompt, seed, prefix, settings, source_name=None):
    width, height = settings['width'], settings['height']
    edit = source_name is not None
    square = width == height
    encoder = {'clip': ['3', 0], 'prompt': prompt, 'negative_prompt': settings['negative_prompt'],
               'resolution': width if square else max(width, height), 'images': {}}
    if edit:
        # The retouch source is resized and padded to the render rectangle, then
        # linked through the flat image input so the encoder sees one source.
        encoder.pop('images')
        encoder['resolution'] = 0
        encoder['images.image_1'] = ['11', 0]
        encoder['vae'] = ['4', 0]
    graph = {
        '1': {'class_type': 'UNETLoader', 'inputs': {'unet_name': DIFFUSION_MODEL, 'weight_dtype': 'default'}},
        '2': {'class_type': 'TextEncodeQwenImage21', 'inputs': encoder},
        '3': {'class_type': 'CLIPLoader', 'inputs': {'clip_name': TEXT_ENCODER, 'type': 'qwen_image', 'device': 'default'}},
        '4': {'class_type': 'VAELoader', 'inputs': {'vae_name': VAE}},
        '5': {'class_type': 'KSampler', 'inputs': {
            'seed': seed, 'steps': settings['steps'], 'cfg': settings['cfg'],
            'sampler_name': settings['sampler_name'], 'scheduler': settings['scheduler'],
            'denoise': settings['denoise'], 'model': ['1', 0], 'positive': ['2', 0],
            'negative': ['2', 1],
            'latent_image': ['2', 2] if edit or square else ['8', 0]}},
        '6': {'class_type': 'VAEDecode', 'inputs': {'samples': ['5', 0], 'vae': ['4', 0]}},
        '7': {'class_type': 'SaveImage', 'inputs': {'images': ['6', 0], 'filename_prefix': prefix}},
    }
    if not edit and not square:
        graph['8'] = {'class_type': 'EmptyLatentImage', 'inputs': {
            'width': width, 'height': height, 'batch_size': 1}}
    if settings['cache_device'] != 'auto' or settings['cache_dtype'] != 'default':
        graph['9'] = {'class_type': 'QwenImage21Cache', 'inputs': {
            'model': ['1', 0], 'device': settings['cache_device'], 'dtype': settings['cache_dtype']}}
        graph['5']['inputs']['model'] = ['9', 0]
    if source_name is not None:
        graph['10'] = {'class_type': 'LoadImage', 'inputs': {'image': source_name}}
        graph['11'] = {'class_type': 'ResizeAndPadImage', 'inputs': {
            'image': ['10', 0], 'target_width': width, 'target_height': height,
            'padding_color': 'white', 'interpolation': 'lanczos'}}
    return graph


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
    except MediaBudget:
        return handler.respond(507, {'error': {'message': 'La sauvegarde des médias est pleine. Attendez le nettoyage automatique des anciennes images.'}})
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
        source = config.get('comfy_input_dir')
        if source is not None and (not isinstance(source, str) or not Path(source).is_absolute()):
            raise ValueError('Le dossier d’entrée ComfyUI doit être absolu.')
        return cls(home, port, valid_owner, output=output, input=source, discover_output=True)

    def __init__(self, home, port, valid_owner, *, output=None, input=None, discover_output=False):
        self.home = Path(home)
        self.path = Path(home) / 'conversation-images.sqlite3'
        self.worker_lock = self.path.with_suffix('.worker')
        self.port = port
        self.valid_owner = valid_owner
        self.output = Path(output) if output is not None else None
        self.input = Path(input) if input is not None else None
        self.discover_output = discover_output
        self.next_cleanup = 0
        self._catalog = None
        self._catalog_live = False
        self._catalog_at = 0.0
        with self.db() as db:
            migrate_schema(db)
            db.execute('CREATE TABLE IF NOT EXISTS image_output_receipts (id TEXT PRIMARY KEY, digest TEXT NOT NULL)')
            # The temporary source of an edit lives beside its job and is removed
            # as soon as the render finishes; it is never archived.
            db.execute("""CREATE TABLE IF NOT EXISTS image_sources (
                            job TEXT PRIMARY KEY, data BLOB NOT NULL, created REAL NOT NULL)""")
            db.execute("""DELETE FROM image_sources WHERE job NOT IN
                          (SELECT id FROM image_jobs WHERE state IN ('queued','running'))""")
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

    def catalog(self):
        """Native sampler and scheduler options, cached once the engine answers."""
        now = time.monotonic()
        if self._catalog is not None and (self._catalog_live or now < self._catalog_at + CATALOG_RETRY):
            return self._catalog
        try:
            # Intersect with the static mirror: any selectable value must stay
            # valid for an archive validated on a machine without the engine.
            samplers = [name for name in self._options('KSampler', 'sampler_name')
                        if name in DEFAULT_SAMPLERS]
            schedulers = [name for name in self._options('KSampler', 'scheduler')
                          if name in DEFAULT_SCHEDULERS]
            if not samplers or not schedulers:
                raise ValueError('Options du moteur d’images hors liste sauvegardable.')
            self._catalog = {'samplers': samplers, 'schedulers': schedulers}
            self._catalog_live = True
        except (OSError, HTTPException, EngineError, ValueError, KeyError, TypeError, IndexError):
            LOG.debug('Options natives du moteur d’images indisponibles.', exc_info=True)
            self._catalog = {'samplers': list(DEFAULT_SAMPLERS), 'schedulers': list(DEFAULT_SCHEDULERS)}
            self._catalog_live = False
        self._catalog_at = now
        return self._catalog

    def _options(self, node, field):
        options = self.engine('/object_info/' + node, timeout=2)[node]['input']['required'][field][0]
        if not isinstance(options, list) or not options or not all(isinstance(item, str) for item in options):
            raise ValueError('Options du moteur d’images invalides.')
        return list(options)

    def parameters(self):
        catalog = self.catalog()
        return {'model': MODEL_NAME, 'defaults': dict(DEFAULT_SETTINGS),
                'samplers': catalog['samplers'], 'schedulers': catalog['schedulers'],
                'cache_devices': list(CACHE_DEVICES), 'cache_dtypes': list(CACHE_DTYPES)}

    def _diagram_bytes(self):
        """Base64 diagram bytes already committed to the same media backup."""
        path = self.home / 'conversation-diagrams.sqlite3'
        if not path.exists():
            return 0
        try:
            with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True,
                                         timeout=2)) as db:
                return db.execute(
                    'SELECT COALESCE(SUM(4 * ((LENGTH(svg) + 2) / 3)), 0) FROM diagrams'
                ).fetchone()[0]
        except sqlite3.OperationalError:
            # Empty or busy store: the backup itself will report the problem.
            return 0

    def budget(self, db, settings, source_bytes=0):
        # The archive counts base64 payloads, not raw bytes; reserve the encoded
        # ceiling of each waiting image and of the new one.
        stored = db.execute(
            'SELECT COALESCE(SUM(4 * ((LENGTH(png) + 2) / 3)), 0) FROM image_jobs').fetchone()[0]
        # Edit sources are archived base64 too, so their encoded bytes count
        # even though they live in their own table until the render ends.
        sources = db.execute(
            'SELECT COALESCE(SUM(4 * ((LENGTH(data) + 2) / 3)), 0) FROM image_sources').fetchone()[0]
        pending = db.execute(
            "SELECT settings FROM image_jobs WHERE state IN ('queued','running')").fetchall()
        reserve = sum(_reserved_bytes(stored_settings(row['settings'])) for row in pending)
        reserve += _reserved_bytes(settings)
        if source_bytes:
            reserve += _encoded_size(source_bytes)
        if stored + sources + self._diagram_bytes() + reserve > min(MEDIA_BUDGET, ADMISSION_BUDGET):
            raise MediaBudget

    def source_for(self, db, owner, conversation, source):
        """Return (source bytes, digest) once the source is owned by this conversation."""
        if source is None:
            return None
        value, suffix = decode_source(source)
        if suffix == 'id':
            row = db.execute(
                "SELECT png FROM image_jobs WHERE id=? AND owner=? AND conversation=? AND state='ready'",
                (value, owner, conversation)).fetchone()
            if row is None or row['png'] is None:
                raise ImageMissing
            data = row['png']
        else:
            data = value
        return data, hashlib.sha256(data).hexdigest()

    def access(self, owner, body):
        if not isinstance(body, dict):
            raise ValueError('Demande d’image invalide.')
        action = body.get('action')
        conversation = body.get('conversation')
        fields = {'list': set(), 'create': {'prompt', 'request'}, 'image': {'id'}}
        extra = {'settings', 'source'} if action == 'create' else set()
        if (not isinstance(action, str) or action not in fields
                or not set(body) <= ({'action', 'conversation'} | fields[action] | extra)
                or not {'action', 'conversation'} | fields[action] <= set(body)
                or not isinstance(conversation, str) or not 1 <= len(conversation) <= 80):
            raise ValueError('Demande d’image invalide.')
        if action == 'create':
            prompt = body['prompt'].strip() if isinstance(body['prompt'], str) else ''
            if not 1 <= len(prompt) <= 1200 or '\0' in prompt:
                raise ValueError('Saisissez une description de 1 à 1 200 caractères.')
            request = body['request']
            if not isinstance(request, str) or len(request) != 36 or str(UUID(request)) != request:
                raise ValueError('Identifiant de demande invalide.')
            settings = normalize_settings(body.get('settings'), self.catalog())
            catalog = self.catalog()
            with self.db() as db, db:
                db.execute('BEGIN IMMEDIATE')
                resolved = self.source_for(db, owner, conversation, body.get('source'))
                digest = resolved[1] if resolved else None
                mode = 'edit' if resolved else 'create'
                existing = db.execute(
                    'SELECT conversation,prompt,settings,mode,source_digest FROM image_jobs WHERE owner=? AND request=?',
                    (owner, request)).fetchone()
                if existing is not None:
                    try:
                        saved = normalize_settings(stored_settings(existing['settings']), catalog)
                    except ValueError:
                        saved = None
                    if ((existing['conversation'], existing['prompt'], saved, existing['mode'],
                         existing['source_digest']) != (conversation, prompt, settings, mode, digest)):
                        raise ValueError('Cette demande a déjà été utilisée.')
                if existing is None:
                    active = db.execute(
                        "SELECT owner FROM image_jobs WHERE state IN ('queued','running')").fetchall()
                    if len(active) >= 12 or sum(row['owner'] == owner for row in active) >= 4:
                        raise QueueFull
                    self.budget(db, settings, len(resolved[0]) if resolved else 0)
                    effective = settings['seed'] if settings['seed'] is not None else secrets.randbits(32)
                    identity = str(uuid4())
                    db.execute("""INSERT INTO image_jobs
                                  (id,owner,conversation,request,prompt,seed,created,state,settings,mode,source_digest)
                                  VALUES (?,?,?,?,?,?,?,'queued',?,?,?)""",
                               (identity, owner, conversation, request, prompt, effective,
                                time.time(), encode_settings(settings), mode, digest))
                    if resolved:
                        db.execute('INSERT INTO image_sources (job,data,created) VALUES (?,?,?)',
                                   (identity, resolved[0], time.time()))
            self.wake.set()
        if action == 'image':
            with self.db() as db:
                row = db.execute("SELECT png FROM image_jobs WHERE owner=? AND conversation=? AND id=? AND state='ready'",
                                 (owner, conversation, body['id'] if isinstance(body['id'], str) else '')).fetchone()
            if row is None:
                raise ImageMissing
            return {'png': b64encode(row['png']).decode('ascii')}
        with self.db() as db:
            jobs = db.execute("""SELECT id,prompt,state,settings,seed,mode FROM image_jobs WHERE owner=? AND conversation=?
                                 ORDER BY created DESC LIMIT 20""", (owner, conversation)).fetchall()
        return {'jobs': [job_record(job) for job in jobs], 'parameters': self.parameters()}

    def engine(self, path, *, payload=None, binary=False, size=(512, 512), timeout=5):
        connection = HTTPConnection('127.0.0.1', self.port, timeout=timeout)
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
                            or struct.unpack('>II', raw[16:24]) != tuple(size)):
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
            source = db.execute('SELECT data FROM image_sources WHERE job=?', (job['id'],)).fetchone()
            db.execute('DELETE FROM image_sources WHERE job=?', (job['id'],))
            db.execute("""DELETE FROM image_jobs WHERE owner=? AND state IN ('ready','failed') AND (
                           created < ? OR id IN (
                               SELECT id FROM image_jobs WHERE owner=? AND state IN ('ready','failed')
                               ORDER BY created DESC LIMIT -1 OFFSET 50))""",
                       (job['owner'], time.time() - 30 * 86400, job['owner']))
            db.execute('DELETE FROM image_sources WHERE job NOT IN (SELECT id FROM image_jobs)')
            waiting = db.execute("SELECT 1 FROM image_jobs WHERE state='queued' LIMIT 1").fetchone()
        if source is not None:
            self.remove_source_file(job['id'], source['data'])
        if waiting is None:
            try:
                self.engine('/free', payload={'unload_models': True, 'free_memory': True})
            except (OSError, HTTPException, EngineError, ValueError):
                LOG.debug('Libération de la VRAM ComfyUI indisponible.', exc_info=True)

    def input_dir(self):
        """ComfyUI input directory: next to the configured output directory."""
        if self.input is not None:
            return self.input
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
        return output.parent / 'input'

    def source_path(self, identity, data):
        suffix = 'jpg' if data[:2] == b'\xff\xd8' else 'png'
        return self.input_dir() / f'kiara-edit-{identity}.{suffix}'

    def remove_source_file(self, identity, data):
        try:
            self.source_path(identity, data).unlink(missing_ok=True)
        except (OSError, ValueError, KeyError, IndexError, EngineError, HTTPException):
            LOG.debug('Image source temporaire non supprimée.', exc_info=True)

    def clean_source_files(self):
        """Remove temporary edit sources left by finished or vanished jobs."""
        with self.db() as db:
            db.execute('DELETE FROM image_sources WHERE job NOT IN (SELECT id FROM image_jobs)')
            active = {row[0] for row in db.execute('SELECT job FROM image_sources')}
        directory = self.input_dir()
        if not directory.is_dir():
            return
        for path in directory.iterdir():
            match = re.fullmatch(r'kiara-edit-([a-f0-9-]{36})\.(?:png|jpg)', path.name)
            if match and match[1] not in active:
                path.unlink(missing_ok=True)

    def clean_outputs(self):
        if time.monotonic() < self.next_cleanup or not (self.output or self.discover_output):
            return
        self.next_cleanup = time.monotonic() + 300
        self.clean_source_files()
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
            settings = stored_settings(job['settings'])
            try:
                png = self.engine('/view?' + urlencode({'filename': filename, 'type': 'output'}),
                                  binary=True, size=(settings['width'], settings['height']))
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
                source = db.execute('SELECT data FROM image_sources WHERE job=?', (job['id'],)).fetchone()
                db.execute('DELETE FROM image_sources WHERE job=?', (job['id'],))
                db.execute("DELETE FROM image_jobs WHERE id=?", (job['id'],))
                if source is not None:
                    self.remove_source_file(job['id'], source['data'])
                return True
            queue = self.engine('/queue')
            if queue['queue_running'] or queue['queue_pending']:
                return True
            db.execute("UPDATE image_jobs SET state='running',started=? WHERE id=?", (time.time(), job['id']))
            try:
                graph = workflow(job['prompt'], job['seed'], 'kiara-' + job['id'],
                                 stored_settings(job['settings']))
                if job['mode'] == 'edit':
                    source = db.execute('SELECT data FROM image_sources WHERE job=?', (job['id'],)).fetchone()
                    if source is None:
                        self.finish(job)
                        return True
                    try:
                        path = self.source_path(job['id'], source['data'])
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_bytes(source['data'])
                    except OSError:
                        LOG.warning('Image source temporaire non écrite.', exc_info=True)
                        self.finish(job)
                        return True
                    graph = workflow(job['prompt'], job['seed'], 'kiara-' + job['id'],
                                     stored_settings(job['settings']), source_name=path.name)
                # The id is committed before the POST. Recovery polls this id even
                # if the response was lost, and never repeats the submission.
                self.engine('/prompt', payload={'prompt_id': job['id'], 'prompt': graph})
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
        body = json_body(handler, REQUEST_LIMIT)
        with store.lock:
            if not handler.access_valid():
                return handler.respond(403, {'error': {'message': 'Accès désactivé.'}})
            result = store.images.access(handler.identity, body)
    except QueueFull:
        return handler.respond(429, {'error': {'message': 'La file est pleine. Réessayez après une génération.'}})
    except MediaBudget:
        return handler.respond(507, {'error': {'message': 'La sauvegarde des médias est pleine. Attendez le nettoyage automatique des anciennes images.'}})
    except ImageMissing:
        return handler.respond(404, {'error': {'message': 'Cette image est indisponible.'}})
    except ValueError as error:
        return handler.respond(400, {'error': {'message': str(error)}})
    except sqlite3.Error:
        return handler.respond(503, {'error': {'message': 'La création d’images est indisponible. Réessayez plus tard.'}})
    return handler.respond(200, result)
