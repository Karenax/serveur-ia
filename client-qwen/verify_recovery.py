"""Recette sans production utilisant réellement CryptProtectData sous Windows."""
import base64
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile
from unittest.mock import patch

SOURCE = Path(__file__).with_name('windows_note_image_recovery.py')
SUPPORT = r"""
import json, socket, sys
data = json.load(sys.stdin)
sys.path[:0] = data['paths']
def denied(*_args, **_kwargs):
    raise AssertionError('Le lecteur de reprise ne doit ouvrir aucune connexion')
socket.create_connection = denied
socket.socket.connect = denied
sys.argv = ['windows_note_image_recovery.py', *data['arguments']]
scope = {'__name__': '__main__', '__file__': 'windows_note_image_recovery.py'}
exec(compile(data['source'], scope['__file__'], 'exec'), scope)
"""
IMAGE = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jf5sAAAAASUVORK5CYII=')
COMMAND = {'command_id': 'f8-fixture-command', 'title': 'Brouillon fictif hors connexion',
           'content': {'version': 1, 'blocks': [{'type': 'paragraph', 'runs': [{'text': 'Saisie locale'}]}]},
           'expected_revision': 14, 'attachment_ids': [], 'insert_at': 1}


def profile(hex_char, secret_char):
    fake_key = base64.b64encode(b'v' * 32).decode()
    return {'url': 'wireguard://10.77.0.1:8766', 'transport': 'wireguard', 'protocol': 4,
            'token': 'qwen_' + hex_char * 16 + '_' + secret_char * 43,
            'wireguard': {'private_key': fake_key, 'server_public_key': fake_key, 'preshared_key': fake_key,
                          'address': '10.77.0.2/32', 'endpoint': 'fixture.invalid:51820'}}


@contextmanager
def fictional_storage():
    parent = Path(r'D:\temp').resolve(strict=True)
    guard = tempfile.TemporaryDirectory(prefix='kiara-f8-native-fixture-', dir=parent)
    folder = Path(guard.name).resolve(strict=True)
    assert folder.parent == parent and folder.name.startswith('kiara-f8-native-fixture-')
    try:
        yield folder
    finally:
        assert folder.resolve(strict=True).parent == parent
        guard.cleanup()


def verify(source, paths):
    assert sys.platform == 'win32'
    sys.path[:0] = paths
    from client import protect
    from kiara_shared.history_store import atomic
    from windows_note_image_recovery import Drafts, Scope
    with fictional_storage() as root:
        settings = root / 'QwenClient'
        profile_file = settings / 'tauri-profile.dpapi'

        def select(obj):
            atomic(profile_file, protect(json.dumps(obj)))

        dependencies = [*paths, *(item for item in sys.path if item.lower().endswith('site-packages'))]

        def cli(*arguments):
            data = json.dumps({'source': source, 'paths': dependencies, 'arguments': [str(a) for a in arguments]})
            return subprocess.run([sys.executable, '-B', '-c', SUPPORT], input=data, capture_output=True,
                                  env={**os.environ, 'LOCALAPPDATA': str(root), 'PYTHONUTF8': '1'},
                                  text=True, encoding='utf-8', timeout=20)

        first, second = profile('a', 'u'), profile('b', 'v')
        select(first)
        first_profile = Drafts(settings, first, protect)
        scope = Scope('operator-alice', 'projet-fictif', 'new')
        first_profile.bind_authenticated_operator(scope.operator_id)
        first_profile.save(scope, COMMAND, 'image/png', IMAGE)
        first_path = first_profile._filename(scope)
        sealed = first_path.read_bytes()
        assert IMAGE not in sealed and COMMAND['title'].encode() not in sealed and b'f8-fixture-command' not in sealed
        first_profile.save(scope, COMMAND, 'image/png', IMAGE)
        assert first_path.read_bytes() == sealed
        try:
            first_profile.save(scope, {**COMMAND, 'command_id': 'new-id'}, 'image/png', IMAGE)
        except FileExistsError:
            pass
        else:
            raise AssertionError('Une image non synchronisée a été remplacée')

        listed = cli('liste')
        assert listed.returncode == 0 and listed.stdout.strip() == 'projet-fictif  new', (listed.stdout, listed.stderr)
        result = root / 'récupération.zip'
        exported = cli('exporter', 'projet-fictif', 'new', result)
        assert exported.returncode == 0, exported.stderr
        with zipfile.ZipFile(result) as archive:
            assert archive.testzip() is None
            assert archive.read('image.png') == IMAGE
            assert json.loads(archive.read('commande.json')) == COMMAND
            assert json.loads(archive.read('contexte.json')) == {
                'operator_id': scope.operator_id, 'project_id': scope.project_id, 'note_id': scope.note_id}
        assert first_path.read_bytes() == sealed
        exported_before = result.read_bytes()
        assert cli('exporter', 'projet-fictif', 'new', result).returncode != 0
        assert result.read_bytes() == exported_before

        # The same on-disk Windows state is reused with a second valid profile, then switched back.
        select(second)
        second_profile = Drafts(settings, second, protect)
        second_profile.bind_authenticated_operator(scope.operator_id)
        denied = root / 'refus.zip'
        listed = cli('liste')
        assert listed.returncode == 0 and listed.stdout.strip() == '', listed.stderr
        assert cli('exporter', 'projet-fictif', 'new', denied).returncode != 0 and not denied.exists()

        # A copied DPAPI envelope is decryptable by this Windows user. The app still rejects its device binding.
        second_path = second_profile._filename(scope)
        second_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(first_path, second_path)
        check = cli('liste')
        assert check.stdout.strip() == '' and 'Collages à vérifier : 1' in check.stderr
        assert cli('exporter', 'projet-fictif', 'new', denied).returncode != 0 and not denied.exists()

        # The device identifier is stable on local secret renewal and old release startup.
        select(profile('a', 'x'))
        assert cli('liste').stdout.strip() == 'projet-fictif  new'
        assert first_path.read_bytes() == sealed

        # Lose the final replacement of the DPAPI operator binding or of a new image.
        later = Scope(scope.operator_id, scope.project_id, 'une-autre-note')
        current_session = first_profile.session.read_bytes()
        with patch('kiara_shared.history_store.os.replace', side_effect=OSError('échec disque fictif')):
            for update in (lambda: first_profile.bind_authenticated_operator('operator-autre'),
                           lambda: first_profile.save(later, COMMAND, 'image/png', IMAGE)):
                try:
                    update()
                except OSError:
                    pass
                else:
                    raise AssertionError('Une écriture interrompue a été acquittée')
        assert first_profile.session.read_bytes() == current_session and first_path.read_bytes() == sealed
        assert not first_profile._filename(later).exists()
        assert not list(settings.rglob('*.tmp'))
        assert cli('liste').stdout.strip() == 'projet-fictif  new'

        first_profile.bind_authenticated_operator('operator-autre')
        assert cli('liste').stdout.strip() == ''
        assert cli('exporter', 'projet-fictif', 'new', denied).returncode != 0 and not denied.exists()
        first_profile.bind_authenticated_operator(scope.operator_id)
        assert cli('liste').stdout.strip() == 'projet-fictif  new'
        assert first_path.read_bytes() == sealed

    return {'protection': 'Windows DPAPI, vrai profil relay lu dans un nouveau processus',
            'seconde_identite': 'aucune lecture, y compris si l’enveloppe est copiée',
            'profil_retour': 'retour au profil et secret local renouvelé, récupération exacte',
            'reprise': 'ZIP image + commande + contexte identiques, original préservé',
            'panne_ecriture': 'remplacement refusé, ancienne image/session intactes, temporaire retiré',
            'perimetre': 'opérateur différent sur le même appareil exclu, accès rétabli au retour',
            'transport': 'aucune connexion, sockets interdits dans chaque nouveau processus',
            'sha256_image_fictive': hashlib.sha256(IMAGE).hexdigest()}


if __name__ == '__main__':
    base = Path(sys.argv[1]).resolve(strict=True)
    sys.dont_write_bytecode = True
    paths = [str(base / 'client-qwen'), str(base / 'shared')]
    sys.path.insert(0, str(SOURCE.resolve().parent))
    print(json.dumps(verify(SOURCE.read_text(encoding='utf-8'), paths), ensure_ascii=False))
