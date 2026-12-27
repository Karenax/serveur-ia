import base64
import hashlib
import http.client
import json
import threading
import time
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

from agent_web import BrowserSessions, LINUX_DOWNLOAD, OLD_WINDOWS_DOWNLOAD, WINDOWS_DOWNLOAD, WINDOWS_INSTALLER, serve_agent_web
from agent_access import AgentAccess
from core import write_json
from releases import DESKTOP_INSTALLER_VERSION
from remote import serve_gateway
from agent_gateway import AgentBridge
from signing import private, sign
from kiara_shared import linux_releases
from workspace import Workspace
import test_agent_gateway


class AgentWebTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_agent_gateway.AgentGatewayTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.addCleanup(self.fixture.tearDown)
        self.store = self.fixture.store
        self.store.workspace = Workspace(self.store.home)
        self.store.valid_owner = lambda identity, **_: identity == 'device-a'
        self.server = serve_agent_web(self.store, 'https://agent.example.test', 0)
        worker = threading.Thread(target=self.server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, method, path, body=None, **headers):
        connection = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
        try:
            connection.request(method, path, body, {'Host': 'agent.example.test', **headers})
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def login(self, origin='https://agent.example.test'):
        return self.request('POST', '/connexion', urlencode({'access': 'valid-token'}),
                            **{'Content-Type': 'application/x-www-form-urlencoded', 'Origin': origin})

    def test_listener_probe_uses_the_configured_host(self):
        status, headers, body = self.request('HEAD', '/')
        self.assertEqual((status, body), (200, b''))
        self.assertEqual(headers['Cache-Control'], 'no-store')
        self.assertEqual(self.request('HEAD', '/', Host='other.example.test')[0], 400)

    def test_saturated_portal_returns_503_after_bounded_wait(self):
        self.assertEqual(self.server.request_queue_size, 128)
        self.assertEqual(self.server.workers._initial_value, 32)
        for _ in range(32):self.assertTrue(self.server.workers.acquire(blocking=False))
        started=time.monotonic()
        try:
            self.assertEqual(self.request('GET', '/')[0], 503)
            self.assertGreaterEqual(time.monotonic()-started, 0.2)
        finally:
            for _ in range(32):self.server.workers.release()

    def test_waiting_request_rechecks_access_before_serving(self):
        cookie=self.login()[1]['Set-Cookie'].split(';',1)[0]
        self.store.valid_owner=lambda identity, **_: identity=='device-a' and self.store.enabled
        for _ in range(32):self.assertTrue(self.server.workers.acquire(blocking=False))
        entered=threading.Event();result=[]
        original=self.server.workers.acquire
        def acquire(*args, **kwargs):
            entered.set()
            return original(*args,**kwargs)
        def request():result.append(self.request('GET','/api/v1/session',Cookie=cookie)[0])
        try:
            with patch.object(self.server.workers,'acquire',side_effect=acquire):
                worker=threading.Thread(target=request)
                worker.start()
                self.assertTrue(entered.wait(2))
                self.store.enabled=False
                self.server.workers.release()
                worker.join(3)
                self.assertFalse(worker.is_alive())
                self.assertEqual(result,[401])
        finally:
            self.store.enabled=True
            for _ in range(31):self.server.workers.release()

    def test_portal_opens_shared_workspace_for_a_connected_account_without_grants(self):
        access = AgentAccess(self.store)
        original = self.store.agent_bridge
        self.store.agent_bridge = AgentBridge(original.port, original.key, access.operator_for, project_access=access)
        cookie = self.login()[1]['Set-Cookie'].split(';', 1)[0]
        status, _, raw = self.request('GET', '/api/v1/session', Cookie=cookie)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw), {'id': 'device-a', 'role': 'owner', 'project_ids': None, 'person_id': None})
        self.assertEqual(self.request('GET', '/api/v1/session')[0], 401)

    def test_portal_session_survives_a_restart_and_logout(self):
        origin = 'https://agent.example.test'
        path = self.store.home / 'portal-sessions.sqlite3'
        cookie = self.login()[1]['Set-Cookie'].split(';', 1)[0]
        token = cookie.split('=', 1)[1]
        restarted = BrowserSessions(path, origin)
        self.assertEqual(restarted.identity(token)[0], 'device-a')
        self.assertIsNone(BrowserSessions(path, 'https://other.example.test').identity(token))
        self.assertEqual(self.request('POST', '/deconnexion', '', Cookie=cookie, Origin=origin)[0], 303)
        self.assertIsNone(restarted.identity(token))

    def test_cookie_session_origin_logout_and_revocation(self):
        self.assertEqual(self.request('GET', '/app')[0], 303)
        self.assertEqual(self.request('GET', '/api/v1/session')[0], 401)
        self.assertEqual(self.login('https://other.example.test')[0], 403)
        status, headers, _ = self.login()
        self.assertEqual(status, 303)
        self.assertEqual(headers['Location'], '/app')
        self.assertIn('Secure; HttpOnly; SameSite=Strict', headers['Set-Cookie'])
        self.assertNotIn('valid-token', headers['Set-Cookie'])
        cookie = headers['Set-Cookie'].split(';', 1)[0]
        self.assertEqual(self.request('GET', '/api/v1/session', Cookie=cookie)[0], 200)
        self.assertEqual(self.request('POST', '/api/v1/test', '{}', Cookie=cookie)[0], 403)
        self.assertEqual(self.request('POST', '/v1/thunderbird/bridge/jobs/claim', '{}',
                                      Cookie=cookie, Origin='https://agent.example.test')[0], 403)
        self.assertEqual(self.request('GET', '/v1/models', Cookie=cookie, Host='other.example.test')[0], 400)
        self.assertEqual(self.request('POST', '/deconnexion', '', Cookie=cookie,
                                      Origin='https://agent.example.test')[0], 303)
        self.assertEqual(self.request('GET', '/api/v1/session', Cookie=cookie)[0], 401)

        cookie = self.login()[1]['Set-Cookie'].split(';', 1)[0]
        self.store.valid_owner = lambda *_args, **_kwargs: False
        self.assertEqual(self.request('GET', '/api/v1/session', Cookie=cookie)[0], 401)

    def test_authenticated_linux_bootstrap(self):
        folder = self.store.home / 'installateurs' / 'linux'
        folder.mkdir(parents=True)
        data = b'test deb'
        release = dict(version='4.0.77', revision=2, platform='linux-amd64-deb',
                       bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
        release['signature'] = base64.b64encode(private(self.store.home).sign(linux_releases.canonical(release))).decode()
        write_json(folder / 'amd64.json', release)
        (folder / linux_releases.filename(release)).write_bytes(data)
        self.assertEqual(self.request('GET', LINUX_DOWNLOAD)[0], 401)
        cookie = self.login()[1]['Set-Cookie'].split(';', 1)[0]
        self.assertIn(LINUX_DOWNLOAD.encode(), self.request('GET', '/', Cookie=cookie)[2])
        status, headers, body = self.request('GET', LINUX_DOWNLOAD, Cookie=cookie)
        self.assertEqual((status, body), (200, data))
        self.assertIn(linux_releases.filename(release), headers['Content-Disposition'])
        self.assertEqual(self.request('HEAD', LINUX_DOWNLOAD, Cookie=cookie)[2], b'')

    def test_authenticated_windows_installer_does_not_use_legacy_update_route(self):
        installer = self.store.home / 'installateurs' / WINDOWS_INSTALLER
        installer.parent.mkdir()
        installer.write_bytes(b'fixture installer')
        release = {'version': DESKTOP_INSTALLER_VERSION, 'protocol': 4, 'bytes': 17,
                   'sha256': hashlib.sha256(b'fixture installer').hexdigest()}
        write_json(installer.parent / f'kiara-{DESKTOP_INSTALLER_VERSION}.json', sign(release, self.store.home))
        self.assertNotIn(WINDOWS_DOWNLOAD.encode(), self.request('GET', '/')[2])
        status, _, body = self.request('GET', WINDOWS_DOWNLOAD)
        self.assertEqual(status, 200)
        self.assertIn(b'action="/connexion?destination=windows"', body)
        self.assertEqual(self.request('HEAD', WINDOWS_DOWNLOAD)[0], 401)
        status, headers, _ = self.request('GET', OLD_WINDOWS_DOWNLOAD)
        self.assertEqual((status, headers['Location']), (303, WINDOWS_DOWNLOAD))
        form = {'Content-Type': 'application/x-www-form-urlencoded', 'Origin': 'https://agent.example.test'}
        status, _, body = self.request('POST', '/connexion?destination=windows', urlencode({'access': 'invalid'}), **form)
        self.assertEqual(status, 403)
        self.assertIn(b'action="/connexion?destination=windows"', body)
        status, headers, _ = self.request('POST', '/connexion?destination=windows', urlencode({'access': 'valid-token'}), **form)
        self.assertEqual((status, headers['Location']), (303, WINDOWS_DOWNLOAD))
        cookie = headers['Set-Cookie'].split(';', 1)[0]
        self.assertIn(WINDOWS_DOWNLOAD.encode(), self.request('GET', '/', Cookie=cookie)[2])
        status, headers, data = self.request('GET', WINDOWS_DOWNLOAD, Cookie=cookie)
        self.assertEqual((status, data), (200, b'fixture installer'))
        self.assertEqual(headers['Content-Disposition'], f'attachment; filename="{WINDOWS_INSTALLER}"')
        self.assertEqual(headers['Cache-Control'], 'private, no-store')
        status, headers, data = self.request('HEAD', WINDOWS_DOWNLOAD, Cookie=cookie)
        self.assertEqual((status, headers['Content-Length'], data), (200, '17', b''))
        installer.write_bytes(b'altered installer data')
        status, headers, _ = self.request('GET', WINDOWS_DOWNLOAD, Cookie=cookie)
        self.assertEqual(status, 503)
        self.assertNotIn('Content-Disposition', headers)
        self.store.valid_owner = lambda *_args, **_kwargs: False
        self.assertEqual(self.request('HEAD', WINDOWS_DOWNLOAD, Cookie=cookie)[0], 401)
        self.assertNotIn('attachment', str(self.request('GET', WINDOWS_DOWNLOAD, Cookie=cookie)[1]))

    def test_shared_gateway_keeps_session_under_both_portal_prefixes(self):
        server = serve_gateway(self.store, lambda: None, port=0, agent_web_origin='https://agent.example.test')
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.server = server
        self.assertEqual(self.request('HEAD', '/agent/')[0], 200)
        self.assertEqual(self.request('GET', '/agent')[1]['Location'], '/agent/')
        self.assertEqual(self.request('GET', '/agent/app')[1]['Location'], '/agent/')
        status, headers, _ = self.request('POST', '/agent/connexion', urlencode({'access': 'valid-token'}),
                                         Origin='https://agent.example.test',
                                         **{'Content-Type': 'application/x-www-form-urlencoded'})
        self.assertEqual(status, 303)
        self.assertEqual(headers['Location'], '/agent/app')
        cookie = headers['Set-Cookie'].split(';', 1)[0]
        self.assertEqual(self.request('GET', '/agent/api/v1/session', Cookie=cookie)[0], 200)
        self.assertEqual(self.request('GET', '/v1/models', Cookie=cookie)[0], 401)
        self.check_conversations('/agent', cookie)
        self.assertEqual(self.request('HEAD', '/kiara/')[0], 200)
        self.assertEqual(self.request('GET', '/kiara')[1]['Location'], '/kiara/')
        self.assertEqual(self.request('GET', '/kiara/app')[1]['Location'], '/kiara/')
        self.assertEqual(self.request('GET', '/kiara/api/v1/session', Cookie=cookie)[0], 200)
        self.check_conversations('/kiara', cookie)
        status, headers, _ = self.request('POST', '/kiara/connexion', urlencode({'access': 'valid-token'}),
                                         Origin='https://agent.example.test',
                                         **{'Content-Type': 'application/x-www-form-urlencoded'})
        self.assertEqual(status, 303)
        self.assertEqual(headers['Location'], '/kiara/app')
        self.assertEqual(self.request('GET', '/kiara/api/v1/session', Cookie=headers['Set-Cookie'].split(';', 1)[0])[0], 200)
        allowed_scope = self.store.scope
        for prefix in ('/agent', '/kiara'):
            with self.subTest(prefix=prefix):
                source = prefix + '/v1/sources/fixture/raw'
                self.store.scope = allowed_scope
                self.assertEqual(self.request('GET', source, Range='bytes=1-3')[0], 401)
                status, headers, body = self.request('GET', source, Cookie=cookie, Range='bytes=1-3')
                self.assertEqual((status, body), (206, b'rig'))
                self.assertEqual(headers['Content-Range'], 'bytes 1-3/5')
                self.assertEqual(headers['Content-Disposition'], 'attachment; filename="original.txt"')
                self.assertEqual(headers['Cache-Control'], 'private, no-store')
                self.store.scope = ['other-project']
                self.assertEqual(self.request('GET', source, Cookie=cookie, Range='bytes=1-3')[0], 403)

    def test_dedicated_gateway_serves_conversations(self):
        server = serve_gateway(self.store, lambda: None, port=0,
                               agent_web_origin='https://agent.example.test', browser_only=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.server = server
        cookie = self.login()[1]['Set-Cookie'].split(';', 1)[0]
        self.check_conversations('', cookie)

    def check_conversations(self, prefix, cookie):
        page = prefix + '/app/conversations'
        self.assertEqual(self.request('GET', page)[0], 303)
        status, _, data = self.request('GET', page, Cookie=cookie)
        self.assertEqual(status, 200)
        self.assertIn(b'<body data-kiara-web-conversations="true"', data)
        self.assertIn(b'<div id="root"></div>', data)
        self.assertIn(b'assets/index-recette.js', data)
        self.assertIn(b'<main>Bureau</main>', data)
        content = page + '/content'
        self.assertEqual(self.request('GET', content)[0], 303)
        status, headers, _ = self.request('GET', content, Cookie=cookie,
                                          **{'Sec-Fetch-Dest': 'document'})
        self.assertEqual((status, headers['Location']), (303, page))
        status, headers, _ = self.request('GET', content + '?project=erp', Cookie=cookie,
                                          **{'Sec-Fetch-Dest': 'document'})
        self.assertEqual((status, headers['Location']), (303, page + '?project=erp'))
        status, headers, data = self.request('GET', content, Cookie=cookie,
                                             **{'Sec-Fetch-Dest': 'iframe'})
        self.assertEqual(status, 200)
        self.assertIn("script-src 'nonce-", headers['Content-Security-Policy'])
        self.assertIn("frame-ancestors 'self'", headers['Content-Security-Policy'])
        self.assertIn(b'project-followup-chat', data)
        self.assertNotIn(b'kiara-project-companion', data)
        self.assertEqual(data.count(b'id="composer"'), 1, "Le contenu intégré embarque encore un second composeur.")
        self.assertIn(b'<body data-kiara-unified-navigation="true" data-kiara-conversation-window', data)
        self.assertNotIn(b'class="brand"', data)
        self.assertIn(b'"web_prefix": ' + json.dumps(prefix).encode(), data)
        self.assertNotIn(b'valid-token', data)
        companion = prefix + '/app/compagnon'
        self.assertEqual(self.request('GET', companion)[0], 303)
        status, headers, data = self.request('GET', companion, Cookie=cookie)
        self.assertEqual(status, 200)
        self.assertIn("script-src 'nonce-", headers['Content-Security-Policy'])
        self.assertIn("frame-ancestors 'self'", headers['Content-Security-Policy'])
        self.assertIn(b'data-kiara-companion-host="true"', data)
        self.assertIn(b'kiara-project-companion', data)
        self.assertIn(b'"web_prefix": ' + json.dumps(prefix).encode(), data)
        self.assertIn(b'state: open ? \'open\' : \'collapsed\'', data)
        # The companion is an internal same-origin host: it publishes its bounds
        # to the Bureau through location.origin, with no native window, OS
        # notification or external bridge involved.
        self.assertIn(b'window.parent.postMessage({type: \'kiara:companion-bounds\'', data)
        self.assertIn(b'}, location.origin);', data)
        self.assertIn(b'pc-panel', data)
        for bridge in (b'parentNotify', b'webkit.messageHandlers', b'chrome.webview',
                       b'window.external', b'new Notification', b'window.open('):
            self.assertNotIn(bridge, data)
        self.assertNotIn(b'valid-token', data)
        # The iframe keeps the host page; a top-level document navigation returns
        # to the Bureau under the authenticated portal prefix.
        for method in ('GET', 'HEAD'):
            with self.subTest(method=method, route='compagnon'):
                status, headers, body = self.request(method, companion, Cookie=cookie,
                                                     **{'Sec-Fetch-Dest': 'document'})
                self.assertEqual((status, headers['Location']), (303, page))
                self.assertEqual(body, b'')
        status, headers, data = self.request('GET', companion, Cookie=cookie,
                                             **{'Sec-Fetch-Dest': 'iframe'})
        self.assertEqual(status, 200)
        self.assertIn(b'data-kiara-companion-host="true"', data)
        panel = prefix + '/app/device-settings'
        self.assertEqual(self.request('GET', panel)[0], 303)
        status, headers, data = self.request('GET', panel, Cookie=cookie)
        self.assertEqual(status, 200)
        self.assertIn("frame-ancestors 'self'", headers['Content-Security-Policy'])
        self.assertIn(b'data-kiara-settings-panel="true">', data)
        self.assertIn(b'<form target="_top" method="post"', data)
        self.assertNotIn(b'valid-token', data)
        status, headers, lightweight = self.request('GET', panel+'?section=notifications', Cookie=cookie)
        self.assertEqual(status, 200)
        self.assertIn("frame-ancestors 'self'", headers['Content-Security-Policy'])
        self.assertIn((prefix+'/app/conversations#notifications').encode(), lightweight)
        self.assertNotIn(b'id="composer"', lightweight)
        self.assertLess(len(lightweight), len(data) // 10)
        history = prefix + '/v1/history'
        self.assertEqual(self.request('GET', history)[0], 401)
        status, _, body = self.request('GET', history, Cookie=cookie)
        self.assertEqual(status, 200)
        value = json.loads(body)
        value = {key: value[key] for key in ('revision', 'reset_id', 'generation')}
        value['history'] = {'currentId': 'd' * 32, 'conversations': [
            {'id': 'd' * 32, 'title': 'Recette', 'messages': []}]}
        body = json.dumps(value)
        self.assertEqual(self.request('POST', history, Cookie=cookie)[0], 403)
        headers = {'Cookie': cookie, 'Origin': 'https://agent.example.test',
                   'Content-Type': 'application/json'}
        self.assertEqual(self.request('POST', history, body, **headers)[0], 200)
        self.assertEqual(self.request('POST', history, body, **headers)[0], 409)
        status, _, body = self.request('GET', history, Cookie=cookie)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['history']['currentId'], 'd' * 32)
        pages = history + '/pages'
        query = json.dumps({'action': 'index'})
        self.assertEqual(self.request('POST', pages, query, Cookie=cookie)[0], 403)
        status, _, body = self.request('POST', pages, query, **headers)
        self.assertEqual(status, 200)
        result = json.loads(body)
        self.assertEqual(result['currentId'], 'd' * 32)
        self.assertEqual(result['conversations'][0]['details']['title'], 'Recette')
