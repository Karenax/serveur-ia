from contextlib import redirect_stdout
import hashlib
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


MAINTENANCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MAINTENANCE))
sys.path.insert(0, str(MAINTENANCE.parent / 'lanceur'))
import core
import verrous_runtime as verifier


class StrataRuntimeLockTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name).resolve()
        self.home = root / 'lanceur'
        self.home.mkdir()
        self.runtime = root / 'runtime'
        self.python = self.runtime / 'python' / 'python.exe'
        self.server = self.runtime / 'source' / 'serve' / 'server.py'
        self.legacy = root / 'Strata-src' / '.venv' / 'Scripts' / 'python.exe'
        self.pointer = self.home / 'strata-http-runtime.json'
        self.enterContext(patch.multiple(core, HOME=self.home, PYTHON=self.legacy))
        self.enterContext(patch.object(verifier, 'ROOT', root))

    def select_portable(self):
        for path in (self.python, self.server):
            path.parent.mkdir(parents=True)
            path.write_bytes(path.name.encode('utf-8'))
        python_sha = hashlib.sha256(self.python.read_bytes()).hexdigest()
        server_sha = hashlib.sha256(self.server.read_bytes()).hexdigest()
        self.pointer.write_text(json.dumps({'format': 2, 'root': str(self.runtime),
                                            'python_sha256': python_sha, 'server_sha256': server_sha,
                                            'source_files': {'serve/server.py': server_sha}}), encoding='utf-8')

    def test_selects_installed_pointer_then_returns_to_launcher_python(self):
        self.assertEqual(verifier.environment('strata'), self.legacy)
        self.select_portable()
        self.assertEqual(verifier.environment('strata'), self.python)
        self.pointer.unlink()
        self.assertEqual(verifier.environment('strata'), self.legacy)

    def test_does_not_fall_back_when_the_pointer_is_invalid(self):
        self.select_portable()
        self.server.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'Empreinte invalide'):
            verifier.environment('strata')

    def test_portable_strata_checks_its_own_wheelhouse(self):
        manifest_name = 'kiara-shared.build-manifest.json'
        artifact = {'manifest': manifest_name, 'wheelhouses': {'strata': 'dependances/kiara-shared'}}
        bundled = self.runtime / 'local-wheels'
        canonical = verifier.ROOT / 'dependances/kiara-shared'
        for directory in (bundled, canonical):
            directory.mkdir(parents=True)
            (directory / manifest_name).touch()
        with patch.object(verifier.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)) as run:
            self.assertEqual(verifier.verify_shared_installation('strata', self.python, artifact, None), str(bundled))
            self.assertEqual(run.call_args.args[0][-2:], ['--output', str(bundled)])
            self.assertEqual(verifier.verify_shared_installation('strata', self.legacy, artifact, None), str(canonical))
            self.assertEqual(verifier.verify_shared_installation('lanceur', self.python, artifact, None), str(canonical))
        (bundled / manifest_name).unlink()
        with patch.object(verifier.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)):
            self.assertEqual(verifier.verify_shared_installation('strata', self.python, artifact, None), str(canonical))
        (canonical / manifest_name).unlink()
        with self.assertRaisesRegex(FileNotFoundError, 'local-wheels'):
            verifier.verify_shared_installation('strata', self.python, artifact, None)


class LauncherRuntimeLockTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name).resolve()
        self.data = root / 'recette'
        self.data.mkdir()
        self.pointer = self.data / 'launcher-runtime.json'
        self.python = root / 'toolchain' / 'portable-lanceur' / 'python.exe'
        self.python.parent.mkdir(parents=True)
        self.python.write_bytes(b'python de recette')
        self.selection = {'format': 1, 'python': self.python.relative_to(root).as_posix(),
                          'sha256': hashlib.sha256(self.python.read_bytes()).hexdigest()}
        self.enterContext(patch.object(verifier, 'ROOT', root))
        self.enterContext(patch.dict(os.environ, {'KIARA_DATA_DIR': str(self.data)}))

    def write_selection(self, **overrides):
        self.pointer.write_text(json.dumps({**self.selection, **overrides}), encoding='utf-8')

    def test_selects_configured_python_and_refuses_a_changed_file(self):
        self.assertIsNone(verifier.configured_launcher_python())
        self.write_selection()
        self.assertEqual(verifier.configured_launcher_python(), self.python)
        self.python.write_bytes(b'fluctuation du binaire')
        with self.assertRaisesRegex(ValueError, 'Empreinte du Python du lanceur'):
            verifier.configured_launcher_python()

    def test_refuses_a_python_outside_toolchain(self):
        (self.data.parent / 'python.exe').write_bytes(self.python.read_bytes())
        self.write_selection(python='toolchain/../python.exe')
        with self.assertRaisesRegex(ValueError, 'introuvable dans toolchain'):
            verifier.configured_launcher_python()

    def test_checks_the_launcher_against_strata_pins_on_full_run_only(self):
        self.write_selection()
        manifest = {'environments': {'strata': {'packages': {'psutil': '7.2.2'}}}, 'local_exclusions': []}
        (self.data / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
        for profile in (None, 'strata'):
            with self.subTest(profile=profile), redirect_stdout(StringIO()) as output:
                with (patch.object(verifier, 'OUT', self.data), patch.object(verifier, 'PROFILES', ('strata',)),
                      patch.object(verifier, 'verified_lock') as lock, patch.object(verifier, 'environment'),
                      patch.object(verifier, 'inventory', return_value={'psutil': '7.2.2'}) as inventory):
                    verifier.check(profile)
                entries = json.loads(output.getvalue())['environments']
                self.assertEqual(entries[0]['runtime'], 'strata')
                if profile is None:
                    self.assertEqual(entries[1]['lock_profile'], 'strata')
                    self.assertEqual(entries[1]['runtime'], 'lanceur')
                    self.assertTrue(entries[1]['passed'])
                    inventory.assert_called_with(self.python)
                    self.assertEqual([call.args[0] for call in lock.call_args_list], ['strata', 'strata'])
                else:
                    self.assertEqual(len(entries), 1)


if __name__ == '__main__':
    unittest.main()
