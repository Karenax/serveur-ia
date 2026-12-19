"""Direct contracts for shared file locking and conversation shell assembly."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from kiara_shared import file_lock
from kiara_shared.conversation_shell import modern_chat

ROOT = Path(__file__).resolve().parents[2]
LOCK_PROBE = """
from pathlib import Path
import sys
from kiara_shared import file_lock

file_lock.LOCK_TIMEOUT = 1
try:
    with file_lock.locked(Path(sys.argv[1])):
        print('acquired')
except OSError as error:
    if str(error) != 'Le fichier est occupé. Réessayer dans quelques secondes.':
        raise
    print('occupied')
"""


class SharedContractsTests(unittest.TestCase):
    def probe_file_lock(self, path):
        result = subprocess.run(
            [sys.executable, '-B', '-X', 'utf8', '-c', LOCK_PROBE, str(path)],
            capture_output=True, text=True, encoding='utf-8', timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def test_file_lock_keeps_outer_lock_until_exit(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'history.json'
            unrelated = Path(folder) / 'other.json'
            with self.assertRaisesRegex(RuntimeError, 'fixture interruption'):
                with file_lock.locked(target):
                    # A nested history read must neither deadlock nor release the outer lock.
                    with file_lock.locked(target):
                        pass
                    self.assertEqual(self.probe_file_lock(target), 'occupied')
                    self.assertEqual(self.probe_file_lock(unrelated), 'acquired')
                    raise RuntimeError('fixture interruption')
            self.assertEqual(self.probe_file_lock(target), 'acquired')

    def test_conversation_shell_refuses_missing_required_anchors(self):
        client = ROOT / 'client-qwen'
        chat = (client / 'chat.html').read_text(encoding='utf-8')
        shell = (client / 'kiara-shell.html').read_text(encoding='utf-8')
        toolbar = '<!-- conversation-toolbar -->'
        rendered = modern_chat(chat, shell)
        self.assertIn('data-kiara-unified-navigation="true"', rendered)
        self.assertNotIn(toolbar, rendered)

        for name in ('new', 'history', 'account', 'tools', 'local'):
            with self.subTest(anchor=name):
                anchor = f'<!-- shell:{name} -->'
                self.assertEqual(chat.count(anchor), 1)
                with self.assertRaisesRegex(ValueError, 'Éléments de navigation Conversations incomplets'):
                    modern_chat(chat.replace(anchor, '', 1), shell)
        self.assertEqual(shell.count(toolbar), 1)
        with self.assertRaises(ValueError):
            modern_chat(chat, shell.replace(toolbar, '', 1))
