"""Image queue recovery, parameters and ownership without a GPU dependency."""
import base64
from contextlib import closing
from pathlib import Path
import sqlite3
import struct
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from conversation_images import (DEFAULT_SETTINGS, DIFFUSION_MODEL, TEXT_ENCODER, VAE,
                                 ConversationImages, ImageMissing, MediaBudget, image_request,
                                 validate_jpeg, workflow)
from conversation_media_backup import _validate_row

SAMPLERS = ['euler', 'dpmpp_2m']
SCHEDULERS = ['simple', 'karras']
JPEG = base64.b64decode(
    '/9j/4AAQSkZJRgABAQEAYABgAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0a'
    'HBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAFAABAAAAAAAA'
    'AAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AVN//2Q==')
JPEG_B64 = base64.b64encode(JPEG).decode('ascii')


def jpeg_frame(width, height):
    """Minimal JPEG carrying only a SOF0 header: no scan, real dimensions."""
    payload = struct.pack('>BHHB', 8, height, width, 1) + b'\x01\x11\x00'
    return b'\xff\xd8\xff\xc0' + struct.pack('>H', len(payload) + 2) + payload + b'\xff\xd9'
OLD_SCHEMA = """
CREATE TABLE image_jobs (
    id TEXT PRIMARY KEY, owner TEXT NOT NULL, conversation TEXT NOT NULL,
    request TEXT NOT NULL, prompt TEXT NOT NULL, seed INTEGER NOT NULL,
    created REAL NOT NULL, started REAL, state TEXT NOT NULL, png BLOB,
    UNIQUE (owner, request)
);
"""


class ConversationImageTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        self.conversation = str(uuid4())
        self.active = None
        self.completed = {}
        self.submissions = []

    def queue(self):
        with patch('conversation_images.threading.Thread.start'):
            queue = ConversationImages(self.home, 18189, lambda owner: owner == 'alice')
        queue.engine = self.engine
        return queue

    def engine(self, path, *, payload=None, binary=False, size=(512, 512), timeout=5):
        if path == '/object_info/KSampler':
            return {'KSampler': {'input': {'required': {
                'sampler_name': [SAMPLERS, {}], 'scheduler': [SCHEDULERS, {}]}}}}
        if path == '/queue':
            return {'queue_running': [self.active] if self.active else [], 'queue_pending': []}
        if path == '/prompt':
            self.assertIsNone(self.active)
            self.active = payload['prompt_id']
            self.submissions.append(payload)
            workflow = payload['prompt']
            self.assertEqual(workflow['1']['inputs']['unet_name'], DIFFUSION_MODEL)
            self.assertEqual(workflow['3']['inputs']['clip_name'], TEXT_ENCODER)
            self.assertEqual(workflow['4']['inputs']['vae_name'], VAE)
            raise TimeoutError('Réponse perdue après acceptation')
        if path.startswith('/history/'):
            identity = path.rsplit('/', 1)[-1]
            return {identity: self.completed[identity]} if identity in self.completed else {}
        if path.startswith('/view?'):
            self.assertTrue(binary)
            return b'png fixture'
        self.assertEqual(path, '/free')
        self.assertEqual(payload, {'unload_models': True, 'free_memory': True})
        return {}

    def request(self, action, **fields):
        return {'action': action, 'conversation': self.conversation, **fields}

    def complete(self):
        identity, self.active = self.active, None
        self.completed[identity] = {
            'status': {'status_str': 'success'},
            'outputs': {'7': {'images': [{'filename': f'kiara-{identity}_00001_.png',
                                          'subfolder': '', 'type': 'output'}]}}}

    def test_timeout_and_restart_do_not_replay_submission_or_skip_queue(self):
        queue = self.queue()
        first = self.request('create', prompt='Cabane', request=str(uuid4()))
        second = self.request('create', prompt='Clairière', request=str(uuid4()))
        queue.access('alice', first)
        queue.access('alice', second)
        self.assertEqual(len(queue.access('alice', second)['jobs']), 2)
        with self.assertRaises(TimeoutError):
            queue.advance()
        self.assertEqual(self.submissions[-1]['prompt']['2']['inputs']['prompt'], 'Cabane')
        self.assertEqual(self.submissions[-1]['prompt']['5']['inputs']['latent_image'], ['2', 2])

        recovered = self.queue()
        recovered.advance()
        self.assertEqual(len(self.submissions), 1)
        self.complete()
        recovered.advance()
        with self.assertRaises(TimeoutError):
            recovered.advance()
        self.assertEqual(self.submissions[-1]['prompt']['2']['inputs']['prompt'], 'Clairière')
        self.complete()
        recovered.advance()
        jobs = recovered.access('alice', self.request('list'))['jobs']
        self.assertEqual([job['state'] for job in jobs], ['ready', 'ready'])
        self.assertEqual(len(self.submissions), 2)
        image = self.request('image', id=jobs[0]['id'])
        self.assertIn('png', recovered.access('alice', image))
        with self.assertRaises(ImageMissing):
            recovered.access('bob', image)
        self.assertEqual(recovered.access('bob', self.request('list'))['jobs'], [])

    def test_remove_only_saved_comfy_outputs_after_render(self):
        output = self.home / 'output'
        output.mkdir()
        queue = self.queue()
        queue.output = output
        queue.access('alice', self.request('create', prompt='Cabane', request=str(uuid4())))
        with self.assertRaises(TimeoutError):
            queue.advance()
        identity = self.active
        self.complete()
        path = output / f'kiara-{identity}_00001_.png'
        other = output / f'kiara-{uuid4()}_00001_.png'
        path.write_bytes(b'png fixture')
        other.write_bytes(b'png fixture')
        queue.advance()
        queue.clean_outputs()
        self.assertFalse(path.exists())
        self.assertTrue(other.is_file())
        self.assertIn('png', queue.access('alice', self.request('image', id=identity)))

    def test_explicit_opt_in(self):
        self.assertIsNone(ConversationImages.configured(self.home, lambda _: True))
        self.assertFalse((self.home / 'conversation-images.sqlite3').exists())

    def test_explicit_image_requests(self):
        for text, expected in (
            ('génère moi une image de chevalier médiéval sur sa monture', 'chevalier médiéval sur sa monture'),
            ('Génère-moi une image de chevalier médiéval sur sa monture', 'chevalier médiéval sur sa monture'),
            ('Dessine une image de dragon', 'dragon'),
            ('Crée-moi une image d’un château', 'un château'),
            ('Peux-tu créer une illustration d’un château ?', 'un château ?'),
            ('Pourrais-tu me générer une image de forêt ?', 'forêt ?'),
            ('J’aimerais une image de forêt', 'forêt'),
            ('Fais-moi une photo : un cheval', 'un cheval'),
            ('Generate an image of a forest', 'a forest'),
            ('Create an image of a knight', 'a knight'),
            ('Comment générer une image de cheval ?', None),
            ('Peux-tu m’expliquer comment créer une image ?', None),
            ('Ne génère pas une image de cheval.', None),
            ('Je ne veux pas générer une image de cheval.', None),
            ('« Génère une image de cheval »', None),
            ('Génère une image de cheval\n--- Fichier joint : secret.txt ---', None),
            ('```python\ncreate_image("cheval")\n```', None),
        ):
            with self.subTest(text=text):
                self.assertEqual(image_request([{'role': 'user', 'content': text}]), expected)

    def test_workflow_uses_native_qwen_image_2_1_nodes(self):
        graph = workflow('chevalier médiéval', 42, 'kiara-test', dict(DEFAULT_SETTINGS))
        self.assertEqual(graph['1'], {'class_type': 'UNETLoader', 'inputs': {
            'unet_name': DIFFUSION_MODEL, 'weight_dtype': 'default'}})
        self.assertEqual(graph['2'], {'class_type': 'TextEncodeQwenImage21', 'inputs': {
            'clip': ['3', 0], 'prompt': 'chevalier médiéval', 'negative_prompt': '',
            'resolution': 512, 'images': {}}})
        self.assertEqual(graph['3']['inputs'], {
            'clip_name': TEXT_ENCODER, 'type': 'qwen_image', 'device': 'default'})
        self.assertEqual(graph['4']['inputs'], {'vae_name': VAE})
        self.assertEqual(graph['5']['inputs'], {
            'seed': 42, 'steps': 25, 'cfg': 1, 'sampler_name': 'euler', 'scheduler': 'simple',
            'denoise': 1, 'model': ['1', 0], 'positive': ['2', 0], 'negative': ['2', 1],
            'latent_image': ['2', 2]})
        self.assertEqual(graph['6']['inputs'], {'samples': ['5', 0], 'vae': ['4', 0]})
        self.assertEqual(graph['7'], {'class_type': 'SaveImage', 'inputs': {
            'images': ['6', 0], 'filename_prefix': 'kiara-test'}})
        self.assertNotIn('8', graph)
        self.assertNotIn('9', graph)
        self.assertNotIn('10', graph)

    def test_edit_workflow_resizes_and_pads_the_job_source_image(self):
        graph = workflow('chevalier plus lumineux', 42, 'kiara-test',
                         dict(DEFAULT_SETTINGS), source_name='kiara-edit-test.jpg')
        self.assertEqual(graph['10'], {'class_type': 'LoadImage', 'inputs': {
            'image': 'kiara-edit-test.jpg'}})
        self.assertEqual(graph['11'], {'class_type': 'ResizeAndPadImage', 'inputs': {
            'image': ['10', 0], 'target_width': 512, 'target_height': 512,
            'padding_color': 'white', 'interpolation': 'lanczos'}})
        encoder = graph['2']['inputs']
        self.assertEqual(encoder['prompt'], 'chevalier plus lumineux')
        self.assertEqual(encoder['resolution'], 0)
        self.assertEqual(encoder['images.image_1'], ['11', 0])
        self.assertEqual(encoder['vae'], ['4', 0])
        self.assertNotIn('images', encoder)
        self.assertEqual(graph['5']['inputs']['positive'], ['2', 0])
        self.assertEqual(graph['5']['inputs']['negative'], ['2', 1])
        self.assertEqual(graph['5']['inputs']['latent_image'], ['2', 2])
        self.assertNotIn('8', graph)
        self.assertEqual(graph['7']['class_type'], 'SaveImage')

    def test_edit_workflow_keeps_a_rectangular_render_without_empty_latent(self):
        graph = workflow('Ajoute un lac au coucher du soleil', 7, 'kiara-test',
                         dict(DEFAULT_SETTINGS, width=768, height=512),
                         source_name='kiara-edit-large.png')
        encoder = graph['2']['inputs']
        self.assertEqual(encoder['prompt'], 'Ajoute un lac au coucher du soleil')
        self.assertEqual(encoder['resolution'], 0)
        self.assertEqual(encoder['images.image_1'], ['11', 0])
        self.assertEqual(graph['11']['inputs']['target_width'], 768)
        self.assertEqual(graph['11']['inputs']['target_height'], 512)
        # The encoder link must reach the padded source, not the bare load.
        node, output = encoder['images.image_1']
        self.assertEqual(output, 0)
        self.assertEqual(graph[node]['class_type'], 'ResizeAndPadImage')
        self.assertEqual(graph[node]['inputs']['image'], ['10', 0])
        self.assertEqual(graph['10']['class_type'], 'LoadImage')
        self.assertEqual(graph['5']['inputs']['latent_image'], ['2', 2])
        self.assertNotIn('8', graph)

    def test_edit_source_upload_is_validated_idempotent_and_cleaned(self):
        queue = self.queue()
        queue.output = self.home / 'output'
        request = str(uuid4())
        body = self.request('create', prompt='Rendez la scène plus lumineuse.',
                            request=request, source={'jpeg': JPEG_B64})
        result = queue.access('alice', body)
        job = result['jobs'][0]
        self.assertEqual(job['mode'], 'edit')
        self.assertEqual(len(queue.access('alice', body)['jobs']), 1)
        other = self.request('create', prompt='Rendez la scène plus lumineuse.',
                             request=request, source={'jpeg': base64.b64encode(JPEG + b'x').decode()})
        with self.assertRaises(ValueError):
            queue.access('alice', other)
        with self.assertRaises(TimeoutError):
            queue.advance()
        path = queue.source_path(job['id'], JPEG)
        self.assertTrue(path.is_file())
        graph = self.submissions[-1]['prompt']
        self.assertEqual(graph['10']['inputs']['image'], path.name)
        self.assertEqual(graph['2']['inputs']['images.image_1'], ['11', 0])
        self.assertEqual(graph['11']['inputs']['image'], ['10', 0])
        self.assertEqual(graph['2']['inputs']['prompt'], 'Rendez la scène plus lumineuse.')
        self.assertNotIn('8', graph)
        self.complete()
        queue.advance()
        self.assertFalse(path.exists())
        with closing(sqlite3.connect(self.home / 'conversation-images.sqlite3')) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM image_sources').fetchone()[0], 0)
        self.assertEqual(queue.access('alice', self.request('list'))['jobs'][0]['mode'], 'edit')

    def test_edit_source_must_be_a_jpeg(self):
        queue = self.queue()
        for source in ({'jpeg': 'pas du base64'}, {'jpeg': base64.b64encode(b'pas jpeg').decode()},
                       {'jpeg': base64.b64encode(JPEG).decode() + 'A'}, {'id': 'x'},
                       {'jpeg': JPEG_B64, 'id': str(uuid4())}, {'png': JPEG_B64}, 'image'):
            with self.subTest(source=source):
                with self.assertRaises(ValueError):
                    queue.access('alice', self.request(
                        'create', prompt='Retouche', request=str(uuid4()), source=source))
        with self.assertRaises(ValueError):
            queue.access('alice', self.request(
                'create', prompt='Retouche', request=str(uuid4()),
                source={'jpeg': base64.b64encode(b'\xff\xd8' + b'x' * (2 * 1024**2)).decode()}))
        self.assertEqual(queue.access('alice', self.request('list'))['jobs'], [])

    def test_oversized_or_malformed_source_jpeg_is_rejected(self):
        queue = self.queue()
        for width, height in ((1537, 512), (512, 1537), (4000, 4000)):
            with self.subTest(width=width, height=height):
                with self.assertRaises(ValueError):
                    queue.access('alice', self.request(
                        'create', prompt='Retouche', request=str(uuid4()),
                        source={'jpeg': base64.b64encode(jpeg_frame(width, height)).decode('ascii')}))
        for broken in (jpeg_frame(0, 512),
                       b'\xff\xd8\xff\xc0\x00\x40\x08\x00\x01\x00\x01\x01\xff\xd9',
                       b'\xff\xd8\xff\xda\x00\x04\x00\x00\xff\xd9',
                       b'\xff\xd8' + b'\x00' * 16 + b'\xff\xd9'):
            with self.subTest(broken=broken):
                with self.assertRaises(ValueError):
                    validate_jpeg(broken)
        self.assertEqual(queue.access('alice', self.request('list'))['jobs'], [])
        # The bound comes from the frame header, before any pixel decoding.
        with patch.dict(sys.modules, {'PIL': None}):
            self.assertIsNone(validate_jpeg(jpeg_frame(1536, 1536)))
            with self.assertRaises(ValueError):
                validate_jpeg(jpeg_frame(1537, 1536))
        self.assertIsNone(validate_jpeg(JPEG))

    def test_edit_source_by_id_is_owned_by_owner_and_conversation(self):
        queue = self.queue()
        queue.access('alice', self.request('create', prompt='Cabane', request=str(uuid4())))
        with self.assertRaises(TimeoutError):
            queue.advance()
        self.complete()
        queue.advance()
        identity = queue.access('alice', self.request('list'))['jobs'][0]['id']
        result = queue.access('alice', self.request(
            'create', prompt='Ajoute un lac.', request=str(uuid4()), source={'id': identity}))
        self.assertEqual(result['jobs'][0]['mode'], 'edit')
        with self.assertRaises(ImageMissing):
            queue.access('bob', self.request(
                'create', prompt='Ajoute un lac.', request=str(uuid4()), source={'id': identity}))
        with self.assertRaises(ImageMissing):
            queue.access('alice', {'action': 'create', 'conversation': str(uuid4()),
                                   'prompt': 'Ajoute un lac.', 'request': str(uuid4()),
                                   'source': {'id': identity}})
        with self.assertRaises(ImageMissing):
            queue.access('alice', self.request(
                'create', prompt='Ajoute un lac.', request=str(uuid4()), source={'id': str(uuid4())}))
        self.assertEqual(len(queue.access('alice', self.request('list'))['jobs']), 2)

    def test_parameters_and_normalized_job_settings(self):
        queue = self.queue()
        result = queue.access('alice', self.request(
            'create', prompt='Cabane', request=str(uuid4()),
            settings={'width': 768, 'height': 512, 'steps': 30}))
        parameters = result['parameters']
        self.assertEqual(parameters['model'], 'Qwen Image 2.1')
        self.assertEqual(parameters['defaults']['width'], 512)
        self.assertEqual(parameters['defaults']['seed'], None)
        self.assertEqual(parameters['samplers'], SAMPLERS)
        self.assertEqual(parameters['schedulers'], SCHEDULERS)
        self.assertEqual(parameters['cache_devices'], ['auto', 'gpu', 'cpu', 'off'])
        self.assertEqual(parameters['cache_dtypes'], ['default', 'int8', 'int4'])
        job = result['jobs'][0]
        self.assertEqual((job['settings']['width'], job['settings']['height']), (768, 512))
        self.assertEqual(job['settings']['steps'], 30)
        self.assertIsNone(job['settings']['seed'])
        self.assertIsInstance(job['seed'], int)
        self.assertEqual(queue.access('alice', self.request('list'))['parameters'], parameters)

    def test_rectangle_uses_empty_latent_and_optional_cache(self):
        queue = self.queue()
        queue.access('alice', self.request(
            'create', prompt='Cabane', request=str(uuid4()),
            settings={'width': 768, 'height': 512, 'cache_device': 'cpu', 'cache_dtype': 'int8'}))
        with self.assertRaises(TimeoutError):
            queue.advance()
        graph = self.submissions[-1]['prompt']
        self.assertEqual(graph['8']['class_type'], 'EmptyLatentImage')
        self.assertEqual(graph['8']['inputs'], {'width': 768, 'height': 512, 'batch_size': 1})
        self.assertEqual(graph['9']['class_type'], 'QwenImage21Cache')
        self.assertEqual(graph['9']['inputs'], {'model': ['1', 0], 'device': 'cpu', 'dtype': 'int8'})
        self.assertEqual(graph['5']['inputs']['latent_image'], ['8', 0])
        self.assertEqual(graph['5']['inputs']['model'], ['9', 0])
        self.assertEqual(graph['5']['inputs']['sampler_name'], 'euler')
        self.assertEqual(graph['7']['class_type'], 'SaveImage')

    def test_settings_are_validated_strictly(self):
        queue = self.queue()
        for settings in (
            {'width': 500}, {'width': 2080}, {'width': 256.0},
            {'steps': 0}, {'steps': 101}, {'steps': True}, {'cfg': 0}, {'cfg': float('inf')},
            {'denoise': 0.01}, {'seed': -1}, {'seed': 2**32}, {'seed': True},
            {'negative_prompt': 'x' * 1201}, {'negative_prompt': 'a\0b'},
            {'sampler_name': 'inconnu'}, {'scheduler': 'inconnu'}, {'cache_device': 'ram'},
            {'cache_dtype': 'int2'}, {'inconnu': 1},
        ):
            with self.subTest(settings=settings):
                with self.assertRaises(ValueError):
                    queue.access('alice', self.request(
                        'create', prompt='Cabane', request=str(uuid4()), settings=settings))
        with self.assertRaises(ValueError):
            queue.access('alice', self.request(
                'create', prompt='Cabane', request=str(uuid4()), settings='large'))
        self.assertEqual(queue.access('alice', self.request('list'))['jobs'], [])

    def test_explicit_and_random_seeds(self):
        queue = self.queue()
        fixed = queue.access('alice', self.request(
            'create', prompt='Cabane', request=str(uuid4()), settings={'seed': 42}))['jobs'][0]
        self.assertEqual(fixed['settings']['seed'], 42)
        self.assertEqual(fixed['seed'], 42)
        random = queue.access('alice', self.request(
            'create', prompt='Forêt', request=str(uuid4()), settings={'seed': None}))['jobs'][0]
        self.assertIsNone(random['settings']['seed'])
        self.assertTrue(0 <= random['seed'] < 2**32)

    def test_same_request_with_same_settings_is_idempotent(self):
        queue = self.queue()
        request, settings = str(uuid4()), {'steps': 30, 'sampler_name': 'dpmpp_2m'}
        for _ in range(2):
            result = queue.access('alice', self.request('create', prompt='Cabane',
                                                        request=request, settings=settings))
        self.assertEqual(len(result['jobs']), 1)
        self.assertEqual(result['jobs'][0]['settings']['steps'], 30)
        with self.assertRaises(ValueError):
            queue.access('alice', self.request('create', prompt='Cabane',
                                                request=request, settings={'steps': 31}))
        with self.assertRaises(ValueError):
            queue.access('alice', self.request('create', prompt='Clairière',
                                                request=request, settings=settings))
        self.assertEqual(len(queue.access('alice', self.request('list'))['jobs']), 1)

    def test_old_database_is_migrated_and_job_readable(self):
        png = b'\x89PNG\r\n\x1a\nfixture'
        identity, request = str(uuid4()), str(uuid4())
        with closing(sqlite3.connect(self.home / 'conversation-images.sqlite3')) as db, db:
            db.executescript(OLD_SCHEMA)
            db.execute('INSERT INTO image_jobs VALUES (?,?,?,?,?,?,?,?,?,?)',
                       (identity, 'alice', self.conversation, request, 'Ancienne image',
                        1234, time.time(), None, 'ready', png))
        queue = self.queue()
        with closing(sqlite3.connect(self.home / 'conversation-images.sqlite3')) as db:
            columns = {row[1] for row in db.execute('PRAGMA table_info(image_jobs)')}
        self.assertIn('settings', columns)
        job = queue.access('alice', self.request('list'))['jobs'][0]
        self.assertEqual(job['id'], identity)
        self.assertEqual(job['seed'], 1234)
        self.assertEqual(job['settings']['width'], 512)
        self.assertIsNone(job['settings']['seed'])
        self.assertIn('png', queue.access('alice', self.request('image', id=identity)))
        with self.assertRaises(ValueError):
            queue.access('alice', self.request('create', prompt='Ancienne image',
                                               request=request, settings={'steps': 30}))


    def test_huge_integer_settings_are_rejected_without_overflow(self):
        queue = self.queue()
        for settings in ({'cfg': 10**1000}, {'denoise': 10**1000}, {'cfg': -10**1000}):
            with self.subTest(settings=settings):
                with self.assertRaises(ValueError):
                    queue.access('alice', self.request(
                        'create', prompt='Cabane', request=str(uuid4()), settings=settings))
        self.assertEqual(queue.access('alice', self.request('list'))['jobs'], [])

    def test_budget_counts_encoded_media_and_reserves_small_images(self):
        queue = self.queue()
        stored = b'\x89PNG\r\n\x1a\n' + bytes(6 * 1024**2)
        identity, request = str(uuid4()), str(uuid4())
        with closing(sqlite3.connect(self.home / 'conversation-images.sqlite3')) as db, db:
            db.execute('INSERT INTO image_jobs (id,owner,conversation,request,prompt,seed,created,started,state,settings,png) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                       (identity, 'alice', self.conversation, request, 'Ancienne', 1,
                        time.time(), None, 'ready', '{}', stored))
        # 6 MiB of PNG becomes 8 MiB once base64 encoded; a 512 x 512 job only
        # needs about 1.4 MiB, so the backup still fits while 20 MiB would not.
        with patch('conversation_images.MEDIA_BUDGET', 10 * 1024**2):
            result = queue.access('alice', self.request(
                'create', prompt='Cabane', request=str(uuid4())))
        self.assertEqual(result['jobs'][0]['state'], 'queued')
        with patch('conversation_images.MEDIA_BUDGET', 9 * 1024**2):
            with self.assertRaises(MediaBudget):
                queue.access('alice', self.request(
                    'create', prompt='Clairière', request=str(uuid4())))

    def test_budget_includes_current_diagrams(self):
        queue = self.queue()
        svg = b'<svg xmlns="http://www.w3.org/2000/svg">' + b' ' * (400 * 1024) + b'</svg>'
        with closing(sqlite3.connect(self.home / 'conversation-diagrams.sqlite3')) as db, db:
            db.execute('CREATE TABLE diagrams (id TEXT PRIMARY KEY, owner TEXT NOT NULL, '
                       'title TEXT NOT NULL, alt TEXT NOT NULL, svg BLOB NOT NULL)')
            db.execute('INSERT INTO diagrams VALUES (?,?,?,?,?)',
                       (uuid4().hex, 'alice', 'Flux', 'Test', svg))
        stored = b'\x89PNG\r\n\x1a\n' + bytes(6 * 1024**2)
        with closing(sqlite3.connect(self.home / 'conversation-images.sqlite3')) as db, db:
            db.execute('INSERT INTO image_jobs (id,owner,conversation,request,prompt,seed,created,started,state,settings,png) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                       (str(uuid4()), 'alice', self.conversation, str(uuid4()), 'Ancienne', 1,
                        time.time(), None, 'ready', '{}', stored))
        # 8 MiB encoded image + ~1.4 MiB reserve fits, but the diagram pushes it over.
        with patch('conversation_images.MEDIA_BUDGET', 10 * 1024**2):
            result = queue.access('alice', self.request(
                'create', prompt='Cabane', request=str(uuid4())))
        self.assertEqual(result['jobs'][0]['state'], 'queued')
        with patch('conversation_images.MEDIA_BUDGET', int(9.8 * 1024**2)):
            with self.assertRaises(MediaBudget):
                queue.access('alice', self.request(
                    'create', prompt='Clairière', request=str(uuid4())))

    def test_admission_limit_is_lower_than_archive_reading_limit(self):
        import conversation_images
        self.assertEqual(conversation_images.MEDIA_BUDGET, 400 * 1024**2)
        self.assertEqual(conversation_images.ADMISSION_BUDGET, 280 * 1024**2)
        queue = self.queue()
        stored = b'\x89PNG\r\n\x1a\n' + bytes(6 * 1024**2)
        with closing(sqlite3.connect(self.home / 'conversation-images.sqlite3')) as db, db:
            db.execute('INSERT INTO image_jobs (id,owner,conversation,request,prompt,seed,created,started,state,settings,png) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                       (str(uuid4()), 'alice', self.conversation, str(uuid4()), 'Ancienne', 1,
                        time.time(), None, 'ready', '{}', stored))
        # 8 MiB encoded image fits the reading budget, so only the admission
        # limit can refuse the new ~1.4 MiB render.
        with patch('conversation_images.MEDIA_BUDGET', 100 * 1024**2), \
                patch('conversation_images.ADMISSION_BUDGET', 10 * 1024**2):
            result = queue.access('alice', self.request(
                'create', prompt='Cabane', request=str(uuid4())))
            self.assertEqual(result['jobs'][0]['state'], 'queued')
        with closing(sqlite3.connect(self.home / 'conversation-images.sqlite3')) as db, db:
            db.execute("DELETE FROM image_jobs WHERE state='queued'")
        with patch('conversation_images.MEDIA_BUDGET', 100 * 1024**2), \
                patch('conversation_images.ADMISSION_BUDGET', 9 * 1024**2):
            with self.assertRaises(MediaBudget):
                queue.access('alice', self.request(
                    'create', prompt='Clairière', request=str(uuid4())))

    def test_migration_is_serialized_and_rolls_back_on_error(self):
        with closing(sqlite3.connect(self.home / 'conversation-images.sqlite3')) as db, db:
            db.executescript(OLD_SCHEMA)
        statements = []

        class Proxy:
            def __init__(self, db, fail=None):
                self.db, self.fail = db, fail

            @property
            def in_transaction(self):
                return self.db.in_transaction

            def executescript(self, sql):
                return self.db.executescript(sql)

            def execute(self, sql, *args):
                statements.append(sql.split()[0] if sql.split()[0] != 'PRAGMA' else 'PRAGMA')
                if self.fail is not None and self.fail in sql:
                    raise sqlite3.OperationalError('échec simulé')
                return self.db.execute(sql, *args)

        from conversation_images import migrate_schema
        with closing(sqlite3.connect(self.home / 'conversation-images.sqlite3')) as db:
            migrate_schema(Proxy(db))
            self.assertFalse(db.in_transaction)
            self.assertEqual(statements[0], 'BEGIN')
            self.assertLess(statements.index('BEGIN'), statements.index('PRAGMA'))
            self.assertLess(statements.index('PRAGMA'), statements.index('ALTER'))
            self.assertEqual(statements[-1], 'COMMIT')
            # A second process sees the committed column and does not alter again.
            statements.clear()
            migrate_schema(Proxy(db))
            self.assertNotIn('ALTER', statements)
        with closing(sqlite3.connect(self.home / 'conversation-images.sqlite3')) as db:
            db.execute('DROP TABLE image_jobs')
            db.executescript(OLD_SCHEMA)
        with closing(sqlite3.connect(self.home / 'conversation-images.sqlite3')) as db:
            with self.assertRaises(sqlite3.OperationalError):
                migrate_schema(Proxy(db, fail='ALTER'))
            self.assertFalse(db.in_transaction)
            columns = {row[1] for row in db.execute('PRAGMA table_info(image_jobs)')}
        self.assertNotIn('settings', columns)

    def test_catalog_is_intersected_and_stays_idempotent_offline(self):
        queue = self.queue()
        queue._options = lambda node, field: (
            ['euler', 'dpmpp_2m', 'moteur_seulement'] if field == 'sampler_name'
            else ['simple', 'karras', 'moteur_seulement'])
        parameters = queue.access('alice', self.request('list'))['parameters']
        self.assertEqual(parameters['samplers'], ['euler', 'dpmpp_2m'])
        self.assertEqual(parameters['schedulers'], ['simple', 'karras'])
        request, settings = str(uuid4()), {'sampler_name': 'dpmpp_2m', 'steps': 30}
        queue.access('alice', self.request('create', prompt='Cabane', request=request,
                                           settings=settings))
        with self.assertRaises(ValueError):
            queue.access('alice', self.request('create', prompt='Clairière',
                                               request=str(uuid4()),
                                               settings={'sampler_name': 'moteur_seulement'}))
        # Same request after the engine stops must stay idempotent, not fail.
        queue._catalog, queue._catalog_live = None, False

        def unavailable(*_args, **_kwargs):
            raise OSError('moteur arrêté')

        queue._options = unavailable
        result = queue.access('alice', self.request('create', prompt='Cabane',
                                                    request=request, settings=settings))
        self.assertEqual(len(result['jobs']), 1)
        self.assertIn('euler', result['parameters']['samplers'])

    def test_archived_rows_reject_nul_prompt_and_mismatched_seed(self):
        png = (b'\x89PNG\r\n\x1a\n' + struct.pack('>I', 13) + b'IHDR'
               + struct.pack('>II', 512, 512) + b'\x08\x02\x00\x00\x00' + bytes(4))
        identity, request = str(uuid4()), str(uuid4())
        row = [identity, 'alice', self.conversation, request, 'Image', 7, time.time(),
               None, 'ready', '{"seed": 7}', base64.b64encode(png).decode('ascii')]
        values = _validate_row('images', row, {'alice'})
        self.assertEqual(values[5], 7)
        for broken in ([*row[:4], 'Ima\0ge', *row[5:]],
                       [*row[:9], '{"seed": 8}', row[10]],
                       [*row[:5], 10**1000, *row[6:]],
                       [*row[:6], 10**1000, None, 'ready', '{}', row[10]]):
            with self.subTest(row=broken):
                with self.assertRaises(ValueError):
                    _validate_row('images', broken, {'alice'})


if __name__ == '__main__':
    unittest.main()
