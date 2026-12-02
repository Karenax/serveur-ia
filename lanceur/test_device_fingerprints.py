"""Isolated Windows DPAPI, rollback and compatibility checks for device fingerprints."""

import hashlib
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from app import Controller, serve
from console_client import console_headers
from core import read_json, write_json
from device_fingerprints import DeviceFingerprints, FIELD, PILOT_ENV, PILOT_SECONDS
from kiara_shared.profiles import decode_access_code
from operations import cipher

PASSWORD = 'phrase de récupération de recette indépendante'


class DeviceFingerprintTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory(prefix='kiara-fingerprints-')))
        self.controller = Controller(self.home, include_legacy=False)
        self.store = self.controller.remote
        self.addCleanup(self.store.workspace.shutdown)
        self.addCleanup(self.controller.operations.backups.close)
        self.controller.wireguard.configure({'public_host': '127.0.0.1', 'listen_port': 51820})
        device = self.controller.wireguard.create_desktop('Appareil pilote', 'fixture')
        self.identity = device['id']
        self.code = self.controller.wireguard.desktop_access_code(self.identity)
        self.profile = decode_access_code(self.code)
        self.digest = hashlib.sha256(self.profile['token'].encode()).hexdigest()
        self.store.configure({'enabled': True, 'url': 'wireguard://10.77.0.1:8766'})

    def registry(self):
        return read_json(self.store.path)

    def enable(self, enabled):
        self.store.configure({'enabled': enabled, 'url': 'wireguard://10.77.0.1:8766'})

    def authenticate(self):
        return self.store.authenticate(self.profile['token'])

    def protect_registry(self):
        with patch.dict('os.environ', {PILOT_ENV: '1'}):
            self.store.configure_fingerprints('pilot')
            self.assertEqual(self.authenticate(), self.identity)
        self.assertEqual(self.registry()[FIELD]['version'], 2)

    def test_pilot_needs_local_opt_in_and_an_active_device_then_keeps_existing_credentials(self):
        with patch.dict('os.environ', {PILOT_ENV: ''}):
            with self.assertRaises(ValueError):
                self.store.configure_fingerprints('pilot')
            self.assertEqual(self.authenticate(), self.identity)
        self.assertNotIn(FIELD, self.registry())
        archived = self.store.issue('Appareil supprimé')
        self.store.delete(archived['id'])
        revoked = self.store.issue('Appareil révoqué')
        self.store.revoke(revoked['id'])
        with patch.dict('os.environ', {PILOT_ENV: '1'}):
            self.assertEqual(self.store.configure_fingerprints('pilot'), {'version': 1, 'pilot': True})
            self.assertIsNone(self.store.authenticate(revoked['token']))
            self.assertEqual(self.registry()[FIELD]['version'], 1)
            self.assertEqual(self.authenticate(), self.identity)
        registry = self.registry()
        self.assertEqual(registry[FIELD]['version'], 2)
        self.assertNotIn(self.digest, json.dumps(registry))
        metadata = self.store.metadata()
        self.assertNotIn(FIELD, metadata)
        self.assertNotIn('hash', json.dumps(metadata))
        self.assertEqual(self.controller.wireguard.desktop_access_code(self.identity), self.code)
        self.assertTrue(self.store.valid_owner(self.identity, credential_hash=self.digest))
        self.assertEqual(self.store.denial(revoked['token'])[0], 'access_revoked')
        self.assertIsNone(self.store.authenticate(archived['token']))
        snapshots = self.controller.client_storage.snapshot()
        self.assertEqual(next(row['profile']['token'] for row in snapshots if row['client']['id'] == self.identity),
                         self.profile['token'])

    def test_window_expiry_and_failed_atomic_write_keep_legacy_access(self):
        with patch.dict('os.environ', {PILOT_ENV: '1'}):
            self.store.configure_fingerprints('pilot')
            with patch('device_fingerprints.time.time', return_value=self.registry()[FIELD]['pilot_until'] + 1):
                self.assertEqual(self.authenticate(), self.identity)
            self.assertEqual(self.registry()[FIELD]['version'], 1)
            self.store.configure_fingerprints('pilot')
            def fail_registry(path, data):
                if path == self.store.path:
                    raise OSError('échec disque isolé')
                write_json(path, data)
            with patch('remote.write_json', side_effect=fail_registry):
                self.assertEqual(self.authenticate(), self.identity)
            self.assertEqual(self.registry()[FIELD]['version'], 1)
            self.assertEqual(self.authenticate(), self.identity)
        self.assertEqual(self.registry()[FIELD]['version'], 2)

    def test_rotation_and_return_cover_new_devices_and_keep_revocations(self):
        self.protect_registry()
        new = self.store.issue('Appareil après migration')
        self.assertEqual(self.store.authenticate(new['token']), new['id'])
        self.store.revoke(new['id'])
        before = self.registry()
        with self.assertRaises(ValueError):
            self.store.configure_fingerprints('rotate')
        self.enable(False)
        self.assertEqual(self.store.configure_fingerprints('rotate')['version'], 2)
        after = self.registry()
        self.assertNotEqual(before[FIELD]['key'], after[FIELD]['key'])
        self.assertNotEqual(before['clients'][0]['hash'], after['clients'][0]['hash'])
        self.enable(True)
        self.assertEqual(self.authenticate(), self.identity)
        self.assertIsNone(self.store.authenticate(new['token']))
        self.enable(False)
        self.assertEqual(self.store.configure_fingerprints('legacy')['version'], 1)
        self.assertNotIn(FIELD, self.registry())
        self.assertEqual(self.registry()['clients'][0]['hash'], self.digest)
        self.enable(True)
        self.assertEqual(self.authenticate(), self.identity)
        self.assertIsNone(self.store.authenticate(new['token']))

    def test_unreadable_key_closes_access_and_can_recover_from_dpapi_copy(self):
        self.protect_registry()
        data = self.registry()
        data[FIELD].pop('key')
        write_json(self.store.path, data)
        self.assertIsNone(self.authenticate())
        self.assertFalse(self.store.valid_owner(self.identity))
        self.assertEqual(self.store.denial(self.profile['token'])[0], 'access_denied')
        self.enable(False)
        with self.assertRaises(ValueError):
            self.store.configure_fingerprints('legacy')
        self.assertEqual(self.store.configure_fingerprints('recover')['version'], 1)
        self.enable(True)
        self.assertEqual(self.authenticate(), self.identity)

    def test_portable_backup_and_restore_into_protected_registry(self):
        draft_key = self.controller.wireguard.note_draft_storage_key()
        self.protect_registry()
        self.assertEqual(self.controller.wireguard.note_draft_storage_key(), draft_key)
        self.enable(False)
        archive = self.controller.operations.backups.create(PASSWORD)
        manager = self.controller.operations.backups
        inspected = manager.inspect({'file': archive['file'], 'password': PASSWORD})
        portable = inspected['package']['files']['acces-distants.json']
        self.assertNotIn(FIELD, portable)
        self.assertEqual(portable['clients'][0]['hash'], self.digest)
        self.assertEqual(inspected['package']['files']['vault']['note_draft_storage_key'], draft_key)
        self.assertNotIn(draft_key.encode(), Path(archive['file']).read_bytes())
        pending = self.store.issue('À conserver dans le point de retour')
        self.store.revoke(pending['id'])
        self.controller.operations.restorations.restore_sync({'file': archive['file'], 'password': PASSWORD})
        active = self.registry()
        self.assertEqual(active[FIELD]['version'], 2)
        self.assertNotIn(self.digest, json.dumps(active))
        self.assertTrue(self.store.revocations.contains(pending['id']))
        restored_profile = decode_access_code(self.controller.wireguard.desktop_access_code(self.identity))
        self.assertEqual(restored_profile, self.profile)
        self.assertEqual(self.controller.wireguard.note_draft_storage_key(), draft_key)
        self.store.configure_fingerprints('rotate')
        self.assertEqual(self.controller.wireguard.note_draft_storage_key(), draft_key)
        self.enable(True)
        self.assertEqual(self.authenticate(), self.identity)
        legacy = self.controller.operations.backup(PASSWORD)
        raw = Path(legacy['file']).read_bytes()
        historical = json.loads(cipher(PASSWORD, raw[11:27]).decrypt(raw[27:]))
        self.assertEqual(historical['files']['acces-distants.json']['clients'][0]['hash'], self.digest)
        self.assertNotIn(FIELD, historical['files']['acces-distants.json'])
        self.assertEqual(historical['files']['vault']['note_draft_storage_key'], draft_key)
        self.enable(False)
        self.store.configure_fingerprints('legacy')
        self.assertEqual(self.controller.wireguard.note_draft_storage_key(), draft_key)
        with tempfile.TemporaryDirectory(prefix='kiara-fingerprints-foreign-') as destination:
            fresh = Controller(destination, include_legacy=False)
            try:
                fresh.operations.restorations.restore_sync({'file': archive['file'], 'password': PASSWORD})
                restored = read_json(fresh.remote.path)
                self.assertNotIn(FIELD, restored)
                self.assertTrue(restored['clients'][0]['suspended'])
                self.assertFalse(fresh.remote.valid_owner(self.identity, credential_hash=self.digest))
                self.assertEqual(fresh.wireguard.note_draft_storage_key(), draft_key)
            finally:
                fresh.remote.workspace.shutdown()
                fresh.operations.backups.close()

    def test_pilot_route_requires_console_cookie_and_origin(self):
        app = serve(0, self.controller)
        thread = threading.Thread(target=app.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(app.server_close)
        self.addCleanup(app.shutdown)
        base = f'http://127.0.0.1:{app.server_port}'
        url = base + '/api/remote/fingerprints'
        body = b'{"action":"pilot"}'
        with patch.dict('os.environ', {PILOT_ENV: '1'}):
            with self.assertRaises(HTTPError) as error:
                urlopen(Request(url, data=body, headers={'Origin': base, 'Content-Type': 'application/json'}), timeout=5)
            self.assertEqual(error.exception.code, 403)
            headers = console_headers(base + '/')
            headers.update({'Origin': base, 'Content-Type': 'application/json'})
            with urlopen(Request(url, data=body, headers=headers), timeout=5) as response:
                self.assertEqual(json.load(response), {'version': 1, 'pilot': True})
        with patch.dict('os.environ', {PILOT_ENV: ''}):
            status = b'{"action":"status"}'
            with urlopen(Request(url, data=status, headers=headers), timeout=5) as response:
                self.assertEqual(json.load(response), {'version': 1, 'pilot': False})
        self.assertEqual(DeviceFingerprints(self.registry()).version, 1)
