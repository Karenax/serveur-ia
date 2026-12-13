"""Focused checks of launch configuration, local HTTP boundaries and process ownership."""
import hashlib
import json
from pathlib import Path
import re
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import urllib.error
import urllib.request
import psutil
from core import ROOT, BASE_PATH, PYTHON, HIDDEN, arg, read_json, write_json, defaults_from_config, build_config, validate, matching_servers, process_identity, stop_processes
from core import read_strata_http_runtime, resolve_strata_http_runtime
from app import Controller, serve
from runtime import supervise
from strata_engine import verify_installed

LEGACY_Q4_CONFIGS = [
    ROOT / 'comparatifs/profils-p100/strata-q4-p100-hybride.json',
    ROOT / 'strata-q4-p100-hybride.json',
]

def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]

class LaunchTests(unittest.TestCase):
    def setUp(self):
        self.base = read_json(BASE_PATH)
        self.settings = defaults_from_config(self.base)

    def test_default_profile_and_unchanged_native_options(self):
        s = validate(self.settings, True)
        self.assertEqual((s['context'], s['workers'], s['history_slots']), (524288, 15, 8))
        self.assertEqual(s['model_name'], 'qwen3.8-flash-next-iq4-xs')
        self.assertFalse(s['mtp_enabled'])
        self.assertEqual(self.base['args'][self.base['args'].index('--draft') + 1], 'dflash2')
        self.assertTrue(s['history_enabled'])
        cfg = build_config(self.base, s)
        self.assertEqual((arg(cfg, '--max-context'), arg(cfg, '--rope-scaling'), arg(cfg, '--rope-scale')),
                         ('524288', 'yarn', '2.0'))
        native = build_config(cfg, {**s, 'context': 262144})
        self.assertNotIn('--rope-scaling', native['args'])
        self.assertNotIn('--rope-scale', native['args'])
        intermediate = build_config(native, {**s, 'context': 327680})
        self.assertEqual(arg(intermediate, '--rope-scale'), '1.25')
        for flag in ['--resident-cpu-experts', '--mmap-experts', '--no-prefill-borrow']:
            self.assertIn(flag, cfg['args'])
        self.assertEqual(cfg['env'], self.base['env'])
        self.assertEqual(cfg['args'][cfg['args'].index('--pack') + 1], self.settings['pack'])
        self.assertNotIn('C:/Strata-cache', json.dumps(cfg))

    def test_network_requires_key_and_rejects_bad_origins(self):
        s = {**self.settings, 'host': '0.0.0.0'}
        with self.assertRaises(ValueError):
            validate(s)
        s['api_key'] = 'TEST-ONLY-' + 'x' * 32
        cfg = build_config(self.base, s)
        self.assertEqual(cfg['host'], '0.0.0.0')
        with self.assertRaises(ValueError):
            validate({**s, 'trusted_origins': 'https://example.org/path'})
        with self.assertRaises(ValueError):
            validate({**s, 'context': 524289})

    def test_three_gpu_dense_and_experts_survive_settings_roundtrip(self):
        settings = {**self.settings, 'gpus': 'GPU-dense,GPU-experts-a,GPU-experts-b'}
        cfg = build_config(self.base, settings)
        self.assertNotIn('--layer-split', cfg['args'])
        self.assertNotIn('--split-device', cfg['args'])
        self.assertIn('--remote-expert-opt', cfg['args'])
        for option in ('--expert-cache-device1', '--expert-cache-device2'):
            self.assertEqual(cfg['args'][cfg['args'].index(option) + 1], 'auto')
        again = build_config(cfg, defaults_from_config(cfg))
        self.assertEqual(again['args'], cfg['args'])
        self.assertEqual(again['env']['CUDA_VISIBLE_DEVICES'], settings['gpus'])
        fallback = build_config(cfg, {**self.settings, 'gpus': 'GPU-a,GPU-b', 'layer_split': 24})
        self.assertNotIn('--remote-expert-opt', fallback['args'])
        self.assertNotIn('--expert-cache-device2', fallback['args'])
        self.assertEqual(fallback['args'][fallback['args'].index('--layer-split') + 1], '24')
        for invalid in ('GPU-a,GPU-a,GPU-b', '0,1,2,3', ''):
            with self.subTest(gpus=invalid), self.assertRaises(ValueError):
                validate({**settings, 'gpus': invalid})

    def test_single_gpu_removes_split_and_remote_expert_options(self):
        multi = build_config(self.base, {**self.settings, 'gpus': 'GPU-a,GPU-b,GPU-c'})
        single = build_config(multi, {**self.settings, 'gpus': 'GPU-a'})
        self.assertEqual(single['env']['CUDA_VISIBLE_DEVICES'], 'GPU-a')
        for flag in ('--layer-split', '--split-device', '--remote-expert-opt', '--expert-cache-device1', '--expert-cache-device2'):
            self.assertNotIn(flag, single['args'])
    def test_mtp_and_history_can_be_disabled_without_changing_sources(self):
        mtp = build_config(self.base, {**self.settings, 'mtp_enabled': True, 'mtp_path': 'mtp-fixture'})
        cfg = build_config(mtp, {**self.settings, 'mtp_enabled': False, 'history_enabled': False})
        self.assertNotIn('--mtp', cfg['args'])
        self.assertEqual(cfg['args'][cfg['args'].index('--spec') + 1], '1')
        self.assertEqual(cfg['args'][cfg['args'].index('--prompt-cache') + 1], '0')

    def test_dflash_window_survives_roundtrip_without_loading_mtp(self):
        cfg = build_config(self.base, {**self.settings, 'mtp_enabled': False, 'spec': 6})
        self.assertNotIn('--mtp', cfg['args'])
        self.assertEqual(cfg['args'][cfg['args'].index('--spec') + 1], '6')
        again = build_config(cfg, defaults_from_config(cfg))
        self.assertEqual(again['args'], cfg['args'])
        mtp = build_config(cfg, {**self.settings, 'mtp_enabled': True, 'mtp_path': 'mtp-fixture'})
        self.assertIn('--mtp', mtp['args'])
        for flag in ('--draft', '--draft-model', '--draft-fallback', '--draft-conf', '--mtp-draft-vocab'):
            self.assertNotIn(flag, mtp['args'])

    def test_native_iq_pack_keeps_its_spec_window_without_an_mtp_sidecar(self):
        base = {**self.base, 'native_iq_pack': True,
                'args': ['--pack', self.settings['pack'], '--native', self.settings['native']]}
        cfg = build_config(base, {**self.settings, 'mtp_enabled': False, 'spec': 2})
        self.assertEqual(arg(cfg, '--spec'), '2')
        self.assertNotIn('--mtp', cfg['args'])

    def test_second_start_is_blocked_before_worker_writes_state(self):
        with tempfile.TemporaryDirectory() as temporary:
            controller = Controller(temporary, include_legacy=False)
            write_json(controller.pointer, {'directory': temporary, 'worker': process_identity(psutil.Process())})
            with self.assertRaisesRegex(ValueError, 'déjà lancé'):
                controller.start(self.settings)
            self.assertFalse((Path(temporary) / 'sessions').exists())

    def strata_http_fixture(self, folder, version=1):
        root = folder / 'portable'
        python = root / 'python' / 'python.exe'
        server = root / 'source' / 'serve' / 'server.py'
        for path, content in ((python, b'recipe-python'), (server, b'recipe-server')):
            path.parent.mkdir(parents=True)
            path.write_bytes(content)
        pointer = {'format': version, 'root': str(root),
                   'python_sha256': hashlib.sha256(python.read_bytes()).hexdigest(),
                   'server_sha256': hashlib.sha256(server.read_bytes()).hexdigest()}
        if version == 2:
            module = server.with_name('ram_residency.py')
            module.write_bytes(b'recipe-module')
            pointer['source_files'] = {'serve/server.py': pointer['server_sha256'],
                                       'serve/ram_residency.py': hashlib.sha256(module.read_bytes()).hexdigest()}
        return pointer, python, server

    def test_strata_http_pointer_pins_only_the_server_child(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary).resolve()
            controller = Controller(folder, include_legacy=False)
            pointer, python, server = self.strata_http_fixture(folder, version=2)
            pointer_path = folder / 'strata-http-runtime.json'
            write_json(pointer_path, pointer)
            process = SimpleNamespace(pid=psutil.Process().pid)
            with (patch('app.validate', return_value=self.settings), patch('app.available_port'),
                  patch.object(controller, 'processes', return_value=[]),
                  patch.object(controller, 'supervisor', return_value=None),
                  patch('app.psutil.virtual_memory', return_value=SimpleNamespace(available=64 * 2**30)),
                  patch('app.subprocess.Popen', return_value=process) as supervisor):
                controller.start(self.settings)
            self.assertEqual(supervisor.call_args.args[0][0], str(PYTHON))
            session = Path(read_json(controller.pointer)['directory'])
            config_path = session / 'strata.json'
            cfg = read_json(config_path)
            self.assertEqual(cfg['cwd'], controller.base['cwd'])
            self.assertEqual(cfg['strata_http_runtime'], pointer)
            write_json(pointer_path, {'format': 2})
            cfg['env']['STRATA_P100_DIAGNOSTIC_SYNC_FILE'] = str(folder / 'test-marker.flag')
            write_json(config_path, cfg)
            with patch('runtime.subprocess.Popen', side_effect=RuntimeError('test sans démarrer le moteur')) as spawn:
                supervise(config_path, session, mock=True)
            self.assertEqual(spawn.call_args.args[0][:7],
                             [str(python), '-E', '-s', '-B', '-u', '-m', 'serve.server'])
            self.assertEqual(spawn.call_args.kwargs['cwd'], server.parent.parent)

    def test_strata_http_pointer_rejects_bad_json_fields_paths_and_hashes(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary).resolve()
            self.assertIsNone(read_strata_http_runtime(folder))
            pointer, python, server = self.strata_http_fixture(folder)
            pointer_path = folder / 'strata-http-runtime.json'
            write_json(pointer_path, pointer)
            self.assertEqual(read_strata_http_runtime(folder), pointer)
            self.assertEqual(resolve_strata_http_runtime(pointer), (python, server.parent.parent))
            for data in ('{', '{"format":1,"format":1}', json.dumps({**pointer, 'extra': 1})):
                with self.subTest(data=data):
                    pointer_path.write_text(data, encoding='utf-8')
                    with self.assertRaises(ValueError):
                        read_strata_http_runtime(folder)
            for runtime in ({**pointer, 'format': True}, {**pointer, 'root': 'portable'},
                            {**pointer, 'root': str(python.parent / '..')},
                            {**pointer, 'python_sha256': '0' * 64},
                            {**pointer, 'server_sha256': '0' * 64}):
                with self.subTest(runtime=runtime), self.assertRaises(ValueError):
                    resolve_strata_http_runtime(runtime)
            write_json(pointer_path, pointer)
            server.write_bytes(b'altered')
            controller = Controller(folder, include_legacy=False)
            with patch('app.validate', return_value={**self.settings, 'port': free_port()}), patch('app.subprocess.Popen') as spawn:
                with self.assertRaisesRegex(ValueError, 'Empreinte invalide'):
                    controller.start(self.settings)
            spawn.assert_not_called()
            self.assertFalse((folder / 'sessions').exists())

    def test_strata_http_manifest_rejects_missing_extra_and_unlisted_directories(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary).resolve()
            pointer, python, server = self.strata_http_fixture(folder, version=2)
            source = server.parent.parent
            module = server.with_name('ram_residency.py')
            self.assertEqual(resolve_strata_http_runtime(pointer), (python, source))
            files = pointer['source_files']
            for invalid in ({**pointer, 'source_files': {'serve/ram_residency.py': files['serve/ram_residency.py']}},
                            {**pointer, 'source_files': {**files, '../ram_residency.py': files['serve/ram_residency.py']}}):
                with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                    resolve_strata_http_runtime(invalid)
            module.unlink()
            with self.assertRaisesRegex(ValueError, 'manquant.*ram_residency'):
                resolve_strata_http_runtime(pointer)
            module.write_bytes(b'recipe-module')
            extra = source / 'unexpected.py'
            extra.write_bytes(b'recipe-extra')
            with self.assertRaisesRegex(ValueError, 'non prévu.*unexpected'):
                resolve_strata_http_runtime(pointer)
            extra.unlink()
            (server.parent / '__pycache__').mkdir()
            with self.assertRaisesRegex(ValueError, 'non prévu.*__pycache__'):
                resolve_strata_http_runtime(pointer)

    def test_supervisor_verifies_the_default_native_engine_before_launch(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary).resolve()
            executable = folder / 'strata.exe'
            library = folder / 'strata_kq.dll'
            original = b'engine-1'
            executable.write_bytes(original)
            library.write_bytes(b'library-1')
            component = folder / 'engine-component.json'
            files = [{'path': path.name, 'bytes': path.stat().st_size,
                      'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
                     for path in (executable, library)]
            write_json(component, {'version': '1.0', 'build_id': 'fixture', 'files': files})
            manifest_hash = hashlib.sha256(component.read_bytes()).hexdigest()
            catalogue = folder / 'recovery.json'
            write_json(catalogue, {'engine': {'version': '1.0', 'build_id': 'fixture',
                                            'component_manifest_sha256': manifest_hash}})
            baseline = folder / 'base.json'
            write_json(baseline, {'exe': str(executable), 'strata_native_release': '1.0'})
            config = build_config(self.base, {**self.settings, 'exe': str(executable)})
            self.assertNotIn('strata_native_release', config)
            marker = folder / 'marker.flag'
            config['env']['STRATA_P100_DIAGNOSTIC_SYNC_FILE'] = str(marker)
            path = folder / 'strata.json'
            write_json(path, config)

            def verify(directory, **options):
                return verify_installed(directory, catalogue, **options)

            with (patch('runtime.BASE_PATH', baseline), patch('runtime.verify_installed', side_effect=verify),
                  patch('runtime.subprocess.Popen', side_effect=RuntimeError('test sans démarrer le moteur')) as spawn):
                state = supervise(path, folder)
                spawn.assert_called_once()
                self.assertEqual(state['native_engine']['manifest_sha256'], manifest_hash)
                self.assertFalse(marker.exists())
                spawn.reset_mock()

                executable.write_bytes(b'engine-2')
                state = supervise(path, folder)
                self.assertIn('Empreinte invalide dans le moteur Strata : strata.exe', state['error'])
                executable.write_bytes(original)
                library.write_bytes(b'library-2')
                state = supervise(path, folder)
                self.assertIn('Empreinte invalide dans le moteur Strata : strata_kq.dll', state['error'])
                library.write_bytes(b'library-1')
                config['strata_native_release'] = '2.0'
                write_json(path, config)
                state = supervise(path, folder)
                self.assertIn('version attendue 2.0', state['error'])
                component.unlink()
                state = supervise(path, folder)
                self.assertIn('Manifeste Strata absent', state['error'])
                spawn.assert_not_called()
                self.assertFalse(marker.exists())

    def test_custom_native_engine_requires_a_verified_entrypoint(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            config = build_config(self.base, {**self.settings, 'exe': str(folder / 'custom.exe')})
            config['env']['STRATA_P100_DIAGNOSTIC_SYNC_FILE'] = str(folder / 'marker.flag')
            path = folder / 'strata.json'
            write_json(path, config)
            with (patch('runtime.verify_installed') as verify,
                  patch('runtime.subprocess.Popen', side_effect=RuntimeError('test sans démarrer le moteur')) as spawn):
                state = supervise(path, folder)
                verify.assert_not_called()
                spawn.assert_not_called()
                self.assertIn('strata.exe', state['error'])
                self.assertNotIn('native_engine', state)

    def test_strata_http_runtime_revalidates_its_session_and_keeps_legacy_fallback(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary).resolve()
            pointer, _, server = self.strata_http_fixture(folder, version=2)
            config_path = folder / 'strata.json'
            marker = folder / 'test-marker.flag'
            cfg = build_config(self.base, self.settings, folder / 'engine.log')
            cfg['env']['STRATA_P100_DIAGNOSTIC_SYNC_FILE'] = str(marker)
            write_json(config_path, cfg)
            with patch('runtime.subprocess.Popen', side_effect=RuntimeError('test sans démarrer le moteur')) as spawn:
                supervise(config_path, folder, mock=True)
            self.assertEqual(spawn.call_args.args[0][:4], [str(PYTHON), '-u', '-m', 'serve.server'])
            self.assertEqual(spawn.call_args.kwargs['cwd'], cfg['cwd'])
            cfg['strata_http_runtime'] = pointer
            write_json(config_path, cfg)
            server.with_name('ram_residency.py').write_bytes(b'altered')
            marker.write_text('témoin', encoding='utf-8')
            with patch('runtime.subprocess.Popen') as spawn:
                state = supervise(config_path, folder, mock=True)
            spawn.assert_not_called()
            self.assertEqual(state['status'], 'erreur')
            self.assertIn('Empreinte invalide pour le runtime HTTP Strata : ram_residency.py', state['error'])
            self.assertEqual(marker.read_text(encoding='utf-8'), 'témoin')

    def test_ram_guard_stops_only_new_loading_process(self):
        originals = [process_identity(p) for p in matching_servers(LEGACY_Q4_CONFIGS)]
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            cfg = build_config(self.base, {**self.settings, 'port': free_port()}, folder / 'engine.log')
            marker = folder / 'test-marker.flag'
            cfg['env']['STRATA_P100_DIAGNOSTIC_SYNC_FILE'] = str(marker)
            config_path = folder / 'strata.json'
            write_json(config_path, cfg)
            # Simulate low free RAM; do not allocate memory or load any model.
            with patch('runtime.health', return_value={}), patch('runtime.psutil.virtual_memory', return_value=SimpleNamespace(available=0)):
                state = supervise(config_path, folder, mock=True)
            self.assertEqual(state['status'], 'erreur')
            self.assertIn('Protection RAM', state['error'])
            self.assertFalse(marker.exists())
            self.assertFalse(matching_servers([config_path]))
            for original in originals:
                self.assertAlmostEqual(psutil.Process(original['pid']).create_time(), original['created'], places=2)

    def test_local_control_rejects_foreign_requests_and_persists_settings(self):
        with tempfile.TemporaryDirectory() as temporary:
            controller = Controller(temporary, include_legacy=False)
            port = free_port()
            server = serve(port, controller)
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            base = f'http://127.0.0.1:{port}'
            try:
                html = urllib.request.urlopen(base).read().decode()
                token = re.search('name="launcher-token" content="([^"]+)"', html)[1]
                def post(origin, key=token):
                    return urllib.request.urlopen(urllib.request.Request(base + '/api/save',
                        data=json.dumps(self.settings).encode(), headers={'Content-Type': 'application/json', 'Origin': origin, 'X-Launcher-Token': key}))
                with self.assertRaises(urllib.error.HTTPError) as error:
                    post('https://foreign.example')
                self.assertEqual(error.exception.code, 403)
                with self.assertRaises(urllib.error.HTTPError):
                    post(base, 'wrong-token')
                with post(base) as response:
                    self.assertEqual(json.load(response)['history_slots'], self.settings['history_slots'])
                self.assertEqual(controller.settings()['context'], 524288)
                with self.assertRaises(urllib.error.HTTPError):
                    urllib.request.urlopen(urllib.request.Request(base, headers={'Host': 'foreign.example'}))
            finally:
                server.shutdown()
                server.server_close()

    def test_mock_lifecycle_key_auth_and_stop_does_not_touch_existing_qwen(self):
        originals = [process_identity(p) for p in matching_servers(LEGACY_Q4_CONFIGS)]
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            controller = Controller(folder, include_legacy=False)
            port = free_port()
            cfg = build_config(self.base, {**self.settings, 'port': port, 'api_key': 'TEST-ONLY-' + 'a' * 32}, folder / 'engine.log')
            cfg['env']['STRATA_P100_DIAGNOSTIC_SYNC_FILE'] = str(folder / 'test-marker.flag')
            config_path = folder / 'strata.json'
            write_json(config_path, cfg)
            write_json(controller.pointer, {'directory': str(folder)})
            process = subprocess.Popen([str(PYTHON), '-u', str(Path(__file__).with_name('runtime.py')), '--config', str(config_path),
                        '--run-dir', str(folder), '--mock'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        creationflags=HIDDEN)
            try:
                deadline = time.monotonic() + 45
                state = {}
                while time.monotonic() < deadline:
                    state = read_json(folder / 'state.json', {})
                    if state.get('status') in ('pret', 'erreur'):
                        break
                    time.sleep(.25)
                self.assertEqual(state.get('status'), 'pret', state.get('error'))
                self.assertFalse((folder / 'test-marker.flag').exists())
                with self.assertRaises(urllib.error.HTTPError) as error:
                    urllib.request.urlopen(f'http://127.0.0.1:{port}/v1/models')
                self.assertEqual(error.exception.code, 401)
                request = urllib.request.Request(f'http://127.0.0.1:{port}/v1/models', headers={'Authorization': 'Bearer ' + cfg['api_key']})
                self.assertEqual(urllib.request.urlopen(request).status, 200)
                self.assertEqual(controller.stop(), {'status': 'arrete'})
                stopped = controller.state()
                self.assertEqual(stopped['status'], 'arrete')
                self.assertFalse(stopped['running'])
                process.wait(timeout=15)
                self.assertFalse(controller.processes())
                for original in originals:
                    self.assertAlmostEqual(psutil.Process(original['pid']).create_time(), original['created'], places=2)
            finally:
                if process.poll() is None:
                    stop_processes([psutil.Process(process.pid)])

    def test_another_workspace_profile_is_recognized_without_changing_defaults(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder=Path(temporary)
            controller=Controller(folder,include_legacy=True)
            profiles = folder / 'comparatifs' / 'profils-p100'
            config = profiles / 'strata-other.json'
            write_json(config,{**self.base,'model_name':'another-live-model','args':['--max-context','4096','--pool-workers','7']})
            legacy = folder / 'strata-legacy.json'
            write_json(legacy, self.base)
            unrelated = profiles / 'strata-unrelated.json'
            write_json(unrelated,{**self.base,'port':9999})
            process=SimpleNamespace(cmdline=lambda:['python.exe','-m','serve.server','--config',str(config)],children=lambda recursive=False:[])
            captured=[]
            def matching(paths):
                captured.extend(paths);return [process]
            with patch('app.ROOT',folder),patch('app.matching_servers',side_effect=matching),patch('app.health',return_value={'loaded':True,'model':'another-live-model'}),patch.object(controller,'gpu_stats',return_value=[]):
                self.assertEqual(controller.remote_backend()[:2],(8080,'another-live-model'))
                state=controller.state()
            self.assertIn(config, captured)
            self.assertIn(legacy, captured)
            self.assertNotIn(unrelated, captured)
            self.assertEqual(state['status'],'pret');self.assertTrue(state['running'])
            self.assertEqual(state['active']['context'],4096)
            self.assertEqual(controller.defaults()['model_name'],self.settings['model_name'])
            self.assertEqual(controller.defaults()['context'],524288)

if __name__ == '__main__':
    unittest.main(verbosity=2)
