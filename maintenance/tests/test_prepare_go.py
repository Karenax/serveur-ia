"""Exercise the pinned Windows Go archive contract without running Go."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from maintenance import prepare_go


class GoToolchainTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.client = self.root / 'client-qwen'
        tools = self.client / 'wireguard-tools'
        tools.mkdir(parents=True)
        self.archive = tools / 'go1.27.4.windows-amd64.zip'
        self.installed = tools / 'versions/go1.27.4'
        self.files = {
            'go/VERSION': b'go1.27.4',
            'go/bin/go.exe': b'fake launcher',
            'go/pkg/tool/windows_amd64/compile.exe': b'fake compiler',
            'go/src/runtime/runtime.go': b'package runtime',
        }
        self.write_archive()

    def write_archive(self, raw_names=None):
        with zipfile.ZipFile(self.archive, 'w') as archive:
            for filename, content in self.files.items():
                archive.writestr(filename, content)
        contents = self.archive.read_bytes()
        for normal, raw in (raw_names or {}).items():
            contents = contents.replace(normal, raw)
        if raw_names:
            self.archive.write_bytes(contents)
        pin = {'version': 'go1.27.4', 'sha256': hashlib.sha256(contents).hexdigest()}
        (self.client / 'wireguard-toolchain.json').write_text(json.dumps(pin), encoding='utf-8')

    def test_prepare_and_verify_the_same_exact_tree_without_network(self):
        with patch.object(prepare_go.urllib.request, 'urlretrieve') as download:
            executable = prepare_go._prepare_windows_go(self.root)
            self.assertEqual(executable, self.installed / 'go/bin/go.exe')
            self.assertEqual(prepare_go.verify_windows_go(self.root), executable)
            self.assertEqual(prepare_go._prepare_windows_go(self.root), executable)
        download.assert_not_called()

    def test_rejects_modified_launcher_compiler_and_standard_library(self):
        prepare_go._prepare_windows_go(self.root)
        for filename, content in self.files.items():
            with self.subTest(filename=filename):
                file = self.installed / filename
                file.write_bytes(b'!' + content[1:])
                with self.assertRaisesRegex(ValueError, 'Fichier modifié'):
                    prepare_go.verify_windows_go(self.root)
                file.write_bytes(content)

    def test_rejects_extra_files_and_missing_members(self):
        prepare_go._prepare_windows_go(self.root)
        extra = self.installed / 'go/bin/extra.dll'
        extra.write_bytes(b'extra')
        with self.assertRaisesRegex(ValueError, 'Entrée inattendue'):
            prepare_go.verify_windows_go(self.root)
        extra.unlink()
        (self.installed / 'go/pkg/tool/windows_amd64/compile.exe').unlink()
        with self.assertRaisesRegex(ValueError, 'manquant'):
            prepare_go.verify_windows_go(self.root)

    def test_rejects_a_modified_archive_before_accepting_a_cached_tree(self):
        prepare_go._prepare_windows_go(self.root)
        with self.archive.open('ab') as archive:
            archive.write(b'changed')
        with self.assertRaisesRegex(ValueError, 'Empreinte'):
            prepare_go.verify_windows_go(self.root)

    def test_rejects_ambiguous_or_escaping_archive_paths(self):
        invalid_names = ('go/../escape.exe', 'go/Bin/other.exe', 'go/bin/CON.txt', 'go/other.exe')
        for name in invalid_names:
            with self.subTest(name=name):
                self.files[name] = b'invalid'
                raw_names = {b'go/other.exe': b'go\\other.exe'} if name == 'go/other.exe' else None
                self.write_archive(raw_names)
                with self.assertRaisesRegex(ValueError, 'inattendue|Collision'):
                    prepare_go._prepare_windows_go(self.root)
                self.assertFalse(self.installed.exists())
                del self.files[name]

    def test_verify_only_never_downloads_if_the_archive_is_missing(self):
        prepare_go._prepare_windows_go(self.root)
        self.archive.unlink()
        with patch.object(prepare_go.urllib.request, 'urlretrieve') as download:
            with self.assertRaises(FileNotFoundError):
                prepare_go.verify_windows_go(self.root)
        download.assert_not_called()


if __name__ == '__main__':
    unittest.main()
