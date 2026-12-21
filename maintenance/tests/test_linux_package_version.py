"""The package version must agree with the Linux Tauri executable."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from maintenance.package_linux_client import build, glib_lock_policy, validate_desktop_dist, validate_linux_requirements, validate_tauri_binary


class LinuxPackageVersionTests(unittest.TestCase):
    def test_build_requires_native_provenance_before_preparing_output(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            binary = root / 'kiara'
            header = bytearray(20)
            header[:6] = b'\x7fELF\x02\x01'
            header[18:20] = (62).to_bytes(2, 'little')
            binary.write_bytes(header + b'KIARA_TAURI_VERSION=4.0.12\0')
            output = root / 'dist'
            with self.assertRaisesRegex(ValueError, 'Manifeste de construction Tauri Linux absent'):
                build(output, 'amd64', binary, '4.0.12')
            (root / 'tauri-build.json').write_text('{}', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'Verrou Cargo de la construction Tauri Linux absent'):
                build(output, 'amd64', binary, '4.0.12')
            self.assertFalse(output.exists())

    def test_binary_version_and_architecture_are_required(self):
        with TemporaryDirectory() as temporary:
            binary = Path(temporary) / 'kiara'
            header = bytearray(20)
            header[:6] = b'\x7fELF\x02\x01'
            header[18:20] = (62).to_bytes(2, 'little')
            for payload in (b'', b'KIARA_TAURI_VERSION=0.1.0\0',
                            b'KIARA_TAURI_VERSION=4.0.10\0KIARA_TAURI_VERSION=4.0.10\0'):
                binary.write_bytes(header + payload)
                with self.assertRaises(ValueError):
                    validate_tauri_binary(binary, 'amd64', '4.0.10')
            binary.write_bytes(header + b'KIARA_TAURI_VERSION=4.0.10\0')
            self.assertEqual(binary, validate_tauri_binary(binary, 'amd64', '4.0.10'))
            with self.assertRaises(ValueError):
                validate_tauri_binary(binary, 'arm64', '4.0.10')

    def test_glib_provenance_matches_effective_lock(self):
        registry = b'source = "registry+https://github.com/rust-lang/crates.io-index"\n'
        backport = b'[[package]]\nname = "glib"\nversion = "0.18.5"\n'
        old_checksum = b'233daaf6e83ae6a12a52055f568f9d7cf4671dabb78ff9560ab6da230ce00ee5'
        old_input = backport + registry + b'checksum = "' + old_checksum + b'"\n'
        upstream = b'[[package]]\nname = "glib"\nversion = "0.22.11"\n'
        new_checksum = b'c9c4cbf1972a07741ae5ce9b23a582a90efc69745fc713f8b037b8d962f604da'
        new_lock = upstream + registry + b'checksum = "' + new_checksum + b'"\n'
        self.assertEqual(glib_lock_policy(old_input, effective=False),
                         glib_lock_policy(backport, effective=True))
        self.assertEqual(glib_lock_policy(new_lock, effective=False),
                         glib_lock_policy(new_lock, effective=True))
        for invalid in (old_input, upstream, new_lock.replace(new_checksum, b'a' * 64),
                        new_lock.replace(b'crates.io-index', b'other-index'), backport + new_lock):
            with self.subTest(lock=invalid), self.assertRaises(ValueError):
                glib_lock_policy(invalid, effective=True)
        with self.assertRaises(ValueError):
            glib_lock_policy(backport, effective=False)

    def test_desktop_distribution_is_complete_and_secret_free(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / 'assets').mkdir()
            (root / 'assets/index-test.js').write_text('export {};\n', encoding='utf-8')
            (root / 'assets/index-test.css').write_text('body{}\n', encoding='utf-8')
            index = root / 'index.html'
            index.write_text('<!doctype html><html><body><div id="root"></div>'
                             '<script type="module" src="/bureau-pilote/assets/index-test.js"></script>'
                             '<link rel="stylesheet" href="/bureau-pilote/assets/index-test.css"></body></html>',
                             encoding='utf-8')
            self.assertEqual(validate_desktop_dist(root), root.resolve())
            desktop_index = index.read_text(encoding='utf-8')
            index.write_text(desktop_index.replace('/bureau-pilote/assets/', '/assets/'), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'base /bureau-pilote/'):
                validate_desktop_dist(root)
            index.write_text(desktop_index, encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'ressource absente'):
                (root / 'assets/index-test.js').unlink()
                validate_desktop_dist(root)
            (root / 'assets/index-test.js').write_text('export {};\n', encoding='utf-8')
            (root / 'assets/secret.key').write_text('interdit', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'donnée sensible'):
                validate_desktop_dist(root)
            (root / 'assets/secret.key').unlink()
            (root / 'assets/index-test.js').unlink()
            with self.assertRaisesRegex(ValueError, 'ressource absente'):
                validate_desktop_dist(root)

    def test_lock_must_match_direct_requirements(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root/'requirements.txt').write_text('demo==1.2.3\n', encoding='utf-8')
            lock = root/'requirements.lock'
            lock.write_text('demo==1.2.3 --hash=sha256:' + 'a'*64 + '\n', encoding='utf-8')
            validate_linux_requirements(root)
            for invalid in ('demo==1.2.4 --hash=sha256:'+'a'*64+'\n', 'demo==1.2.3\n', ''):
                lock.write_text(invalid, encoding='utf-8')
                with self.assertRaises(ValueError):
                    validate_linux_requirements(root)


if __name__ == '__main__':
    unittest.main()
