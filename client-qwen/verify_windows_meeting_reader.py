"""Run the portable meeting reader with genuine DPAPI and no Kiara client process."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from unittest.mock import patch

from kiara_shared.history_store import atomic
from kiara_shared.windows_dpapi import protect
from verify_note_images_relay import relay
from verify_recovery import fictional_storage, profile
from verify_windows_meeting_text import ACTOR, CMD, OUTSIDE, PROJECT, PROJECT_STATE, SID, MeetingOpener
from windows_meeting_reader import write_exclusive
from windows_meeting_text import MeetingTextDrafts, Scope


NO_NETWORK = r"""
import runpy, socket, sys
def denied(*_args, **_kwargs):
    raise AssertionError('La lecture de retour ne doit ouvrir aucune connexion')
socket.create_connection = denied
socket.getaddrinfo = denied
socket.socket.connect = denied
archive = sys.argv.pop(1)
sys.argv[0] = archive
try:
    runpy.run_path(archive, run_name='__main__')
finally:
    assert 'client' not in sys.modules
"""


def encoded(value):
    return json.dumps(value, ensure_ascii=False, indent=2).encode('utf-8')


def run(archive):
    body = {'version': 1, 'blocks': [{'type': 'paragraph', 'runs': [{'text': 'Texte fictif à réextraire'}]}]}
    note = {'format': 1, 'session_id': SID, 'revision': 8, 'note_version_id': OUTSIDE,
            'title': 'Séance fictive', 'content': body, 'command': {'command_id': CMD, 'expected_revision': 8,
                'expected_note_revision': 2, 'expected_note_version_id': OUTSIDE, 'title': 'Séance fictive', 'content': body}}
    markdown = {'format': 1, 'text': '**Ça reste local.**\nDeuxième ligne.', 'base': body}
    first, second = profile('a', 'u'), profile('b', 'v')
    prior_project = PROJECT_STATE['project_id']
    try:
        PROJECT_STATE['project_id'] = PROJECT
        with fictional_storage() as state:
            data_root = state / 'donnees-explicites'
            unrelated = state / 'profil-par-defaut-inutilisable'
            unrelated.mkdir()
            first_file, other_file = state / 'profil-choisi.dpapi', state / 'profil-different.dpapi'
            atomic(first_file, protect(encoded(first)))
            atomic(other_file, protect(encoded(second)))
            reader_cwd = state / 'hors-kiara'
            reader_cwd.mkdir()

            def recover(proof_profile, operator, kind, output, *, sid=SID, guarded=True):
                arguments = ['--profil', str(proof_profile), '--donnees', str(data_root), '--operateur', operator,
                             '--seance', sid, '--type', kind, '--destination', str(output)]
                launch = [sys.executable, '-I', '-S', '-B']
                if guarded:
                    launch += ['-c', NO_NETWORK]
                return subprocess.run([*launch, str(archive), *arguments], cwd=reader_cwd,
                    env={**os.environ, 'LOCALAPPDATA': str(unrelated), 'PYTHONPATH': str(unrelated)},
                    capture_output=True, timeout=15)

            writer = MeetingTextDrafts(data_root, first, protect)
            scope = Scope(ACTOR, 'personal', SID)
            writer.bind_authenticated_operator(ACTOR, [PROJECT])
            writer.save_text(scope, 'meeting-note', None, encoded(note))
            writer.save_text(scope, 'meeting-markdown', None, encoded(markdown))
            old_bytes = {p.name: p.read_bytes() for p in writer._operator_directory(ACTOR).glob('text-*.dpapi')}
            refused = state / 'refus.json'
            assert recover(first_file, ACTOR, 'note', refused).returncode != 0 and not refused.exists()
            assert old_bytes

            # The live path obtains the missing lease from an authenticated meeting-scope response.
            # Use explicit LOCALAPPDATA different from reader defaults to force our named root.
            # The relay persists beneath QwenClient, so make that directory the chosen data root.
            relay_parent = state / 'local-relay'
            relay_parent.mkdir()
            native_root = relay_parent / 'QwenClient'
            os.rename(data_root, native_root)
            data_root = native_root
            with patch('verify_note_images_relay.Opener', MeetingOpener), \
                 patch.dict(os.environ, {'LOCALAPPDATA': str(relay_parent), 'KIARA_NATIVE_MEETING_NOTE_TEXT': '1',
                                         'KIARA_NATIVE_NOTE_TEXT': '1', 'KIARA_NATIVE_NOTE_IMAGES': '0'}):
                with relay(first) as (request, authorize, _, upstream):
                    headers = {**authorize(), 'X-Kiara-Meeting-Note-Text': '1'}
                    response = request('GET', '/client/meeting-note-context?session=' + SID, headers=headers)
                    assert response[0] == 200 and json.loads(response[2])['project_id'] == PROJECT
                    upstream.offline = True

            writer = MeetingTextDrafts(data_root, first, protect)
            paths = writer._operator_directory(ACTOR)
            unchanged = {p.name:p.read_bytes() for p in paths.glob('*.dpapi')}
            assert {name:raw for name,raw in unchanged.items() if name.startswith('text-')} == old_bytes
            note_out, md_out = state / 'note-exportee.json', state / 'markdown-exporte.json'
            outcome = recover(first_file, ACTOR, 'note', note_out, guarded=False)
            assert outcome.returncode == 0, outcome.stderr
            outcome = recover(first_file, ACTOR, 'markdown', md_out)
            assert outcome.returncode == 0, outcome.stderr
            assert note_out.read_bytes() == encoded(note)
            assert md_out.read_bytes() == encoded(markdown)
            assert recover(first_file, ACTOR, 'note', note_out).returncode != 0
            assert note_out.read_bytes() == encoded(note)
            assert recover(first_file, ACTOR, 'note', 'relatif.json').returncode != 0
            assert not (reader_cwd / 'relatif.json').exists()
            assert recover(first_file, ACTOR, 'note', refused, sid=OUTSIDE).returncode != 0 and not refused.exists()
            assert recover(first_file, 'autre-operateur', 'note', refused).returncode != 0 and not refused.exists()

            another = MeetingTextDrafts(data_root, second, protect)
            another.bind_authenticated_operator(ACTOR, [PROJECT])
            if not another._operator_directory(ACTOR).is_dir():
                another._operator_directory(ACTOR).mkdir()
            for item in paths.glob('*.dpapi'):
                shutil.copyfile(item, another._operator_directory(ACTOR) / item.name)
            assert recover(other_file, ACTOR, 'note', refused).returncode != 0 and not refused.exists()
            writer.bind_authenticated_operator(ACTOR, None)
            private = Scope(ACTOR, 'personal', OUTSIDE)
            writer.remember_verified_scope(ACTOR, OUTSIDE, None)
            writer.save_text(private, 'meeting-note', None, encoded({**note, 'session_id': OUTSIDE}))
            writer.bind_authenticated_operator(ACTOR, [PROJECT])
            assert recover(first_file, ACTOR, 'note', refused, sid=OUTSIDE).returncode != 0 and not refused.exists()
            for item in (writer._lease_path(private), writer._text_path(private, 'meeting-note')):
                item.unlink()
            writer.bind_authenticated_operator(ACTOR, ['autre-projet'])
            assert recover(first_file, ACTOR, 'note', refused).returncode != 0 and not refused.exists()
            writer.bind_authenticated_operator('autre-operateur', [PROJECT])
            assert recover(first_file, ACTOR, 'note', refused).returncode != 0 and not refused.exists()
            assert {p.name:p.read_bytes() for p in paths.glob('*.dpapi')} == unchanged

            # A competing writer can appear after the precheck without being overwritten.
            concurrent = state / 'destination-concurrente.json'
            rename = os.rename
            def appeared(source, target):
                Path(target).write_bytes(b'copie concurrente')
                return rename(source, target)
            with patch('windows_meeting_reader.os.rename', side_effect=appeared):
                try:
                    write_exclusive(concurrent, b'nouvelle sortie')
                except FileExistsError:
                    pass
                else:
                    raise AssertionError('La destination concurrente a été écrasée.')
            assert concurrent.read_bytes() == b'copie concurrente'
            assert not list(state.glob('.kiara-meeting-*.pending'))
    finally:
        PROJECT_STATE['project_id'] = prior_project
    return {'lecteur': 'ZIP Python autonome, Python isolé sans site-packages ni client',
            'identite': 'Même compte Windows et opérateur explicite, profil, séance et projet vérifiés',
            'hors_reseau': 'Aucun relais démarré lors de l’export, garde sockets dans un second processus',
            'reprise': 'Octets exacts de la note et du Markdown, y compris révisions et commande',
            'profil_different': 'Refus après copie du texte et du bail vers un second profil',
            'role_revocation': 'Refus après changement du dernier opérateur ou de sa portée',
            'historique': 'Enveloppe ancienne conservée et indisponible avant attestation',
            'sortie': 'Chemins explicites, échec si destination relative, existante ou créée concurremment'}
