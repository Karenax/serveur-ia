"""Le lanceur termine les requêtes admises avant sa mise à jour."""

import http.client
import json
import tempfile
import threading
import time
import unittest
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from remote import AccessStore, serve_gateway


class PublicationWindowTests(unittest.TestCase):
    def test_gateway_drains_an_admitted_request_and_refuses_new_work(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            store = AccessStore(home)
            entered = threading.Event()
            finish = threading.Event()
            authentications = []

            def authenticate(token):
                authentications.append(token)
                entered.set()
                finish.wait(3)
                return None

            store.authenticate = authenticate
            gateway = serve_gateway(store, lambda: None, port=0, agent_web_origin='https://agent.example.test')
            threading.Thread(target=gateway.serve_forever, daemon=True).start()

            def request(method, path, headers=None, body=None):
                with closing(http.client.HTTPConnection('127.0.0.1', gateway.server_port, timeout=5)) as connection:
                    connection.request(method, path, body, headers or {})
                    response = connection.getresponse()
                    return response.status, dict(response.getheaders()), response.read()

            try:
                with ThreadPoolExecutor(max_workers=1) as pool:
                    current = pool.submit(request, 'GET', '/v1/business/api/v1/projects',
                                          {'Authorization': 'Bearer already-admitted'})
                    try:
                        self.assertTrue(entered.wait(2))
                        marker = home / 'publication-window.json'
                        marker.write_text(json.dumps({'expires': int(time.time()) + 240}), encoding='utf-8')
                        self.assertEqual(store.publication.status(), {'active': 1, 'pending': True})
                        status, headers, _ = request('POST', '/v1/business/api/v1/projects', body=b'{}')
                        self.assertEqual(status, 503)
                        self.assertEqual(headers['X-Kiara-Publication'], 'waiting')
                        self.assertEqual(headers['Retry-After'], '2')
                        status, headers, _ = request('GET', '/kiara/api/v1/publication-status',
                                                     {'Host': 'agent.example.test'})
                        self.assertEqual((status, headers['X-Kiara-Publication']), (503, 'waiting'))
                        self.assertEqual(authentications, ['already-admitted'])
                    finally:
                        finish.set()
                    self.assertEqual(current.result(timeout=3)[0], 401)
                self.assertEqual(store.publication.status(), {'active': 0, 'pending': True})
                marker.write_text(json.dumps({'expires': int(time.time()) - 1}), encoding='utf-8')
                status, _, body = request('GET', '/v1/business/api/v1/publication-status')
                self.assertEqual((status, body), (204, b''))
            finally:
                gateway.shutdown()
                gateway.server_close()
