import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from core import read_json, write_json
from model_profiles import CONFIG_FILES, JOURNAL, ModelProfiles, recover_profile
from publication_window import PublicationWindow


class ModelProfileTests(unittest.TestCase):
    def setUp(self):
        project = Path('D:/temp')
        temporary = tempfile.TemporaryDirectory(prefix='kiara-test-profils-',
                                                dir=project if project.is_dir() else None)
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.lock = threading.RLock()
        self.window = PublicationWindow(self.home / 'publication.json', self.lock)
        self.current = {'model_name': 'Qwen4', 'host': '127.0.0.1', 'port': 8080,
                        'api_key': 'local', 'cors_origins': '', 'trusted_origins': ''}
        for name in CONFIG_FILES:
            write_json(self.home / name, self.current)
        target = self.home / 'profils-strata/flash-next'
        binary = self.home / 'vision.exe'
        binary.touch()
        write_json(target / 'base-strata.json', {'model_name': 'Flash Next',
                   'vision': {'exe': str(binary), 'mmproj': str(binary)}})
        write_json(target / 'reglages.json', {'model_name': 'Flash Next', 'context': 524288})
        self.console = SimpleNamespace(
            home=self.home, lock=self.lock, base=self.current, settings=lambda: self.current,
            processes=Mock(return_value=[object()]), supervisor=Mock(return_value=None), stop=Mock(),
            current_run=lambda: {}, start=Mock(), operations=SimpleNamespace(desired=True),
            remote=SimpleNamespace(lock=self.lock, publication=self.window, agent_active=0, active=0,
                                   maintenance=False, scheduler=Mock()),
        )
        self.console.remote.scheduler.snapshot.return_value = {'active': 0, 'waiting': 0}
        self.profiles = ModelProfiles(self.console)

    def test_basalt_restart_after_stop(self):
        directory = self.home / 'basalt'
        directory.mkdir()
        script = directory / 'kiara_basalt.py'
        exe = self.home / 'bin' / 'basalt.exe'
        python = self.home / '.venv' / 'Scripts' / 'pythonw.exe'
        model = self.home / 'model.basalt'
        for path in (script, exe, python, model):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        write_json(directory / 'basalt.json', {
            'model_name': 'Mistral-5-Nano-Uncensored-Basalt', 'host': '127.0.0.1',
            'port': 8080, 'exe': str(exe), 'model': str(model)})
        write_json(self.home / 'session.json', {'directory': str(directory)})
        self.console.processes.return_value = []
        status = self.profiles.status()
        self.assertEqual(status['current'], 'basalt')
        self.assertEqual(status['profiles'][-1]['label'], 'M5nano (Basalt)')
        with patch('model_profiles.subprocess.Popen') as launch, patch('model_profiles.available_port'):
            self.console.remote.active = 1
            with self.assertRaises(ValueError):
                self.profiles.select('basalt')
            self.console.remote.active = 0
            launch.return_value.poll.return_value = None
            launch.return_value.pid = 123
            self.assertEqual(self.profiles.select('basalt')['phase'], 'loading')
            with self.assertRaises(ValueError):
                self.profiles.select('basalt')
            launch.assert_called_once()
            self.assertEqual(launch.call_args.args[0], [str(python), '-E', '-s', '-B', str(script)])
            write_json(self.home / 'session.json', {'directory': str(directory), 'worker': {'pid': 456}})
            self.console.current_run = lambda: {'engine': 'basalt', 'supervisor': {'pid': 456}}
            self.assertTrue(self.profiles.busy)
            self.console.supervisor.return_value = object()
            self.assertFalse(self.profiles.busy)
            self.assertEqual(self.profiles.status('pret')['current'], 'basalt')
            self.assertEqual(read_json(self.home / 'reglages.json'), self.current)

    def select(self):
        with patch('model_profiles.validate', side_effect=lambda settings, **_: settings):
            with patch('model_profiles.threading.Thread') as thread:
                thread.side_effect = lambda *, target, args, **_: SimpleNamespace(start=lambda: target(*args))
                return self.profiles.select('flash-next')

    def test_selects_all_settings_and_preserves_server_access(self):
        with patch.object(self.profiles, '_wait_ready'):
            status = self.select()
        self.assertEqual(status['phase'], 'ready')
        self.assertEqual(status['current'], 'flash-next')
        self.assertEqual(self.console.start.call_args.args[0]['context'], 524288)
        self.assertEqual(self.console.start.call_args.args[0]['api_key'], 'local')
        self.assertFalse(self.window.pending())

    def test_failed_launch_restores_previous_profile(self):
        with patch.object(self.profiles, '_wait_ready', side_effect=[RuntimeError('GPU'), None]):
            with self.assertLogs('model_profiles', level='ERROR'):
                status = self.select()
        self.assertEqual(status['phase'], 'error')
        self.assertTrue(status['restored'])
        self.assertEqual(self.console.start.call_args.args[0], self.current)
        self.assertEqual(read_json(self.home / 'base-strata.json'), self.current)
        self.assertFalse(self.window.pending())

    def test_active_request_prevents_switch(self):
        self.window.active = 1
        with self.assertRaisesRegex(ValueError, 'traite une demande'):
            self.select()
        self.console.stop.assert_not_called()

    def test_replays_configuration_after_an_interrupted_save(self):
        selected = dict.fromkeys(CONFIG_FILES, {'model_name': 'Flash Next'})
        write_json(self.home / JOURNAL, selected)
        recover_profile(self.home)
        self.assertFalse((self.home / JOURNAL).exists())
        self.assertEqual(self.console.settings()['model_name'], 'Qwen4')
        self.assertEqual(read_json(self.home / 'reglages.json'), selected['reglages.json'])
