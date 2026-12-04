from codecs import BOM_UTF8
from pathlib import Path
import json
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


class CommonSourcePinsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        scripts = self.root/'maintenance'
        scripts.mkdir()
        for name in ('compile_runtime_locks.py', 'verrous_runtime.py'):
            shutil.copyfile(ROOT/'maintenance'/name, scripts/name)
        self.shared_project = self.root/'shared/pyproject.toml'
        self.shared_project.parent.mkdir()
        shutil.copyfile(ROOT/'shared/pyproject.toml', self.shared_project)
        definitions = json.loads((ROOT/'dependances/verrous/profils.json').read_text(encoding='utf-8'))
        definitions['common_pins']['pyyaml'] = '8.0.0'
        definitions['requirement_sources'] = {'first.in': ['pyyaml'], 'second.txt': ['pyyaml']}
        self.configuration = self.root/'dependances/verrous/profils.json'
        self.configuration.parent.mkdir(parents=True)
        self.configuration.write_text(json.dumps(definitions), encoding='utf-8')
        self.original = b'# direct pins\r\nPyYAML == 6.0.3  # keep this comment\r\nnumpy==2.2.6\r\n'
        self.first = self.root/'first.in'
        self.first.write_bytes(self.original)
        self.second = self.root/'second.txt'

    def sync(self, mode):
        return subprocess.run(
            [sys.executable, '-X', 'utf8', '-B', str(self.root/'maintenance/compile_runtime_locks.py'),
             '--sync-sources', mode],
            capture_output=True, encoding='utf-8', timeout=15,
        )

    def test_check_write_and_idempotence(self):
        self.second.write_bytes(b'pyyaml==6.0.3')
        stale = self.sync('check')
        self.assertNotEqual(stale.returncode, 0)
        self.assertIn('first.in, second.txt', stale.stderr)
        self.assertEqual(self.first.read_bytes(), self.original)
        updated = self.sync('write')
        self.assertEqual(updated.returncode, 0, updated.stderr)
        self.assertEqual(self.first.read_bytes(), self.original.replace(b'6.0.3', b'8.0.0'))
        self.assertEqual(self.second.read_bytes(), b'pyyaml==8.0.0')
        check = self.sync('check')
        self.assertEqual(check.returncode, 0, check.stderr)

    def test_windows_bom_preserved_on_first_line(self):
        configuration = BOM_UTF8 + self.configuration.read_bytes()
        self.configuration.write_bytes(configuration)
        original = BOM_UTF8 + b'PyYAML==6.0.3\r\n# version commune\r\n'
        self.second.write_bytes(original)
        checked = self.sync('check')
        self.assertIn('Pins communes à synchroniser', checked.stderr)
        self.assertEqual(self.second.read_bytes(), original)
        updated = self.sync('write')
        self.assertEqual(updated.returncode, 0, updated.stderr)
        self.assertEqual(self.second.read_bytes(), original.replace(b'6.0.3', b'8.0.0'))
        self.assertEqual(self.configuration.read_bytes(), configuration)
        checked = self.sync('check')
        self.assertEqual(checked.returncode, 0, checked.stderr)

    def test_error_reports_applied_changes_and_allows_retry(self):
        replacement_probe = """
from pathlib import Path
import runpy
import sys
from unittest.mock import patch

replace = Path.replace
mode = sys.argv.pop()
tool = sys.argv[1]
sys.path.insert(0, str(Path(tool).parent))
sys.argv[:] = sys.argv[1:]

def replace_with_failure(source, target):
    if mode == 'concurrent' and target.name == 'first.in':
        target.with_name('second.txt').write_bytes(b'pyyaml==6.0.4 # concurrent edit')
    if mode == 'replace' and target.name == 'second.txt':
        raise PermissionError('replacement refused')
    return replace(source, target)

with patch.object(Path, 'replace', replace_with_failure):
    runpy.run_path(tool, run_name='__main__')
"""
        for mode, existing, expected_second, detail in (
            ('replace', b'pyyaml==6.0.3', b'pyyaml==8.0.0', 'replacement refused'),
            ('concurrent', b'pyyaml==6.0.4 # concurrent edit',
             b'pyyaml==8.0.0 # concurrent edit', 'depuis sa lecture'),
        ):
            with self.subTest(mode=mode):
                self.first.write_bytes(self.original)
                self.second.write_bytes(b'pyyaml==6.0.3')
                command = [sys.executable, '-X', 'utf8', '-B', '-c', replacement_probe,
                           str(self.root/'maintenance/compile_runtime_locks.py'), '--sync-sources', 'write', mode]
                failed = subprocess.run(command, capture_output=True, encoding='utf-8', timeout=15)
                self.assertNotEqual(failed.returncode, 0)
                self.assertIn('interrompue pour second.txt', failed.stderr)
                self.assertIn('Fichiers actualisés (first.in).', failed.stderr)
                self.assertIn(detail, failed.stderr)
                expected_first = self.original.replace(b'6.0.3', b'8.0.0')
                self.assertEqual(self.first.read_bytes(), expected_first)
                self.assertEqual(self.second.read_bytes(), existing)
                retried = self.sync('write')
                self.assertEqual(retried.returncode, 0, retried.stderr)
                self.assertEqual(self.first.read_bytes(), expected_first)
                self.assertEqual(self.second.read_bytes(), expected_second)

    def test_bad_attachment_rejects_all_writes(self):
        for invalid in (
            b'numpy==2.2.6\n',
            b'PyYAML==6.0.3\npyyaml==6.0.3\n',
            b'PyYAML>=6.0.3,<7\n',
            b'PyYAML==6.0.3; python_version=="3.12"\n',
            b'PyYAML==6.0.3 \\\n  --hash=sha256:example\n',
        ):
            with self.subTest(invalid=invalid):
                self.second.write_bytes(invalid)
                failed = self.sync('write')
                self.assertNotEqual(failed.returncode, 0)
                self.assertIn('second.txt', failed.stderr)
                self.assertEqual(self.first.read_bytes(), self.original)
                self.assertEqual(self.second.read_bytes(), invalid)

    def test_inconsistent_shared_project_pin_rejects_all_writes(self):
        self.second.write_bytes(b'pyyaml==6.0.3')
        source = self.shared_project.read_bytes()
        version = json.loads(self.configuration.read_text(encoding='utf-8'))['common_pins']['cryptography']
        expected = f'cryptography=={version}'
        self.shared_project.write_bytes(source.replace(expected.encode(), b'cryptography>=50,<51'))
        failed = self.sync('write')
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn(f'shared/pyproject.toml doit être {expected}', failed.stderr)
        self.assertEqual(self.first.read_bytes(), self.original)
        self.assertEqual(self.second.read_bytes(), b'pyyaml==6.0.3')


if __name__ == '__main__':
    unittest.main()
