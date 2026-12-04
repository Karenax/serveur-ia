import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import prepare_eg2_gpu as installer


class PrepareEg2CpuTests(unittest.TestCase):
    def test_resolves_a_venv_launcher_to_its_standalone_python(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary).resolve()
            python, base = path / 'venv/Scripts/python.exe', path / 'base/python.exe'
            for item in (python, base):
                item.parent.mkdir(parents=True)
                item.touch()
            with patch.object(installer.subprocess, 'check_output', side_effect=[
                json.dumps([str(base), False, [3, 12]]), json.dumps([str(base), True, [3, 12]]),
            ]) as probe:
                self.assertEqual(installer.standalone_python(python), base)
            self.assertEqual([call.args[0][0] for call in probe.call_args_list], [str(python), str(base)])

    def test_touches_no_files_when_the_lanceur_owns_the_canonical_runtime(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary).resolve()
            destination = path / 'eg2-python'
            destination.mkdir()
            with patch.dict(installer.TARGETS, eg2=destination), patch.object(installer.socket, 'socket') as listener:
                listener.return_value.__enter__.return_value.connect_ex.return_value = 0
                with self.assertRaisesRegex(ValueError, 'Arrêter le lanceur'):
                    installer.prepare_cpu([], destination, None, None, None, None)
            self.assertEqual(list(path.iterdir()), [destination])

    def test_restores_previous_runtime_when_the_relocated_python_fails(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary).resolve()
            destination = path / 'eg2-python'
            destination.mkdir()
            witness = destination / 'original'
            witness.write_bytes(b'old runtime')

            def prepare(_command, _profile, staged, *_):
                staged.mkdir()
                (staged / 'new').touch()

            def verify(command, **_):
                if command[-1] == '--version':
                    self.assertTrue((destination / 'new').is_file())
                    self.assertFalse(witness.exists())
                    raise subprocess.CalledProcessError(1, command)

            with patch.object(installer, 'prepare_runtime', side_effect=prepare), \
                    patch.object(installer.subprocess, 'run', side_effect=verify):
                with self.assertRaises(subprocess.CalledProcessError):
                    installer.prepare_cpu([], destination, None, None, None, None)
            self.assertEqual(witness.read_bytes(), b'old runtime')
            self.assertEqual(list(path.iterdir()), [destination])


if __name__ == '__main__':
    unittest.main()
