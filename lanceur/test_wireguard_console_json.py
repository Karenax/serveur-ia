"""Loopback HTTP contract for the console session used by WireGuard tooling."""
from contextlib import closing
from http.client import HTTPConnection
from http.cookies import SimpleCookie
from pathlib import Path
import runpy
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import app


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
        (home / 'web/index.html').write_bytes(b'<h1>Console Kiara</h1>')
        self.enterContext(patch.object(app, 'HOME', home))
        self.wireguard = FixtureWireGuard()
        control = SimpleNamespace(remote=SimpleNamespace(maintenance=False), lock=threading.RLock(),
                                  wireguard=self.wireguard, gateway=object(),
                                  remote_backend=lambda: (0, 'modele-fictif', ''),
                                  remote_state=lambda: {'enabled': False})
        self.server = self.enterContext(app.serve(0, controller=control))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop_server)
        self.port = self.server.server_address[1]
        self.origin = f'http://127.0.0.1:{self.port}'

    def stop_server(self):
        self.server.shutdown()
        self.thread.join(3)

    def request(self, method, path, headers=None, body=None):
        with closing(HTTPConnection('127.0.0.1', self.port, timeout=3)) as connection:
            connection.request(method, path, headers=headers or {}, body=body)
            with connection.getresponse() as response:
                return response.status, dict(response.getheaders()), response.read()

    def test_session_cookie_is_private_and_uncached(self):
        status, headers, raw = self.request('GET', '/')
        self.assertEqual(status, 200)
        session = SimpleCookie(headers['Set-Cookie'])['kiara_launcher']
        self.assertTrue(session['httponly'])
        self.assertEqual(session['samesite'], 'Strict')
        self.assertEqual(session['path'], '/api/')
        self.assertGreaterEqual(len(session.value), 32)
        self.assertNotIn(session.value.encode(), raw)
        self.assertNotIn(b'launcher-token', raw)
        self.assertEqual(headers['Cache-Control'], 'no-store')
        self.assertEqual(headers['X-Content-Type-Options'], 'nosniff')
        self.assertNotIn('Access-Control-Allow-Origin', headers)
        cookie = headers['Set-Cookie'].split(';', 1)[0]
        self.assertEqual(self.request('GET', '/api/remote/launcher-token', {'Cookie': cookie})[0], 404)
        self.assertEqual(self.request('GET', '/api/remote', {'Cookie': cookie})[0], 200)

    def test_session_refuses_foreign_host_and_origin(self):
        _, page_headers, _ = self.request('GET', '/')
        cookie = page_headers['Set-Cookie'].split(';', 1)[0]
        for headers in ({'Host': f'outside.example.invalid:{self.port}'},
                        {'Origin': 'http://outside.example.invalid'},
                        {'Origin': 'http://127.0.0.1:1'}, {'Origin': 'null'}):
            with self.subTest(headers=headers):
                status, response_headers, raw = self.request('GET', '/api/remote', {**headers, 'Cookie': cookie})
                self.assertEqual(status, 403)
                self.assertEqual(response_headers['Cache-Control'], 'no-store')
                self.assertNotIn(cookie.encode(), raw)

    def test_mutation_requires_json_and_the_local_session(self):
        _, page_headers, _ = self.request('GET', '/')
        cookie = page_headers['Set-Cookie'].split(';', 1)[0]
        json_header = {'Content-Type': 'application/json', 'Origin': self.origin}
        authorized = {**json_header, 'Cookie': cookie}
        for headers in (json_header, {**json_header, 'Cookie': 'kiara_launcher=incorrect'},
                        {'Content-Type': 'application/json', 'Cookie': cookie},
                        {**authorized, 'Host': f'outside.example.invalid:{self.port}'},
                        {**authorized, 'Origin': 'http://outside.example.invalid'}):
            with self.subTest(header_names=tuple(headers)):
                self.assertEqual(self.request('POST', ACTIVATE, headers, b'{}')[0], 403)
        self.assertEqual(self.request('POST', ACTIVATE, {'Cookie': cookie, 'Origin': self.origin}, b'{}')[0], 415)
        self.assertEqual(self.wireguard.calls, [])
        self.assertEqual(self.request('POST', ACTIVATE, authorized, b'{}')[0], 200)
        self.assertEqual(self.wireguard.calls, [('activate', True)])

    def test_script_http_helper_uses_json_with_the_existing_wireguard_commands(self):
        script = Path(__file__).with_name('Appliquer-WireGuard.py')
        with patch('subprocess.run', side_effect=AssertionError('Aucun lanceur réel')):
            client = runpy.run_path(str(script), run_name='_fixture_wireguard_client')['console_json']
            self.assertEqual(client(ACTIVATE, {}, port=self.port), {'message': 'Activation fictive'})
            created = client('/api/remote/create-client', {'name': 'Client fictif'}, port=self.port)
            self.assertEqual(created, {'id': '1234567890abcdef'})
        self.assertEqual(self.wireguard.calls, [('activate', True), ('desktop', 'Client fictif', 'modele-fictif')])


if __name__ == '__main__':
    unittest.main(verbosity=2)
