"""Internal Agent credentials only reach the shared inference endpoints."""

import http.client
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

from remote import AccessStore, serve_gateway


class AgentInferenceTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.store = AccessStore(self.folder.name)
        self.store.agent_inference_token = 'agent-' + 'a' * 40
        self.requests = []
        requests = self.requests

        class Engine(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                data = b'{"loaded":true,"service":"strata"}'
                self.send_response(200)
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                requests.append(payload)
                content_type, body = getattr(self.server, 'reply', None) or (
                    'application/json',
                    json.dumps({'choices': [{'message': {'role': 'assistant', 'content': 'ok'},
                                             'finish_reason': 'stop'}]}).encode(),
                )
                self.send_response(200)
                self.send_header('Content-Type', content_type)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.engine = ThreadingHTTPServer(('127.0.0.1', 0), Engine)
        self.gateway = serve_gateway(self.store, lambda: (self.engine.server_port, 'qwen-test', ''), port=0)
        for server in (self.engine, self.gateway):
            threading.Thread(target=server.serve_forever, daemon=True).start()

    def tearDown(self):
        for server in (self.gateway, self.engine):
            server.shutdown()
            server.server_close()
        self.folder.cleanup()

    def call(self, method, path, body=None, token=None):
        connection = http.client.HTTPConnection('127.0.0.1', self.gateway.server_port, timeout=10)
        headers = {'Authorization': 'Bearer ' + (token or self.store.agent_inference_token)}
        if body is not None:
            headers['Content-Type'] = 'application/json'
        connection.request(method, path, json.dumps(body).encode() if body is not None else None, headers)
        response = connection.getresponse()
        status = response.status
        payload = json.loads(response.read())
        connection.close()
        return status, payload

    def test_internal_token_is_confined_and_preserves_generation_budget(self):
        self.assertEqual(self.call('GET', '/v1/workspace')[0], 403)
        self.assertEqual(self.call('GET', '/v1/business/api/v1/portfolio')[0], 403)
        status, _ = self.call('POST', '/v1/chat/completions', {
            'model': 'fred-qwen', 'messages': [{'role': 'user', 'content': 'bonjour'}], 'max_tokens': 32,
            'reasoning_effort': 'low', 'chat_template_kwargs': {'enable_thinking': True}})
        self.assertEqual(status, 200)
        self.assertEqual(self.requests[0]['max_tokens'], 32)
        self.assertEqual(self.requests[0]['model'], 'qwen-test')
        self.assertEqual(self.requests[0]['reasoning_effort'], 'low')
        self.assertEqual(self.requests[0]['chat_template_kwargs'], {'enable_thinking': True})
        self.assertEqual(self.requests[0]['messages'], [{'role': 'user', 'content': 'bonjour'}])
        self.store.agent_inference_token = None
        self.assertIsNone(self.store.authenticate('agent-' + 'a' * 40))

    def test_progress_refuses_a_busy_gateway_without_a_late_model_call(self):
        path = '/v1/project-progress/completions'
        payload = {'model': 'fred-qwen', 'messages': [{'role': 'user', 'content': 'Fixture'}], 'max_tokens': 16}
        self.store.configure({'enabled': True})
        normal = self.store.issue('Utilisateur de recette')
        self.assertEqual(self.call('POST', path, payload, token=normal['token'])[0], 403)
        self.assertEqual(self.call('POST', path, {**payload, 'tools': []})[0], 400)
        pending = self.store.scheduler.submit('interactive')
        try:
            status, body = self.call('POST', path, payload)
            self.assertEqual((status, body['error']['code']), (429, 'interactive_busy'))
            self.assertEqual(len(self.store.scheduler.requests), 1)
            self.assertEqual(self.requests, [])
        finally:
            self.store.scheduler.finish(pending)
        self.assertEqual(self.call('POST', path, payload)[0], 200)
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.requests[0]['max_tokens'], 16)

    def test_analysis_uses_remaining_context_even_with_old_worker_limit(self):
        path = '/v1/project-progress/completions'
        payload = {'model': 'fred-qwen', 'messages': [{'role': 'user', 'content': 'Fixture'}],
                   'reasoning_effort': 'high',
                   'chat_template_kwargs': {'enable_thinking': True, 'reasoning_effort': 'high'}}
        for extra in ({}, {'max_tokens': 4096}, {'max_tokens': 65536}):
            self.assertEqual(self.call('POST', path, {**payload, **extra})[0], 200)
            sent = self.requests[-1]
            self.assertEqual(sent['max_tokens'], -1)
            self.assertNotIn('max_completion_tokens', sent)
            self.assertEqual(sent['reasoning_effort'], 'high')
            self.assertEqual(sent['chat_template_kwargs'], payload['chat_template_kwargs'])
        self.assertEqual(self.call('POST', path, {**payload, 'tools': []})[0], 400)
        self.assertEqual(self.call('POST', path, {**payload, 'reasoning_effort': 'none'})[0], 400)
        self.assertEqual(len(self.requests), 3)

    def test_project_reading_accepts_a_full_section_above_the_old_byte_budget(self):
        body = 'é' * 12_000 + ' Avenant reportant la livraison.'
        payload = {'model': 'fred-qwen', 'messages': [{'role': 'user', 'content': body}],
                   'max_tokens': 1024}
        self.assertEqual(self.call('POST', '/v1/project-progress/completions', payload)[0], 200)
        self.assertEqual(self.requests[-1]['messages'][0]['content'], body)
        self.assertEqual(self.requests[-1]['max_tokens'], 1024)

    def test_extraction_reply_above_the_old_reply_cap_reaches_the_worker(self):
        content = 'Synthèse vérifiée. ' * 6000
        reply = json.dumps({'choices': [{'message': {'role': 'assistant', 'content': content},
                                         'finish_reason': 'stop'}]}, ensure_ascii=False).encode()
        self.assertGreater(len(reply), 64 * 1024)
        self.engine.reply = ('application/json', reply)
        try:
            status, body = self.call('POST', '/v1/project-progress/completions', {
                'model': 'fred-qwen', 'messages': [{'role': 'user', 'content': 'Fixture'}],
                'max_tokens': 1024})
        finally:
            self.engine.reply = None
        self.assertEqual(status, 200)
        self.assertEqual(body['choices'][0]['message']['content'], content)
        self.assertEqual(self.requests[-1]['max_tokens'], 1024)

    def test_streamed_extraction_above_the_old_reply_cap_is_forwarded_whole(self):
        answer = 'La livraison est confirmée. ' * 6000
        stream = (b'data: ' + json.dumps({'choices': [{'delta': {'content': answer}}]},
                                         ensure_ascii=False).encode() + b'\n\n'
                  + b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n'
                  + b'data: [DONE]\n\n')
        self.assertGreater(len(answer.encode()), 64 * 1024)
        self.engine.reply = ('text/event-stream', stream)
        connection = http.client.HTTPConnection('127.0.0.1', self.gateway.server_port, timeout=10)
        try:
            connection.request('POST', '/v1/project-progress/completions', json.dumps({
                'model': 'fred-qwen', 'messages': [{'role': 'user', 'content': 'Fixture'}],
                'max_tokens': 1024, 'stream': True}).encode(), {
                'Authorization': 'Bearer ' + self.store.agent_inference_token,
                'Content-Type': 'application/json'})
            response = connection.getresponse()
            received = response.read()
        finally:
            connection.close()
            self.engine.reply = None
        self.assertEqual(response.status, 200)
        self.assertIn(answer.encode(), received)
        self.assertIn(b'[DONE]', received)

    def test_long_analysis_yields_to_an_interactive_request_using_the_same_service(self):
        from scheduler import Scheduler
        queue = Scheduler()
        item = queue.submit('service', idle_only=True)
        queue.wait(item, lambda: True, lambda position: None)
        chat = queue.submit('service')
        self.assertTrue(item['cancelled'])
        queue.finish(item)
        queue.wait(chat, lambda: True, lambda position: None)
        queue.finish(chat)

    def test_progress_gives_up_its_slot_if_an_interactive_request_enters(self):
        from scheduler import InteractiveBusy, Scheduler

        queue = Scheduler()
        short = queue.submit('analysis', idle_only=True)
        interactive = queue.submit('chat')
        with self.assertRaises(InteractiveBusy):
            queue.wait(short, lambda: True, lambda _position: None)
        queue.finish(short)
        queue.wait(interactive, lambda: True, lambda _position: None)
        queue.finish(interactive)

    def test_running_extraction_can_pass_the_old_deadline_but_yields_to_chat(self):
        from scheduler import Scheduler
        from unittest.mock import patch

        queue = Scheduler()
        with patch('scheduler.time.time', return_value=100) as clock:
            extraction = queue.submit('extract', idle_only=True, inactivity_only=True)
            queue.wait(extraction, lambda: True, lambda _: None)
            clock.return_value = 1101
            queue.progress(extraction)
            queue.expire()
            self.assertFalse(extraction['cancelled'])
            aborted = []
            extraction['abort'] = lambda: aborted.append(True)
            chat = queue.submit('chat')
        self.assertTrue(extraction['preempted'])
        self.assertTrue(extraction['cancelled'])
        self.assertEqual(aborted, [True])
        queue.finish(extraction)
        queue.wait(chat, lambda: True, lambda _: None)
        queue.finish(chat)

    def test_embeddings_use_shared_engine(self):
        calls = []

        class Engine:
            def encode(self, texts, mode, timeout, include_usage):
                calls.append((texts, mode))
                return {'vectors': [[1.0] + [0.0] * 767 for _ in texts], 'prompt_tokens': 3}

        self.store.workspace.knowledge = SimpleNamespace(engine=Engine(), close=lambda: None)
        status, result = self.call('POST', '/v1/embeddings', {
            'model': 'google/embeddinggemma-2', 'input': ['title: none | text: exemple']})
        self.assertEqual(status, 200)
        self.assertEqual(len(result['data'][0]['embedding']), 768)
        self.assertEqual(calls, [(['title: none | text: exemple'], 'document')])


if __name__ == '__main__':
    unittest.main()
