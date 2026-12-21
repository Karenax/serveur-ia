"""Mes fichiers storage: identities, scans, versions, trash and quotas."""

import hashlib
import io
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

from types import SimpleNamespace
from unittest.mock import patch

from personal_files import (CapacityExceeded, DefenderScanner, Denied, FileMissing, IncompleteTransfer,
                            IntegrityFailure, NameConflict, PayloadTooLarge, PersonalFiles,
                            QuotaExceeded, ScanBlocked, ScanUnavailable, VersionConflict,
                            valid_name)

ROOT = Path(os.environ.get('KIARA_PERSONAL_TEST_TMP', r'D:\temp'))


class Scanner:
    def __init__(self, verdict='clean', during=None):
        self.verdict = verdict
        self.during = during
        self.calls = []

    def scan(self, path):
        self.calls.append(Path(path))
        if self.during is not None:
            self.during()
        return self.verdict


def no_acl(path):
    return None


def body(value):
    return io.BytesIO(value)


class PersonalFilesTests(unittest.TestCase):
    def setUp(self):
        ROOT.mkdir(parents=True, exist_ok=True)
        self.temp = Path(tempfile.mkdtemp(prefix='kiara-personal-', dir=str(ROOT)))
        self.addCleanup(shutil.rmtree, self.temp, True)
        self.active = {'alice', 'bob'}
        self.scanner = Scanner()
        self.files = PersonalFiles(self.temp, self.owner, scanner=self.scanner, acl=no_acl,
                                   max_versions=5)

    def owner(self, name):
        return name in self.active

    def upload(self, name, data=b'contenu', owner='alice', folder=None, **fields):
        return self.files.upload(owner, folder, name, body(data), len(data), **fields)

    def test_upload_list_download_and_owner_isolation(self):
        data = b'\x00\x01contenu inconnu'
        item = self.upload('plan.xyz', data)
        self.assertEqual(item['name'], 'plan.xyz')
        self.assertEqual(item['size'], len(data))
        listing = self.files.list('alice')
        self.assertEqual([row['name'] for row in listing['items']], ['plan.xyz'])
        self.assertEqual(listing['usage']['used'], len(data))
        self.assertEqual(self.files.list('bob')['items'], [])
        record = self.files.open_version('alice', item['id'])
        self.assertEqual(record['path'].read_bytes(), b'\x00\x01contenu inconnu')
        self.assertEqual(record['sha256'], hashlib.sha256(b'\x00\x01contenu inconnu').hexdigest())
        with self.assertRaises(FileMissing):
            self.files.open_version('bob', item['id'])

    def test_folder_tree_move_paths_and_windows_names(self):
        inbox = self.files.create_folder('alice', None, 'Documents')
        nested = self.files.create_folder('alice', inbox['id'], 'Contrats')
        item = self.upload('devis.pdf', folder=nested['id'])
        moved = self.files.move('alice', item['id'], inbox['id'], expected=item['revision'])
        self.assertEqual(moved['parent'], inbox['id'])
        listing = self.files.list('alice', inbox['id'])
        self.assertEqual(listing['path'], [{'id': inbox['id'], 'name': 'Documents'}])
        self.assertEqual([row['name'] for row in listing['items']], ['Contrats', 'devis.pdf'])
        renamed = self.files.rename('alice', item['id'], 'devis-final.pdf', expected=moved['revision'])
        self.assertEqual(renamed['name'], 'devis-final.pdf')
        with self.assertRaises(ValueError):
            self.files.move('alice', inbox['id'], nested['id'])
        for bad in ('CON', 'a/b', 'point.', 'question?', '..', ''):
            with self.assertRaises(ValueError):
                valid_name(bad)

    def test_trash_restore_purge_and_quota(self):
        folder = self.files.create_folder('alice', None, 'Archives')
        item = self.upload('note.txt', folder=folder['id'])
        self.files.trash('alice', folder['id'])
        self.assertEqual(self.files.list('alice')['items'], [])
        self.assertEqual(len(self.files.list('alice', trash=True)['items']), 2)
        with self.assertRaises(FileMissing):
            self.files.open_version('alice', item['id'])
        self.files.restore('alice', folder['id'])
        self.assertEqual(self.files.open_version('alice', item['id'])['size'], 7)
        self.files.purge('alice', folder['id'])
        with self.assertRaises(FileMissing):
            self.files.open_version('alice', item['id'])
        self.assertEqual(self.files.usage('alice')['used'], 0)
        self.assertEqual(list((self.temp / 'donnees-clients' / 'alice' / 'fichiers-personnels'
                               / 'blobs').iterdir()), [])

    def test_parent_trashed_during_scan_keeps_no_new_file_or_blob(self):
        folder = self.files.create_folder('alice', None, 'Entrants')
        self.scanner.during = lambda: self.files.trash('alice', folder['id'])
        with self.assertRaises(FileMissing):
            self.upload('a.txt', folder=folder['id'])
        self.assertEqual(self.files.usage('alice')['used'], 0)
        self.assertEqual(list((self.files.root('alice') / 'blobs').iterdir()), [])

    def test_restore_parent_preserves_earlier_trash_and_maintenance_expires_it(self):
        folder = self.files.create_folder('alice', None, 'Archives')
        old = self.upload('ancien.txt', folder=folder['id'])
        self.files.trash('alice', old['id'])
        self.files.trash('alice', folder['id'])
        self.files.restore('alice', folder['id'])
        self.assertEqual(self.files.list('alice', folder['id'])['items'], [])
        with self.files._db('alice') as db:
            db.execute('UPDATE files SET trashed=1 WHERE id=?', (old['id'],))
        self.files.maintain_trash(lambda: ['alice'])
        self.assertEqual(self.files.list('alice', trash=True)['items'], [])
        self.assertEqual(self.files.usage('alice')['used'], 0)

    def test_scanner_verdicts_never_publish(self):
        self.scanner.verdict = 'infected'
        with self.assertRaises(ScanBlocked):
            self.upload('virus.txt', b'faux test inoffensif')
        self.assertEqual(self.files.list('alice')['items'], [])
        with self.files._db('alice') as db:
            self.assertEqual(db.execute('SELECT reason FROM rejections').fetchone()[0], 'threat')
            self.assertEqual(db.execute('SELECT COUNT(*) FROM versions').fetchone()[0], 0)
        self.scanner.verdict = 'indeterminate'
        with self.assertRaises(ScanUnavailable):
            self.upload('inconnu.bin')
        temp = self.temp / 'donnees-clients' / 'alice' / 'fichiers-personnels' / 'temp'
        self.assertEqual(list(temp.iterdir()), [])
        self.assertEqual(self.files.list('alice')['items'], [])

    def test_failed_replace_preserves_previous_version(self):
        first = self.upload('rapport.txt', b'version un')
        self.scanner.verdict = 'indeterminate'
        with self.assertRaises(ScanUnavailable):
            self.upload('rapport.txt', b'version deux', expected=first['version'], replace=True)
        current = self.files.list('alice')['items'][0]
        self.assertEqual(current['version'], first['version'])
        self.assertEqual(self.files.open_version('alice', first['id'])['path'].read_bytes(), b'version un')

    def test_revocation_during_scan_blocks_publication(self):
        def revoke():
            self.active.discard('alice')
        self.scanner.during = revoke
        with self.assertRaises(Denied):
            self.upload('secret.txt', b'contenu')
        self.active.add('alice')
        self.assertEqual(self.files.list('alice')['items'], [])
        temp = self.temp / 'donnees-clients' / 'alice' / 'fichiers-personnels' / 'temp'
        self.assertEqual(list(temp.iterdir()), [])

    def test_explicit_and_concurrent_replace(self):
        first = self.upload('cahier.txt', b'v1')
        with self.assertRaises(NameConflict):
            self.upload('cahier.txt', b'v2')
        with self.assertRaises(VersionConflict):
            self.upload('cahier.txt', b'v2', replace=True)
        second = self.upload('cahier.txt', b'v2', expected=first['version'], replace=True)
        self.assertNotEqual(second['version'], first['version'])
        old = self.files.open_version('alice', first['id'], first['version'])
        self.assertEqual(old['path'].read_bytes(), b'v1')
        self.assertEqual(self.files.open_version('alice', first['id'])['path'].read_bytes(), b'v2')

        results = []
        barrier = threading.Barrier(2)

        def replace():
            barrier.wait()
            try:
                results.append(self.upload('cahier.txt', b'v3', expected=second['version'], replace=True))
            except VersionConflict as error:
                results.append(error)

        threads = [threading.Thread(target=replace) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(10)
        self.assertEqual(len(results), 2)
        self.assertEqual(sum(isinstance(value, VersionConflict) for value in results), 1)
        winner = next(value for value in results if not isinstance(value, VersionConflict))
        self.assertEqual(self.files.open_version('alice', first['id'])['path'].read_bytes(), b'v3')
        self.assertEqual(winner['version'], self.files.list('alice')['items'][0]['version'])

    def test_quota_limits_and_incomplete_transfer(self):
        self.files = PersonalFiles(self.temp, self.owner, scanner=self.scanner, acl=no_acl,
                                   quota_bytes=5, max_file_bytes=20)
        with self.assertRaises(PayloadTooLarge):
            self.upload('gros.bin', b'x' * 21)
        with self.assertRaises(QuotaExceeded):
            self.files.upload('alice', None, 'moyen.bin', body(b'12345678'), 8)
        with self.assertRaises(IncompleteTransfer):
            self.files.upload('alice', None, 'court.bin', body(b'abc'), 4)
        temp = self.temp / 'donnees-clients' / 'alice' / 'fichiers-personnels' / 'temp'
        self.assertEqual(list(temp.iterdir()), [])
        self.assertEqual(self.files.list('alice')['items'], [])

    def test_default_capacity_follows_the_private_space_policy(self):
        self.assertEqual(PersonalFiles.QUOTA_BYTES, 20 * 1024 ** 3)
        self.assertEqual(PersonalFiles.CAPACITY_BYTES, 80 * 1024 ** 3)
        self.assertIsNone(self.files.max_file_bytes)

    def test_large_declared_length_is_checked_before_reading(self):
        class Unreadable:
            def read(self, size=-1):
                raise AssertionError('le corps ne doit pas être lu')

        files = PersonalFiles(self.temp, self.owner, scanner=self.scanner, acl=no_acl,
                              quota_bytes=5)
        with patch('personal_files.shutil.disk_usage') as usage:
            usage.return_value = SimpleNamespace(free=10 * 1024 ** 3)
            with self.assertRaises(QuotaExceeded):
                files.upload('alice', None, 'volumineux.bin', Unreadable(), 64 * 1024 ** 2 + 1)
            with self.assertRaises(IncompleteTransfer):
                files.upload('alice', None, 'négatif.bin', Unreadable(), -1)
            with self.assertRaises(IncompleteTransfer):
                files.upload('alice', None, 'type.bin', Unreadable(), True)

    def test_real_free_space_is_reserved_before_transfer(self):
        class Unreadable:
            def read(self, size=-1):
                raise AssertionError('le corps ne doit pas être lu')

        with patch('personal_files.shutil.disk_usage') as usage:
            usage.return_value = SimpleNamespace(free=3)
            with self.assertRaises(CapacityExceeded):
                self.files.upload('alice', None, 'plein.bin', Unreadable(), 4)
        self.assertEqual(self.files.list('alice')['items'], [])

    def test_integrity_is_checked_before_download(self):
        item = self.upload('intègre.txt', b'contenu fiable')
        with self.files._db('alice') as db:
            row = db.execute('SELECT file_id, blob FROM versions WHERE file_id=?', (item['id'],)).fetchone()
        blob = (self.temp / 'donnees-clients' / 'alice' / 'fichiers-personnels'
                / 'blobs' / row['file_id'] / row['blob'])
        blob.write_bytes(b'contenu faux!!')
        with self.assertRaises(IntegrityFailure):
            self.files.open_version('alice', item['id'])

    def test_versions_are_immutable_and_manifest_stable(self):
        first = self.upload('contrat.txt', b'v1')
        second = self.upload('contrat.txt', b'v2', expected=first['version'], replace=True)
        self.files.rename('alice', first['id'], 'contrat-2026.txt', expected=second['revision'])
        self.assertEqual(self.files.open_version('alice', first['id'], first['version'])['sha256'],
                         hashlib.sha256(b'v1').hexdigest())
        self.assertEqual(self.files.open_version('alice', first['id'], second['version'])['sha256'],
                         hashlib.sha256(b'v2').hexdigest())
        manifest = self.files.manifest('alice')
        self.assertEqual({row['version'] for row in manifest}, {first['version'], second['version']})
        self.assertTrue(all(len(row['sha256']) == 64 for row in manifest))
        with self.assertRaises(FileMissing):
            self.files.open_version('alice', first['id'], 'f' * 32)

    def test_attachment_resolution_read_and_exact_search(self):
        first = self.upload('devis.txt', b'devis prive')
        folder = self.files.create_folder('alice', None, 'Archives')
        self.files.upload('alice', folder['id'], 'rapport.txt',
                          body(b'rapport un'), len(b'rapport un'))
        other = self.upload('rapport.txt', b'rapport deux')
        composite = first['id'] + '-' + first['version']
        record = self.files.resolve('alice', composite)
        self.assertEqual(record['name'], 'devis.txt')
        self.assertEqual(record['version'], first['version'])
        self.assertEqual(record['reference'], composite)
        self.assertEqual(self.files.resolve('alice', first['version'])['name'], 'devis.txt')
        self.assertEqual(self.files.read('alice', first['version'], max_bytes=100), b'devis prive')
        with self.assertRaises(Denied):
            self.files.read('alice', first['version'], max_bytes=3)
        matches = self.files.search('alice', 'rapport.txt')
        self.assertEqual(len(matches), 2)
        self.assertEqual({row['name'] for row in matches}, {'rapport.txt'})
        self.assertEqual(self.files.search('alice', 'RAPPORT.TXT'), matches)
        self.assertEqual(self.files.search('alice', 'devis.txt')[0]['version'], first['version'])
        self.assertEqual(self.files.search('bob', 'rapport.txt'), [])
        with self.assertRaises(FileMissing):
            self.files.resolve('alice', 'f' * 32)
        with self.assertRaises(FileMissing):
            self.files.resolve('alice', other['id'] + '-' + first['version'])
        self.files.trash('alice', first['id'])
        with self.assertRaises(Denied):
            self.files.resolve('alice', first['version'])

    def test_scanner_modification_is_rejected_before_publication(self):
        def corrupt(path):
            Path(path).write_bytes(b'contenu altere pendant le scan')
        self.scanner.during = lambda: corrupt(self.scanner.calls[-1])
        with self.assertRaises(IntegrityFailure):
            self.upload('altere.txt', b'contenu attendu')
        self.assertEqual(self.files.list('alice')['items'], [])
        temp = self.temp / 'donnees-clients' / 'alice' / 'fichiers-personnels' / 'temp'
        self.assertEqual(list(temp.iterdir()), [])

    def test_defender_exit_codes_need_usable_evidence(self):
        scanner = DefenderScanner(executable='MpCmdRun.exe')
        cases = [
            (SimpleNamespace(returncode=0, stdout='Scan finished.', stderr=''), 'clean'),
            (SimpleNamespace(returncode=0, stdout='Remediation completed.', stderr=''), 'indeterminate'),
            (SimpleNamespace(returncode=0, stdout='Threat information:\nTrojan', stderr=''), 'infected'),
            (SimpleNamespace(returncode=2, stdout='', stderr=''), 'indeterminate'),
            (SimpleNamespace(returncode=2, stdout='Scan error 0x80070005', stderr=''), 'indeterminate'),
            (SimpleNamespace(returncode=2, stdout='Threat information:\nTrojan', stderr=''), 'infected'),
            (SimpleNamespace(returncode=1, stdout='', stderr=''), 'indeterminate'),
        ]
        for done, expected in cases:
            with self.subTest(done=done):
                with patch('personal_files.subprocess.run', return_value=done):
                    self.assertEqual(scanner.scan('ignore.bin'), expected)
        with patch('personal_files.subprocess.run',
                   side_effect=subprocess.TimeoutExpired('MpCmdRun.exe', 1)):
            self.assertEqual(scanner.scan('ignore.bin'), 'indeterminate')

    def test_links_are_refused_up_to_the_blob(self):
        item = self.upload('protege.txt', b'contenu protege')
        personal = self.temp / 'donnees-clients' / 'alice' / 'fichiers-personnels'
        folder = personal / 'blobs' / item['id']
        outside = self.temp / 'hors-blobs'
        outside.mkdir()
        shutil.copyfile(folder / item['version'], outside / item['version'])
        shutil.move(str(folder), str(self.temp / 'blobs-origine'))
        done = subprocess.run(['cmd', '/c', 'mklink', '/J', str(folder), str(outside)],
                              capture_output=True, text=True)
        if done.returncode != 0:
            shutil.move(str(self.temp / 'blobs-origine'), str(folder))
            self.skipTest('Jonction indisponible sur ce poste.')
        try:
            with self.assertRaises(Denied):
                self.files.open_version('alice', item['id'])
        finally:
            os.rmdir(folder)
            shutil.move(str(self.temp / 'blobs-origine'), str(folder))

    def test_links_and_junctions_are_refused(self):
        base = self.temp / 'donnees-clients' / 'alice'
        base.mkdir(parents=True)
        outside = self.temp / 'hors-dossier'
        outside.mkdir()
        link = base / 'fichiers-personnels'
        done = subprocess.run(['cmd', '/c', 'mklink', '/J', str(link), str(outside)],
                              capture_output=True, text=True)
        if done.returncode != 0:
            self.skipTest('Jonction indisponible sur ce poste.')
        self.addCleanup(lambda: link.exists() and os.rmdir(link))
        with self.assertRaisesRegex(ValueError, 'liens et jonctions'):
            self.files.root('alice')
        self.assertFalse(any(outside.iterdir()))


if __name__ == '__main__':
    unittest.main()
