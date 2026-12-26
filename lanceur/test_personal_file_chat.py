"""Conversations reads of Mes fichiers stay bounded, owned and out of history.

Every fixture is disposable under D:\\temp. The real storage is exercised for
streaming, versions and ownership; document parsers run in the isolated worker
with real pypdf/python-docx, never with a client path.
"""

import io
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'shared'))

import personal_file_chat as chat

ROOT = Path(os.environ.get('KIARA_PERSONAL_TEST_TMP', r'D:\temp'))
REF = 'a' * 32
OTHER = 'b' * 32


class Service:
    """Store exposing only ``read``: the historical test seam is preserved."""

    def __init__(self):
        self.calls = []
        self.data = b'Contenu utile'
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
        return self.data

    def search(self, owner, name):
        self.calls.append(('search', owner, name))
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


def minimal_pdf(text='Contenu PDF lisible'):
    """A tiny valid PDF, built with exact offsets so strict parsing succeeds."""
    stream = f'BT /F1 18 Tf 72 720 Td ({text}) Tj ET'
    objects = [
        '<< /Type /Catalog /Pages 2 0 R >>',
        '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R '
        '/Resources << /Font << /F1 5 0 R >> >> >>',
        f'<< /Length {len(stream)} >>\nstream\n{stream}\nendstream',
        '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
    ]
    output = bytearray(b'%PDF-1.4\n')
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(output))
        output += f'{number} 0 obj\n{body}\nendobj\n'.encode('latin-1')
    xref = len(output)
    output += f'xref\n0 {len(objects) + 1}\n'.encode()
    output += b'0000000000 65535 f \n'
    for offset in offsets:
        output += f'{offset:010d} 00000 n \n'.encode()
    output += (f'trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n'
               f'startxref\n{xref}\n%%EOF\n').encode()
    return bytes(output)


class PersonalFileChatTests(unittest.TestCase):
    def setUp(self):
        self.service = Service()
        self.controller = Controller(self.service)

    def test_read_middle_at_character_position(self):
        raw = ("é" * 250 + "milieu" + "z" * 80).encode()
        part = chat._stream(io.BytesIO(raw), len(raw), 6, "utf-8", 0, 250)
        self.assertIn("milieu", part)
        self.assertIn("257", part)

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

    def test_trashed_blocked_pending_and_invalid_metadata_fail_closed(self):
        cases = [
            {'name': 'x.txt', 'reference': REF, 'trashed_at': '2026-12-06'},
            {'name': 'x.txt', 'reference': REF, 'scan': 'blocked'},
            {'name': 'x.txt', 'reference': REF, 'scan': {'state': 'pending'}},
            {'name': 'x.txt', 'reference': REF, 'scan': 'error'},
            {'name': 'x.txt', 'reference': REF, 'size_bytes': -1},
            {'name': 'x.txt', 'reference': REF, 'size_bytes': '12'},
            {'name': 'x.txt', 'reference': OTHER},
            {'name': 'x.txt', 'reference': 'chemin/relatif'},
            {'name': '', 'reference': REF},
        ]
        for metadata in cases:
            with self.subTest(metadata=metadata):
                self.service.items[REF] = metadata
                with self.assertRaises(chat.PersonalFilesError):
                    chat.resolve(self.controller, 'compte-a', REF)

    def test_a_file_above_two_megabytes_is_no_longer_refused_by_metadata(self):
        self.service.items[REF] = {'name': 'gros.txt', 'reference': REF,
                                   'size_bytes': 3 * 1024 * 1024, 'scan': 'clean'}
        metadata = chat.resolve(self.controller, 'compte-a', REF)
        self.assertEqual(metadata['size_bytes'], 3 * 1024 * 1024)
        # Reading stays available through the legacy seam; the budget truncates.
        _, text = chat.attach_text(self.controller, 'compte-a', REF, limit=5)
        self.assertTrue(text.startswith('Cont'))
        self.assertIn('omis', text)

    def test_unsupported_format_stays_downloadable_and_is_reported(self):
        self.service.items[REF] = {'name': 'archive.zip', 'reference': REF, 'scan': 'clean'}
        self.service.data = b'PK\x03\x04\x00\x01binaire'
        expanded = chat.expand_text(self.controller, 'compte-a',
                                    '[[kiara-personal:' + REF + ']]')
        self.assertIn('extracteur sûr', expanded)
        self.assertIn('téléchargeable', expanded)
        self.assertIn('archive.zip', expanded)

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

    def test_personal_name_may_reach_two_hundred_and_fifty_five_characters(self):
        name = 'a' * 251 + '.txt'
        self.service.items[REF] = {'name': name, 'reference': REF, 'scan': 'clean'}
        self.assertEqual(chat.resolve(self.controller, 'compte-a', REF)['name'], name)
        with self.assertRaises(chat.Denied):
            chat.resolve_named(self.controller, 'compte-a', name + 'a')


class Scanner:
    def scan(self, path):
        return 'clean'


def no_acl(path):
    return None


class RealServiceTest(unittest.TestCase):
    """Streaming and parsing against the real lot 1 storage, isolated in D:\\temp."""

    def setUp(self):
        ROOT.mkdir(parents=True, exist_ok=True)
        self.temp = Path(tempfile.mkdtemp(prefix='kiara-chat-extract-', dir=str(ROOT)))
        self.addCleanup(shutil.rmtree, self.temp, True)
        from personal_files import PersonalFiles
        self.service = PersonalFiles(self.temp, lambda owner: True, scanner=Scanner(),
                                     acl=no_acl)
        self.store = type('Store', (), {})()
        self.store.personal_files = self.service

    def upload(self, name, data, owner='compte-a'):
        return self.service.upload(owner, None, name, io.BytesIO(data), len(data))

    @staticmethod
    def reference(item):
        return item['id'] + '-' + item['version']

    def test_large_utf8_file_is_streamed_and_excerpted(self):
        head = 'PREMIERE LIGNE\n'
        body = ''.join('Ligne %06d — caractères accentués et emoji 😀\n' % index
                       for index in range(70_000))
        tail = 'DERNIERE LIGNE\n'
        payload = (head + body + tail).encode('utf-8')
        self.assertGreater(len(payload), 2 * 1024 * 1024)
        item = self.upload('journal.txt', payload)
        metadata, text = chat.attach_text(self.store, 'compte-a', self.reference(item),
                                          limit=5_000)
        self.assertEqual(metadata['size_bytes'], len(payload))
        self.assertLess(len(text), 5_100)
        self.assertIn('PREMIERE LIGNE', text)
        self.assertIn('DERNIERE LIGNE', text)
        self.assertIn('caractères omis', text)

    def test_large_utf8_file_expands_in_a_turn_without_size_refusal(self):
        payload = ('ligne de journal\n' * 130_000).encode('utf-8')
        item = self.upload('volume.log', payload)
        expanded = chat.expand_text(self.store, 'compte-a',
                                    'Lis [[kiara-personal:' + self.reference(item) + ']]')
        self.assertIn('Pièce jointe Mes fichiers : volume.log', expanded)
        self.assertIn('caractères omis', expanded)
        self.assertNotIn('2 Mo', expanded)

    def test_arbitrary_binary_is_attached_with_an_explicit_status(self):
        payload = bytes(range(256)) * 40
        item = self.upload('archive.bin', payload)
        expanded = chat.expand_text(self.store, 'compte-a',
                                    'Lis [[kiara-personal:' + self.reference(item) + ']]')
        self.assertIn('archive.bin', expanded)
        self.assertIn('extracteur sûr', expanded)
        self.assertIn('téléchargeable', expanded)

    def test_unknown_extension_with_text_is_recognised(self):
        item = self.upload('notes.perso', 'Réunion du lundi\nDécisions prises'.encode('utf-8'))
        _, text = chat.attach_text(self.store, 'compte-a', self.reference(item))
        self.assertIn('Décisions prises', text)

    def test_utf16_text_with_bom_is_decoded(self):
        item = self.upload('compte.ini', 'clé = valeur\n'.encode('utf-16'))
        _, text = chat.attach_text(self.store, 'compte-a', self.reference(item))
        self.assertIn('clé = valeur', text)

    def test_pdf_is_parsed_in_the_isolated_worker(self):
        item = self.upload('note.pdf', minimal_pdf())
        _, text = chat.attach_text(self.store, 'compte-a', self.reference(item))
        self.assertIn('Contenu PDF lisible', text)

    def test_docx_is_parsed_in_the_isolated_worker(self):
        try:
            from docx import Document
        except ImportError:
            self.skipTest('python-docx indisponible')
        document = Document()
        document.add_paragraph('Contenu DOCX lisible')
        buffer = io.BytesIO()
        document.save(buffer)
        item = self.upload('note.docx', buffer.getvalue())
        _, text = chat.attach_text(self.store, 'compte-a', self.reference(item))
        self.assertIn('Contenu DOCX lisible', text)

    def test_pdf_continuation_reads_the_same_version(self):
        source = 'Premiere partie. Deuxieme partie. Preuve finale.'
        item = self.upload('long.pdf', minimal_pdf(source))
        ref = self.reference(item)
        _, first = chat.attach_text(self.store, 'compte-a', ref, limit=17)
        self.assertIn('Lire à partir du caractère 18', first)
        _, second = chat.attach_text(self.store, 'compte-a', ref, limit=17, offset=17)
        _, last = chat.attach_text(self.store, 'compte-a', ref, limit=17, offset=34)
        self.assertEqual(first.split('\n')[0] + second.split('\n')[0] + last, source)
        with self.assertRaises(chat.Denied):
            chat.attach_text(self.store, 'compte-b', ref, limit=17, offset=17)

    def test_xlsx_uses_the_available_safe_extractor(self):
        try:
            import openpyxl
        except ImportError:
            self.skipTest('openpyxl indisponible')
        workbook = openpyxl.Workbook()
        workbook.active.append(['Libellé', 'Montant'])
        workbook.active.append(['Devis fictif', 42])
        buffer = io.BytesIO()
        workbook.save(buffer)
        workbook.close()
        item = self.upload('suivi.xlsx', buffer.getvalue())
        _, text = chat.attach_text(self.store, 'compte-a', self.reference(item))
        self.assertIn('Devis fictif', text)

    def test_office_windows_include_tables_and_preserve_order(self):
        try:
            from docx import Document
            from openpyxl import Workbook
            from pptx import Presentation
            from pptx.util import Inches
        except ImportError as error:
            self.skipTest(str(error))
        doc = Document()
        doc.add_paragraph('Début')
        doc.add_table(rows=1, cols=1).cell(0, 0).text = 'Contradiction'
        doc.add_paragraph('Fin')
        workbook = Workbook()
        workbook.active.title = 'Ordres'
        workbook.active.append(['Début'])
        workbook.active.append(['Fin'])
        deck = Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        table = slide.shapes.add_table(1, 2, 0, 0, Inches(2), Inches(1)).table
        table.cell(0, 0).text, table.cell(0, 1).text = 'Début', 'Fin'
        for name, file, expected in [('a.docx', doc, 'Début\nContradiction\nFin'),
                                     ('b.xlsx', workbook, '--- Ordres ---\nDébut\nFin'),
                                     ('c.pptx', deck, 'Début | Fin')]:
            with self.subTest(name=name):
                buffer = io.BytesIO()
                file.save(buffer)
                ref = self.reference(self.upload(name, buffer.getvalue()))
                first = chat.attach_text(self.store, 'compte-a', ref, limit=8)[1]
                self.assertIn('Lire à partir du caractère 9', first)
                last = chat.attach_text(self.store, 'compte-a', ref, limit=100, offset=8)[1]
                self.assertEqual(first[:8] + last, expected)

    def test_missing_version_file_fails_closed_with_an_explicit_error(self):
        record = {'path': self.temp / 'absent.txt', 'size': 12, 'sha256': 'b' * 64}
        with self.assertRaises(chat.PersonalFilesError) as raised:
            chat._read_record({'name': 'absent.txt', 'reference': 'a' * 32}, record, 100, None)
        self.assertIn('plus disponible', str(raised.exception))

    def test_other_account_and_stale_version_are_refused(self):
        item = self.upload('secret.txt', b'contenu reserve')
        with self.assertRaises(chat.Denied):
            chat.attach_text(self.store, 'compte-b', self.reference(item))
        replacement = self.service.upload(
            'compte-a', None, 'secret.txt', io.BytesIO(b'deuxieme version'),
            len(b'deuxieme version'), expected=item['version'], replace=True)
        _, old = chat.attach_text(self.store, 'compte-a', self.reference(item))
        self.assertEqual(old, 'contenu reserve')
        _, newest = chat.attach_text(self.store, 'compte-a', self.reference(replacement))
        self.assertEqual(newest, 'deuxieme version')
        forged = item['id'] + '-' + self.upload('autre.txt', b'autre').get('version')
        with self.assertRaises(chat.Denied):
            chat.attach_text(self.store, 'compte-a', forged)


if __name__ == '__main__':
    unittest.main()
