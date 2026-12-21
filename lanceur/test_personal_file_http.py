"""HTTP surface of Mes fichiers: bearer API, private session and CSRF."""

import json
import os
import shutil
import socket
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit

import personal_file_http
from personal_files import PersonalFiles

ROOT = Path(os.environ.get('KIARA_PERSONAL_TEST_TMP', r'D:\temp'))
ORIGIN = 'https://kiara.example.test'
COOKIE = '__Host-kiara-agent'


class Scanner:
    def __init__(self):
        self.verdict = 'clean'

    def scan(self, path):
        return self.verdict


def no_acl(path):
    return None


class Store:
    def __init__(self, home):
        self.home = home
        self.lock = threading.RLock()
        self.tokens = {'alice-token': 'alice', 'bob-token': 'bob'}
        self.active = {'alice', 'bob'}
        self.revoked = set()
        self.enabled = True
        self.scanner = Scanner()
        self.personal_files = PersonalFiles(home, self.valid_owner, scanner=self.scanner,
                                            acl=no_acl)

    def authenticate(self, token):
        return self.tokens.get(token)

    def valid_owner(self, owner):
        return self.enabled and owner in self.active and owner not in self.revoked


def responder(handler, code, data):
    raw = json.dumps(data, ensure_ascii=False).encode('utf-8')
    handler.send_response(code)
    handler.send_header('Content-Type', 'application/json; charset=utf-8')
    handler.send_header('Content-Length', str(len(raw)))
    handler.send_header('Cache-Control', 'no-store')
    handler.send_header('Connection', 'close')
    handler.end_headers()
    handler.wfile.write(raw)


def api_handler(store):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def authorized(self):
            key = self.headers.get('Authorization', '')
            owner = store.authenticate(key[7:]) if key.startswith('Bearer ') else None
            if self.headers.get('Origin'):
                responder(self, 403, {'error': {'code': 'origin', 'message': 'Client API attendu.'}})
                return False
            if not owner:
                responder(self, 401, {'error': {'code': 'access_denied', 'message': 'Accès refusé.'}})
                return False
            self.identity = owner
            return True

        def access_valid(self):
            return store.valid_owner(self.identity)

        def respond(self, code, data):
            responder(self, code, data)

        def dispatch(self):
            self.close_connection = True
            return personal_file_http.handle(self, store, self.path)

        do_GET = do_POST = do_PUT = dispatch

    return Handler


def browser_handler(store, tokens):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def session(self):
            try:
                cookies = SimpleCookie()
                cookies.load(self.headers.get('Cookie', ''))
                return cookies[COOKIE].value
            except Exception:
                return ''

        def respond(self, code, data):
            responder(self, code, data)

        def dispatch(self):
            self.close_connection = True
            origins = self.headers.get_all('Origin')
            if ((origins and origins != [ORIGIN])
                    or (self.command not in ('GET', 'HEAD') and origins != [ORIGIN])):
                return self.respond(403, {'error': {'code': 'csrf', 'message': 'Origine refusée.'}})
            token = self.session()
            identity = tokens.get(token)
            active = lambda: bool(identity and tokens.get(token) == identity
                                  and store.valid_owner(identity))
            if not active():
                return self.respond(401, {'error': {'code': 'access_denied', 'message': 'Reconnectez-vous.'}})
            parsed = urlsplit(self.path)
            if not personal_file_http.matches(parsed.path):
                return self.respond(404, {'error': {'code': 'not_found'}})
            return personal_file_http.browser(self, store, parsed.path, identity, active,
                                              parsed.query)

        do_GET = do_POST = do_PUT = dispatch

    return Handler


class PersonalFileHttpTests(unittest.TestCase):
    def setUp(self):
        ROOT.mkdir(parents=True, exist_ok=True)
        self.temp = Path(tempfile.mkdtemp(prefix='kiara-personal-http-', dir=str(ROOT)))
        self.addCleanup(shutil.rmtree, self.temp, True)
        self.store = Store(self.temp)
        self.api = ThreadingHTTPServer(('127.0.0.1', 0), api_handler(self.store))
        self.api.daemon_threads = True
        self.api_port = self.api.server_address[1]
        threading.Thread(target=self.api.serve_forever, daemon=True).start()
        self.addCleanup(self.api.server_close)
        self.addCleanup(self.api.shutdown)
        self.tokens = {'A' * 43: 'alice', 'B' * 43: 'bob'}
        self.web = ThreadingHTTPServer(('127.0.0.1', 0), browser_handler(self.store, self.tokens))
        self.web.daemon_threads = True
        self.web_port = self.web.server_address[1]
        threading.Thread(target=self.web.serve_forever, daemon=True).start()
        self.addCleanup(self.web.server_close)
        self.addCleanup(self.web.shutdown)

    # ------------------------------------------------------------------ helpers
    def call(self, method, path, data=None, headers=None, port=None):
        connection = HTTPConnection('127.0.0.1', port or self.api_port, timeout=15)
        try:
            connection.request(method, path, body=data, headers=headers or {})
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def api_call(self, method, path, data=None, owner='alice'):
        token = {'alice': 'alice-token', 'bob': 'bob-token'}[owner]
        headers = {'Authorization': 'Bearer ' + token}
        if data is not None:
            headers['Content-Type'] = 'application/octet-stream'
        return self.call(method, path, data, headers)

    def upload(self, name, data=b'abc', owner='alice', query=''):
        return self.api_call('PUT', '/v1/personal-files/content?name=' + name + query,
                             data, owner)

    def web_call(self, method, path, data=None, token='A' * 43, origin=ORIGIN):
        headers = {'Cookie': f'{COOKIE}={token}'}
        if origin is not None:
            headers['Origin'] = origin
        if data is not None:
            headers['Content-Type'] = 'application/octet-stream'
        return self.call(method, path, data, headers, port=self.web_port)

    # -------------------------------------------------------------------- tests
    def test_bearer_round_trip_and_passive_download(self):
        status, _, raw = self.upload('note.inconnue', b'\x00contenu binaire')
        self.assertEqual(status, 201)
        item = json.loads(raw)['item']
        status, _, raw = self.api_call('GET', '/v1/personal-files')
        self.assertEqual(status, 200)
        self.assertEqual([row['name'] for row in json.loads(raw)['items']], ['note.inconnue'])
        status, headers, raw = self.api_call('GET', '/v1/personal-files/content/' + item['id'])
        self.assertEqual(status, 200)
        self.assertEqual(raw, b'\x00contenu binaire')
        self.assertEqual(headers['Content-Type'], 'application/octet-stream')
        self.assertIn('attachment', headers['Content-Disposition'])
        self.assertIn("filename*=UTF-8''", headers['Content-Disposition'])
        self.assertEqual(headers['X-Content-Type-Options'], 'nosniff')
        self.assertNotIn('text/html', headers['Content-Type'])

    def test_owner_isolation_and_revocation(self):
        item = json.loads(self.upload('prive.txt')[2])['item']
        status, _, raw = self.api_call('GET', '/v1/personal-files', owner='bob')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)['items'], [])
        status, _, _ = self.api_call('GET', '/v1/personal-files/content/' + item['id'], owner='bob')
        self.assertEqual(status, 404)
        self.store.revoked.add('alice')
        status, _, raw = self.api_call('GET', '/v1/personal-files')
        self.assertEqual(status, 403)
        self.assertEqual(json.loads(raw)['error']['code'], 'access_denied')
        status, _, _ = self.api_call('GET', '/v1/personal-files/content/' + item['id'])
        self.assertEqual(status, 403)

    def test_scanner_failures_conflicts_and_quota(self):
        self.store.scanner.verdict = 'indeterminate'
        status, _, raw = self.upload('inconnu.bin')
        self.assertEqual(status, 503)
        self.assertEqual(json.loads(raw)['error']['code'], 'scan_unavailable')
        self.store.scanner.verdict = 'infected'
        status, _, raw = self.upload('virus.txt')
        self.assertEqual(status, 422)
        self.assertEqual(json.loads(raw)['error']['code'], 'scan_blocked')
        self.store.scanner.verdict = 'clean'
        status, _, raw = self.upload('test.txt', b'v1')
        self.assertEqual(status, 201)
        first = json.loads(raw)['item']
        status, _, raw = self.upload('test.txt', b'v2')
        self.assertEqual(status, 409)
        self.assertEqual(json.loads(raw)['error']['code'], 'name_conflict')
        status, _, raw = self.upload('test.txt', b'v2', query='&replace=1&expected=' + 'f' * 32)
        self.assertEqual(status, 409)
        self.assertEqual(json.loads(raw)['error']['code'], 'version_conflict')
        status, _, raw = self.upload('test.txt', b'v2', query='&replace=1&expected=' + first['version'])
        self.assertEqual(status, 200)
        self.assertNotEqual(json.loads(raw)['item']['version'], first['version'])
        self.store.personal_files.quota_bytes = 10
        status, _, raw = self.upload('quota.bin', b'x' * 40)
        self.assertEqual(status, 413)
        self.assertEqual(json.loads(raw)['error']['code'], 'quota_exceeded')

    def test_integrity_incomplete_and_oversized(self):
        item = json.loads(self.upload('fiable.txt', b'contenu fiable')[2])['item']
        with self.store.personal_files._db('alice') as db:
            row = db.execute('SELECT file_id, blob FROM versions WHERE file_id=?', (item['id'],)).fetchone()
        blob = (self.temp / 'donnees-clients' / 'alice' / 'fichiers-personnels'
                / 'blobs' / row['file_id'] / row['blob'])
        blob.write_bytes(b'contenu faux!!')
        status, _, raw = self.api_call('GET', '/v1/personal-files/content/' + item['id'])
        self.assertEqual(status, 500)
        self.assertEqual(json.loads(raw)['error']['code'], 'integrity_error')

        sock = socket.create_connection(('127.0.0.1', self.api_port), timeout=15)
        try:
            sock.sendall(('PUT /v1/personal-files/content?name=court.bin HTTP/1.1\r\n'
                          'Host: localhost\r\nAuthorization: Bearer alice-token\r\n'
                          'Content-Length: 10\r\n\r\nabc').encode('ascii'))
            sock.shutdown(socket.SHUT_WR)
            answer = b''
            while block := sock.recv(65536):
                answer += block
        finally:
            sock.close()
        self.assertTrue(answer.startswith(b'HTTP/1.0 400') or answer.startswith(b'HTTP/1.1 400'))
        self.assertIn(b'incomplete_transfer', answer)

        self.store.personal_files.max_file_bytes = 4
        status, _, raw = self.upload('gros.bin', b'12345')
        self.assertEqual(status, 413)
        self.assertEqual(json.loads(raw)['error']['code'], 'file_too_large')

    def test_large_declared_size_is_quota_bounded_without_reading(self):
        self.assertIsNone(self.store.personal_files.max_file_bytes)
        self.store.personal_files.quota_bytes = 10
        length = 64 * 1024 ** 2 + 1
        with patch('personal_files.shutil.disk_usage') as usage:
            usage.return_value = SimpleNamespace(free=10 * 1024 ** 3)
            with socket.create_connection(('127.0.0.1', self.api_port), timeout=15) as sock:
                sock.sendall(('PUT /v1/personal-files/content?name=volumineux.bin HTTP/1.1\r\n'
                              'Host: localhost\r\nAuthorization: Bearer alice-token\r\n'
                              f'Content-Length: {length}\r\n\r\n').encode('ascii'))
                answer = b''
                while block := sock.recv(65536):
                    answer += block
        self.assertTrue(answer.startswith(b'HTTP/1.0 413') or answer.startswith(b'HTTP/1.1 413'))
        self.assertIn(b'quota_exceeded', answer)

    def test_private_session_csrf_origin_and_identity(self):
        status, _, raw = self.web_call('PUT', '/v1/personal-files/content?name=web.txt',
                                       b'contenu web', origin=None)
        self.assertEqual(status, 403)
        self.assertEqual(json.loads(raw)['error']['code'], 'csrf')
        status, _, _ = self.web_call('PUT', '/v1/personal-files/content?name=web.txt',
                                     b'contenu web', origin='https://evil.example.test')
        self.assertEqual(status, 403)
        status, _, raw = self.web_call('PUT', '/v1/personal-files/content?name=web.txt', b'contenu web')
        self.assertEqual(status, 201)
        item = json.loads(raw)['item']
        status, _, raw = self.web_call('GET', '/v1/personal-files')
        self.assertEqual(status, 200)
        self.assertEqual([row['name'] for row in json.loads(raw)['items']], ['web.txt'])
        status, _, raw = self.web_call('GET', '/v1/personal-files/content/' + item['id'])
        self.assertEqual(status, 200)
        self.assertEqual(raw, b'contenu web')
        status, _, raw = self.web_call('GET', '/v1/personal-files', token='B' * 43)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)['items'], [])
        status, _, raw = self.web_call('PUT', '/v1/personal-files/content?name=web.txt&owner=bob',
                                       b'x')
        self.assertEqual(status, 400)
        self.tokens.pop('A' * 43)
        status, _, _ = self.web_call('GET', '/v1/personal-files')
        self.assertEqual(status, 401)


if __name__ == '__main__':
    unittest.main()
