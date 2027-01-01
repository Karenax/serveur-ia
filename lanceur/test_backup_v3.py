"""Forced, small v3 (FREDBACKUP3) round trips, tamper refusal and rollback.

These tests never create large files: forcing the streamed route on a tiny
fixture exercises the normal creation, verification, secondary copy, preview
and restoration path without touching production data.
"""
import copy
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from app import Controller
from backups import BackupManager, STREAM_HEADER, HEADER, LEGACY_HEADER
from core import read_json, write_json, validate
from operations import cipher
from restoration import recover
from wg_crypto import protect

PHRASE = 'phrase de récupération v3 de test uniquement 2026'


class V3BackupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='fred-backup-v3-')
        self.home = Path(self.tmp.name)
        self.c = Controller(self.home, include_legacy=False)
        self.b = self.c.operations.backups
        self.b.force_v3 = True
        self.c.wireguard.configure({'public_host': '127.0.0.1', 'listen_port': 51820})
        access = self.c.remote.issue('Appareil v3 de test')
        self.owner = access['id']
        self.profile = self.c.wireguard.new_peer(access)
        saved = self.c.wireguard.directory / 'profils-restaures.dpapi'
        saved.write_bytes(protect(json.dumps({self.owner: self.profile}).encode()))
        self.c.remote.accounts.configure(
            {'id': self.owner, 'username': 'v3user', 'password': 'mot de passe v3 de test'},
            self.c.remote.metadata()['clients'])
        self.w = self.c.remote.workspace
        self.project = 'a' * 32
        self.document = 'b' * 32
        self.original = 'Document v3 original café été'.encode()
        with self.w.db() as db:
            db.execute('INSERT INTO projects(id,owner,title,instructions,revision,updated) VALUES(?,?,?,?,?,?)',
                       (self.project, self.owner, 'Projet v3', 'Instructions', 1, time.time()))
            db.execute('INSERT INTO documents VALUES(?,?,?,?,?,?,?,?,?)',
                       (self.document, self.owner, self.project, 'Original',
                        self.original.decode(), self.original, 'txt', 1, time.time()))
        # The removed Hermes tree is an ordinary local folder now: it must be
        # neither captured nor restored, and no Hermes counter may be exposed.
        self.root = self.home / 'hermes-fred'
        self.memory = self.root / 'profiles' / ('fred-' + self.owner) / 'memories' / 'USER.md'
        self.memory.parent.mkdir(parents=True)
        self.memory.write_text('Préférence v3 avant sauvegarde', encoding='utf-8')
        (self.root / 'config.yaml').write_text('fixture: v3\n', encoding='utf-8')
        write_json(self.home / 'derniers-reglages-valides.json', self.c.settings())
        self.settings_saved = read_json(self.home / 'derniers-reglages-valides.json')

    def tearDown(self):
        self.b.close()
        self.c.remote.workspace.shutdown()
        self.tmp.cleanup()

    def header(self, path):
        with Path(path).open('rb') as stream:
            return stream.read(11)

    def document_title(self):
        with self.w.db() as db:
            return db.execute('SELECT title FROM documents WHERE id=?', (self.document,)).fetchone()[0]

    def test_forced_v3_create_verify_secondary_and_restore(self):
        secondary = self.home / 'seconde-copie'
        self.b.configure({'secondary_destination': str(secondary)})
        result = self.b.create(PHRASE)
        record = next(r for r in self.b.data['catalog'] if r['id'] == result['id'])
        self.assertEqual(record['version'], 3)
        self.assertEqual(self.header(result['file']), STREAM_HEADER)
        self.assertEqual(record['secondary']['status'], 'copied')
        copy_path = secondary / Path(result['file']).name
        self.assertTrue(copy_path.is_file())
        self.assertEqual(hashlib.sha256(copy_path.read_bytes()).hexdigest(), record['sha256'])
        inspected = self.b.inspect({'id': result['id'], 'password': PHRASE})
        self.assertEqual(inspected['format'], 3)
        self.assertEqual(inspected['summary']['version'], 3)
        self.assertEqual(inspected['summary']['counts']['documents'], 1)
        self.assertNotIn('hermes_files', inspected['summary']['counts'])
        self.b.release_extraction()
        with self.w.db() as db:
            db.execute("UPDATE documents SET title='Modifié après sauvegarde' WHERE id=?", (self.document,))
        self.memory.write_text('Préférence v3 après sauvegarde', encoding='utf-8')
        # The backup must carry the last valid settings, not the current file:
        # overwrite it with another *valid* document before restoring.
        altered = copy.deepcopy(self.settings_saved)
        altered['history_slots'] = 1 if self.settings_saved['history_slots'] != 1 else 2
        self.assertEqual(validate(altered), altered)
        self.assertNotEqual(altered, self.settings_saved)
        write_json(self.home / 'derniers-reglages-valides.json', altered)
        restored = self.c.operations.restore({'file': result['file'], 'password': PHRASE})
        self.assertEqual(self.document_title(), 'Original')
        self.assertEqual(read_json(self.home / 'derniers-reglages-valides.json'), self.settings_saved)
        # Hermes is excluded: its changed tree survives the restoration intact.
        self.assertEqual(self.memory.read_text(encoding='utf-8'), 'Préférence v3 après sauvegarde')
        self.assertTrue((self.root / 'config.yaml').is_file())
        rollback = Path(restored['rollback'])
        self.assertTrue(rollback.is_file())
        self.assertEqual(self.header(rollback), STREAM_HEADER)
        self.assertFalse((self.home / 'securite' / 'retour-restauration.dpapi').exists())
        self.assertFalse(read_json(self.home / 'acces-distants.json')['enabled'])

    def personal_service(self):
        from types import SimpleNamespace
        from personal_files import PersonalFiles
        service = PersonalFiles(
            self.home, lambda identity: identity == self.owner,
            scanner=SimpleNamespace(scan=lambda path: 'clean'),
            acl=lambda path: None)
        self.c.personal_files = service
        return service

    def test_v3_personal_file_roundtrip_uses_streamed_blob_entries(self):
        service = self.personal_service()
        raw = b'contenu personnel v3 ' * 4096
        record = service.upload(self.owner, None, 'note.txt', io.BytesIO(raw), len(raw))
        result = self.b.create(PHRASE)
        self.assertEqual(self.header(result['file']), STREAM_HEADER)
        inspected = self.b.inspect({'id': result['id'], 'password': PHRASE})
        payload = inspected['package']['files']['personal_files']
        self.assertEqual(payload['format'], 2)
        self.assertTrue(payload['_paths'])
        versions = payload['bundle']['owners'][self.owner]['versions']
        self.assertEqual(len(versions), 1)
        self.assertNotIn('data', versions[0])
        self.assertEqual(inspected['summary']['counts']['personal_files'], 1)
        self.assertEqual(inspected['summary']['counts']['personal_bytes'], len(raw))
        for name, path in payload['_paths'].items():
            self.assertTrue(name.startswith('personal-files/' + self.owner + '/'))
            self.assertTrue(Path(path).is_file())
        self.b.release_extraction()

        replacement = b'contenu remplace apres la sauvegarde'
        service.upload(self.owner, None, 'note.txt', io.BytesIO(replacement),
                       len(replacement), replace=True,
                       expected=record['version'])
        restored = self.c.operations.restore({'file': result['file'], 'password': PHRASE})
        self.assertTrue(Path(restored['rollback']).is_file())
        self.assertEqual(service.read(self.owner, record['version']), raw)

    def test_v3_personal_file_entries_are_authenticated(self):
        service = self.personal_service()
        raw = b'blob personnel authentifie'
        record = service.upload(self.owner, None, 'preuve.txt', io.BytesIO(raw), len(raw))
        result = self.b.create(PHRASE)
        inspected = self.b.inspect({'id': result['id'], 'password': PHRASE})
        payload = inspected['package']['files']['personal_files']
        path = next(iter(payload['_paths'].values()))
        Path(path).write_bytes(b'altere')
        from personal_files_backup import validate_snapshot
        with self.assertRaisesRegex(ValueError, 'altér'):
            validate_snapshot(payload, {self.owner})
        self.b.release_extraction()

    def test_v3_personal_blob_without_metadata_entry_is_refused(self):
        import backup_stream
        import backup_v3
        work = self.home / 'bundle-brut'
        work.mkdir()
        blob_name = 'personal-files/%s/%s/%s' % (self.owner, 'c' * 32, 'd' * 32)
        sources = {backup_v3.WORKSPACE_NAME: b'SQLite format 3\0',
                   blob_name: b'blob personnel orphelin'}
        entries = {}
        pointers = []
        for name, content in sources.items():
            path = work.joinpath(*name.split('/'))
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
            entries[name] = path
            size, digest = backup_stream.stream_hash(path)
            pointers.append({'name': name,
                             'kind': 'sqlite' if name == backup_v3.WORKSPACE_NAME else 'file',
                             'bytes': size, 'sha256': digest})
        document = {'format': 3, 'created_at': '2026-12-21T00:00:00Z',
                    'server_version': 'test', 'package': {'version': 1, 'files': {}},
                    'extras': {}, 'security': {}, 'agent': None, 'entries': pointers}
        meta = work / backup_v3.META_NAME
        meta.write_bytes(json.dumps(document, ensure_ascii=False, sort_keys=True,
                                    separators=(',', ':')).encode('utf-8'))
        entries[backup_v3.META_NAME] = meta
        target = self.home / 'orphelin.fredbackup3'
        backup_stream.write_archive(target, PHRASE, {'format': 3}, entries)
        with self.assertRaisesRegex(ValueError, 'sans instantané'):
            backup_v3.read_bundle(target, PHRASE, self.home / 'lecture')

    def test_v3_archive_root_comes_from_metadata_not_first_blob(self):
        import backup_v3
        from backup_stream import read_archive, write_archive
        service = self.personal_service()
        raw = b'racine archive v3 ' * 64
        service.upload(self.owner, None, 'note.txt', io.BytesIO(raw), len(raw))
        result = self.b.create(PHRASE)
        _, extracted = read_archive(result['file'], PHRASE, self.home / 'relecture')
        blobs = [name for name in extracted if name.startswith('personal-files/')]
        self.assertTrue(blobs)
        # Put a personal blob first: the archive root must still be the folder of
        # metadata.json, never the parent of that blob.
        reordered = {name: extracted[name] for name in blobs}
        for name, path in extracted.items():
            reordered.setdefault(name, path)
        target = self.home / 'reordonne.fredbackup3'
        write_archive(target, PHRASE, {'format': 3}, reordered)
        bundle = backup_v3.read_bundle(target, PHRASE, self.home / 'lecture')
        personal = bundle['package']['files']['personal_files']
        root = Path(personal['_root'])
        self.assertTrue((root / backup_v3.META_NAME).is_file())
        relative = Path(next(iter(personal['_paths'])))
        self.assertEqual(relative.parts[0], 'personal-files')
        self.assertTrue((root / relative).is_file())
        self.assertEqual(bundle['staging'], str(root))

    def test_v3_preview_releases_plaintext_extraction(self):
        result = self.b.create(PHRASE)
        preview = self.c.operations.restorations.preview({'id': result['id'], 'password': PHRASE})
        self.assertTrue(preview['restore_token'])
        leftovers = [p for p in self.b.staging.iterdir() if p.name.startswith('.fredbackup3-')]
        self.assertEqual(leftovers, [])

    def test_tampered_v3_archive_is_refused_without_staging(self):
        result = self.b.create(PHRASE)
        path = Path(result['file'])
        raw = bytearray(path.read_bytes())
        raw[len(raw) // 2] ^= 0x01
        path.write_bytes(bytes(raw))
        with self.assertRaises(ValueError):
            self.b.inspect({'file': str(path), 'password': PHRASE})
        self.b.release_extraction()
        leftovers = [p for p in self.b.staging.iterdir() if p.name.startswith('.fredbackup3-')]
        self.assertEqual(leftovers, [])

    def test_interrupted_v3_restore_recovers_from_file_backed_rollback(self):
        result = self.b.create(PHRASE)
        with self.w.db() as db:
            db.execute("UPDATE documents SET title='Titre avant interruption' WHERE id=?", (self.document,))
        self.memory.write_text('Mémoire Hermes modifiée hors sauvegarde', encoding='utf-8')
        with patch('server_state.new_generation', side_effect=OSError('interruption v3 simulée')):
            with self.assertRaises(OSError):
                self.c.operations.restore({'file': result['file'], 'password': PHRASE})
        journal = read_json(self.home / 'securite' / 'restauration.json')
        self.assertEqual(journal['state'], 'recovered')
        self.assertEqual(self.document_title(), 'Titre avant interruption')
        self.assertEqual(self.memory.read_text(encoding='utf-8'), 'Mémoire Hermes modifiée hors sauvegarde')
        self.assertFalse((self.home / 'securite' / 'retour-restauration.dpapi').exists())
        self.assertFalse(self.c.remote.maintenance)

    def test_recover_before_services_with_v3_descriptor(self):
        # Create the return point, then simulate a crash after mutation.
        result = self.b.create(PHRASE)
        self.b.release_extraction()
        rollback = self.b.create_rollback()
        descriptor = self.home / 'securite' / 'retour-restauration.dpapi'
        descriptor.parent.mkdir(parents=True, exist_ok=True)
        from restoration import atomic
        atomic(descriptor, protect(json.dumps({
            'version': 2, 'format': 3, 'file': rollback['file'],
            'sha256': rollback['sha256'], 'password': rollback['password'],
            'owners': [self.owner]}).encode()))
        write_json(self.home / 'securite' / 'restauration.json',
                   {'state': 'applying', 'active': True})
        with self.w.db() as db:
            db.execute("UPDATE documents SET title='État écrasé' WHERE id=?", (self.document,))
        self.memory.write_text('État écrasé', encoding='utf-8')
        recovered = recover(self.home)
        self.assertEqual(recovered['state'], 'recovered')
        # Ordinary server data is rolled back; the Hermes tree is left untouched.
        self.assertEqual(self.document_title(), 'Original')
        self.assertEqual(self.memory.read_text(encoding='utf-8'), 'État écrasé')

    def test_legacy_archive_restores_through_file_backed_path(self):
        # The archive is v2, but the current state is treated as large, so the
        # restoration must still use the portable v3 return point.
        self.b.force_v3 = False
        archive = self.b.create(PHRASE)
        self.assertEqual(self.header(archive['file']), HEADER)
        self.b.release_extraction()
        with self.w.db() as db:
            db.execute("UPDATE documents SET title='Titre modifié' WHERE id=?", (self.document,))
        self.memory.write_text('Mémoire modifiée', encoding='utf-8')
        self.b.force_v3 = True
        restored = self.c.operations.restore({'file': archive['file'], 'password': PHRASE})
        self.assertEqual(self.document_title(), 'Original')
        self.assertEqual(self.memory.read_text(encoding='utf-8'), 'Mémoire modifiée')
        self.assertEqual(self.header(restored['rollback']), STREAM_HEADER)

    def test_small_state_keeps_v2_and_legacy_formats(self):
        self.b.force_v3 = False
        result = self.b.create(PHRASE)
        self.assertEqual(self.header(result['file']), HEADER)
        self.assertEqual(next(r for r in self.b.data['catalog'] if r['id'] == result['id'])['version'], 2)
        inspected = self.b.inspect({'id': result['id'], 'password': PHRASE})
        self.assertEqual(inspected['summary']['version'], 2)
        self.assertNotIn('hermes_files', inspected['summary']['counts'])
        self.b.release_extraction()
        legacy = self.c.operations.backup(PHRASE)
        self.assertEqual(self.header(legacy['file']), LEGACY_HEADER)
        older = self.b.inspect({'file': legacy['file'], 'password': PHRASE})
        self.assertEqual(older['summary']['version'], 1)
        self.b.release_extraction()


    def test_extractions_are_isolated_per_reader(self):
        first = self.b.create(PHRASE)
        second = self.b.create(PHRASE)
        results = {}

        def read(key, result):
            results[key] = self.b.inspect({'id': result['id'], 'password': PHRASE})

        workers = [threading.Thread(target=read, args=(key, value))
                   for key, value in (('a', first), ('b', second))]
        for worker in workers: worker.start()
        for worker in workers: worker.join()
        staging_a = Path(results['a']['package']['files']['workspace']).parent
        staging_b = Path(results['b']['package']['files']['workspace']).parent
        self.assertTrue(staging_a.is_dir() and staging_b.is_dir())
        self.b.release_extraction(results['a']['summary']['sha256'])
        self.assertFalse(staging_a.exists())
        self.assertTrue(staging_b.is_dir())
        self.b.release_extraction(results['b']['summary']['sha256'])
        self.assertFalse(staging_b.exists())

    def test_return_point_uses_the_provided_phrase_and_stays_exploitable(self):
        info = self.b.create_rollback(PHRASE)
        self.assertEqual(info['password'], PHRASE)
        self.b.register_rollback(info)
        record = next(r for r in self.b.data['catalog'] if r['kind'] == 'pre_restore')
        self.assertEqual(record['file'], info['file'])
        self.assertTrue(Path(record['file']).is_file())
        inspected = self.b.inspect({'file': record['file'], 'password': PHRASE})
        self.assertEqual(inspected['format'], 3)
        self.b.release_extraction(inspected['summary']['sha256'])

    def test_interrupted_v3_restore_replays_exact_absence(self):
        result = self.b.create(PHRASE)
        settings_backup = self.home / 'derniers-reglages-valides.json'
        settings_backup.unlink()
        with patch('server_state.new_generation', side_effect=OSError('interruption v3 simulée')):
            with self.assertRaises(OSError):
                self.c.operations.restore({'file': result['file'], 'password': PHRASE})
        # The archive contained the settings file, but it was absent before the
        # attempt: recovery restores that exact absence.
        self.assertFalse(settings_backup.exists())

    def test_recovery_replays_small_files_map_exactly(self):
        rollback = self.b.create_rollback(PHRASE)
        catalogue = self.home / 'sauvegardes' / 'catalogue.json'
        manual = {'version': 1, 'config': {}, 'catalog': [], 'job': {'state': 'idle'}}
        write_json(catalogue, manual)
        settings_backup = self.home / 'derniers-reglages-valides.json'
        descriptor = self.home / 'securite' / 'retour-restauration.dpapi'
        descriptor.parent.mkdir(parents=True, exist_ok=True)
        from restoration import atomic
        atomic(descriptor, protect(json.dumps({
            'version': 3, 'format': 3,
            'v3': {'file': rollback['file'], 'sha256': rollback['sha256'],
                   'password': PHRASE, 'owners': [self.owner]},
            'files': {'sauvegardes/catalogue.json':
                      base64.b64encode(catalogue.read_bytes()).decode(),
                      'derniers-reglages-valides.json': None}}).encode()))
        write_json(self.home / 'securite' / 'restauration.json',
                   {'state': 'applying', 'active': True})
        write_json(catalogue, {'écrasé': True})
        write_json(settings_backup, {'écrasé': True})
        recovered = recover(self.home)
        self.assertEqual(recovered['state'], 'recovered')
        self.assertEqual(read_json(catalogue), manual)
        self.assertFalse(settings_backup.exists())
        self.assertFalse(descriptor.exists())


if __name__ == '__main__':
    unittest.main()
