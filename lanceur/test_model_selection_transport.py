"""Authenticated model selection over HTTP: local engine and OpenRouter, without Hermes."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import socket
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

from openrouter_gateway import MODEL_ID, NATIVE_MODEL, OpenRouterModels
from remote import AccessStore, serve_gateway


class FakeLocalEngine(BaseHTTPRequestHandler):
    captured = []

    def log_message(self, *args):
        pass

    def do_GET(self):
        body = {'service': 'strata', 'loaded': True, 'model': 'local-test-model'}
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        FakeLocalEngine.captured.append(data)
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream' if data.get('stream') else 'application/json')
        self.end_headers()
        if self.path == '/v1/messages/count_tokens':
            self.wfile.write(json.dumps({'input_tokens': len(json.dumps(data))}).encode()); return
        if data.get('stream'):
            self.wfile.write(b'data: {"choices":[{"delta":{"content":"Bonjour"}}]}\n\n'
                             b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n')
        else:
            self.wfile.write(b'{"choices":[{"message":{"content":"Bonjour"},"finish_reason":"stop"}]}')


class ModelSelectionTransportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='fred-model-selection-')
        self.policy = Path(self.tmp.name) / 'openrouter-models.json'
        self.environment = patch.dict(os.environ, {'OPENROUTER_API_KEY': 'fixture-only'})
        self.environment.start()
        self.store = AccessStore(self.tmp.name)
        self.store.configure({'enabled': True, 'url': 'wireguard://10.77.0.1:8766'})
        self.access = self.store.issue('Sélecteur de modèle')
        self.share()
        FakeLocalEngine.captured = []
        self.engine = ThreadingHTTPServer(('127.0.0.1', 0), FakeLocalEngine)
        threading.Thread(target=self.engine.serve_forever, daemon=True).start()
        self.gateway = serve_gateway(self.store, lambda: (self.engine.server_port, 'local-test-model', 'private'), 0)
        threading.Thread(target=self.gateway.serve_forever, daemon=True).start()

    def tearDown(self):
        self.gateway.shutdown(); self.gateway.server_close()
        self.engine.shutdown(); self.engine.server_close()
        self.store.workspace.shutdown(); self.store.voice.close()
        patch.stopall()
        self.tmp.cleanup()

    def share(self, exposed=(MODEL_ID,)):
        self.policy.write_text(json.dumps({'shared_accounts': [self.access['id']],
                                           'exposed_models': list(exposed)}), encoding='utf-8')

    def call(self, path='/v1/models', value=None, token=None):
        headers = {'Authorization': 'Bearer ' + (token or self.access['token'])}
        if value is not None: headers['Content-Type'] = 'application/json'
        request = urllib.request.Request(
            f'http://127.0.0.1:{self.gateway.server_port}' + path,
            json.dumps(value).encode() if value is not None else None, headers)
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as response:
            try: return response.code, response.read()
            finally: response.close()

    @staticmethod
    def body(model):
        return {'model': model, 'messages': [{'role': 'user', 'content': 'Bonjour'}], 'stream': True}

    @staticmethod
    def reply():
        return {'model': MODEL_ID, 'choices': [{'index': 0, 'finish_reason': 'stop',
                'message': {'role': 'assistant', 'content': 'Réponse distante'}}]}

    def test_catalog_covers_local_engine_and_openrouter_without_external_call(self):
        with patch('openrouter_gateway.http.client.HTTPSConnection',
                   side_effect=AssertionError('no external network call')):
            code, raw = self.call()
        self.assertEqual(200, code)
        catalog = json.loads(raw)
        self.assertEqual('fred-qwen', catalog['default_model'])
        self.assertEqual(['fred-qwen', MODEL_ID], [model['id'] for model in catalog['data']])
        self.assertEqual('local-test-model', catalog['data'][0]['name'])
        self.assertEqual(NATIVE_MODEL, catalog['data'][1]['name'])
        self.assertTrue(catalog['data'][1]['available'])
        self.assertEqual(401, self.call(token='invalid-access')[0])

    def test_catalog_hides_unshared_provider_model_and_keeps_the_local_one(self):
        self.share(())
        code, raw = self.call()
        self.assertEqual(200, code)
        self.assertEqual(['fred-qwen'], [model['id'] for model in json.loads(raw)['data']])

    def test_catalog_reports_unloaded_local_engine_without_provider_share(self):
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
        unloaded = serve_gateway(self.store, lambda: (port, 'unloaded', ''), 0)
        threading.Thread(target=unloaded.serve_forever, daemon=True).start()
        def request():
            req = urllib.request.Request(
                f'http://127.0.0.1:{unloaded.server_port}/v1/models',
                headers={'Authorization': 'Bearer ' + self.access['token']})
            try:
                with urllib.request.urlopen(req, timeout=5) as response:
                    return response.status, json.load(response)
            except urllib.error.HTTPError as response:
                try: return response.code, json.load(response)
                finally: response.close()
        try:
            self.share(())
            code, refusal = request()
            self.assertEqual(503, code); self.assertEqual('model_unloaded', refusal['error']['code'])
            self.share()
            code, catalog = request()
            self.assertEqual(200, code); self.assertEqual([MODEL_ID], [model['id'] for model in catalog['data']])
        finally:
            unloaded.shutdown(); unloaded.server_close()

    def test_local_turn_uses_the_local_engine_without_provider(self):
        with patch.object(OpenRouterModels, 'complete',
                          side_effect=AssertionError('provider must not be called')):
            code, raw = self.call('/v1/chat/completions', self.body('fred-qwen'))
        self.assertEqual(200, code); self.assertIn(b'[DONE]', raw)
        self.assertEqual('local-test-model', FakeLocalEngine.captured[-1]['model'])
        self.assertEqual('Bonjour', FakeLocalEngine.captured[-1]['messages'][-1]['content'])
        self.assertEqual(1, len(FakeLocalEngine.captured))

    def test_cloud_turn_uses_selected_provider_without_local_health(self):
        value = {'model': MODEL_ID, 'messages': [{'role': 'user', 'content': 'Question'}]}
        with patch.object(OpenRouterModels, 'complete', return_value=self.reply()) as provider, \
                patch('remote.health', side_effect=AssertionError('local health must not be queried')):
            code, raw = self.call('/v1/chat/completions', value)
        self.assertEqual(200, code)
        self.assertEqual(MODEL_ID, json.loads(raw)['model'])
        self.assertEqual(value['messages'], provider.call_args.args[2]['messages'])
        self.assertEqual([], FakeLocalEngine.captured)

    def test_forbidden_unknown_and_unsupported_image_do_not_start_any_run(self):
        with patch.object(OpenRouterModels, 'complete',
                          side_effect=AssertionError('provider must not be called')) as provider:
            image = {'model': MODEL_ID, 'messages': [{'role': 'user', 'content': [
                {'type': 'text', 'text': 'Image'},
                {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,iVBORw0KGgo='}}]}]}
            code, raw = self.call('/v1/chat/completions', image)
            self.assertEqual(400, code); self.assertEqual('image_not_supported', json.loads(raw)['error']['code'])
            self.share(())
            self.assertEqual(403, self.call('/v1/chat/completions', {'model': MODEL_ID, 'messages': [
                {'role': 'user', 'content': 'Bonjour'}]})[0])
            self.share()
            self.assertEqual(400, self.call('/v1/chat/completions', self.body('fred-model-' + 'f' * 24))[0])
            self.assertEqual([], provider.call_args_list)
        self.assertEqual([], FakeLocalEngine.captured)

    def test_provider_reasoning_levels_are_exact_and_reject_the_rest(self):
        with patch.object(OpenRouterModels, 'complete', return_value=self.reply()) as provider:
            self.assertEqual(200, self.call('/v1/chat/completions',
                                            {**self.body(MODEL_ID), 'reasoning_effort': 'on'})[0])
            self.assertEqual('on', provider.call_args.args[2]['reasoning_effort'])
            before = provider.call_count
            for effort in ('medium', 'high', 'max'):
                with self.subTest(effort=effort):
                    self.assertEqual(400, self.call('/v1/chat/completions',
                                                    {**self.body(MODEL_ID), 'reasoning_effort': effort})[0])
            self.assertEqual(before, provider.call_count)
        self.assertEqual([], FakeLocalEngine.captured)

    def test_cloud_context_is_an_estimate_without_any_inference(self):
        with patch.object(OpenRouterModels, 'complete',
                          side_effect=AssertionError('no inference')) as provider, \
                patch('remote.health', side_effect=AssertionError('local health must not be queried')):
            code, raw = self.call('/v1/context', {'model': MODEL_ID,
                                                  'messages': [{'role': 'user', 'content': 'Bonjour'}]})
        self.assertEqual(200, code)
        context = json.loads(raw)
        self.assertTrue(context['estimated']); self.assertEqual(1_000_000, context['capacity'])
        self.assertEqual(MODEL_ID, context['model']); self.assertEqual('visible_history', context['scope'])
        self.assertEqual([], provider.call_args_list); self.assertEqual([], FakeLocalEngine.captured)


if __name__ == '__main__': unittest.main()
