"""Linux update channel: signed releases and package verification."""
import base64
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from kiara_shared import linux_releases
import linux_updater


class Updates(unittest.TestCase):
    def setUp(self):
        self.key = Ed25519PrivateKey.generate()
        public = self.key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        self.remote = SimpleNamespace(version='4.0.77', profile={'update_public_key':base64.b64encode(public).decode()})
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.conf = Path(self.temp.name)/'install.conf'
        self.conf.write_text("KIARA_VERSION='4.0.77'\nKIARA_DEBIAN_REVISION='5'\nKIARA_ARCH='amd64'\n")
        self.patcher = patch.object(linux_updater, 'CONF', self.conf)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        runtime = patch.object(linux_updater, 'RUNTIME_ROOT', Path(self.temp.name)/'4.0.77-r5')
        runtime.start()
        self.addCleanup(runtime.stop)

    def offer(self, revision=6):
        body = {'version':'4.0.77', 'revision':revision, 'platform':'linux-amd64-deb', 'bytes':3,
                'sha256':'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad'}
        body['signature'] = base64.b64encode(self.key.sign(linux_releases.canonical(body))).decode()
        return body

    def test_revision_and_signature_are_checked(self):
        self.remote.open = lambda route: io.BytesIO(json.dumps(self.offer()).encode())
        checked=linux_updater.check(self.remote)
        self.assertTrue(checked['available'])
        self.assertEqual((checked['current'],checked['display_version']),('4.0.77-5','4.0.77-6'))
        self.remote.open = lambda route: io.BytesIO(json.dumps(self.offer(5)).encode())
        self.assertFalse(linux_updater.check(self.remote)['available'])
        bad = self.offer();bad['revision'] = 7
        self.remote.open = lambda route: io.BytesIO(json.dumps(bad).encode())
        with self.assertRaises(ValueError):linux_updater.check(self.remote)

    def test_mismatched_installed_binary_rejected(self):
        self.remote.version = '4.0.76'
        with self.assertRaises(ValueError):linux_updater.installed(self.remote.version)

    def test_install_checks_hash_before_privileged_helper(self):
        data = json.dumps(self.offer()).encode()
        self.remote.open = lambda route: io.BytesIO(data if route == linux_releases.RELEASE else b'bad')
        with patch.object(linux_updater.subprocess, 'run') as command:
            with self.assertRaises(ValueError):linux_updater.install(self.remote)
        command.assert_not_called()

    def test_authorization_failure_does_not_claim_success(self):
        data = json.dumps(self.offer()).encode()
        self.remote.open = lambda route: io.BytesIO(data if route == linux_releases.RELEASE else b'abc')
        with patch.object(linux_updater.subprocess, 'run', return_value=SimpleNamespace(returncode=126)):
            with self.assertRaises(ValueError):linux_updater.install(self.remote)

    def test_restart_request_and_refusal_keep_relay_open(self):
        self.remote.activity_lock=threading.RLock()
        self.remote.applying_update=True
        events=io.BytesIO()
        restart=linux_updater.DesktopRestart(io.BytesIO(b'c'),events)
        restart.stage(self.remote)
        self.assertEqual(events.getvalue(),b'KIARA_RELAY_LINUX_UPDATED\n')
        restart.wait(self.remote)
        self.assertFalse(self.remote.applying_update)
        self.assertFalse(self.remote.update_state['busy'])
        self.assertIn('Enregistrez votre travail',self.remote.update_state['message'])

    def test_restart_acceptance_returns_to_close_relay(self):
        restart=linux_updater.DesktopRestart(io.BytesIO(b'u'),io.BytesIO())
        restart.wait(self.remote)


if __name__ == '__main__':unittest.main()
