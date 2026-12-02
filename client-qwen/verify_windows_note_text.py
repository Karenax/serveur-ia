"""Notes texte Windows en recette locale contrôlée, sans backend réel."""
import json
import os
import sys
from urllib.parse import urlencode
from unittest.mock import patch

import client
from kiara_shared.history_store import atomic
from verify_note_images_relay import relay
from verify_recovery import fictional_storage, profile
from windows_note_text import MAX_TEXT


def encoded(value):
    return json.dumps(value, ensure_ascii=False).encode('utf-8')


def run():
    first = profile('a', 'u')
    second = profile('b', 'v')
    actor = 'operator-alice'
    params = {'operator': actor, 'project': 'projet-fictif', 'note': 'new'}
    route = '/client/project-note-text?'
    note_route = route + urlencode({**params, 'kind': 'note'})
    markdown_route = route + urlencode({**params, 'kind': 'markdown'})
    body = {'format': 1, 'operator_id': actor, 'project_id': 'projet-fictif', 'note_id': 'new',
            'title': 'Brouillon utilisateur fictif', 'content': {'version': 1, 'blocks': []},
            'expected_revision': 5, 'pending': {'kind': 'save', 'payload': {'command_id': 'text-local-command'}}}
    original = encoded(body)
    update = encoded({**body, 'title': 'Saisie modifiée, commande locale conservée'})
    markdown = encoded({'format': 1, 'text': '# Saisie Markdown fictive\n\nRévision à reprendre.',
                        'base': {'version': 1, 'blocks': []}})
    with fictional_storage() as root, patch.dict(os.environ, {'LOCALAPPDATA': str(root), 'KIARA_NATIVE_NOTE_TEXT': '1',
                                                                'KIARA_NATIVE_NOTE_IMAGES': '0'}):
        with relay(first) as (request, authorize, origin, upstream):
            assert request('GET', note_route)[0] == 403
            headers = authorize()
            assert b'data-kiara-local-note-text="true"' in request('GET', '/app', headers=headers)[2]
            headers = {**headers, 'X-Kiara-Note-Text': '1', 'Content-Type': 'application/json; charset=utf-8'}
            headers.pop('X-Kiara-Note-Images')
            before = list(upstream.calls)
            upstream.offline = True
            assert request('GET', note_route, headers={**headers, 'Host': 'fixture.invalid'})[0] == 403
            assert request('GET', note_route, headers={**headers, 'Origin': 'https://fixture.invalid'})[0] == 403
            assert request('PUT', note_route, original, {**headers, 'Origin': ''})[0] == 403
            assert request('PUT', note_route, original, headers)[0] == 428
            assert request('GET', note_route, headers=headers)[0] == 404
            empty = {**headers, 'If-None-Match': '*'}
            assert request('PUT', note_route, b'{}', {**empty, 'Content-Length': str(MAX_TEXT + 1)})[0] == 413
            first_write = request('PUT', note_route, original, empty)
            assert first_write[0] == 200
            repeat = request('PUT', note_route, original, empty)
            assert repeat[0] == 200 and repeat[2] == first_write[2]
            stored = request('GET', note_route, headers=headers)
            assert stored[0] == 200 and stored[1]['Cache-Control'] == 'no-store' and stored[2] == original
            assert json.loads(first_write[2])['revision'] == stored[1]['ETag'].strip('"')
            assert request('PUT', note_route, update, empty)[0] == 409
            conflict_scope = encoded({**body, 'project_id': 'different'})
            assert request('PUT', note_route, conflict_scope, empty)[0] == 403
            assert request('PUT', markdown_route, markdown, empty)[0] == 200
            assert request('GET', markdown_route, headers=headers)[2] == markdown
            assert request('GET', route + urlencode({**params, 'kind': 'note', 'operator': 'autre'}), headers=headers)[0] == 409
            assert request('GET', route + urlencode({**params, 'kind': 'note', 'project': 'autre'}), headers=headers)[0] == 403
            state = root / 'QwenClient'
            pending = list(state.rglob('text-note-*.dpapi'))
            assert len(pending) == 1
            previous = pending[0].read_bytes()
            assert original not in previous and b'text-local-command' not in previous
            revision = {**headers, 'If-Match': stored[1]['ETag']}
            with patch('kiara_shared.history_store.os.replace', side_effect=OSError('panne fictive disque')):
                assert request('PUT', note_route, update, revision)[0] == 503
            assert pending[0].read_bytes() == previous and not list(state.rglob('*.tmp'))
            recovered = request('GET', note_route, headers=headers)
            assert (recovered[1]['ETag'], recovered[2]) == (stored[1]['ETag'], original)
            assert request('PUT', note_route, update, revision)[0] == 200
            assert request('PUT', note_route, original, revision)[0] == 409
            assert request('DELETE', note_route, headers=headers)[0] == 405
            assert upstream.calls == before

        for selected, status in ((second, 404), (first, 200)):
            with relay(selected) as (request, authorize, _, upstream):
                headers = {**authorize(), 'X-Kiara-Note-Text': '1'}
                before = list(upstream.calls)
                upstream.offline = True
                note = request('GET', note_route, headers=headers)
                assert note[0] == status
                if status == 200:
                    assert note[2] == update and request('GET', markdown_route, headers=headers)[2] == markdown
                assert upstream.calls == before

        profile_file = root / 'QwenClient' / 'tauri-profile.dpapi'
        atomic(profile_file, client.protect(encoded(first)))
        export = root / 'brouillon-fictif.json'
        with patch.object(sys, 'argv', ['kiara-relay', '--recover-note-text', 'note', 'projet-fictif', 'new', str(export)]):
            client.main()
        assert export.read_bytes() == update and pending[0].is_file()

    return {'reseau': 'lecture et écriture hors réseau après ouverture dans le vrai relais',
            'reprise': 'NOTE et Markdown exacts après recréation du relais',
            'isolation': 'second profil, projet et opérateur distincts refusés',
            'durabilite': 'échec os.replace conserve les octets et la version précédente',
            'concurrence': 'révision optimiste, réessai, conflit et absence de suppression'}


if __name__ == '__main__':
    print(json.dumps(run(), ensure_ascii=False))
