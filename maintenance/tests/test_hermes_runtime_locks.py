import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch


MAINTENANCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MAINTENANCE))
import compile_runtime_locks as compiler
import verrous_runtime as verifier


class HermesRuntimeLockTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.out = root / 'dependances/verrous'
        self.out.mkdir(parents=True)
        self.manifest = json.loads((verifier.OUT / 'manifest.json').read_text(encoding='utf-8'))
        self.baseline = self.manifest['environments']['hermes-fred']
        self.digest = self.manifest['runtime_variants'][verifier.HERMES_PYAV_LOCK]
        self.lock = self.out / 'hermes-fred.requirements.txt'
        self.variant = self.out / verifier.HERMES_PYAV_LOCK
        for path in (self.lock, self.variant):
            shutil.copyfile(verifier.OUT / path.name, path)
        self.selected = root / verifier.HERMES_PYAV_RUNTIME_LOCK
        self.selected.parent.mkdir(parents=True)
        shutil.copyfile(self.variant, self.selected)
        self.pointer = self.selected.parent.parent / 'runtime.json'
        self.enterContext(patch.multiple(verifier, ROOT=root, OUT=self.out))
        self.enterContext(patch.multiple(compiler, ROOT=root, OUT=self.out))

    def select(self, path, digest):
        self.pointer.write_text(json.dumps({'runtime_lock': str(path), 'runtime_lock_sha256': digest}),
                                encoding='utf-8')

    def verify(self):
        return verifier.verify_hermes_pointer(self.lock, self.manifest)

    def test_selects_both_approved_versions(self):
        self.select(self.lock, self.baseline['sha256'])
        self.assertEqual(self.verify(), self.baseline['packages'])
        self.select(self.selected, self.digest)
        baseline = {verifier.normalize_package(name): version for name, version in self.baseline['packages'].items()}
        self.assertEqual(self.verify(), {**baseline, 'av': '18.1.1'})

    def test_rejects_an_unapproved_pointer_or_either_changed_file(self):
        unknown = self.selected.with_name('other.txt')
        shutil.copyfile(self.variant, unknown)
        self.select(unknown, self.digest)
        with self.assertRaisesRegex(ValueError, 'aucun verrou approuvé'):
            self.verify()
        self.select(self.selected, '0' * 64)
        with self.assertRaisesRegex(ValueError, 'incohérente'):
            self.verify()
        self.selected.write_bytes(b'av==18.1.0\n')
        self.select(self.selected, self.digest)
        with self.assertRaisesRegex(ValueError, 'incohérente'):
            self.verify()
        shutil.copyfile(self.variant, self.selected)
        self.variant.write_bytes(b'av==18.1.0\n')
        with self.assertRaisesRegex(ValueError, 'Empreinte inattendue'):
            self.verify()

    def test_recompiling_keeps_the_qualified_variant_selected(self):
        profile = {'pins': {'av': '18.1.0'}, 'python': '3.14', 'platform': 'windows'}
        definitions = {'profiles': {'hermes-fred': profile}, 'local_exclusions': []}
        manifest_path = self.out / 'manifest.json'
        manifest_path.write_text(json.dumps(self.manifest), encoding='utf-8')
        self.select(self.selected, self.digest)
        active = self.pointer.read_bytes()

        def fake_uv(command, **_):
            Path(command[-1]).write_text(f'av==18.1.0  --hash=sha256:{"b" * 64}\n', encoding='utf-8')

        with patch.object(compiler, 'load_profiles', return_value=definitions), \
                patch.object(compiler.subprocess, 'run', side_effect=fake_uv):
            compiler.compile_profiles(self.out, ('hermes-fred',), 'uv')

        updated = json.loads(manifest_path.read_text(encoding='utf-8'))
        self.assertEqual(updated['runtime_variants'], self.manifest['runtime_variants'])
        self.assertEqual(updated['environments']['hermes-fred']['sha256'],
                         hashlib.sha256(self.lock.read_bytes()).hexdigest())
        self.assertEqual(self.pointer.read_bytes(), active)
        self.assertEqual(self.verify()['av'], '18.1.1')


if __name__ == '__main__':
    unittest.main()
