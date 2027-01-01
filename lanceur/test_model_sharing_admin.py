"""Sharing is file-based: no Hermes admin route remains in the local console."""
import json
import os
from pathlib import Path
import re
import socket
import tempfile
import threading
from types import SimpleNamespace
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

from app import serve
from openrouter_gateway import MODEL_ID, OpenRouterModels


class ModelSharingAdminTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='fred-model-sharing-')
        self.addCleanup(self.temporary.cleanup)
        self.home = Path(self.temporary.name)
        self.policy = self.home / 'openrouter-models.json'
        self.owner = 'a' * 16
        self.store = SimpleNamespace(home=str(self.home),
                                     valid_owner=lambda owner: owner == self.owner)
        self.controller = SimpleNamespace(lock=threading.RLock(),
                                          remote=SimpleNamespace(maintenance=False),
                                          model_profiles=SimpleNamespace(busy=False))
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
        self.server = serve(port, self.controller)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f'http://127.0.0.1:{port}'
        with urllib.request.urlopen(self.url, timeout=5) as response:
            self.token = re.search(r'name="launcher-token" content="([^"]+)"', response.read().decode())[1]

    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(3)
        patch.stopall()

    def call(self, path, body=None, token=True, origin=None):
        headers = {'X-Launcher-Token': self.token} if token else {}
        if origin: headers['Origin'] = origin
        if body is not None: headers['Content-Type'] = 'application/json'
        request = urllib.request.Request(
            self.url + path, json.dumps(body).encode() if body is not None else None, headers)
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as response:
            try: return response.code, json.load(response)
            finally: response.close()

    def share(self, exposed=(MODEL_ID,)):
        self.policy.write_text(json.dumps({'shared_accounts': [self.owner],
                                           'exposed_models': list(exposed)}), encoding='utf-8')

    def test_hermes_admin_routes_are_removed_and_change_nothing(self):
        self.share()
        before = self.policy.read_bytes()
        self.assertEqual(403, self.call('/api/hermes/models', token=False)[0])
        self.assertEqual(404, self.call('/api/hermes/models')[0])
        self.assertEqual(404, self.call('/api/hermes/models?refresh=1')[0])
        for body in ({'share_all': True}, {'exposed_models': [MODEL_ID]}, {'api_key': 'not-permitted'}):
            with self.subTest(body=body):
                self.assertEqual(404, self.call('/api/hermes/models/configure', body)[0])
        self.assertEqual(403, self.call('/api/hermes/models/configure', {'share_all': True},
                                        origin='https://foreign.example')[0])
        self.assertEqual(before, self.policy.read_bytes())
        self.assertEqual([], sorted(path.name for path in self.home.iterdir() if 'hermes' in path.name))

    def test_openrouter_sharing_is_decided_only_by_its_policy_file(self):
        self.share()
        with patch.dict(os.environ, {'OPENROUTER_API_KEY': 'fixture-only'}), \
                patch('openrouter_gateway.http.client.HTTPSConnection',
                      side_effect=AssertionError('no external network call')):
            self.assertEqual([MODEL_ID], [row['id'] for row in OpenRouterModels(self.store).catalog(self.owner)])
            self.assertEqual(404, self.call('/api/hermes/models/configure', {'share_all': True})[0])
            self.assertEqual([MODEL_ID], [row['id'] for row in OpenRouterModels(self.store).catalog(self.owner)])
            self.share(())
            self.assertEqual([], OpenRouterModels(self.store).catalog(self.owner))

    def test_local_model_selection_does_not_touch_the_sharing_policy(self):
        selected = []
        self.controller.model_profiles = SimpleNamespace(
            busy=False, select=lambda value: selected.append(value) or {'id': value, 'message': 'Modèle local actif.'})
        code, result = self.call('/api/model-profile', {'id': 'local-profile'})
        self.assertEqual(200, code); self.assertEqual('local-profile', result['id'])
        self.assertEqual(['local-profile'], selected)
        self.assertFalse(self.policy.exists())
        with patch.dict(os.environ, {'OPENROUTER_API_KEY': 'fixture-only'}):
            self.assertEqual([], OpenRouterModels(self.store).catalog(self.owner))


if __name__ == '__main__': unittest.main()
