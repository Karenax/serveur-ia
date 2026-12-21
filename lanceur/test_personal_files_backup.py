"""Lot 4: encrypted personal-files backup, restore and alteration rejection.

Every fixture lives under D:\\temp. The fake service stands in for lot 1 and
proves the documented contract without touching a real account or storage.
"""
import base64
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from app import Controller
from backups import _canonical
from operations import cipher
from personal_files_backup import (MAX_PERSONAL_BYTES, PersonalFilesBackup,
                                   snapshot_counts, validate_snapshot)

PHRASE = 'phrase de récupération de test uniquement 2026'
TEMP_ROOT = Path(r'D:\temp\kiara-personal-files-tests')


def _b64(raw):
    return base64.b64encode(raw).decode('ascii')


def _state():
    return {'active': {}, 'versions': {}, 'trash': {}}


class FakePersonalFiles:
    """Fixture service implementing the documented bridge contract only."""

    def __init__(self):
        self.lock = threading.RLock()
        self.state = {}
        self.revisions = {}
        self.excluded = {'temporary': 0, 'blocked': 0, 'links': 0}
        self.calls = []
        self.previous = {}
        self.staged = {}
        self.fail_after = None
        self.journal = False
        self.recovered = False
        self.staged_capture = None

    def add(self, owner, name, raw, *, state='active', version=None):
        with self.lock:
            bucket = self.state.setdefault(owner, _state())
            if state == 'active':
                bucket['active'][name] = raw
            elif state == 'trash':
                bucket['trash'][name] = raw
            else:
                bucket['versions'].setdefault(name, []).append((version, raw))
            self.revisions[owner] = self.revisions.get(owner, 0) + 1

    def _fingerprint(self, owner):
        value = self.state.get(owner, _state())
        encoded = json.dumps(value, sort_keys=True, separators=(',', ':'),
                             default=lambda raw: _b64(raw)).encode()
        return hashlib.sha256(encoded).hexdigest()

    def _counts(self, owner):
        bucket = self.state.get(owner, _state())
        return {'active': len(bucket['active']),
                'versions': sum(len(items) for items in bucket['versions'].values()),
                'trash': len(bucket['trash'])}

    def _bytes(self, owner):
        bucket = self.state.get(owner, _state())
        return (sum(len(raw) for raw in bucket['active'].values())
                + sum(len(raw) for items in bucket['versions'].values() for _, raw in items)
                + sum(len(raw) for raw in bucket['trash'].values()))

    def backup_snapshot(self, owners, staging=None):
        self.calls.append('backup_snapshot')
        with self.lock:
            if staging is not None:
                self.staged_capture = Path(staging)
                meta = {'files': [], 'versions': []}
                fingerprint = hashlib.sha256(
                    json.dumps(meta, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
                return {
                    'format': 2,
                    'owners': {owner: {'identity': owner, 'fingerprint': fingerprint,
                                       'revision': 0, 'bytes': 0,
                                       'counts': {'active': 0, 'versions': 0, 'trash': 0}}
                               for owner in owners},
                    'bundle': {'version': 2,
                               'owners': {owner: {'files': [], 'versions': []}
                                          for owner in owners}},
                    'excluded': dict(self.excluded),
                    '_paths': {}, '_root': Path(staging),
                }
            result = {}
            for owner in owners:
                bucket = copy.deepcopy(self.state.get(owner, _state()))
                result[owner] = {
                    'active': [{'name': name, 'data': _b64(raw)} for name, raw in bucket['active'].items()],
                    'versions': [{'name': name, 'version': version, 'data': _b64(raw)}
                                 for name, items in bucket['versions'].items() for version, raw in items],
                    'trash': [{'name': name, 'data': _b64(raw)} for name, raw in bucket['trash'].items()],
                }
            envelope = {
                'format': 1,
                'owners': {owner: {'identity': owner, 'fingerprint': self._fingerprint(owner),
                                   'revision': self.revisions.get(owner, 0),
                                   'bytes': self._bytes(owner), 'counts': self._counts(owner)}
                           for owner in owners},
                'bundle': {'owners': result},
                'excluded': dict(self.excluded),
            }
        return envelope

    def restore_validate(self, envelope, owners):
        self.calls.append('restore_validate')
        if not set(envelope['bundle']['owners']) <= set(owners):
            raise ValueError('Propriétaire inconnu.')

    def restore_prepare(self, envelope, owners):
        self.calls.append('restore_prepare')
        self.previous = copy.deepcopy(self.state)
        self.staged = {}
        for owner, item in envelope['bundle']['owners'].items():
            bucket = _state()
            for entry in item['active']:
                bucket['active'][entry['name']] = base64.b64decode(entry['data'])
            for entry in item['versions']:
                bucket['versions'].setdefault(entry['name'], []).append(
                    (entry['version'], base64.b64decode(entry['data'])))
            for entry in item['trash']:
                bucket['trash'][entry['name']] = base64.b64decode(entry['data'])
            self.staged[owner] = bucket
        self.journal = True
        return {'owners': list(self.staged), 'started': False}

    def restore_apply(self, plan):
        self.calls.append('restore_apply')
        plan['started'] = True
        owners = plan['owners']
        if self.fail_after is not None:
            for owner in owners[:self.fail_after]:
                self.state[owner] = copy.deepcopy(self.staged[owner])
            self.fail_after = None
            raise OSError('simulated personal-files failure')
        for owner in owners:
            self.state[owner] = copy.deepcopy(self.staged[owner])
        self.journal = False

    def restore_cancel(self, plan):
        self.calls.append('restore_cancel')
        if plan.get('started'):
            self.state = copy.deepcopy(self.previous)
        self.journal = False

    def restore_commit(self, plan):
        self.calls.append('restore_commit')
        self.journal = False

    def restore_recover(self):
        self.recovered = True


class PersonalFilesBackupTests(unittest.TestCase):
    def setUp(self):
        TEMP_ROOT.mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(prefix='personal-backup-', dir=str(TEMP_ROOT))
        self.home = Path(self.tmp.name) / 'home'
        self.home.mkdir()
        self.c = Controller(self.home, include_legacy=False)
        self.c.wireguard.configure({'public_host': '127.0.0.1', 'listen_port': 51820})
        self.owner = self.c.remote.issue('Appareil de test personnel')['id']
        self.c.remote.configure({'enabled': False, 'url': 'wireguard://10.77.0.1:8766'})
        self.fake = FakePersonalFiles()
        self.c.personal_files = self.fake
        self.manager = self.c.operations.backups

    def tearDown(self):
        self.manager.close()
        self.c.remote.workspace.shutdown()
        self.tmp.cleanup()

    def backup(self):
        return self.manager.create(PHRASE)

    def restore(self, archive):
        return self.c.operations.restorations.restore_sync(
            {'file': archive['file'], 'password': PHRASE})

    def test_personal_files_versions_and_trash_round_trip_per_owner(self):
        self.fake.add(self.owner, 'contrat.txt', 'Version courante café'.encode())
        self.fake.add(self.owner, 'contrat.txt', 'Version précédente été'.encode(),
                      state='version', version=1)
        self.fake.add(self.owner, 'brouillon.bin', b'\x00\x01contenu inconnu\xff', state='trash')
        original = copy.deepcopy(self.fake.state)
        result = self.backup()
        prepared = self.manager.inspect({'id': result['id'], 'password': PHRASE})
        payload = prepared['package']['files']['personal_files']
        self.assertEqual(payload['owners'][self.owner]['counts'],
                         {'active': 1, 'versions': 1, 'trash': 1})
        self.assertEqual(payload['owners'][self.owner]['identity'], self.owner)
        self.assertEqual(len(payload['owners'][self.owner]['fingerprint']), 64)
        self.assertEqual(prepared['summary']['counts']['personal_files'], 1)
        self.assertEqual(prepared['summary']['counts']['personal_versions'], 1)
        self.assertEqual(prepared['summary']['counts']['personal_trash'], 1)
        raw = Path(result['file']).read_bytes()
        for secret in (b'contrat.txt', 'Version courante café'.encode(), b'contenu inconnu'):
            self.assertNotIn(secret, raw)

        self.fake.add(self.owner, 'nouveau.txt', b'apareil apres sauvegarde')
        self.fake.add(self.owner, 'contrat.txt', b'version remplacee')
        restored = self.restore(result)
        self.assertTrue(Path(restored['rollback']).is_file())
        self.assertEqual(self.fake.state, original)
        self.assertIn('restore_prepare', self.fake.calls)
        self.assertIn('restore_apply', self.fake.calls)
        self.assertFalse(self.fake.journal)

    def test_temporary_blocked_and_links_are_out_of_the_snapshot(self):
        self.fake.add(self.owner, 'accepte.txt', b'accepte')
        self.fake.excluded = {'temporary': 2, 'blocked': 1, 'links': 1}
        result = self.backup()
        payload = self.manager.inspect({'id': result['id'], 'password': PHRASE})['package']['files']['personal_files']
        self.assertEqual(payload['excluded'], {'temporary': 2, 'blocked': 1, 'links': 1})
        self.assertEqual(set(payload['bundle']['owners'][self.owner]),
                         {'active', 'versions', 'trash'})
        names = [entry['name'] for entry in payload['bundle']['owners'][self.owner]['active']]
        self.assertEqual(names, ['accepte.txt'])

    def test_altered_personal_envelope_and_archive_are_rejected(self):
        envelope = self.fake.backup_snapshot([self.owner])
        altered = copy.deepcopy(envelope)
        altered['owners'][self.owner]['fingerprint'] = 'not-a-fingerprint'
        with self.assertRaisesRegex(ValueError, 'Empreinte'):
            validate_snapshot(altered, {self.owner})
        altered = copy.deepcopy(envelope)
        altered['owners'][self.owner]['counts']['temporary'] = 1
        with self.assertRaisesRegex(ValueError, 'Décompte'):
            validate_snapshot(altered, {self.owner})
        altered = copy.deepcopy(envelope)
        altered['owners']['b' * 16] = copy.deepcopy(altered['owners'][self.owner])
        altered['owners']['b' * 16]['identity'] = 'b' * 16
        with self.assertRaisesRegex(ValueError, 'accès absent'):
            validate_snapshot(altered, {self.owner})
        altered = copy.deepcopy(envelope)
        altered['owners'][self.owner]['bytes'] = MAX_PERSONAL_BYTES + 1
        with self.assertRaisesRegex(ValueError, 'volumineux'):
            validate_snapshot(altered, {self.owner})

        result = self.backup()
        path = Path(result['file'])
        blob = path.read_bytes()
        key = cipher(PHRASE, blob[11:27])
        document = json.loads(key.decrypt(blob[27:]))
        document['package']['files']['personal_files']['owners'][self.owner]['fingerprint'] = 'a' * 64
        path.write_bytes(blob[:27] + key.encrypt(_canonical(document)))
        with self.assertRaisesRegex(ValueError, 'Manifeste'):
            self.manager.inspect({'id': result['id'], 'password': PHRASE})

    def test_restore_failure_returns_personal_files_and_keeps_archive(self):
        self.fake.add(self.owner, 'avant.txt', b'avant restauration')
        original = copy.deepcopy(self.fake.state)
        result = self.backup()
        self.fake.add(self.owner, 'apres.txt', b'apres sauvegarde')
        before = copy.deepcopy(self.fake.state)
        before_settings = self.c.settings()
        self.fake.fail_after = 1
        with self.assertRaises(OSError):
            self.restore(result)
        self.assertEqual(self.fake.state, before)
        self.assertEqual(self.c.settings(), before_settings)
        self.assertTrue(Path(result['file']).is_file())
        self.assertFalse(self.c.remote.maintenance)
        self.assertFalse(self.fake.journal)
        self.assertIn('restore_cancel', self.fake.calls)
        self.assertEqual(self.fake.state, before, 'Le retour partiel ne doit pas remplacer les données courantes.')
        self.assertNotEqual(self.fake.state, original)

    def test_revoked_owner_keeps_personal_content_and_revocation(self):
        self.fake.add(self.owner, 'prive.txt', b'contenu du compte revoque')
        result = self.backup()
        self.c.wireguard.revoke(self.owner)
        self.fake.add(self.owner, 'prive.txt', b'remplace apres revocation')
        self.restore(result)
        self.assertTrue(self.c.remote.revocations.contains(self.owner))
        self.assertFalse(self.c.remote.valid_owner(self.owner))
        self.assertEqual(self.fake.state[self.owner]['active']['prive.txt'],
                         b'contenu du compte revoque')

    def test_older_archive_without_personal_files_leaves_them_untouched(self):
        self.c.personal_files = None
        self.c.remote.personal_files = None
        legacy = self.backup()
        self.fake.add(self.owner, 'actuel.txt', b'donnees actuelles')
        before = copy.deepcopy(self.fake.state)
        self.c.personal_files = self.fake
        self.restore(legacy)
        self.assertEqual(self.fake.state, before)
        self.assertNotIn('restore_prepare', self.fake.calls)
        self.assertNotIn('restore_apply', self.fake.calls)

    def test_bridge_reports_the_branch_to_verify_when_lot_one_is_incomplete(self):
        class Incomplete:
            def backup_snapshot(self, owners):
                return {}

        self.c.personal_files = Incomplete()
        bridge = PersonalFilesBackup(self.c)
        self.assertEqual(bridge.contract()[1], 'interface_incomplete')
        self.assertIsNone(bridge.capture({self.owner}))
        self.assertIn('restore_prepare', bridge.diagnostics()['missing_methods'])
        with self.assertRaisesRegex(ValueError, 'incomplet'):
            bridge.prepare({'format': 1}, {self.owner})
        self.c.personal_files = None
        self.c.remote.personal_files = None
        self.assertEqual(bridge.contract()[1], 'not_installed')
        self.assertIsNone(bridge.capture({self.owner}))
        self.assertEqual(self.manager.status()['personal_files']['state'], 'not_installed')

    def test_bridge_passes_staging_and_validates_a_metadata_only_envelope(self):
        staging = Path(self.tmp.name) / 'capture-v3'
        staging.mkdir()
        bridge = PersonalFilesBackup(self.c)
        payload = bridge.capture({self.owner}, staging=staging)
        self.assertEqual(payload['format'], 2)
        self.assertEqual(payload['_root'], staging)
        self.assertEqual(payload['_paths'], {})
        self.assertEqual(self.fake.staged_capture, staging)
        self.assertEqual(payload['owners'][self.owner]['counts'],
                         {'active': 0, 'versions': 0, 'trash': 0})
        validate_snapshot(payload, {self.owner})

    def test_snapshot_helpers_are_public_and_path_free(self):
        self.fake.add(self.owner, 'fichier.txt', b'abc')
        envelope = self.fake.backup_snapshot([self.owner])
        counts = snapshot_counts(envelope)
        self.assertEqual(counts['personal_owners'], 1)
        self.assertEqual(counts['personal_files'], 1)
        self.assertNotIn('fichier.txt', json.dumps(counts))


if __name__ == '__main__':
    unittest.main()
