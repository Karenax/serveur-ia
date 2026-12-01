"""Loopback HTTP contract for the console token used by WireGuard tooling."""
from contextlib import closing
from http.client import HTTPConnection
import json
from pathlib import Path
import runpy
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import app


TOKEN_ROUTE = '/api/remote/launcher-token'
ACTIVATE = '/api/remote/activate'


class FixtureWireGuard:
    def __init__(self):
        self.calls = []

    def activate(self, gateway):
        self.calls.append(('activate', gateway))
        return {'message': 'Activation fictive'}

    def create_desktop(self, name, model):
        self.calls.append(('desktop', name, model))
        return {'id': '1234567890abcdef'}


class WireGuardConsoleTests(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory(prefix='wireguard-json-')))
        (home / 'web').mkdir()
        (home / 'web/index.html').write_bytes(b'<meta name="launcher-token" content="__TOKEN__">')
        self.enterContext(patch.object(app, 'HOME', home))
        self.wireguard = FixtureWireGuard()
        control = SimpleNamespace(remote=SimpleNamespace(maintenance=False), lock=threading.RLock(),
                                  wireguard=self.wireguard, gateway=object(),
                                  remote_backend=lambda: (0, 'modele-fictif', ''))
        self.server = self.enterContext(app.serve(0, controller=control))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop_server)
        self.port = self.server.server_address[1]

    def stop_server(self):
        self.server.shutdown()
        self.thread.join(3)

    def request(self, method, path, headers=None, body=None):
        with closing(HTTPConnection('127.0.0.1', self.port, timeout=3)) as connection:
            connection.request(method, path, headers=headers or {}, body=body)
            with connection.getresponse() as response:
                return response.status, dict(response.getheaders()), response.read()

    def test_json_is_private_uncached_and_matches_the_browser_token(self):
        status, headers, raw = self.request('GET', TOKEN_ROUTE)
        self.assertEqual(status, 200)
        self.assertEqual(headers['Cache-Control'], 'no-store')
        self.assertEqual(headers['Content-Type'], 'application/json; charset=utf-8')
        self.assertEqual(headers['X-Content-Type-Options'], 'nosniff')
        self.assertNotIn('Access-Control-Allow-Origin', headers)
        self.assertEqual(set(json.loads(raw)), {'launcher_token'})
        token = json.loads(raw)['launcher_token']
        self.assertGreaterEqual(len(token), 32)
        status, _, page = self.request('GET', '/')
        self.assertEqual(status, 200)
        self.assertIn(f'content="{token}"'.encode(), page)
        self.assertEqual(self.request('GET', TOKEN_ROUTE, {
            'Host': f'localhost:{self.port}', 'Origin': f'http://localhost:{self.port}'})[0], 200)

    def test_token_route_refuses_foreign_host_and_origin(self):
        for headers in ({'Host': f'outside.example.invalid:{self.port}'},
                        {'Origin': 'http://outside.example.invalid'},
                        {'Origin': 'http://127.0.0.1:1'}, {'Origin': 'null'}):
            with self.subTest(headers=headers):
                status, response_headers, raw = self.request('GET', TOKEN_ROUTE, headers)
                self.assertEqual(status, 403)
                self.assertEqual(response_headers['Cache-Control'], 'no-store')
                self.assertNotIn('launcher_token', json.loads(raw))

    def test_mutation_requires_json_and_the_local_token(self):
        token = json.loads(self.request('GET', TOKEN_ROUTE)[2])['launcher_token']
        json_header = {'Content-Type': 'application/json'}
        authorized = {**json_header, 'X-Launcher-Token': token}
        for headers in (json_header, {**json_header, 'X-Launcher-Token': 'incorrect'},
                        {**authorized, 'Host': f'outside.example.invalid:{self.port}'},
                        {**authorized, 'Origin': 'http://outside.example.invalid'}):
            with self.subTest(header_names=tuple(headers)):
                self.assertEqual(self.request('POST', ACTIVATE, headers, b'{}')[0], 403)
        self.assertEqual(self.request('POST', ACTIVATE, {'X-Launcher-Token': token}, b'{}')[0], 415)
        self.assertEqual(self.wireguard.calls, [])
        self.assertEqual(self.request('POST', ACTIVATE, authorized, b'{}')[0], 200)
        self.assertEqual(self.wireguard.calls, [('activate', True)])

    def test_script_http_helper_uses_json_with_the_existing_wireguard_commands(self):
        script = Path(__file__).with_name('Appliquer-WireGuard.py')
        with patch('subprocess.run', side_effect=AssertionError('Aucun lanceur réel')):
            client = runpy.run_path(str(script), run_name='_fixture_wireguard_client')['console_json']
            token = client(TOKEN_ROUTE, port=self.port)['launcher_token']
            self.assertEqual(client(ACTIVATE, {}, token, port=self.port), {'message': 'Activation fictive'})
            created = client('/api/remote/create-client', {'name': 'Client fictif'}, token, port=self.port)
            self.assertEqual(created, {'id': '1234567890abcdef'})
        self.assertEqual(self.wireguard.calls, [('activate', True), ('desktop', 'Client fictif', 'modele-fictif')])


if __name__ == '__main__':
    unittest.main(verbosity=2)
