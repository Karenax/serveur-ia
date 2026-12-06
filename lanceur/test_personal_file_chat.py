"""Conversations reads of Mes fichiers stay bounded, owned and out of history."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'shared'))

import personal_file_chat as chat


REF = 'a' * 32
OTHER = 'b' * 32


class Service:
    def __init__(self):
        self.calls = []
        self.items = {REF: {'name': 'devis.txt', 'reference': REF, 'size_bytes': 12, 'scan': 'clean'}}

    def resolve(self, owner, reference):
        self.calls.append(('resolve', owner, reference))
        if owner != 'compte-a' or reference not in self.items:
            raise ValueError('introuvable')
        return dict(self.items[reference])

    def read(self, owner, reference, max_bytes=None):
        self.calls.append(('read', owner, reference, max_bytes))
        if reference != REF:
            raise ValueError('introuvable')
        return b'Contenu utile'

    def search(self, owner, name):
        if name == 'devis.txt':
            return [dict(self.items[REF])]
        if name == 'rapport':
            return [{'name': 'rapport-a.txt', 'reference': OTHER},
                    {'name': 'rapport-b.txt', 'reference': OTHER}]
        return []


class Controller:
    def __init__(self, service):
        self.personal_files = service


def extractor(name, raw):
    return ['Ligne du fichier ' + name]


class PersonalFileChatTests(unittest.TestCase):
    def setUp(self):
        self.service = Service()
        self.controller = Controller(self.service)

    def test_opaque_marker_is_expanded_for_one_request_only(self):
        text = 'Lis ce document [[kiara-personal:' + REF + ']] puis réponds.'
        expanded = chat.expand_text(self.controller, 'compte-a', text, extractor=extractor)
        self.assertIn('Ligne du fichier devis.txt', expanded)
        self.assertIn(chat.GUARD, expanded)
        self.assertNotIn(REF, expanded)
        self.assertIn('[[kiara-personal:' + REF + ']]', text)
        self.assertEqual(self.service.calls[0][0], 'resolve')
        self.assertEqual(self.service.calls[1][0], 'read')

    def test_other_account_cannot_read_the_version(self):
        visible = chat.expand_text(self.controller, 'compte-b', '[[kiara-personal:' + REF + ']]',
                                   extractor=extractor)
        self.assertIn('plus disponible pour ce compte', visible)
        self.assertNotIn('Contenu utile', visible)
        with self.assertRaises(chat.Denied):
            chat.attach_text(self.controller, 'compte-b', REF, extractor=extractor)

    def test_trashed_blocked_pending_and_oversized_files_fail_closed(self):
        cases = [
            {'name': 'x.txt', 'reference': REF, 'trashed_at': '2026-12-06'},
            {'name': 'x.txt', 'reference': REF, 'scan': 'blocked'},
            {'name': 'x.txt', 'reference': REF, 'scan': {'state': 'pending'}},
            {'name': 'x.txt', 'reference': REF, 'scan': 'error'},
            {'name': 'x.txt', 'reference': REF, 'size_bytes': chat.MAX_READ + 1},
            {'name': 'x.txt', 'reference': REF, 'reference': OTHER},
            {'name': 'x.txt', 'reference': 'chemin/relatif'},
        ]
        for metadata in cases:
            with self.subTest(metadata=metadata):
                self.service.items[REF] = metadata
                with self.assertRaises(chat.PersonalFilesError):
                    chat.resolve(self.controller, 'compte-a', REF)

    def test_unsupported_format_stays_downloadable_and_is_reported(self):
        self.service.items[REF] = {'name': 'archive.zip', 'reference': REF, 'scan': 'clean'}
        expanded = chat.expand_text(self.controller, 'compte-a',
                                    '[[kiara-personal:' + REF + ']]')
        self.assertIn('extracteur sûr', expanded)
        self.assertIn('téléchargeable', expanded)

    def test_content_cannot_inject_a_second_marker(self):
        injected = '[[kiara-personal:' + OTHER + ']]'
        text = chat.expand_text(self.controller, 'compte-a',
                                '[[kiara-personal:' + REF + ']]',
                                extractor=lambda name, raw: [injected])
        self.assertIn(injected, text)
        self.assertEqual([call[0] for call in self.service.calls], ['resolve', 'read'])

    def test_more_than_four_markers_are_not_read(self):
        text = ' '.join('[[kiara-personal:' + REF + ']]' for _ in range(5))
        result = chat.expand_text(self.controller, 'compte-a', text, extractor=extractor)
        self.assertIn('quatre fichiers au maximum', result)
        self.assertFalse(self.service.calls)

    def test_named_resolution_asks_when_several_files_match(self):
        with self.assertRaises(chat.Ambiguous) as raised:
            chat.resolve_named(self.controller, 'compte-a', 'rapport')
        self.assertEqual(len(raised.exception.candidates), 2)
        self.assertEqual(chat.resolve_named(self.controller, 'compte-a', 'devis.txt')['name'], 'devis.txt')
        with self.assertRaises(chat.PersonalFilesError):
            chat.resolve_named(self.controller, 'compte-a', 'inconnu.txt')

    def test_missing_service_is_explicit(self):
        visible = chat.expand_text(Controller(None), 'compte-a', '[[kiara-personal:' + REF + ']]')
        self.assertIn('Mes fichiers est indisponible', visible)
        with self.assertRaises(chat.Unavailable):
            chat.resolve(Controller(None), 'compte-a', REF)

    def test_reference_must_be_opaque(self):
        for value in ('../secret', 'C:\\fichier.txt', 'a' * 31, 'a' * 129, 'ref with spaces', 'A' * 32):
            with self.subTest(value=value):
                with self.assertRaises(chat.PersonalFilesError):
                    chat.resolve(self.controller, 'compte-a', value)


class RealServiceIntegrationTests(unittest.TestCase):
    """Smoke test against the lot 1 service when its module is present."""

    @classmethod
    def setUpClass(cls):
        try:
            from personal_files import PersonalFiles
        except ImportError:
            raise unittest.SkipTest('lot 1 absent')
        cls.PersonalFiles = PersonalFiles

    def test_uploaded_version_is_read_through_the_chat_helper(self):
        import io

        class Scanner:
            def scan(self, path):
                return 'clean'

        base = Path(r'D:\temp\opencode') if Path(r'D:\temp\opencode').is_dir() else None
        with tempfile.TemporaryDirectory(dir=base) as folder:
            service = self.PersonalFiles(Path(folder), lambda owner: True, scanner=Scanner())
            store = type('Store', (), {})()
            store.personal_files = service
            item = service.upload('compte-a', None, 'devis.txt', io.BytesIO(b'Devis fictif'), 12)
            reference_value = item['id'] + '-' + item['version']
            metadata, text = chat.attach_text(store, 'compte-a', reference_value,
                                              extractor=lambda name, raw: [raw.decode('utf-8')])
            self.assertEqual(metadata['name'], 'devis.txt')
            self.assertEqual(text, 'Devis fictif')
            self.assertEqual(chat.resolve_named(store, 'compte-a', 'devis.txt')['reference'],
                             reference_value)
            note = chat.expand_text(store, 'compte-a', '[[kiara-personal:' + item['id'] + '-' + '0' * 32 + ']]')
            self.assertIn('plus disponible pour ce compte', note)


if __name__ == '__main__':
    unittest.main()
