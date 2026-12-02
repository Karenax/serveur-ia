import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from maintenance.sign_linux_release import release_checksum, sign_release
from maintenance.verify_linux_release import MAX_ARCHIVE_BYTES, MAX_METADATA_BYTES, sidecar, verify_release


class LinuxReleaseSignatureTests(unittest.TestCase):
    def test_signature_binds_the_checksum_to_the_versioned_archive_name(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / 'Kiara-linux-amd64-4.0.33-tauri.tar.gz'
            archive.write_bytes(b'isolated Linux release fixture')
            checksum = archive.with_suffix('.gz.sha256')
            material = release_checksum(archive)
            checksum.write_bytes(material)
            key = Ed25519PrivateKey.generate()
            signature = sign_release(archive, key).read_bytes()
            key.public_key().verify(signature, material)
            other_release = material.replace(b'4.0.33', b'4.0.34')
            with self.assertRaises(InvalidSignature):
                key.public_key().verify(signature, other_release)
            with self.assertRaises(FileExistsError):
                sign_release(archive, key)

    def test_differs_from_packaging_checksum(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / 'Kiara-linux-arm64-4.0.33-tauri.tar.gz'
            archive.write_bytes(b'isolated Linux release fixture')
            archive.with_suffix('.gz.sha256').write_bytes(release_checksum(archive))
            archive.write_bytes(b'different fixture')
            with self.assertRaisesRegex(ValueError, 'diffère'):
                sign_release(archive, Ed25519PrivateKey.generate())
            self.assertFalse(archive.with_suffix('.gz.sha256.sig').exists())


@unittest.skipUnless(shutil.which('openssl'), 'OpenSSL requis')
class LinuxReleaseVerificationTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.archive = self.root / 'Kiara-linux-amd64-4.0.33-tauri.tar.gz'
        self.archive.write_bytes(b'isolated Linux release fixture')
        self.key = Ed25519PrivateKey.generate()
        self.public = self.root / 'test-public.pem'
        sidecar(self.archive, '.sha256').write_bytes(release_checksum(self.archive))
        sign_release(self.archive, self.key, public_key_out=self.public)
        self.manifest = sidecar(self.archive, '.manifest.json')
        self.signature = sidecar(self.archive, '.manifest.json.sig')

    def check_release(self, *, version='4.0.33', architecture='amd64', legacy=False):
        verify_release(self.archive, self.public, version, architecture, legacy=legacy)

    def test_manifest_binds_version_release_channel_byte_count_and_digest(self):
        manifest = self.manifest.read_bytes()
        self.key.public_key().verify(self.signature.read_bytes(), manifest)
        self.assertEqual(json.loads(manifest), {
            'format': 'kiara-linux-release-v1', 'archive': self.archive.name,
            'platform': 'linux-amd64-tauri', 'version': '4.0.33',
            'bytes': self.archive.stat().st_size,
            'sha256': release_checksum(self.archive)[:64].decode('ascii'),
        })
        self.check_release()

        arm = self.root / 'Kiara-linux-arm64-4.0.33-tauri.tar.gz'
        arm.write_bytes(self.archive.read_bytes())
        sidecar(arm, '.sha256').write_bytes(release_checksum(arm))
        sign_release(arm, self.key)
        verify_release(arm, self.public, '4.0.33', 'arm64')

    def test_default_does_not_fall_back_to_valid_legacy_signature(self):
        self.manifest.unlink()
        self.signature.unlink()
        with self.assertRaises(FileNotFoundError):
            self.check_release()
        self.check_release(legacy=True)

    def test_wrong_expected_version_or_platform_is_refused(self):
        for expected in ({'version': '4.0.34'}, {'architecture': 'arm64'}):
            with self.subTest(expected=expected), self.assertRaisesRegex(ValueError, 'plateforme attendue'):
                self.check_release(**expected)
        renamed = self.archive.with_name(self.archive.name.replace('4.0.33', '4.0.34'))
        renamed.write_bytes(self.archive.read_bytes())
        sidecar(renamed, '.manifest.json').write_bytes(self.manifest.read_bytes())
        sidecar(renamed, '.manifest.json.sig').write_bytes(self.signature.read_bytes())
        with self.assertRaisesRegex(ValueError, 'Manifeste incompatible'):
            verify_release(renamed, self.public, '4.0.34', 'amd64')

    def test_modified_bytes_refused_for_wrong_size_and_same_size(self):
        content = self.archive.read_bytes()
        for data, reason in ((content + b'+', 'Taille de'), (content[:-1], 'Taille de'),
                             (b'!' + content[1:], 'Empreinte')):
            self.archive.write_bytes(data)
            with self.subTest(reason=reason, size=len(data)), self.assertRaisesRegex(ValueError, reason):
                self.check_release()

    def test_tampered_signature_payload_and_wrong_trusted_key(self):
        original_manifest = self.manifest.read_bytes()
        original_signature = self.signature.read_bytes()
        for path, data in ((self.manifest, original_manifest + b'\n'),
                           (self.signature, bytes([original_signature[0] ^ 1]) + original_signature[1:]),
                           (self.public, Ed25519PrivateKey.generate().public_key().public_bytes(
                               Encoding.PEM, PublicFormat.SubjectPublicKeyInfo))):
            before = path.read_bytes()
            path.write_bytes(data)
            with self.subTest(path=path.name), self.assertRaisesRegex(ValueError, 'Signature Ed25519 invalide'):
                self.check_release()
            path.write_bytes(before)

    def test_rejects_signed_noncanonical_metadata_and_overlimit_byte_count(self):
        raw = self.manifest.read_bytes()
        data = json.loads(raw)
        variants = [raw.replace(b'"bytes":', b'"bytes":1,"bytes":', 1)]
        for changes in ({'bytes': True}, {'bytes': MAX_ARCHIVE_BYTES + 1}, {'platform': 'linux-arm64-tauri'}):
            variants.append((json.dumps({**data, **changes}, sort_keys=True, separators=(',', ':')) + '\n').encode())
        for variant in variants:
            self.manifest.write_bytes(variant)
            self.signature.write_bytes(self.key.sign(variant))
            with self.subTest(variant=variant), self.assertRaisesRegex(ValueError, 'Manifeste incompatible'):
                self.check_release()

    def test_rejects_oversize_metadata_signature_and_non_ed25519_key(self):
        manifest = self.manifest.read_bytes()
        self.manifest.write_bytes(b'x' * (MAX_METADATA_BYTES + 1))
        with self.assertRaisesRegex(ValueError, 'Taille du fichier'):
            self.check_release()
        self.manifest.write_bytes(manifest)

        signature = self.signature.read_bytes()
        for data, reason in ((signature + b'x', 'Taille du fichier'), (signature[:-1], 'Taille de signature')):
            self.signature.write_bytes(data)
            with self.assertRaisesRegex(ValueError, reason):
                self.check_release()
        self.signature.write_bytes(signature)

        wrong_format = ec.generate_private_key(ec.SECP256R1()).public_key()
        self.public.write_bytes(wrong_format.public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo))
        with self.assertRaisesRegex(ValueError, 'Clé publique Ed25519'):
            self.check_release()

    def test_metadata_is_authenticated_before_the_archive_is_read(self):
        self.manifest.write_bytes(self.manifest.read_bytes() + b'\n')
        with patch('maintenance.verify_linux_release.archive_fingerprint') as read_archive:
            with self.assertRaisesRegex(ValueError, 'Signature Ed25519 invalide'):
                self.check_release()
            read_archive.assert_not_called()


class LinuxReleasePublicationTests(unittest.TestCase):
    def test_preexisting_output_preserved_and_partial_outputs_rolled_back(self):
        with tempfile.TemporaryDirectory() as name:
            archive = Path(name) / 'Kiara-linux-amd64-4.0.33-tauri.tar.gz'
            archive.write_bytes(b'fixture')
            sidecar(archive, '.sha256').write_bytes(release_checksum(archive))
            reserved = sidecar(archive, '.manifest.json.sig')
            reserved.write_bytes(b'existing file')

            with self.assertRaises(FileExistsError):
                sign_release(archive, Ed25519PrivateKey.generate())

            self.assertEqual(reserved.read_bytes(), b'existing file')
            self.assertFalse(sidecar(archive, '.manifest.json').exists())
            self.assertFalse(sidecar(archive, '.sha256.sig').exists())

