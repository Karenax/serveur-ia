"""Streaming FREDBACKUP3 archives: framing, binding, bounds and restores."""
import hashlib
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import backup_stream
from backup_stream import (HEADER, MAX_FRAME, SALT_BYTES, ARCHIVE_ID_BYTES,
                           read_archive, write_archive)

PASSWORD = 'phrase de sauvegarde de test'
BASE = Path('D:/temp') if Path('D:/temp').is_dir() else None


def frames(blob):
    position = len(HEADER) + SALT_BYTES + ARCHIVE_ID_BYTES
    length = struct.unpack('>I', blob[position:position + 4])[0]
    position += 4 + length
    starts = []
    while blob[position:position + 1] == b'R':
        size = struct.unpack('>I', blob[position + 1:position + 5])[0]
        starts.append((position, position + 5 + size))
        position += 5 + size
    return starts, position


class StreamArchiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='fred-backup-stream-', dir=BASE)
        self.base = Path(self.tmp.name)
        self.sources = self.base / 'sources'
        self.sources.mkdir()
        self.staging = self.base / 'staging'

    def tearDown(self):
        self.tmp.cleanup()

    def archive(self, entries, metadata=None, name='sauvegarde.fred'):
        target = self.base / name
        summary = write_archive(target, PASSWORD, metadata if metadata is not None else {'kind': 'test'},
                                {key: self.sources / key for key in entries})
        return target, summary

    def test_roundtrip_streams_multiframe_entries_and_returns_metadata(self):
        big = self.base / 'big.bin'
        big.write_bytes(os.urandom(2 * MAX_FRAME + 12345))
        small = self.sources / 'petit.txt'
        small.write_text('Bonjour Kiara', encoding='utf-8')
        empty = self.sources / 'vide.txt'
        empty.write_bytes(b'')
        (self.sources / 'big.bin').write_bytes(big.read_bytes())
        target = self.base / 'sauvegarde.fred'
        metadata = {'kind': 'espaces', 'created': '2026-12-20', 'counts': {'documents': 2}}
        summary = write_archive(target, PASSWORD, metadata, {
            'big.bin': self.sources / 'big.bin',
            'petit.txt': small,
            'vide.txt': empty,
        })
        self.assertEqual(summary['entries'], 3)
        self.assertEqual(summary['records'], 5)
        self.assertTrue(target.read_bytes().startswith(HEADER))
        self.assertNotIn(b'Bonjour Kiara', target.read_bytes())
        restored, paths = read_archive(target, PASSWORD, self.staging)
        self.assertEqual(restored, metadata)
        self.assertEqual(sorted(paths), ['big.bin', 'petit.txt', 'vide.txt'])
        self.assertEqual(paths['big.bin'].read_bytes(), big.read_bytes())
        self.assertEqual(paths['petit.txt'].read_text(encoding='utf-8'), 'Bonjour Kiara')
        self.assertEqual(paths['vide.txt'].read_bytes(), b'')
        self.assertEqual(paths['big.bin'].parent.parent, self.staging.resolve())
        self.assertTrue(paths['big.bin'].parent.name.startswith(backup_stream.STAGING_PREFIX))

    def test_wrong_password_is_refused_without_leaving_staging_files(self):
        (self.sources / 'a.txt').write_text('secret')
        target, _ = self.archive({'a.txt': None})
        with self.assertRaisesRegex(ValueError, 'phrase incorrecte'):
            read_archive(target, 'une autre phrase de test', self.staging)
        self.assertEqual(list(self.staging.glob(backup_stream.STAGING_PREFIX + '*')), [])

    def test_refuses_truncation_trailing_junk_and_oversized_frames(self):
        (self.sources / 'a.txt').write_text('premier')
        (self.sources / 'b.txt').write_text('second')
        target, _ = self.archive({'a.txt': None, 'b.txt': None})
        blob = target.read_bytes()
        starts, end = frames(blob)
        self.assertEqual(len(starts), 2)
        variants = {
            'troncature': blob[:-7],
            'ajout final': blob + b'junk',
            'trame trop grande': blob[:starts[0][0] + 1] + struct.pack('>I', 0x7fffffff) + blob[starts[0][0] + 5:],
        }
        for label, value in variants.items():
            with self.subTest(label):
                broken = self.base / 'broken.fred'
                broken.write_bytes(value)
                with self.assertRaises(ValueError):
                    read_archive(broken, PASSWORD, self.staging)

    def test_refuses_reordered_duplicated_and_cross_entry_records(self):
        (self.sources / 'a.txt').write_text('premier')
        (self.sources / 'b.txt').write_text('second')
        target, _ = self.archive({'a.txt': None, 'b.txt': None})
        blob = target.read_bytes()
        (first, second), end = frames(blob)
        reordered = blob[:first[0]] + blob[second[0]:second[1]] + blob[first[0]:first[1]] + blob[second[1]:]
        duplicated = blob[:end] + blob[first[0]:first[1]] + blob[end:]
        for label, value in {'réordonné': reordered, 'dupliqué': duplicated}.items():
            with self.subTest(label):
                broken = self.base / 'broken.fred'
                broken.write_bytes(value)
                with self.assertRaises(ValueError):
                    read_archive(broken, PASSWORD, self.staging)

    def test_refuses_tampered_record_and_manifest(self):
        (self.sources / 'a.txt').write_text('premier')
        target, _ = self.archive({'a.txt': None})
        blob = bytearray(target.read_bytes())
        starts, _ = frames(bytes(blob))
        start, stop = starts[0]
        blob[start + 8] ^= 0x01
        tampered = self.base / 'tampered.fred'
        tampered.write_bytes(blob)
        with self.assertRaises(ValueError):
            read_archive(tampered, PASSWORD, self.staging)
        # The manifest itself is authenticated: flipping a byte in its token fails.
        blob = bytearray(target.read_bytes())
        blob[len(HEADER) + SALT_BYTES + ARCHIVE_ID_BYTES + 9] ^= 0x01
        tampered.write_bytes(blob)
        with self.assertRaises(ValueError):
            read_archive(tampered, PASSWORD, self.staging)

    def test_rejects_unsafe_names_case_collisions_and_large_metadata(self):
        (self.sources / 'ok.txt').write_text('ok')
        target = self.base / 'x.fred'
        for entries in ({'../secret': self.sources / 'ok.txt'},
                        {'profiles/../../secret': self.sources / 'ok.txt'},
                        {'C:/secret': self.sources / 'ok.txt'},
                        {'D:\\secret': self.sources / 'ok.txt'},
                        {'CON.txt': self.sources / 'ok.txt'},
                        {'espace /fichier': self.sources / 'ok.txt'}):
            with self.subTest(entries=list(entries)):
                with self.assertRaises(ValueError):
                    write_archive(target, PASSWORD, {'kind': 'test'}, entries)
        with self.assertRaises(ValueError):
            write_archive(target, PASSWORD, {'kind': 'test'},
                          {'A.txt': self.sources / 'ok.txt', 'a.txt': self.sources / 'ok.txt'})
        with self.assertRaisesRegex(ValueError, 'trop volumineuses'):
            write_archive(target, PASSWORD, {'padding': 'x' * (backup_stream.MAX_METADATA + 1)},
                          {'ok.txt': self.sources / 'ok.txt'})
        with self.assertRaises(ValueError):
            write_archive(target, PASSWORD, ['not', 'a', 'mapping'], {'ok.txt': self.sources / 'ok.txt'})
        with self.assertRaises(ValueError):
            write_archive(target, PASSWORD, {'kind': 'test'}, {})
        self.assertFalse(target.exists())

    def test_hash_and_copy_helpers_are_bounded(self):
        source = self.base / 'source.bin'
        source.write_bytes(os.urandom(300000))
        size, digest = backup_stream.stream_hash(source, chunk=1024)
        self.assertEqual(size, 300000)
        self.assertEqual(digest, hashlib.sha256(source.read_bytes()).hexdigest())
        destination = self.base / 'copie.bin'
        copied = backup_stream.copy_stream(source, destination, chunk=1024)
        self.assertEqual(copied, size)
        self.assertEqual(destination.read_bytes(), source.read_bytes())
        with self.assertRaises(ValueError):
            backup_stream.stream_hash(source, limit=10)

    def test_record_bound_rounds_per_entry_and_refuses_oversize_before_reading(self):
        self.assertEqual(backup_stream.MAX_RECORDS,
                         -(-backup_stream.MAX_LOGICAL_BYTES // MAX_FRAME) + backup_stream.MAX_ENTRIES)
        (self.sources / 'a.txt').write_text('x')
        target, _ = self.archive({'a.txt': None})
        with patch.object(backup_stream, 'MAX_WIRE_BYTES', 64):
            with self.assertRaisesRegex(ValueError, 'trop volumineuse'):
                read_archive(target, PASSWORD, self.staging)
        self.assertEqual(list(self.staging.glob(backup_stream.STAGING_PREFIX + '*')), [])

    def test_physical_archive_bound_and_free_space_preflight(self):
        self.assertGreater(backup_stream.MAX_LOGICAL_BYTES, 80 * 1024 ** 3)
        self.assertGreater(backup_stream.MAX_WIRE_BYTES, backup_stream.MAX_LOGICAL_BYTES * 4 // 3)
        self.assertGreater(backup_stream.MAX_WIRE_BYTES, backup_stream.MAX_LOGICAL_BYTES)
        (self.sources / 'ok.txt').write_text('ok')
        with patch('backup_stream.shutil.disk_usage', return_value=type('U', (), {'free': 1})()):
            with self.assertRaisesRegex(ValueError, 'Espace disque insuffisant'):
                self.archive({'ok.txt': None})
        target, _ = self.archive({'ok.txt': None})
        with patch('backup_stream.shutil.disk_usage', return_value=type('U', (), {'free': 1})()):
            with self.assertRaisesRegex(ValueError, 'Espace disque insuffisant'):
                read_archive(target, PASSWORD, self.staging)


if __name__ == '__main__':
    unittest.main()
