"""Loopback HTTP contract for the console token used by WireGuard tooling."""
from contextlib import closing
from http.client import HTTPConnection
import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import app
import wireguard_access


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


class PilotBridgeTests(unittest.TestCase):
    def test_only_local_pilot_uses_its_own_loopback_bridge(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        pilot = root / '.kiara-dev' / 'lanceur'
        binary = pilot / 'bin' / 'wireguard-bridge.exe'
        binary.parent.mkdir(parents=True)
        binary.touch()
        for home, host, port, local in (
            (pilot, '127.0.0.1', 18766, True),
            (root, '127.0.0.1', 18766, False),
            (pilot, '127.0.0.1', 8766, False),
            (pilot, 'example.test', 18766, False),
        ):
            access = Mock(home=home, gateway_port=port, engine=None)
            access.lock = threading.RLock()
            access.store.maintenance = False
            access.settings.return_value = {'public_host':host, 'listen_port':51829}
            access.vault.return_value = {'private_key':'fixture'}
            access.peers.return_value = []
            with self.subTest(home=home, host=host, port=port), patch.object(wireguard_access, 'ROOT', root), patch.object(wireguard_access, 'Engine') as engine:
                wireguard_access.WireGuardAccess.activate(access)
                self.assertEqual(engine.call_args.args[0].get('loopback_only', False), local)
                self.assertEqual(engine.call_args.kwargs, {'executable':binary} if local else {})


class WireGuardConsoleTests(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory(prefix='wireguard-json-')))
        web = home / 'web'
        web.mkdir()
        (web / 'index.html').write_bytes(b'<meta name="launcher-token" content="__TOKEN__">')
        self.wireguard = FixtureWireGuard()
        control = SimpleNamespace(development=False, remote=SimpleNamespace(maintenance=False),
                                  lock=threading.RLock(), model_profiles=SimpleNamespace(busy=False),
                                  wireguard=self.wireguard, gateway=object(),
                                  operations=SimpleNamespace(status=lambda: {'state': 'idle'}),
                                  remote_backend=lambda: (0, 'modele-fictif', ''))
        self.server = self.enterContext(app.serve(0, controller=control, web_directory=web))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop_server)
        self.port = self.server.server_address[1]

    def stop_server(self):
        self.server.shutdown()
        self.thread.join(3)
        self.server.server_close()

    def request(self, method, path, body=None, headers=None):
        with closing(HTTPConnection('127.0.0.1', self.port, timeout=5)) as connection:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            return response.status, response.headers, response.read()

    def test_token_is_served_as_json_to_loopback_only(self):
        status, headers, raw = self.request('GET', TOKEN_ROUTE, headers={'Origin': f'http://127.0.0.1:{self.port}'})
        self.assertEqual(status, 200)
        token = json.loads(raw)['launcher_token']
        self.assertRegex(token, r'^[A-Za-z0-9_-]{43}$')
        status, _, _ = self.request('GET', TOKEN_ROUTE, headers={'Origin': 'https://foreign.example'})
        self.assertEqual(status, 403)

    def test_activate_uses_the_json_token(self):
        token = json.loads(self.request('GET', TOKEN_ROUTE)[2])['launcher_token']
        headers = {'Content-Type': 'application/json', 'Origin': f'http://127.0.0.1:{self.port}',
                   'X-Launcher-Token': token}
        status, _, raw = self.request('POST', ACTIVATE, b'{}', headers)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)['message'], 'Activation fictive')
        self.assertEqual(self.wireguard.calls, [('activate', True)])

    def test_api_requires_a_console_credential(self):
        status, _, _ = self.request('GET', '/api/operations')
        self.assertEqual(status, 403)
        token = json.loads(self.request('GET', TOKEN_ROUTE)[2])['launcher_token']
        status, _, _ = self.request('GET', '/api/operations', headers={'X-Launcher-Token': token})
        self.assertEqual(status, 200)


if __name__ == '__main__':
    unittest.main()
