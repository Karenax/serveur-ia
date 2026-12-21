"""Gateway side of Mes fichiers: last user turn only, local and ephemeral.

Every fixture is a disposable directory under D:\\temp. The storage is the real
``PersonalFiles`` service with a clean fake scanner and no ACL command; the
gateway helpers are exercised directly, without a model, a provider or a real
Defender scan.
"""

import io
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'shared'))

import remote
from personal_files import PersonalFiles

ROOT = Path(os.environ.get('KIARA_PERSONAL_TEST_TMP', r'D:\temp'))


class Scanner:
    def __init__(self, verdict='clean'):
        self.verdict = verdict

    def scan(self, path):
        return self.verdict


def no_acl(path):
    return None


def body(value):
    return io.BytesIO(value)


class CountingService:
    """Fake storage that records every call, for history and size boundaries."""

    def __init__(self):
        self.calls = []
        self.items = {}

    def resolve(self, owner, reference):
        self.calls.append(('resolve', owner, reference))
        return dict(self.items[reference])

    def read(self, owner, reference, max_bytes=None):
        self.calls.append(('read', owner, reference, max_bytes))
        return b'contenu lu'

    def search(self, owner, name):
        self.calls.append(('search', owner, name))
        return []


class GatewayPersonalFilesTests(unittest.TestCase):
    def setUp(self):
        ROOT.mkdir(parents=True, exist_ok=True)
        self.temp = Path(tempfile.mkdtemp(prefix='kiara-gateway-personal-', dir=str(ROOT)))
        self.addCleanup(shutil.rmtree, self.temp, True)
        self.active = {'a1' * 8, 'b2' * 8}
        self.owner_a = 'a1' * 8
        self.owner_b = 'b2' * 8
        self.files = PersonalFiles(self.temp, self.valid_owner, scanner=Scanner(),
                                   acl=no_acl)
        self.store = SimpleNamespace(personal_files=self.files)

    def valid_owner(self, identity):
        return identity in self.active

    def upload(self, name, data, owner=None):
        return self.files.upload(owner or self.owner_a, None, name, body(data), len(data))

    def marker(self, item):
        return ('[[kiara-personal:' + item['id'] + '-' + item['version'] + ']]')

    def only_user(self, text):
        return [{'role': 'user', 'content': text}]

    # ------------------------------------------------------------------- tests
    def test_only_the_last_user_message_is_expanded(self):
        old = self.upload('ancien.txt', b'contenu ancien')
        last = self.upload('dernier.txt', b'contenu dernier')
        messages = [
            {'role': 'user', 'content': 'Historique ' + self.marker(old)},
            {'role': 'assistant', 'content': 'Réponse ' + self.marker(old)},
            {'role': 'user', 'content': 'Lis ' + self.marker(last)},
        ]
        result, expanded = remote.expand_personal_attachments(
            self.store, self.owner_a, messages)
        self.assertTrue(expanded)
        self.assertIn(self.marker(old), messages[0]['content'])
        self.assertNotIn('contenu ancien', result[0]['content'])
        self.assertEqual(result[1], messages[1])
        self.assertIn('contenu dernier', result[2]['content'])
        self.assertNotIn(last['id'], result[2]['content'])
        self.assertIsNot(result[2], messages[2])
        self.assertEqual(messages[2]['content'], 'Lis ' + self.marker(last))

    def test_assistant_and_history_never_cause_a_read(self):
        service = CountingService()
        store = SimpleNamespace(personal_files=service)
        old = {'name': 'x.txt', 'reference': 'a' * 32, 'size_bytes': 1, 'scan': 'clean'}
        service.items['a' * 32] = old
        messages = [
            {'role': 'user', 'content': '[[kiara-personal:' + 'a' * 32 + ']]'},
            {'role': 'assistant', 'content': '[[kiara-personal:' + 'a' * 32 + ']]'},
            {'role': 'user', 'content': 'Rien à ouvrir ici.'},
        ]
        result, expanded = remote.expand_personal_attachments(store, 'compte', messages)
        self.assertFalse(expanded)
        self.assertEqual(result, messages)
        self.assertFalse(service.calls)

    def test_version_reference_stays_immutable_after_a_replace(self):
        first = self.upload('contrat.txt', b'version un')
        second = self.files.upload(self.owner_a, None, 'contrat.txt',
                                   body(b'version deux'), len(b'version deux'),
                                   expected=first['version'], replace=True)
        self.assertNotEqual(first['version'], second['version'])
        # The old version stays byte-identical in storage.
        self.assertEqual(self.files.open_version(
            self.owner_a, first['id'], first['version'])['path'].read_bytes(), b'version un')
        # A stale attachment never silently reads the replacement.
        result, expanded = remote.expand_personal_attachments(
            self.store, self.owner_a,
            self.only_user('Ancienne version ' + self.marker(first)))
        self.assertTrue(expanded)
        self.assertIn('version un', result[0]['content'])
        self.assertNotIn('version deux', result[0]['content'])

    def test_explicit_name_is_resolved_in_the_owner_account_only(self):
        mine = self.upload('devis.txt', b'devis prive')
        other = self.files.upload(self.owner_b, None, 'devis.txt',
                                  body(b'devis de b'), len(b'devis de b'))
        result, expanded = remote.expand_personal_attachments(
            self.store, self.owner_a,
            self.only_user('Lis [[kiara-personal-name:devis.txt]]'))
        self.assertTrue(expanded)
        self.assertIn('devis prive', result[0]['content'])
        self.assertNotIn('devis de b', result[0]['content'])
        self.assertNotIn(other['version'], result[0]['content'])
        self.assertTrue(mine['version'])

    def test_ambiguous_name_asks_before_reading(self):
        folder = self.files.create_folder(self.owner_a, None, 'Archives')
        self.upload('rapport.txt', b'un')
        self.files.upload(self.owner_a, folder['id'], 'rapport.txt',
                          body(b'deux'), len(b'deux'))
        result, expanded = remote.expand_personal_attachments(
            self.store, self.owner_a,
            self.only_user('Lis [[kiara-personal-name:rapport.txt]]'))
        self.assertTrue(expanded)
        self.assertIn('Plusieurs fichiers correspondent', result[0]['content'])
        self.assertNotIn('--- Pièce jointe', result[0]['content'])

    def test_other_account_and_trashed_files_fail_closed(self):
        item = self.upload('secret.txt', b'contenu reserve')
        result, _ = remote.expand_personal_attachments(
            SimpleNamespace(personal_files=self.files), self.owner_b,
            self.only_user('Lis ' + self.marker(item)))
        self.assertIn('plus disponible', result[0]['content'])
        self.assertNotIn('contenu reserve', result[0]['content'])
        self.files.trash(self.owner_a, item['id'])
        result, _ = remote.expand_personal_attachments(
            self.store, self.owner_a, self.only_user('Lis ' + self.marker(item)))
        self.assertIn('plus disponible', result[0]['content'])
        self.assertNotIn('contenu reserve', result[0]['content'])

    def test_unsupported_format_remains_downloadable(self):
        item = self.upload('archive.zip', b'PK\x03\x04binaire')
        result, _ = remote.expand_personal_attachments(
            self.store, self.owner_a, self.only_user(self.marker(item)))
        self.assertIn('extracteur sûr', result[0]['content'])
        self.assertIn('téléchargeable', result[0]['content'])

    def test_file_above_two_megabytes_is_read_with_a_head_and_tail_excerpt(self):
        head = 'DEBUT DU JOURNAL\n'
        rows = ''.join('Ligne %06d de remplissage\n' % index for index in range(80_000))
        tail = 'FIN DU JOURNAL\n'
        payload = (head + rows + tail).encode('utf-8')
        self.assertGreater(len(payload), 2 * 1024 * 1024)
        item = self.upload('journal.txt', payload)
        result, expanded = remote.expand_personal_attachments(
            self.store, self.owner_a, self.only_user('Lis ' + self.marker(item)))
        self.assertTrue(expanded)
        content = result[0]['content']
        self.assertNotIn('2 Mo', content)
        self.assertNotIn('extracteur sûr', content)
        self.assertIn('DEBUT DU JOURNAL', content)
        self.assertIn('FIN DU JOURNAL', content)
        self.assertIn('caractères omis', content)

    def test_natural_explicit_request_names_the_file_and_mes_fichiers(self):
        self.upload('devis.txt', b'devis lisible')
        for request in ('Lis `devis.txt` dans Mes fichiers.', 'Lis devis.txt dans Mes fichiers.'):
            messages = self.only_user(request)
            self.assertTrue(remote.personal_attachment_requested(messages))
            result, expanded = remote.expand_personal_attachments(self.store, self.owner_a, messages)
            self.assertTrue(expanded)
            self.assertIn(request, result[0]['content'])
            self.assertIn('devis lisible', result[0]['content'])
        untouched = 'Regarde le devis.txt dans Mes fichiers sans le lire.'
        result, expanded = remote.expand_personal_attachments(
            self.store, self.owner_a, self.only_user(untouched))
        self.assertFalse(expanded)
        self.assertEqual(result[0]['content'], untouched)

    def test_turn_predicate_is_strict(self):
        base = dict(internal_agent=False, external_api=False,
                    text_transform=False, voice_conversation=False, project=None,
                    document=None, path='/v1/chat/completions')
        self.assertTrue(remote.personal_attachment_turn(**base))
        for name, value in (('internal_agent', True),
                            ('external_api', True), ('text_transform', True),
                            ('voice_conversation', True), ('project', 'p'),
                            ('document', 'd'), ('path', '/v1/context')):
            with self.subTest(name=name):
                values = dict(base)
                values[name] = value
                self.assertFalse(remote.personal_attachment_turn(**values))

    def test_a_final_assistant_message_never_reopens_a_user_file(self):
        item = self.upload('secret.txt', b'contenu secret')
        messages = [{'role': 'user', 'content': 'Lis ' + self.marker(item)},
                    {'role': 'assistant', 'content': 'Réponse en cours.'}]
        result, expanded = remote.expand_personal_attachments(
            self.store, self.owner_a, messages)
        self.assertFalse(expanded)
        self.assertEqual(result, messages)
        self.assertFalse(remote.personal_attachment_requested(messages))

    def test_last_page_of_the_fourth_file_is_kept(self):
        markers = []
        for index in range(1, 5):
            pages = ''.join('Fichier %d page %d\n' % (index, page) for page in range(1, 3001))
            markers.append(self.marker(self.upload('long-%d.txt' % index, pages.encode())))
        result, expanded = remote.expand_personal_attachments(
            self.store, self.owner_a,
            self.only_user('Lis ces documents : ' + '\n'.join(markers)))
        self.assertTrue(expanded)
        content = result[0]['content']
        self.assertIn('Fichier 4 page 3000', content)
        self.assertIn('caractères omis', content)

    def test_known_model_allows_more_than_fifty_thousand_characters(self):
        markers = []
        for index in range(1, 5):
            pages = ''.join('Bloc %d page %d\n' % (index, page) for page in range(1, 1501))
            markers.append(self.marker(self.upload('complet-%d.txt' % index, pages.encode())))
        result, expanded = remote.expand_personal_attachments(
            self.store, self.owner_a, self.only_user('Lis ' + ' '.join(markers)),
            capacity=262_144)
        self.assertTrue(expanded)
        content = result[0]['content']
        self.assertGreater(len(content), 50_000)
        self.assertEqual(content.count('Bloc '), 6000)
        self.assertNotIn('omis', content)

    def test_unknown_model_still_keeps_the_fifty_thousand_bound(self):
        payload = ('ligne de remplissage\n' * 3000) + 'DERNIERE PAGE\n'
        item = self.upload('long.txt', payload.encode())
        result, expanded = remote.expand_personal_attachments(
            self.store, self.owner_a, self.only_user('Lis ' + self.marker(item)))
        self.assertTrue(expanded)
        content = result[0]['content']
        self.assertIn('DERNIERE PAGE', content)
        self.assertIn('caractères omis', content)
        self.assertLess(len(content), 52_000)

    def test_four_files_maximum_holds_across_message_parts(self):
        service = CountingService()
        refs = []
        for index in range(1, 6):
            reference = str(index) * 32
            service.items[reference] = {'name': 'part-%d.txt' % index, 'reference': reference,
                                        'size_bytes': 5, 'scan': 'clean'}
            refs.append(reference)
        content = [{'type': 'text', 'text': 'Lis [[kiara-personal:' + ref + ']]'}
                   for ref in refs]
        result, _ = remote.expand_personal_attachments(
            SimpleNamespace(personal_files=service), 'compte',
            [{'role': 'user', 'content': content}])
        self.assertFalse([call for call in service.calls if call[0] == 'read'])
        joined = ' '.join(part['text'] for part in result[0]['content'])
        self.assertIn('quatre fichiers au maximum', joined)

    def test_text_part_of_an_image_message_is_expanded(self):
        item = self.upload('note.txt', b'texte joint')
        content = [{'type': 'text', 'text': 'Lis ' + self.marker(item)},
                   {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,AA=='}}]
        result, expanded = remote.expand_personal_attachments(
            self.store, self.owner_a, [{'role': 'user', 'content': content}])
        self.assertTrue(expanded)
        self.assertIn('texte joint', result[0]['content'][0]['text'])
        self.assertEqual(result[0]['content'][1], content[1])


if __name__ == '__main__':
    unittest.main()
