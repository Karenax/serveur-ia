"""TinyASR Low: shared catalogues, HTTPS/SHA-256 integrity, both native ctypes bridges."""
import ctypes
import hashlib
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
for folder in ('client-qwen', 'lanceur', 'client-voice'):
    sys.path.insert(0, str(ROOT / folder))
import local_voice
from local_voice import NativeEngine, VoiceService
from conversation_service import ConversationService
from kiara_shared.http_download import HTTPSRedirect

SHA = 'bad824503ae2250abab9004e36e863746e540209e01200a2294314e185a6b226'
URL = 'https://raw.githubusercontent.com/dkaraush/tinyasr/c2e03f26442ab2e4b9e14c3919a85eede2f86d84/models/fr-de.tzf.gz'
CATALOGUES = (ROOT/'client-voice/conversation-models.json', ROOT/'client-qwen/voice/conversation-models.json',
              ROOT/'client-qwen/voice/conversation-models-linux.json')
try:
    import numpy
    import recognition
except ImportError:  # Réduction des dépendances : les ponts natifs exigent le runtime de conversation.
    numpy = None
    recognition = None


class Function:
    def __init__(self, callback):
        self.callback = callback; self.argtypes = None; self.restype = None
    def __call__(self, *args):
        return self.callback(*args)


class Directory:
    def __init__(self): self.closed = False
    def close(self): self.closed = True


class VoiceStub:
    """Stands in for fredvoice.dll's dictation API; never decodes in Python."""
    def __init__(self, text='Bonjour Kiara', create_failure=False, status_failure=False):
        self.status_value = {'phase': 'listening', 'text': '', 'partial': 'Bonjour', 'seconds': 1,
                             'processing': True, 'message': ''}
        self.text = text; self.create_failure = create_failure; self.status_failure = status_failure
        self.calls = []; self.created = []; self.fed = []; self.values = []
        for name in ('create', 'feed', 'status', 'stop', 'cancel', 'destroy'):
            setattr(self, 'fred_voice_' + name, Function(getattr(self, '_' + name)))
    def _create(self, model, backends, threads):
        self.calls.append('create'); self.created.append((model.decode('utf-8'), backends.decode('utf-8'), threads))
        return None if self.create_failure else ctypes.c_void_p(0x1234)
    def _feed(self, handle, samples, count):
        self.calls.append('feed'); self.fed.append(count)
        self.values.extend(ctypes.cast(samples, ctypes.POINTER(ctypes.c_int16))[:count])
    def _status(self, handle, output, capacity):
        self.calls.append('status')
        if self.status_failure:
            return 0
        payload = json.dumps(self.status_value).encode('utf-8')
        ctypes.memmove(output, payload, len(payload)); return len(payload)
    def _stop(self, handle): self.calls.append('stop')
    def _cancel(self, handle): self.calls.append('cancel')
    def _destroy(self, handle): self.calls.append('destroy')


class AsrStub:
    """Stands in for the fred_asr_* engine embedded in fredvoice.dll."""
    def __init__(self, text='Bonjour Kiara', failure=False, load_failure=False):
        self.text = text.encode('utf-8'); self.failure = failure; self.load_failure = load_failure
        self.calls = []; self.loaded = []; self.decoded = []; self.samples = []; self.freed = []
        for name in ('load', 'decode', 'free'):
            setattr(self, 'fred_asr_' + name, Function(getattr(self, '_' + name)))
    def _load(self, path, threads):
        self.calls.append('load'); self.loaded.append((path.decode('utf-8'), threads))
        return None if self.load_failure else ctypes.c_void_p(0x5678)
    def _decode(self, handle, pcm, count, out, capacity):
        self.calls.append('decode'); self.decoded.append(count)
        self.samples.extend(ctypes.cast(pcm, ctypes.POINTER(ctypes.c_float))[:count])
        if self.failure:
            return -1
        written = min(len(self.text), capacity - 1)
        ctypes.memmove(out, self.text[:written], written)
        return written
    def _free(self, handle): self.calls.append('free'); self.freed.append(handle)


class ManifestTests(unittest.TestCase):
    def catalogue(self, path):
        return json.loads(Path(path).read_text(encoding='utf-8'))
    def test_windows_catalogues_share_one_pinned_tinyasr_model(self):
        windows, portal = CATALOGUES[:2]
        self.assertEqual(windows.read_bytes(), portal.read_bytes())
        for path in (windows, portal):
            with self.subTest(path=str(path)):
                spec = self.catalogue(path)
                self.assertEqual(spec['engine'], 'tinyasr')
                self.assertEqual(spec['engine_version'], '0.1.0')
                self.assertEqual(spec['language'], 'fr')
                self.assertEqual(spec['asr'], 'TinyASR')
                names = [item['name'] for item in spec['files']]
                self.assertEqual(names, ['fr-de.tzf.gz', 'smart-turn.onnx', 'silero-vad.onnx'])
                model = spec['files'][0]
                self.assertEqual(model['bytes'], 32274593)
                self.assertEqual(model['sha256'], SHA)
                self.assertEqual(model['url'], URL)
                self.assertEqual(model['license'], 'Apache-2.0')
                self.assertEqual(sum(item['bytes'] for item in spec['files']), 41597629)
                self.assertEqual(spec['revisions']['dkaraush/tinyasr'], 'c2e03f26442ab2e4b9e14c3919a85eede2f86d84')
                self.assertFalse(any('parakeet' in name or 'whisper' in name or name.endswith('.bin') for name in names))
    def test_model_manifest_is_identical_for_windows_android_and_portal(self):
        windows = (ROOT/'client-voice/model.json').read_bytes()
        for path in (ROOT/'client-qwen/voice/model.json', ROOT/'client-android/app/src/main/assets/voice/model.json'):
            self.assertEqual(path.read_bytes(), windows)
        spec = json.loads(windows)
        self.assertEqual(spec['engine'], 'tinyasr'); self.assertEqual(spec['model'], 'fr-de')
        self.assertEqual(spec['language'], 'fr'); self.assertEqual(spec['license'], 'Apache-2.0')
        self.assertEqual(spec['engine_version'], '0.1.0')
        self.assertEqual(spec['bytes'], 32274593); self.assertEqual(spec['sha256'], SHA); self.assertEqual(spec['url'], URL)
    def test_real_catalogues_pin_https_urls_and_sha256_hashes(self):
        hosts = {'huggingface.co', 'raw.githubusercontent.com', 'github.com'}
        for path in CATALOGUES:
            spec = self.catalogue(path)
            for item in spec['files']:
                with self.subTest(catalogue=path.name, file=item['name']):
                    self.assertRegex(item['sha256'], r'^[0-9a-f]{64}$')
                    self.assertIs(type(item['bytes']), int); self.assertGreater(item['bytes'], 0)
                    parts = urlsplit(item['url'])
                    self.assertEqual(parts.scheme, 'https')
                    self.assertIsNone(parts.username); self.assertIsNone(parts.password); self.assertIsNone(parts.port)
                    self.assertIn(parts.hostname, hosts)
        windows = self.catalogue(CATALOGUES[0]); model = json.loads((ROOT/'client-voice/model.json').read_text(encoding='utf-8'))
        self.assertEqual((model['url'], model['sha256'], model['bytes']),
                         (windows['files'][0]['url'], windows['files'][0]['sha256'], windows['files'][0]['bytes']))
        linux = self.catalogue(CATALOGUES[2])
        self.assertEqual(linux['asr'], 'Parakeet v3')
        self.assertEqual([item['name'] for item in linux['files']][:3],
                         ['decoder.int8.onnx', 'encoder.int8.onnx', 'joiner.int8.onnx'])
    def test_https_downgrade_redirect_is_refused(self):
        handler = HTTPSRedirect()
        with self.assertRaises(ValueError):
            handler.redirect_request(None, None, 302, 'Found', {}, 'http://' + URL[8:])
    def test_catalogue_selection_follows_the_platform(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(sys, 'platform', 'win32'):
                windows = ConversationService(ROOT/'client-qwen/voice', Path(folder)); self.addCleanup(windows.close)
                self.assertEqual(windows.spec['asr'], 'TinyASR')
                self.assertEqual(windows.spec['files'][0]['name'], 'fr-de.tzf.gz')
            with patch.object(sys, 'platform', 'linux'):
                linux = ConversationService(ROOT/'client-qwen/voice', Path(folder)/'linux'); self.addCleanup(linux.close)
                self.assertEqual(linux.spec['asr'], 'Parakeet v3')
                self.assertEqual(linux.spec['files'][0]['name'], 'decoder.int8.onnx')
    def test_legacy_whisper_file_is_never_reused_nor_removed(self):
        with tempfile.TemporaryDirectory() as folder:
            cache = Path(folder); legacy = cache/'ggml-small.bin'; legacy.write_bytes(b'old Whisper Small')
            service = VoiceService(ROOT/'client-qwen/voice', cache); self.addCleanup(service.close)
            self.assertEqual(service.model.name, 'fr-de.tzf.gz')
            service.action({'action': 'remove'})
            self.assertEqual(legacy.read_bytes(), b'old Whisper Small')


class Response:
    status = 200
    def __init__(self, data): self.data = data; self.offset = 0
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def read(self, count):
        data = self.data[self.offset:self.offset + count]; self.offset += len(data); return data


class Opener:
    def __init__(self, payload=b''): self.payload = payload; self.calls = []
    def open(self, url, timeout=None):
        self.calls.append(url)
        return Response(self.payload if not callable(self.payload) else self.payload(url))


class CacheTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name); self.resources = self.root/'voice'; self.resources.mkdir()
        self.cache = self.root/'cache'; self.data = b'verified model content'
        self.item = {'name': 'fr-de.tzf.gz', 'bytes': len(self.data), 'sha256': hashlib.sha256(self.data).hexdigest(),
                     'url': 'https://raw.githubusercontent.com/dkaraush/tinyasr/' + 'a'*40 + '/models/fr-de.tzf.gz'}
        self.write_catalogue([self.item])
    def write_catalogue(self, items):
        (self.resources/'conversation-models.json').write_text(json.dumps({'files': items}), encoding='utf-8')
    def service(self):
        service = ConversationService(self.resources, self.cache); self.addCleanup(service.close); return service
    def install(self, service, opener):
        with patch('conversation_service.urllib.request.build_opener', return_value=opener):
            service.action({'action': 'install'}); service.thread.join(5)
        self.assertFalse(service.thread.is_alive())
        return service.status()
    def test_verified_cache_is_reused_without_network(self):
        self.cache.mkdir(); (self.cache/self.item['name']).write_bytes(self.data)
        opener = Opener(b'not requested')
        state = self.install(self.service(), opener)
        self.assertEqual(opener.calls, [])
        self.assertEqual(state['phase'], 'idle'); self.assertEqual(state['downloaded_bytes'], len(self.data))
        self.assertEqual((self.cache/self.item['name']).read_bytes(), self.data)
    def test_repair_downloads_only_missing_files(self):
        second = dict(self.item, name='smart-turn.onnx', bytes=len(b'smart turn'),
                      sha256=hashlib.sha256(b'smart turn').hexdigest(),
                      url='https://huggingface.co/pipecat-ai/smart-turn-v3/resolve/' + 'b'*40 + '/smart-turn.onnx')
        self.write_catalogue([self.item, second])
        service = self.service(); self.cache.mkdir(); (self.cache/self.item['name']).write_bytes(self.data)
        opener = Opener(lambda url: b'smart turn' if url == second['url'] else b'')
        state = self.install(service, opener)
        self.assertEqual(opener.calls, [second['url']])
        self.assertEqual(state['phase'], 'idle')
        self.assertEqual((self.cache/second['name']).read_bytes(), b'smart turn')
        self.assertEqual((self.cache/self.item['name']).read_bytes(), self.data)
    def test_corrupt_cache_is_replaced_after_hash_verification(self):
        service = self.service(); self.cache.mkdir(); (self.cache/self.item['name']).write_bytes(b'OLD')
        state = self.install(service, Opener(self.data))
        self.assertEqual(state['phase'], 'idle')
        self.assertEqual((self.cache/self.item['name']).read_bytes(), self.data)
    def test_corrupt_download_preserves_the_cached_model(self):
        service = self.service(); self.cache.mkdir(); stale = self.cache/self.item['name']; stale.write_bytes(b'OLD')
        state = self.install(service, Opener(b'X'*len(self.data)))
        self.assertEqual(state['phase'], 'error'); self.assertIn('empreinte', state['message'])
        self.assertEqual(stale.read_bytes(), b'OLD')


@unittest.skipUnless(numpy, 'runtime de conversation requis pour les ponts natifs')
class NativeEngineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name); self.resources = self.root/'resources'; self.resources.mkdir()
        (self.resources/'fredvoice.dll').write_bytes(b'fixture')
        self.models = self.root/'models'; self.models.mkdir()
        self.model = self.models/'fr-de.tzf.gz'; self.model.write_bytes(b'fixture')
        self.directory = Directory()
        self.stub = VoiceStub()
        for target, name, value in ((local_voice.ctypes, 'CDLL', lambda path: self.stub),
                                    (local_voice.os, 'add_dll_directory', lambda path: self.directory)):
            patcher = patch.object(target, name, value, create=True)
            patcher.start(); self.addCleanup(patcher.stop)
    def test_fred_voice_abi_feeds_pcm_and_keeps_native_previews(self):
        engine = NativeEngine(self.resources, self.model)
        self.addCleanup(engine.close)
        model, backends, threads = self.stub.created[0]
        self.assertEqual(model, str(self.model)); self.assertEqual(backends, str(self.resources)); self.assertEqual(threads, 4)
        self.assertEqual(engine.status(), self.stub.status_value)
        engine.feed((numpy.ones(800, dtype='<i2')*1000).tobytes())
        self.assertEqual(self.stub.fed, [800]); self.assertEqual(set(self.stub.values), {1000})
        engine.stop(); engine.cancel()
        self.assertEqual([call for call in self.stub.calls if call in ('stop', 'cancel')], ['stop', 'cancel'])
        self.assertFalse(any(call.startswith('fred_asr') for call in self.stub.calls))
        engine.close(); engine.close()
        self.assertEqual(self.stub.calls.count('destroy'), 1)
        self.assertTrue(self.directory.closed)
    def test_invalid_frames_and_native_failures_are_reported(self):
        engine = NativeEngine(self.resources, self.model)
        for invalid in (b'', b'\0', b'\0'*32002, b'\0'*3):
            with self.subTest(length=len(invalid)), self.assertRaises(ValueError): engine.feed(invalid)
        engine.close()
        broken = VoiceStub(status_failure=True)
        with patch.object(local_voice.ctypes, 'CDLL', lambda path: broken):
            engine = NativeEngine(self.resources, self.model)
            with self.assertRaises(OSError): engine.status()
            engine.close()
        with patch.object(local_voice.ctypes, 'CDLL', lambda path: VoiceStub(create_failure=True)):
            with self.assertRaises(OSError): NativeEngine(self.resources, self.model)


@unittest.skipUnless(numpy and recognition, 'runtime de conversation requis pour les ponts natifs')
class TinyAsrBridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name); self.resources = self.root/'resources'; self.resources.mkdir()
        (self.resources/'fredvoice.dll').write_bytes(b'fixture')
        self.models = self.root/'models'; self.models.mkdir()
        self.model = self.models/'fr-de.tzf.gz'; self.model.write_bytes(b'fixture')
        self.directory = Directory()
        self.stub = AsrStub()
        for target, name, value in ((recognition.ctypes, 'CDLL', lambda path: self.stub),
                                    (recognition.os, 'add_dll_directory', lambda path: self.directory)):
            patcher = patch.object(target, name, value, create=True)
            patcher.start(); self.addCleanup(patcher.stop)
    def test_fred_asr_bridge_decodes_float_audio_once_and_frees(self):
        self.assertEqual(recognition.NATIVE, 'fredvoice.dll')
        for platform in ('win32', 'linux'):
            with self.subTest(platform=platform), patch.object(recognition.sys, 'platform', platform):
                self.stub = AsrStub(); self.directory = Directory()
                with patch.object(recognition.ctypes, 'CDLL', lambda path: self.stub):
                    engine = recognition.TinyAsr(self.resources, self.model)
                    try:
                        text = engine.decode(numpy.zeros(160, dtype=numpy.float32))
                        self.assertEqual(text, 'Bonjour Kiara')
                        self.assertEqual(self.stub.decoded, [160])
                    finally:
                        engine.close(); engine.close()
                self.assertEqual([pointer.value for pointer in self.stub.freed], [0x5678])
                self.assertTrue(self.directory.closed)
    def test_native_failure_and_missing_engine_are_reported(self):
        with patch.object(recognition.ctypes, 'CDLL', lambda path: AsrStub(failure=True)):
            broken = recognition.TinyAsr(self.resources, self.model)
            with self.assertRaises(ValueError): broken.decode(numpy.zeros(160, dtype=numpy.float32))
            broken.close()
        with patch.object(recognition.ctypes, 'CDLL', lambda path: AsrStub(load_failure=True)):
            with self.assertRaises(OSError): recognition.TinyAsr(self.resources, self.model)
        empty = self.root/'empty'; empty.mkdir()
        with self.assertRaises(OSError): recognition.TinyAsr(empty, self.model)
    def test_tiny_model_requires_the_pinned_archive(self):
        empty = self.root/'archive'; empty.mkdir()
        with self.assertRaises(ValueError): recognition.tiny_model(empty)
        self.assertEqual(recognition.tiny_model(self.models), self.model)


@unittest.skipUnless(numpy and recognition, 'runtime de conversation requis pour la reconnaissance')
class WorkerTests(unittest.TestCase):
    class Silero: pass
    class Config:
        def __init__(self):
            self.sample_rate = 0; self.num_threads = 0; self.silero_vad = WorkerTests.Silero()
    class Vad:
        def __init__(self, config, buffer_size_in_seconds=35): pass
    class Input: name = 'input'
    class Options:
        def __init__(self): self.intra_op_num_threads = 0; self.inter_op_num_threads = 0
    class Session:
        def __init__(self, path, options=None, providers=None): pass
        def get_inputs(self): return [WorkerTests.Input()]
    def test_close_waits_for_a_running_decode_before_releasing(self):
        started = threading.Event(); release = threading.Event(); finished = threading.Event()
        def transcribe(audio):
            started.set(); release.wait(5); finished.set(); return 'Bonjour'
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(recognition.sherpa_onnx, 'VadModelConfig', self.Config), \
             patch.object(recognition.sherpa_onnx, 'VoiceActivityDetector', self.Vad), \
             patch.object(recognition.ort, 'SessionOptions', self.Options), \
             patch.object(recognition.ort, 'InferenceSession', self.Session):
            recognizer = recognition.Recognizer(Path(folder), transcribe=transcribe)
            try:
                with recognizer.guard:
                    recognizer.finals.append((1, numpy.zeros(1600, dtype=numpy.float32), True))
                    recognizer.guard.notify_all()
                self.assertTrue(started.wait(5))
                closer = threading.Thread(target=recognizer.close); closer.start()
                time.sleep(.15)
                self.assertTrue(closer.is_alive(), 'close released the engine during a decode')
                self.assertFalse(finished.is_set())
                release.set(); closer.join(5)
                self.assertFalse(closer.is_alive())
                self.assertTrue(finished.is_set())
            finally:
                release.set(); recognizer.close()


if __name__ == '__main__':
    unittest.main(verbosity=2)
