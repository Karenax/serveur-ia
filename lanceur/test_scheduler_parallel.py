"""Parallel admission and stream framing without any agent-specific path."""
import io
import threading
import time
import unittest
from unittest.mock import patch

from gateway_chat_adapters import forward_model_response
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



if __name__ == '__main__':
    unittest.main()
