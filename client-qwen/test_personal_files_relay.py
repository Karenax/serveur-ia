"""The Windows relay forwards Mes fichiers with the existing local authorization."""

import base64
import http.client
import io
import json
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import client

from personal_files_proxy import (PERSONAL_FILES_COMMAND_MAX_BODY, PERSONAL_FILES_MAX_BODY,
                                  personal_files_body_limit, personal_files_target,
                                  safe_content_disposition)


class PersonalFilesRelayTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.calls = []
        calls = self.calls

        class Opener:
            def open(self, request, timeout):
                body = b''.join(request.data) if request.data is not None and not isinstance(request.data, bytes) else request.data
                calls.append({'method': request.get_method(), 'url': request.full_url,
                              'body': body, 'range': request.get_header('Range'),
                              'content_type': request.get_header('Content-type')})
                if request.full_url.endswith('/hostile/content'):
                    result = io.BytesIO(b'x')
                    result.headers = http.client.HTTPMessage()
                    result.headers['Content-Type'] = 'application/octet-stream'
                    result.headers['Content-Length'] = '1'
                    result.headers['Content-Disposition'] = 'attachment; filename="../../evil.exe"'
                elif request.full_url.endswith('/content'):
                    result = io.BytesIO(b'\x00\xffOriginal fictif')
                    result.headers = http.client.HTTPMessage()
                    result.headers['Content-Type'] = 'application/pdf'
                    result.headers['Content-Length'] = str(len(result.getvalue()))
                    result.headers['Content-Range'] = 'bytes 0-15/16'
                    result.headers['Accept-Ranges'] = 'bytes'
                    result.headers['Content-Disposition'] = "attachment; filename*=UTF-8''Rapport%20fictif.pdf"
                else:
                    payload = json.dumps({'folder': {'id': '', 'name': 'Mes fichiers'},
                                          'items': [], 'quota': {'used_bytes': 0}}).encode()
                    result = io.BytesIO(payload)
                    result.headers = http.client.HTTPMessage()
                    result.headers['Content-Type'] = 'application/json'
                    result.headers['Content-Length'] = str(len(payload))
                result.status = 200
                return result

        encoded = base64.b64encode(b'x' * 32).decode()
        profile = {'url': 'wireguard://10.77.0.1:8766', 'transport': 'wireguard',
                   'token': 'qwen_' + 'a' * 16 + '_' + 'b' * 43, 'protocol': 4,
                   'wireguard': {'private_key': encoded, 'server_public_key': encoded, 'preshared_key': encoded,
                                 'address': '10.77.0.2/32', 'endpoint': 'example.test:51820'}}
        self.remote = client.Remote(profile, Opener())
        with patch.object(client, 'settings_path', return_value=Path(self.folder.name) / 'settings.json'):
            self.server = client.serve_local(self.remote, 'local-key', 0, managed=sys.platform == 'win32')
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.server.server_address[1]
        self.auth = {'Authorization': 'Bearer local-key'}
        self.origin = f'http://127.0.0.1:{self.port}'

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(3)
        self.folder.cleanup()

    def call(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        result = (response.status, dict(response.getheaders()), response.read())
        connection.close()
        return result

    def test_listing_requires_the_local_access_and_keeps_the_query(self):
        self.assertEqual(self.call('GET', '/v1/personal-files')[0], 401)
        self.assertFalse(self.calls)
        status, headers, body = self.call('GET', '/v1/personal-files?folder=dossier-1', headers=self.auth)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['folder']['name'], 'Mes fichiers')
        self.assertEqual(headers['Cache-Control'], 'no-store')
        self.assertEqual(headers['X-Content-Type-Options'], 'nosniff')
        self.assertTrue(self.calls[-1]['url'].endswith('/v1/personal-files?folder=dossier-1'))

    def test_api_and_agent_alias_are_canonicalised(self):
        for path in ('/api/v1/personal-files/folders', '/agent/v1/personal-files/folders'):
            with self.subTest(path=path):
                status, _, _ = self.call('GET', path, headers=self.auth)
                self.assertEqual(status, 200)
                self.assertTrue(self.calls[-1]['url'].endswith('/v1/personal-files/folders'))

    def test_writes_need_the_local_origin_and_forward_the_method(self):
        payload = json.dumps({'name': 'Nouveau dossier', 'parent_id': None})
        headers = {**self.auth, 'Content-Type': 'application/json'}
        self.assertEqual(self.call('POST', '/v1/personal-files/folders', payload,
                                   {**headers, 'Origin': 'https://example.test'})[0], 403)
        self.assertFalse(self.calls)
        status, _, _ = self.call('POST', '/v1/personal-files/folders', payload, {**headers, 'Origin': self.origin})
        self.assertEqual(status, 200)
        self.assertEqual(self.calls[-1]['method'], 'POST')
        self.assertEqual(self.calls[-1]['body'], payload.encode())
        status, _, _ = self.call('PUT', '/v1/personal-files/content?name=devis.txt', b'Devis fictif',
                                 {**self.auth, 'Origin': self.origin, 'Content-Type': 'text/plain'})
        self.assertEqual(status, 200)
        self.assertEqual(self.calls[-1]['method'], 'PUT')
        self.assertEqual(self.calls[-1]['body'], b'Devis fictif')
        self.assertTrue(self.calls[-1]['url'].endswith('/v1/personal-files/content?name=devis.txt'))
        status, _, _ = self.call('PATCH', '/v1/personal-files/items/item-1', json.dumps({'name': 'Renommé'}),
                                 {**headers, 'Origin': self.origin})
        self.assertEqual(status, 200)
        self.assertEqual(self.calls[-1]['method'], 'PATCH')
        status, _, _ = self.call('DELETE', '/api/v1/personal-files/items/item-1',
                                 headers={**self.auth, 'Origin': self.origin})
        self.assertEqual(status, 200)
        self.assertEqual(self.calls[-1]['method'], 'DELETE')
        self.assertTrue(self.calls[-1]['url'].endswith('/v1/personal-files/items/item-1'))

    def test_download_streams_safe_headers_and_range(self):
        status, headers, body = self.call('GET', '/v1/personal-files/items/item-1/content',
                                          headers={**self.auth, 'Range': 'bytes=0-15'})
        self.assertEqual(status, 200)
        self.assertEqual(body, b'\x00\xffOriginal fictif')
        self.assertEqual(headers['Content-Type'], 'application/pdf')
        self.assertEqual(headers['Content-Disposition'], "attachment; filename*=UTF-8''Rapport%20fictif.pdf")
        self.assertEqual(headers['Content-Range'], 'bytes 0-15/16')
        self.assertEqual(headers['Content-Security-Policy'], "default-src 'none'; frame-ancestors 'none'")
        self.assertEqual(self.calls[-1]['range'], 'bytes=0-15')

    def test_hostile_download_name_is_dropped(self):
        status, headers, body = self.call('GET', '/v1/personal-files/items/hostile/content', headers=self.auth)
        self.assertEqual(status, 200)
        self.assertEqual(body, b'x')
        self.assertEqual(headers['Content-Disposition'], 'attachment')

    def test_encoded_dot_segments_are_refused_before_upstream(self):
        status, _, _ = self.call('GET', '/v1/personal-files/items/%2e%2e/secret', headers=self.auth)
        self.assertEqual(status, 403)
        self.assertFalse(self.calls)

    def test_oversized_declared_command_is_refused_before_reading(self):
        request = (f'POST /v1/personal-files/uploads HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\n'
                   f'Authorization: Bearer local-key\r\nOrigin: {self.origin}\r\n'
                   f'Content-Type: application/octet-stream\r\n'
                   f'Content-Length: {PERSONAL_FILES_COMMAND_MAX_BODY + 1}\r\n\r\n')
        with socket.create_connection(('127.0.0.1', self.port), timeout=5) as connection:
            connection.sendall(request.encode('ascii'))
            answer = connection.recv(4096)
        self.assertIn(b'413', answer.split(b'\r\n', 1)[0])
        self.assertFalse(self.calls)

    def test_deposit_limit_follows_the_private_space_quota(self):
        self.assertEqual(PERSONAL_FILES_MAX_BODY, 20 * 1024 ** 3)
        self.assertEqual(PERSONAL_FILES_COMMAND_MAX_BODY, 64 * 1024 ** 2)
        self.assertEqual(personal_files_body_limit('PUT', '/v1/personal-files/content'),
                         PERSONAL_FILES_MAX_BODY)
        self.assertGreater(personal_files_body_limit('PUT', '/v1/personal-files/content'),
                           64 * 1024 ** 2)
        for method, target in (('POST', '/v1/personal-files/command'),
                               ('PUT', '/v1/personal-files/items/1/content'),
                               ('GET', '/v1/personal-files')):
            self.assertEqual(personal_files_body_limit(method, target),
                             PERSONAL_FILES_COMMAND_MAX_BODY)

    def test_route_helpers_cover_the_three_prefixes_only(self):
        self.assertEqual(personal_files_target('/v1/personal-files'), '/v1/personal-files')
        self.assertEqual(personal_files_target('/api/v1/personal-files/items/1'), '/v1/personal-files/items/1')
        self.assertEqual(personal_files_target('/agent/v1/personal-files/uploads'), '/v1/personal-files/uploads')
        self.assertIsNone(personal_files_target('/v1/personal-files-bis'))
        self.assertEqual(safe_content_disposition('attachment; filename="plan.pdf"'),
                         'attachment; filename="plan.pdf"')
        self.assertEqual(safe_content_disposition(
            "attachment; filename=\"Rapport fictif.pdf\"; filename*=UTF-8''Rapport%20fictif.pdf"),
            "attachment; filename*=UTF-8''Rapport%20fictif.pdf")
        self.assertEqual(safe_content_disposition('attachment; filename=".."'), 'attachment')
        self.assertEqual(safe_content_disposition('inline; filename="plan.pdf"'),
                         'attachment; filename="plan.pdf"')


if __name__ == '__main__':
    unittest.main()
