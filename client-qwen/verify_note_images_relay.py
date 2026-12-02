"""Exercise F8 through the actual relay on Windows with fictitious Agent responses."""
from contextlib import contextmanager
import http.client
import io
import json
import os
import threading
from urllib.parse import urlencode
from unittest.mock import patch

import client
from verify_recovery import COMMAND, IMAGE, fictional_storage, profile
from windows_note_image_recovery import Drafts, Scope, decode_record


class Opener:
    def __init__(self):
        self.offline = False
        self.calls = []
        self.operator = {'id': 'operator-alice', 'project_ids': ['projet-fictif'], 'can_edit': True}

    def open(self, request, timeout):
        path = request.full_url.rsplit('/v1/business/', 1)[-1]
        self.calls.append(path)
        if self.offline:
            raise OSError('Réseau fictif coupé')
        if path == 'api/v1/session':
            payload = json.dumps({'operator': self.operator}).encode('utf-8')
        elif path == 'app':
            payload = b'<!doctype html><body>Fixture Projets</body>'
        else:
            raise AssertionError(path)
        reply = io.BytesIO(payload)
        reply.status = 200
        reply.headers = {'Content-Type': 'text/html' if path == 'app' else 'application/json',
                         'Content-Length': str(len(payload))}
        return reply


@contextmanager
def relay(profile_data):
    chat = 'a' * 64
    upstream = Opener()
    remote = client.Remote(profile_data, upstream)
    listener = client.serve_local(remote, 'local-test-key', 0, managed=True, chat_session=chat)
    thread = threading.Thread(target=listener.serve_forever, daemon=True)
    thread.start()
    origin = f'http://127.0.0.1:{listener.server_port}'

    def request(method, path, body=None, headers=None):
        connection = http.client.HTTPConnection('127.0.0.1', listener.server_port, timeout=5)
        try:
            connection.request(method, path, body, headers or {})
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def authorize():
        res = request('POST', '/client/project-session', b'{}', {
            'Cookie': f'kiara_chat={chat}', 'Origin': origin, 'Content-Type': 'application/json',
        })
        assert res[0] == 200, res
        cookie = res[1]['Set-Cookie'].split(';')[0]
        return {'Cookie': cookie + f'; kiara_chat={chat}', 'Origin': origin, 'X-Kiara-Note-Images': '1'}

    try:
        yield request, authorize, origin, upstream
    finally:
        listener.shutdown()
        listener.server_close()
        thread.join(timeout=3)
        remote.close()


def verify_relay():
    first = profile('a', 'u')
    second = profile('b', 'v')
    actor = 'operator-alice'
    filename = 'Capture.png'
    scope = Scope(actor, 'projet-fictif', 'new')
    query = {'operator': actor, 'project': scope.project_id, 'note': scope.note_id}
    prefix = '/client/project-note-image?'
    route = prefix + urlencode(query)
    header = {'payload': COMMAND, 'type': 'image/png', 'name': filename, 'lastModified': 12345}
    raw = json.dumps(header).encode('utf-8')
    data = len(raw).to_bytes(4, 'big') + raw + IMAGE

    with fictional_storage() as root, patch.dict(os.environ, {'LOCALAPPDATA': str(root), 'KIARA_NATIVE_NOTE_IMAGES': '1'}):
        with relay(first) as (request, authorize, origin, upstream):
            assert request('GET', route)[0] == 403
            granted = authorize()
            assert b'data-kiara-local-note-images="true"' in request('GET', '/app', headers=granted)[2]
            before = list(upstream.calls)
            upstream.offline = True
            assert request('GET', route, headers={**granted, 'Host': 'fixture.invalid'})[0] == 403
            assert request('GET', route, headers={**granted, 'Origin': 'https://fixture.invalid'})[0] == 403
            assert request('GET', route, headers={**granted, 'Cookie': granted['Cookie'].split(';')[0]})[0] == 403
            assert request('GET', route, headers={**granted, 'X-Kiara-Note-Images': '0'})[0] == 403
            assert request('GET', route, headers=granted)[0] == 404
            assert request('POST', route, data, {**granted, 'Content-Type': 'application/octet-stream'})[0] == 200
            assert request('POST', route, data, {**granted, 'Content-Type': 'application/octet-stream'})[0] == 200
            assert request('GET', prefix + urlencode({**query, 'operator': 'autre-compte'}), headers=granted)[0] == 409
            assert request('GET', prefix + urlencode({**query, 'project': 'projet-non-autorise'}), headers=granted)[0] == 403
            saved = request('GET', route, headers=granted)
            assert saved[0] == 200 and saved[1]['Cache-Control'] == 'no-store'
            assert decode_record(saved[2]) == (header, IMAGE)
            assert request('DELETE', route + '&command=other', headers=granted)[0] == 200
            assert request('GET', route, headers=granted)[0] == 200
            assert upstream.calls == before
            files = list((root / 'QwenClient').rglob('image-*.dpapi'))
            assert len(files) == 1
            persisted = files[0].read_bytes()
            assert IMAGE not in persisted and b'f8-fixture-command' not in persisted

        with relay(second) as (request, authorize, _, upstream):
            granted = authorize()
            before = list(upstream.calls)
            upstream.offline = True
            assert request('GET', route, headers=granted)[0] == 404
            assert upstream.calls == before

        readback = Drafts(root / 'QwenClient', first, client.protect)
        assert readback.read(scope)[1] == IMAGE
        with relay(first) as (request, authorize, _, upstream):
            granted = authorize()
            before = list(upstream.calls)
            upstream.offline = True
            assert decode_record(request('GET', route, headers=granted)[2]) == (header, IMAGE)
            assert request('DELETE', route + '&command=' + COMMAND['command_id'], headers=granted)[0] == 200
            assert request('GET', route, headers=granted)[0] == 404
            assert upstream.calls == before
            assert not files[0].exists()

    return {'uuid_commande': COMMAND['command_id'], 'protection': 'DPAPI Windows réelle',
            'identite': 'deux cookies, origine canonique et opérateur/périmètre de la réponse du serveur contrôlée',
            'deux_profils': 'le second appareil ne trouve aucun brouillon, le premier récupère son état après recréation du relais',
            'coupure': 'le relais écrit, lit et retire sans appeler le serveur après ouverture de Projets',
            'rejeu': 'identique accepté, commande différente ne supprime pas le collage'}


if __name__ == '__main__':
    print(json.dumps(verify_relay(), ensure_ascii=False))
