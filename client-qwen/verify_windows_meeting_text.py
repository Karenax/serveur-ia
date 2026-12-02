"""Windows loopback and DPAPI recipe with simulated Agent and meeting identities."""
import io
import json
import os
import urllib.error
from urllib.parse import urlencode
from unittest.mock import patch

from verify_note_images_relay import Opener, relay
from verify_recovery import fictional_storage, profile


SID = '7d28bf3f-86df-4e27-b63b-ac4ce760d7d2'
OUTSIDE = '8d28bf3f-86df-4e27-b63b-ac4ce760d7d2'
CMD = '9d28bf3f-86df-4e27-b63b-ac4ce760d7d2'
ACTOR = 'operator-alice'
PROJECT = 'projet-fictif'
PROJECT_STATE = {'project_id': None}


class MeetingOpener(Opener):
    def open(self, request, timeout):
        path = request.full_url.rsplit('/v1/business/', 1)[-1]
        if path.endswith('/draft-scope'):
            self.calls.append(path)
            if self.offline:
                raise OSError('Réseau fictif coupé')
            if path != f'api/v1/meeting-sessions/{SID}/draft-scope':
                raise urllib.error.HTTPError(request.full_url, 404, 'Séance inconnue', {}, io.BytesIO())
            data = {'session_id': SID, 'operator_id': self.operator['id'], 'project_id': PROJECT_STATE['project_id'],
                    'legacy_owner': self.operator['id'] == ACTOR}
            payload = json.dumps(data).encode('utf-8')
            reply = io.BytesIO(payload)
            reply.status = 200
            reply.headers = {'Content-Type': 'application/json', 'Content-Length': str(len(payload))}
            return reply
        return super().open(request, timeout)


def encoded(value):
    return json.dumps(value, ensure_ascii=False).encode('utf-8')


def run():
    content = {'version': 1, 'blocks': [{'type': 'paragraph', 'runs': [{'text': 'Saisie locale fictive'}]}]}
    command = {'command_id': CMD, 'expected_revision': 4, 'expected_note_revision': 2, 'expected_note_version_id': OUTSIDE,
               'title': 'Notes de recette', 'content': content}
    text = {'format': 1, 'session_id': SID, 'title': 'Notes de recette', 'revision': 4,
            'note_version_id': OUTSIDE, 'content': content, 'command': command}
    markdown = {'format': 1, 'text': '**Compte rendu hors réseau**', 'base': content}
    params = {'operator': ACTOR, 'project': 'personal', 'note': SID}
    root = '/client/meeting-note-text?'
    note_route = root + urlencode({**params, 'kind': 'meeting-note'})
    md_route = root + urlencode({**params, 'kind': 'meeting-markdown'})
    context = '/client/meeting-note-context?session=' + SID
    first, second = profile('a', 'u'), profile('b', 'v')
    prior_project = PROJECT_STATE['project_id']
    try:
        PROJECT_STATE['project_id'] = None
        with fictional_storage() as state, patch('verify_note_images_relay.Opener', MeetingOpener), \
             patch.dict(os.environ, {'LOCALAPPDATA': str(state), 'KIARA_NATIVE_MEETING_NOTE_TEXT': '1',
                                     'KIARA_NATIVE_NOTE_TEXT': '1', 'KIARA_NATIVE_NOTE_IMAGES': '0'}):
            with relay(first) as (request, authorize, origin, upstream):
                assert request('GET', context)[0] == 403
                ready = authorize()
                assert b'data-kiara-local-meeting-note-text="true"' in request('GET', '/app', headers=ready)[2]
                headers = {**ready, 'X-Kiara-Meeting-Note-Text': '1', 'Content-Type': 'application/json'}
                before = request('GET', context, headers=headers)
                assert before[0] == 200 and json.loads(before[2])['legacy_owner'] is True
                outside = root + urlencode({**params, 'note': OUTSIDE, 'kind': 'meeting-note'})
                assert request('GET', outside, headers=headers)[0] == 403
                assert request('GET', note_route, headers={**headers, 'Origin': 'https://fixture.invalid'})[0] == 403
                upstream.offline = True
                count = len(upstream.calls)
                expected = {**headers, 'If-None-Match': '*'}
                assert request('GET', note_route, headers=headers)[0] == 404
                assert request('PUT', note_route, encoded({**text, 'session_id': OUTSIDE}), expected)[0] == 400
                assert request('PUT', note_route, encoded({**text, 'command': {**command, 'action': 'capture-stop'}}), expected)[0] == 400
                assert request('PUT', note_route, encoded(text), expected)[0] == 200
                assert request('PUT', md_route, encoded(markdown), expected)[0] == 200
                pending = request('GET', note_route, headers=headers)
                assert pending[0] == 200 and json.loads(pending[2]) == text
                assert len(upstream.calls) == count
                wrong_actor = root + urlencode({**params, 'operator': 'autre-compte', 'kind': 'meeting-note'})
                assert request('GET', wrong_actor, headers=headers)[0] == 409
                reject_notes_route = '/client/project-note-text?' + urlencode({**params, 'kind': 'meeting-note'})
                assert request('GET', reject_notes_route, headers={**headers, 'X-Kiara-Note-Text': '1'})[0] == 400
                files = list((state / 'QwenClient').rglob('text-meeting-note-*.dpapi'))
                assert len(files) == 1
                protected = files[0].read_bytes()
                assert encoded(text) not in protected and CMD.encode() not in protected
                revision = {**headers, 'If-Match': pending[1]['ETag']}
                with patch('kiara_shared.history_store.os.replace', side_effect=OSError('panne fictive disque')):
                    assert request('PUT', note_route, encoded({**text, 'title': 'Nouvelle frappe'}), revision)[0] == 503
                assert files[0].read_bytes() == protected
                assert request('DELETE', note_route, headers=headers)[0] == 405
                assert len(upstream.calls) == count

            PROJECT_STATE['project_id'] = PROJECT
            for active, expected in ((second, 404), (first, 200)):
                with relay(active) as (request, authorize, _, upstream):
                    headers = {**authorize(), 'X-Kiara-Meeting-Note-Text': '1'}
                    scope = request('GET', context, headers=headers)
                    assert scope[0] == 200 and json.loads(scope[2])['project_id'] == PROJECT
                    upstream.offline = True
                    count = len(upstream.calls)
                    result = request('GET', note_route, headers=headers)
                    assert result[0] == expected
                    if expected == 200:
                        assert json.loads(result[2]) == text
                        assert json.loads(request('GET', md_route, headers=headers)[2]) == markdown
                    assert len(upstream.calls) == count

            with relay(first) as (request, authorize, _, upstream):
                upstream.operator = {'id': 'operator-bob', 'project_ids': [PROJECT], 'can_edit': True}
                headers = {**authorize(), 'X-Kiara-Meeting-Note-Text': '1'}
                scope = request('GET', context, headers=headers)
                assert scope[0] == 200 and json.loads(scope[2])['legacy_owner'] is False
                assert request('GET', note_route, headers=headers)[0] == 409
                bob = root + urlencode({**params, 'operator': 'operator-bob', 'kind': 'meeting-note'})
                assert request('GET', bob, headers=headers)[0] == 404
    finally:
        PROJECT_STATE['project_id'] = prior_project
    return {'native': 'DPAPI Windows réelle, HTTP loopback et Agent fictif',
            'identite': 'attestation du serveur, deuxième appareil, autre opérateur, séance non accessible',
            'rejeu': 'image absente de ce magasin, notes humaines avec révisions/commande et Markdown séparés',
            'durabilite': 'réouverture et rattachement sans changement du fichier, panne atomique sans perte',
            'hors_reseau': 'écriture et lecture après attestation sans appel serveur'}


if __name__ == '__main__':
    print(json.dumps(run(), ensure_ascii=False))
