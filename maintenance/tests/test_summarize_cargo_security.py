import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import summarize_cargo_security as cargo_security


class CargoSecurityTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.project = self.root / 'client-tauri'
        self.project.mkdir()
        (self.project / 'Cargo.toml').write_text('[package]\nname="kiara"\nversion="0.1.0"\n', encoding='utf-8')
        (self.project / 'Cargo.lock').write_text('# locked\n', encoding='utf-8')
        self.report = json.dumps({'passed': False, 'affected': [
            {'ecosystem': 'crates.io', 'package': 'chrono', 'version': '0.4.45',
             'sources': ['client-tauri/Cargo.lock'], 'ids': ['RUSTSEC-test']},
            {'ecosystem': 'PyPI', 'package': 'example', 'version': '1.0', 'sources': ['requirements.txt']},
        ]}).encode()

    def test_only_the_affected_version_is_counted_for_each_target(self):
        calls = ['cargo 1.98.0\nhost: x86_64-unknown-linux-gnu\n',
                 'kiara v0.1.0 (/app)\nchrono v0.4.46\n',
                 'kiara v0.1.0 (/app)\nchrono v0.4.45 (*)\n']
        with patch.object(cargo_security, 'cargo_output', side_effect=calls) as probe:
            result = cargo_security.summarize(self.report, self.root, 'cargo')
        self.assertEqual(len(result['findings']), 1)
        self.assertEqual(result['findings'][0]['selected'], {
            'x86_64-unknown-linux-gnu': False, 'aarch64-unknown-linux-gnu': True,
        })
        self.assertIn('--locked', probe.call_args.args[1])
        self.assertIn('--offline', probe.call_args.args[1])
        self.assertIn('tauri/custom-protocol', probe.call_args.args[1])
        self.assertFalse(json.loads(self.report)['passed'])

    def test_timeout_or_unreadable_graph_has_unknown_coverage(self):
        host = 'cargo 1.98.0\nhost: x86_64-pc-windows-msvc\n'
        for error in (subprocess.TimeoutExpired('cargo', 60), 'a warning instead of a graph\n'):
            with self.subTest(error=error), patch.object(cargo_security, 'cargo_output', side_effect=[host, error]):
                result = cargo_security.summarize(self.report, self.root, 'cargo')
                self.assertFalse(result['targets']['x86_64-pc-windows-msvc']['checked'])
                self.assertIsNone(result['findings'][0]['selected']['x86_64-pc-windows-msvc'])

    def test_no_rust_advisory_leaves_cargo_unused(self):
        report = b'{"passed": true, "affected": []}'
        with patch.object(cargo_security, 'cargo_output') as probe:
            result = cargo_security.summarize(report, self.root, 'cargo')
        self.assertEqual(result['findings'], [])
        probe.assert_not_called()

    def test_command_reports_a_failure_when_the_graph_cannot_be_checked(self):
        report = self.root / 'osv.json'
        report.write_bytes(self.report)
        output = self.root / 'graph.json'
        result = subprocess.run([
            sys.executable, '-B', cargo_security.__file__, '--report', str(report),
            '--output', str(output), '--root', str(self.root),
            '--cargo', str(self.root / 'cargo-indisponible.exe'),
        ], capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 1, result.stderr)
        graph = json.loads(output.read_text(encoding='utf-8'))
        self.assertIn('error', graph)
        self.assertEqual(graph['targets'], {})


if __name__ == '__main__':
    unittest.main()
