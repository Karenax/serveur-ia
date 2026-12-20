"""Image queue recovery and ownership without a GPU dependency."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from conversation_images import DIFFUSION_MODEL, TEXT_ENCODER, VAE, ConversationImages, ImageMissing, image_request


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

    def engine(self, path, *, payload=None, binary=False):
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
            self.assertEqual(workflow['5']['inputs']['latent_image'], ['2', 2])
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
        self.assertEqual(recovered.access('bob', self.request('list')), {'jobs': []})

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
            ('Peux-tu créer une illustration d’un château ?', 'un château ?'),
            ('Pourrais-tu me générer une image de forêt ?', 'forêt ?'),
            ('J’aimerais une image de forêt', 'forêt'),
            ('Fais-moi une photo : un cheval', 'un cheval'),
            ('Generate an image of a forest', 'a forest'),
            ('Comment générer une image de cheval ?', None),
            ('Ne génère pas une image de cheval.', None),
            ('« Génère une image de cheval »', None),
            ('Génère une image de cheval\n--- Fichier joint : secret.txt ---', None),
        ):
            with self.subTest(text=text):
                self.assertEqual(image_request([{'role': 'user', 'content': text}]), expected)


if __name__ == '__main__':
    unittest.main()
