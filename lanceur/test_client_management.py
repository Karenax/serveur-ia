"""Client edits must preserve credentials; removal must revoke both transports."""
import json
import hashlib
import http.client
import io
from pathlib import Path
import socket
import struct
import threading
from contextlib import ExitStack
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import urllib.error
import urllib.request
from app import serve
from core import read_json, write_json
from kiara_shared.profiles import decode_access_code
from releases import DESKTOP_INSTALLER, DESKTOP_INSTALLER_VERSION
from signing import sign
import remote
import test_remote


class ClientManagementTests(unittest.TestCase):
    setUp=test_remote.RemoteTests.setUp
    tearDown=test_remote.RemoteTests.tearDown
    request=test_remote.RemoteTests.request

    def test_rename_keeps_token_peer_and_history(self):
        before=read_json(self.store.path)['clients'][0]
        history={'conversations':[{'id':'test','title':'Test','messages':[]}],'currentId':'test'}
        with self.request('/v1/history') as response:state=json.load(response)
        with self.request('/v1/history',{'history':history,'revision':state['revision'],'reset_id':state['reset_id']}) as response:response.read()
        self.store.rename(self.access['id'],'  PC Frédéric  ')
        after=read_json(self.store.path)['clients'][0]
        self.assertEqual(after,{**before,'name':'PC Frédéric'})
        self.assertEqual(self.store.authenticate(self.access['token']),self.access['id'])
        with self.request('/v1/history') as response:self.assertEqual(json.load(response)['history'],history)
        for name in ('', ' '*3, 'x'*81, None, 'PC\r\nInjected'):
            with self.subTest(name=name),self.assertRaises(ValueError):self.store.rename(self.access['id'],name)
        with self.assertRaises(ValueError):self.store.rename('missing','PC')
        self.assertEqual(read_json(self.store.path)['clients'][0],after)

    def test_delete_blocks_api_updates_tunnel_and_preserves_other_client(self):
        other=self.store.issue('Autre PC');self.wireguard.new_peer(other)
        before=next(c for c in read_json(self.store.path)['clients'] if c['id']==other['id'])
        history={'conversations':[{'id':'test','title':'Test','messages':[]}],'currentId':'test'}
        with self.request('/v1/history') as response:state=json.load(response)
        with self.request('/v1/history',{'history':history,'revision':state['revision'],'reset_id':state['reset_id']}) as response:response.read()
        engine=Mock();engine.running.return_value=True;self.wireguard.engine=engine
        self.wireguard.delete(self.access['id'])
        self.assertIsNone(self.store.authenticate(self.access['token']))
        self.assertEqual(read_json(self.store.path)['clients'],[before])
        deleted=read_json(self.store.path)['deleted_clients'][0]
        self.assertEqual(deleted['id'],self.access['id']);self.assertTrue(deleted['revoked'])
        self.assertNotIn('deleted_clients',self.store.metadata())
        engine.update.assert_called_once_with(self.wireguard.peers())
        self.assertEqual(len(engine.update.call_args.args[0]),1)
        with self.assertRaises(urllib.error.HTTPError) as error:self.request('/v1/models')
        self.assertEqual(error.exception.code,401);error.exception.close()
        self.assertEqual(self.store.workspace.history_read(self.access['id'])['history'],history)
        from profiles import validate_access
        from app import Controller
        from operations import cipher
        validate_access(read_json(self.store.path))
        controller=Controller(self.temporary.name,include_legacy=False)
        directory=Path(self.temporary.name)/'clients';directory.mkdir()
        blob=json.dumps({**self.profile,'version':'3.5.3'}).encode()
        exe=b'MZfixture'+blob+struct.pack('<I',len(blob))+b'QWENPROFILE1'
        (directory/(self.access['id']+'.exe')).write_bytes(exe)
        (directory/'Acces Kiara v3.5.3 - Copie.exe').write_bytes(exe)
        backup=controller.operations.backup('test backup password long')
        raw=Path(backup['file']).read_bytes()
        package=json.loads(cipher('test backup password long',raw[11:27]).decrypt(raw[27:]))
        records=package['files']['acces-distants.json']
        owners={c['id'] for c in records['clients']+records['deleted_clients']}
        controller.remote.workspace.validate_backup(package['files']['workspace'],owners)
        self.assertEqual(set(package['files']['profiles']),{self.access['id']})
        controller.remote.configure({'enabled':False,'url':'wireguard://10.77.0.1:8766'})
        controller.operations.restore({'file':backup['file'],'password':'test backup password long'})
        self.assertEqual(controller.remote.workspace.history_read(self.access['id'])['history'],history)
        self.assertEqual(read_json(self.store.path)['deleted_clients'][0]['id'],self.access['id'])
        with self.assertRaises(ValueError):self.wireguard.delete(self.access['id'])

    def test_failed_deletion_keeps_access_revoked(self):
        write=remote.write_json
        def fail_removal(path,values):
            if path==self.store.path and not any(c['id']==self.access['id'] for c in values['clients']):
                raise OSError('Simulated write failure')
            return write(path,values)
        with patch.object(remote,'write_json',side_effect=fail_removal):
            with self.assertRaises(OSError):self.store.delete(self.access['id'])
        self.assertTrue(read_json(self.store.path)['clients'][0]['revoked'])
        self.assertIsNone(self.store.authenticate(self.access['token']))

    def test_windows_enrollment_from_console_to_native_relay_keeps_legacy_access(self):
        from kiara_shared.profiles import DESKTOP_ENROLLMENT_PATH, desktop_enrollment_ticket

        client = test_remote.client
        existing = self.wireguard.create_desktop('Code historique', 'test-model')
        historic = self.wireguard.desktop_access_code(existing['id'])
        previous_devices = {record['id'] for record in self.store.metadata()['clients']}
        host = urllib.parse.urlsplit(client.HTTPS_ENDPOINT).netloc
        controller = SimpleNamespace(home=self.store.home, remote=self.store, wireguard=self.wireguard,
                                     lock=threading.RLock(), remote_backend=lambda: (None, 'test-model'))
        with ExitStack() as servers:
            console = serve(0, controller)
            servers.callback(console.server_close)
            portal = remote.serve_gateway(self.store, lambda: None, port=0, agent_web_origin=client.HTTPS_ENDPOINT)
            servers.callback(portal.server_close)
            for server in (console, portal):
                threading.Thread(target=server.serve_forever, daemon=True).start()
                servers.callback(server.shutdown)

            def request(server, method, path, body=None, headers=None):
                connection = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=5)
                try:
                    connection.request(method, path, body, headers or {})
                    response = connection.getresponse()
                    return response.status, dict(response.getheaders()), response.read()
                finally:
                    connection.close()

            status, headers, _ = request(console, 'GET', '/')
            self.assertEqual(status, 200)
            cookie = headers['Set-Cookie'].split(';', 1)[0]
            issuing = {'Content-Type': 'application/json', 'Origin': f'http://127.0.0.1:{console.server_port}'}
            payload = json.dumps({'name': 'Nouveau PC de recette', 'owner': 'Recette'})
            self.assertEqual(request(console, 'POST', '/api/remote/enrollment', payload, issuing)[0], 403)
            status, headers, raw = request(console, 'POST', '/api/remote/enrollment', payload, {**issuing, 'Cookie': cookie})
            self.assertEqual(status, 200, raw)
            self.assertEqual(headers['Cache-Control'], 'no-store')
            ticket = json.loads(raw)
            self.assertEqual(ticket['expires_in'], 600)
            self.assertEqual(desktop_enrollment_ticket(ticket['code']), ticket['code'])
            self.assertEqual({record['id'] for record in self.store.metadata()['clients']}, previous_devices)

            origin = {'Content-Type': 'application/json', 'Origin': client.HTTPS_ENDPOINT, 'Host': host}
            activation_body = json.dumps({'code': ticket['code']})
            self.assertEqual(request(portal, 'POST', DESKTOP_ENROLLMENT_PATH, activation_body,
                                     {**origin, 'Origin': 'https://other.example.test'})[0], 403)
            self.assertEqual(request(portal, 'GET', DESKTOP_ENROLLMENT_PATH, headers=origin)[0], 404)
            self.assertEqual(request(portal, 'POST', DESKTOP_ENROLLMENT_PATH + '?source=recette',
                                     activation_body, origin)[0], 404)

            def activate(native_request, timeout):
                self.assertEqual(native_request.full_url, client.HTTPS_ENDPOINT + DESKTOP_ENROLLMENT_PATH)
                self.assertEqual(native_request.get_header('Origin'), client.HTTPS_ENDPOINT)
                self.assertEqual(native_request.get_method(), 'POST')
                status, headers, raw = request(portal, 'POST', DESKTOP_ENROLLMENT_PATH, native_request.data, origin)
                self.assertEqual(status, 200, raw)
                self.assertEqual(headers['Cache-Control'], 'no-store')
                self.assertNotIn('Set-Cookie', headers)
                return io.BytesIO(raw)

            with patch.object(client.urllib.request, 'build_opener', return_value=SimpleNamespace(open=activate)) as opener:
                profile = client.redeem_relay_access_code(ticket['code'])
            self.assertIsInstance(opener.call_args.args[0], client.NoRedirect)
            identity = self.store.authenticate(profile['token'])
            self.assertIsNotNone(identity)
            self.assertNotIn(identity, previous_devices)
            self.assertEqual(profile['client_name'], 'Nouveau PC de recette')
            self.assertEqual(decode_access_code(self.wireguard.desktop_access_code(identity))['token'], profile['token'])
            self.assertEqual(request(portal, 'POST', DESKTOP_ENROLLMENT_PATH, activation_body, origin)[0], 403)
            self.assertEqual(self.wireguard.desktop_access_code(existing['id']), historic)
            self.assertEqual(self.store.authenticate(decode_access_code(historic)['token']), existing['id'])

    def test_windows_enrollment_is_consumed_once_under_concurrent_redemption(self):
        ticket = self.wireguard.issue_desktop_enrollment('PC à usage unique', 'test-model')
        before = len(self.store.metadata()['clients'])

        def redeem(_):
            try:
                return self.wireguard.redeem_desktop_enrollment(ticket['code'])
            except ValueError:
                return None

        with ThreadPoolExecutor(max_workers=2) as executor:
            outcomes = list(executor.map(redeem, range(2)))
        self.assertEqual(len([outcome for outcome in outcomes if outcome is not None]), 1)
        self.assertEqual(len(self.store.metadata()['clients']), before + 1)

    def test_windows_enrollment_expires_without_an_access_and_preserves_revocation(self):
        before = len(self.store.metadata()['clients'])
        with patch('wireguard_access.time.monotonic', return_value=100):
            first = self.wireguard.issue_desktop_enrollment('PC expiré', 'test-model')
        with patch('wireguard_access.time.monotonic', return_value=700), self.assertRaises(ValueError):
            self.wireguard.redeem_desktop_enrollment(first['code'])
        self.assertEqual(len(self.store.metadata()['clients']), before)

        second = self.wireguard.issue_desktop_enrollment('PC à révoquer', 'test-model')
        profile = decode_access_code(self.wireguard.redeem_desktop_enrollment(second['code']))
        identity = self.store.authenticate(profile['token'])
        self.assertIsNotNone(identity)
        self.store.revoke(identity)
        self.assertIsNone(self.store.authenticate(profile['token']))

    def test_http_download_is_current_and_access_code_requires_admin(self):
        home=Path(self.temporary.name);directory=home/'clients';directory.mkdir()
        target=directory/(self.access['id']+'.exe')
        profile={**self.profile,'version':'3.5.3'};encoded=json.dumps(profile).encode()
        target.write_bytes(b'MZfixture'+encoded+struct.pack('<I',len(encoded))+b'QWENPROFILE1')
        installers=home/'installateurs';installers.mkdir()
        binary=b'current setup fixture'
        (installers/DESKTOP_INSTALLER).write_bytes(binary)
        release=sign({'version':DESKTOP_INSTALLER_VERSION,'protocol':4,'bytes':len(binary),
                      'sha256':hashlib.sha256(binary).hexdigest()},home)
        write_json(installers/f'kiara-{DESKTOP_INSTALLER_VERSION}.json',release)
        with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        controller=SimpleNamespace(home=home,remote=self.store,wireguard=self.wireguard,lock=threading.RLock())
        server=serve(port,controller);threading.Thread(target=server.serve_forever,daemon=True).start()
        base=f'http://127.0.0.1:{port}'
        try:
            with urllib.request.urlopen(base) as response:cookie=response.headers['Set-Cookie'].split(';', 1)[0]
            def post(route,data,key=cookie,origin=base):
                return urllib.request.urlopen(urllib.request.Request(base+route,json.dumps(data).encode(),
                    {'Content-Type':'application/json','Origin':origin,'Cookie':key}),timeout=5)
            link = urllib.request.Request(base+'/api/remote/client/'+self.access['id'], headers={'Cookie':cookie})
            for route in ('rename','delete','access-code'):
                with self.assertRaises(urllib.error.HTTPError) as error:
                    post('/api/remote/'+route,{'id':self.access['id'],'name':'PC'},key='bad')
                self.assertEqual(error.exception.code,403);error.exception.close()
            with post('/api/remote/rename',{'id':self.access['id'],'name':'PC Frédéric'}) as response:self.assertEqual(response.status,200)
            with urllib.request.urlopen(link) as response:
                self.assertEqual(response.url,base+'/api/releases/windows/download')
                self.assertIn(DESKTOP_INSTALLER,response.headers['Content-Disposition'])
                self.assertEqual(response.read(),binary)
            with post('/api/remote/access-code',{'id':self.access['id']}) as response:
                self.assertEqual(response.headers['Cache-Control'],'no-store')
                personal=decode_access_code(json.load(response)['code'])
            self.assertEqual(personal['client_name'],'PC Frédéric')
            self.assertEqual(personal['wireguard'],self.profile['wireguard'])
            self.assertEqual(personal['token'],self.profile['token'])
            with post('/api/remote/delete',{'id':self.access['id']}) as response:self.assertEqual(response.status,200)
            with self.assertRaises(urllib.error.HTTPError) as error:urllib.request.urlopen(link)
            self.assertEqual(error.exception.code,404);error.exception.close()
            with self.assertRaises(urllib.error.HTTPError):
                post('/api/remote/access-code',{'id':self.access['id']})
        finally:server.shutdown();server.server_close()


if __name__=='__main__':unittest.main()
