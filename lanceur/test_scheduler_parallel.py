"""Parallel admission reserved for streamed Hermes turns; every other path stays exclusive."""
import io
import json
import threading
import time
import unittest
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from unittest.mock import patch

from gateway_chat_adapters import forward_model_response
from hermes_inference import HermesPrivateServer, _local_slots
from scheduler import Scheduler


def _start(scheduler, item):
    state = {'beats': 0, 'started': False}
    condition = threading.Condition()

    def beat(_position):
        with condition:
            state['beats'] += 1
            condition.notify_all()

    def run():
        try:
            scheduler.wait(item, lambda: True, beat)
            state['started'] = True
        except BaseException as error:  # noqa: BLE001 - reported by the test
            state['error'] = error

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    with condition:
        condition.wait_for(lambda: state['beats'] >= 1, 2)
    return thread, state


def _eventually(predicate, timeout=2):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


class ParallelAdmissionTests(unittest.TestCase):
    def test_two_slots_run_together_and_the_fifth_waits(self):
        scheduler = Scheduler()
        first = scheduler.submit('a', slots=2)
        scheduler.wait(first, lambda: True, lambda _: None)
        second = scheduler.submit('b', slots=2)
        scheduler.wait(second, lambda: True, lambda _: None)
        waiting = [scheduler.submit(owner, slots=2) for owner in ('c', 'd', 'e')]
        threads = [_start(scheduler, item) for item in waiting]
        self.assertFalse(_eventually(lambda: any(item['started'] is not None for item in waiting), 0.2))
        scheduler.finish(first)
        threads[0][0].join(2)
        self.assertTrue(threads[0][1]['started'])
        self.assertIsNone(waiting[1]['started'])
        self.assertIsNone(waiting[2]['started'])
        scheduler.finish(second)
        threads[1][0].join(2)
        self.assertTrue(threads[1][1]['started'])
        self.assertIsNone(waiting[2]['started'])
        scheduler.finish(waiting[0])
        threads[2][0].join(2)
        self.assertTrue(threads[2][1]['started'])
        for item in (waiting[1], waiting[2]):
            scheduler.finish(item)

    def test_four_slots_run_together_and_a_fifth_waits(self):
        scheduler = Scheduler()
        active = [scheduler.submit(owner, slots=4) for owner in ('a', 'b', 'c', 'd')]
        for item in active:
            scheduler.wait(item, lambda: True, lambda _: None)
        fifth = scheduler.submit('e', slots=4)
        thread, state = _start(scheduler, fifth)
        self.assertFalse(_eventually(lambda: fifth['started'] is not None, 0.2))
        scheduler.finish(active[0])
        thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertTrue(state['started'])
        for item in active[1:]:
            scheduler.finish(item)
        scheduler.finish(fifth)

    def test_exclusive_head_drains_and_blocks_bypass(self):
        scheduler = Scheduler()
        active = scheduler.submit('a', slots=2)
        scheduler.wait(active, lambda: True, lambda _: None)
        exclusive = scheduler.submit('x')
        parallel = scheduler.submit('y', slots=4)
        first, first_state = _start(scheduler, exclusive)
        second, second_state = _start(scheduler, parallel)
        self.assertFalse(_eventually(lambda: exclusive['started'] is not None, 0.2))
        self.assertIsNone(parallel['started'])
        scheduler.finish(active)
        first.join(2)
        self.assertTrue(first_state['started'])
        self.assertFalse(_eventually(lambda: parallel['started'] is not None, 0.2))
        scheduler.finish(exclusive)
        second.join(2)
        self.assertTrue(second_state['started'])
        scheduler.finish(parallel)

    def test_interactive_still_overtakes_queued_background(self):
        scheduler = Scheduler()
        active = scheduler.submit('first', background=True)
        scheduler.wait(active, lambda: True, lambda _: None)
        background = scheduler.submit('scan', background=True)
        first = scheduler.submit('conversation')
        second = scheduler.submit('conversation-2')
        self.assertEqual(scheduler.requests, [active, first, second, background])
        scheduler.finish(active)
        scheduler.wait(first, lambda: True, lambda _: None)
        self.assertEqual(scheduler.position(background), 2)
        scheduler.finish(first)
        scheduler.finish(second)
        scheduler.finish(background)

    def test_cancelling_one_concurrent_request_leaves_the_others_alone(self):
        scheduler = Scheduler()
        items = [scheduler.submit('owner-' + str(index), slots=4) for index in range(3)]
        for item in items:
            scheduler.wait(item, lambda: True, lambda _: None)
        waiting = scheduler.submit('waiter', slots=4)
        scheduler.cancel('waiter', waiting['id'])
        self.assertFalse(any(item['cancelled'] for item in items))
        self.assertNotIn(waiting, scheduler.requests)
        scheduler.cancel(items[1]['owner'], items[1]['id'])
        self.assertFalse(items[0]['cancelled'])
        self.assertFalse(items[2]['cancelled'])
        scheduler.finish(items[0])
        scheduler.finish(items[1])
        scheduler.finish(items[2])

    def test_same_account_restriction_and_clamped_slots(self):
        scheduler = Scheduler()
        accepted = scheduler.submit('a', slots=2)
        with self.assertRaises(ValueError):
            scheduler.submit('a', slots=2)
        for value in (0, 5, True, '2', None):
            item = scheduler.submit('clamp-' + str(value), slots=value)
            self.assertEqual(item['slots'], 1)
            scheduler.cancel(item['owner'], item['id'])
        concurrency = [scheduler.submit('other', concurrent=True) for _ in range(4)]
        with self.assertRaises(ValueError):
            scheduler.submit('other', concurrent=True)
        for item in concurrency:
            scheduler.cancel(item['owner'], item['id'])
        scheduler.cancel('a', accepted['id'])
        self.assertFalse(scheduler.requests)

    def test_concurrent_items_never_adopt_global_engine_counters(self):
        scheduler = Scheduler()
        item = scheduler.submit('a', slots=2)
        scheduler.wait(item, lambda: True, lambda _: None)
        before = item['progress']
        with patch('scheduler._local_counters', return_value={
                'state': 'generating', 'generated': 9999, 'elapsed_s': 1.0}):
            scheduler.track_local(item, 8080, '')
            self.assertNotIn('engine_probe', item)
            scheduler.expire()
        self.assertNotIn('engine_started', item)
        self.assertNotIn('engine_counts', item)
        self.assertEqual(item['progress'], before)
        self.assertFalse(item['cancelled'])
        scheduler.finish(item)
        single = scheduler.submit('b')
        scheduler.wait(single, lambda: True, lambda _: None)
        scheduler.track_local(single, 8080, '')
        self.assertIn('engine_probe', single)
        scheduler.finish(single)

    def test_prompt_progress_is_strictly_monotonic_and_not_a_first_fragment(self):
        scheduler = Scheduler()
        item = scheduler.submit('a', slots=2)
        scheduler.wait(item, lambda: True, lambda _: None)
        with patch('scheduler.time.time', return_value=100):
            scheduler.prompt_progress(item, 5)
        self.assertEqual(item['prompt_processed'], 5)
        self.assertEqual(item['progress'], 100)
        with patch('scheduler.time.time', return_value=200):
            scheduler.prompt_progress(item, 5)
            scheduler.prompt_progress(item, 4)
            self.assertEqual(item['progress'], 100)
            scheduler.prompt_progress(item, 7)
        self.assertEqual(item['prompt_processed'], 7)
        self.assertEqual(item['progress'], 200)
        self.assertNotIn('first_fragment', item)
        scheduler.prompt_progress(item, '9')
        self.assertEqual(item['prompt_processed'], 7)
        scheduler.finish(item)
        single = scheduler.submit('b')
        scheduler.wait(single, lambda: True, lambda _: None)
        scheduler.prompt_progress(single, 5)
        self.assertNotIn('prompt_processed', single)
        scheduler.finish(single)


class StatusSlotsTests(unittest.TestCase):
    def setUp(self):
        self.state = {'payload': {}, 'status': 200, 'auth': []}
        state = self.state

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                state['auth'].append(self.headers.get('Authorization'))
                if self.path != '/v1/status':
                    self.send_response(404)
                    self.end_headers()
                    return
                raw = json.dumps(state['payload']).encode()
                self.send_response(state['status'])
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_port
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()

    def payload(self, serving, **extra):
        return {'family': 'nemochonk', 'loaded': True,
                'concurrency': {'serving': serving}, **extra}

    def test_reads_capacity_with_local_auth(self):
        self.state['payload'] = self.payload(2)
        self.assertEqual(_local_slots(self.port, 'private-key'), 2)
        self.assertEqual(self.state['auth'], ['Bearer private-key'])
        self.state['payload'] = self.payload(4)
        self.assertEqual(_local_slots(self.port, ''), 4)
        self.assertEqual(self.state['auth'][-1], None)

    def test_rejects_anything_that_is_not_a_loaded_basalt_engine(self):
        cases = [
            self.payload(9), self.payload(0), self.payload(2, family='maya'),
            self.payload(2, loaded=False), self.payload(2, loaded=1),
            {'family': 'nemochonk', 'loaded': True},
            {'family': 'nemochonk', 'loaded': True, 'concurrency': {'serving': '2'}},
            {'family': 'nemochonk', 'loaded': True, 'concurrency': {'serving': True}},
            ['not', 'a', 'status'],
        ]
        for payload in cases:
            with self.subTest(payload=payload):
                self.state['payload'] = payload
                self.assertEqual(_local_slots(self.port, ''), 1)
        self.state['payload'] = self.payload(2)
        self.state['status'] = 503
        self.assertEqual(_local_slots(self.port, ''), 1)

    def test_unavailable_port_falls_back_to_one_slot(self):
        self.server.shutdown()
        self.server.server_close()
        self.server = None
        self.assertEqual(_local_slots(self.port, ''), 1)


class StreamFlowTests(unittest.TestCase):
    class Response:
        status = 200

        def __init__(self, lines):
            self.lines = iter(lines)

        def readline(self, _limit):
            return next(self.lines, b'')

    class Handler:
        def __init__(self):
            self.wfile = io.BytesIO()

    def test_prompt_progress_updates_only_concurrent_items_and_output_is_unchanged(self):
        events = [
            b'data: {"choices":[{"index":0,"delta":{},"finish_reason":null}],'
            b'"prompt_progress":{"total":20,"cache":0,"processed":8,"time_ms":5}}\n',
            b'data: {"choices":[{"index":0,"delta":{},"finish_reason":null}],'
            b'"prompt_progress":{"total":20,"cache":0,"processed":8,"time_ms":9}}\n',
            b'data: {"choices":[{"index":0,"delta":{"content":"Bonjour"},"finish_reason":null}]}\n',
            b'data: {"choices":[{"index":0,"delta":{},"finish_reason":"stop"}],'
            b'"usage":{"prompt_tokens":20,"completion_tokens":1}}\n',
            b'data: [DONE]\n',
        ]
        scheduler = Scheduler()
        item = scheduler.submit('a', slots=2)
        scheduler.wait(item, lambda: True, lambda _: None)
        handler = self.Handler()
        with patch('scheduler.time.time', return_value=100):
            forward_model_response(handler, self.Response(events), item, scheduler,
                                   lambda: True, True)
        self.assertEqual(handler.wfile.getvalue(), b''.join(events))
        self.assertEqual(item['prompt_processed'], 8)
        self.assertIn('first_fragment', item)
        self.assertTrue(item['succeeded'])
        scheduler.finish(item)

    def test_single_slot_stream_keeps_existing_progress_behaviour(self):
        events = [
            b'data: {"choices":[{"index":0,"delta":{},"finish_reason":null}],'
            b'"prompt_progress":{"total":20,"cache":0,"processed":8,"time_ms":5}}\n',
            b'data: {"choices":[{"index":0,"delta":{"content":"Bonjour"},"finish_reason":null}]}\n',
            b'data: {"choices":[{"index":0,"delta":{},"finish_reason":"stop"}]}\n',
            b'data: [DONE]\n',
        ]
        scheduler = Scheduler()
        item = scheduler.submit('a')
        scheduler.wait(item, lambda: True, lambda _: None)
        handler = self.Handler()
        forward_model_response(handler, self.Response(events), item, scheduler,
                               lambda: True, True)
        self.assertNotIn('prompt_processed', item)
        self.assertIn('first_fragment', item)
        self.assertTrue(item['succeeded'])
        scheduler.finish(item)


class HermesStreamAdmissionTests(unittest.TestCase):
    TOKEN = 'private-token'

    def setUp(self):
        self.servers = []
        self.context = {'remote': 'run-1', 'request_id': 'request-1',
                        'model_calls': 0, 'tokens': 0}
        context = self.context

        class Accounts:
            def authenticate_private(self, token, kind):
                return 'owner' if token == HermesStreamAdmissionTests.TOKEN else None

        class Conversations:
            lock = threading.RLock()

            def context(self, owner):
                return context

            def valid(self, owner, value):
                return value is context

            @staticmethod
            def storage():
                pass

        Conversations.storage = SimpleNamespace(check=lambda owner: None)
        self.scheduler = Scheduler()
        self.store = SimpleNamespace(
            scheduler=self.scheduler, accounts=Accounts(), conversations=Conversations(),
            models=None, valid_owner=lambda owner: owner == 'owner')

    def tearDown(self):
        for server in self.servers:
            server.shutdown()
            server.server_close()

    def engine(self, serving, posts):
        class Engine(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def answer(self, status, body, content_type='application/json'):
                self.send_response(status)
                self.send_header('Content-Type', content_type)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path == '/v1/status':
                    payload = {'family': 'nemochonk', 'loaded': True,
                               'concurrency': {'serving': serving}}
                else:
                    payload = {'loaded': True, 'model': 'fixture'}
                self.answer(200, json.dumps(payload).encode())

            def do_POST(self):
                posts.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
                stream = (
                    b'data: {"choices":[{"index":0,"delta":{},"finish_reason":null}],'
                    b'"prompt_progress":{"total":20,"cache":0,"processed":8,"time_ms":5}}\n'
                    b'data: {"choices":[{"index":0,"delta":{"content":"Bonjour"},'
                    b'"finish_reason":null}]}\n'
                    b'data: {"choices":[{"index":0,"delta":{},"finish_reason":"stop"}]}\n'
                    b'data: [DONE]\n'
                )
                self.answer(200, stream, 'text/event-stream')

        server = ThreadingHTTPServer(('127.0.0.1', 0), Engine)
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.servers.append(server)
        return server

    def start(self, backend):
        server = HermesPrivateServer(self.store, backend)
        server.accounts = self.store.accounts
        server.conversations = self.store.conversations
        server.start()
        self.addCleanup(server.close)
        return server

    def call(self, server, stream=True):
        body = {'model': 'fred-qwen', 'messages': [{'role': 'user', 'content': 'bonjour'}],
                'stream': stream}
        if stream:
            body['return_progress'] = True
        connection = http.client.HTTPConnection('127.0.0.1', server.server.server_port, timeout=10)
        try:
            connection.request('POST', '/v1/chat/completions', json.dumps(body).encode(), {
                'Content-Type': 'application/json',
                'Authorization': 'Bearer ' + self.TOKEN,
                'X-Fred-Request': 'request-1'})
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def test_stream_uses_the_advertised_slots_and_injects_progress(self):
        posts = []
        engine = self.engine(4, posts)
        captured = {}
        original = self.scheduler.submit

        def submit(*args, **kwargs):
            item = original(*args, **kwargs)
            captured['slots'] = item['slots']
            return item

        self.scheduler.submit = submit
        server = self.start(lambda: (engine.server_port, 'fixture', 'engine-key'))
        status, body = self.call(server)
        self.assertEqual(status, 200)
        self.assertIn(b'Bonjour', body)
        self.assertIn(b'[DONE]', body)
        self.assertEqual(captured['slots'], 4)
        self.assertEqual(len(posts), 1)
        self.assertIs(posts[0]['return_progress'], True)
        self.assertIs(posts[0]['stream_options']['include_usage'], True)
        self.assertEqual(self.context['tokens'], 0)

    def test_engine_change_after_wait_fails_without_forwarding(self):
        first_posts, second_posts = [], []
        first = self.engine(4, first_posts)
        second = self.engine(4, second_posts)
        calls = {'count': 0}

        def backend():
            calls['count'] += 1
            port = first.server_port if calls['count'] == 1 else second.server_port
            return port, 'fixture', ''

        server = self.start(backend)
        status, body = self.call(server)
        self.assertEqual(status, 503)
        self.assertIn(b'error', body)
        self.assertEqual(first_posts, [])
        self.assertEqual(second_posts, [])

    def test_single_slot_stream_does_not_inject_progress(self):
        posts = []
        engine = self.engine(1, posts)
        server = self.start(lambda: (engine.server_port, 'fixture', ''))
        status, body = self.call(server)
        self.assertEqual(status, 200)
        self.assertEqual(len(posts), 1)
        self.assertNotIn('return_progress', posts[0])
        self.assertIs(posts[0]['stream_options']['include_usage'], True)


if __name__ == '__main__':
    unittest.main()
