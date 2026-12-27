"""Payload limits of a v3 bundle: large documents keep their read bound on write.

``conversation_media.json`` and ``personal_files.json`` are read with a 300 MiB
bound, so ``write_bundle`` must apply the same bound instead of the 4 MiB
``metadata.json`` one. Ordinary metadata stays small, and the shared bound is
exercised through the ``limit`` parameter on a tiny payload, so no test ever
writes hundreds of megabytes.
"""
import json
import tempfile
import unittest
from pathlib import Path

import backup_v3
from backup_v3 import BundleError, MAX_DOCUMENT, MAX_META, _read_json, _write_json

PHRASE = 'phrase de sauvegarde v3 pour les limites de charge utile 2026'
OVER_META = MAX_META + 4096


def media_document(size):
    return {'format': 1, 'conversations': {'a' * 32: {'titre': 'Conversation',
                                                      'notes': 'x' * size}}}


def personal_document(size):
    # A legacy (format 1) envelope: the whole document travels as one JSON entry.
    return {'format': 1, 'owners': {},
            'bundle': {'version': 1, 'owners': {}, 'contenu': 'y' * size},
            'excluded': {'temporary': 0, 'blocked': 0, 'links': 0}}


class PayloadLimitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='fred-backup-v3-limites-')
        self.home = Path(self.tmp.name)
        self.work = self.home / 'travail'
        self.work.mkdir()
        self.workspace = self.work / 'workspace.sqlite3'
        self.workspace.write_bytes(b'SQLite format 3\0' + b'0' * 4096)
        self.staging = self.home / 'staging'

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, media, personal, name='bundle.fredbackup3', extras=None):
        files = {'workspace': self.workspace,
                 'conversation_media': media,
                 'personal_files': personal}
        return backup_v3.write_bundle(
            self.home / name, PHRASE, {'version': 1, 'files': files},
            {} if extras is None else extras, {}, '2026-12-27T00:00:00Z',
            'test', self.staging)

    def test_documents_above_the_metadata_bound_survive_a_round_trip(self):
        self.assertGreater(MAX_DOCUMENT, MAX_META)
        media = media_document(OVER_META)
        personal = personal_document(OVER_META)
        self.assertGreater(len(backup_v3._canonical_json(media)), MAX_META)
        self.assertGreater(len(backup_v3._canonical_json(personal)), MAX_META)
        written = self.write(media, personal)
        self.assertLessEqual(written['metadata_bytes'], MAX_META)
        self.assertGreater(written['bytes'], 2 * MAX_META)
        duplicate = self.write(media, personal, name='copie.fredbackup3')
        self.assertEqual(duplicate['sha256'], written['sha256'])
        bundle = backup_v3.read_bundle(self.home / 'bundle.fredbackup3', PHRASE,
                                       self.home / 'lecture')
        package = bundle['package']['files']
        self.assertEqual(package['conversation_media'], media)
        self.assertEqual(package['personal_files'], personal)
        self.assertEqual(Path(bundle['staging']).name,
                         Path(package['workspace']).parent.name)

    def test_ordinary_metadata_still_obeys_the_small_bound(self):
        oversized = {'derniers-reglages-valides.json': {'contenu': 'z' * OVER_META}}
        with self.assertRaisesRegex(BundleError, 'trop volumineuses'):
            self.write(media_document(0), personal_document(0), extras=oversized)
        self.assertFalse((self.home / 'bundle.fredbackup3').exists())

    def test_write_json_bound_is_a_parameter(self):
        path = self.work / 'limite.json'
        with self.assertRaisesRegex(BundleError, 'trop volumineuses'):
            _write_json(path, {'contenu': 'w' * 2048}, limit=1024)
        self.assertFalse(path.exists())
        value = {'contenu': 'w' * 2048}
        _write_json(path, value, limit=MAX_META)
        self.assertEqual(_read_json(path, limit=MAX_META), value)
        self.assertEqual(json.loads(path.read_text(encoding='utf-8')), value)
        with self.assertRaisesRegex(BundleError, 'trop volumineuses'):
            _read_json(path, limit=1024)


if __name__ == '__main__':
    unittest.main()
