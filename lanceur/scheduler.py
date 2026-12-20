"""Bounded inference queue with priority for interactive requests."""
import http.client
import json
import math
import secrets
import threading
import time

from kiara_shared.request_ids import validate_request_id


STALL_SECONDS = 120
FINISH_REASONS = {
    'stop': 'completed', 'tool_calls': 'tool', 'function_call': 'tool',
    'length': 'length', 'content_filter': 'refused', 'max_output_tokens': 'length',
}


def _local_counters(port, key):
    connection = http.client.HTTPConnection('127.0.0.1', port, timeout=1)
    try:
        headers = {'Authorization': 'Bearer ' + key} if key else {}
        connection.request('GET', '/metrics', headers=headers)
        with connection.getresponse() as response:
            if response.status == 200:
                body = response.read(512 * 1024 + 1)
                if len(body) <= 512 * 1024:
                    live = json.loads(body).get('live')
                    return live if isinstance(live, dict) else {}
    except (OSError, ValueError, AttributeError, http.client.HTTPException):
        pass
    finally:
        connection.close()
    return {}


class InteractiveBusy(ValueError):
    """Project analysis can use the engine while the interactive queue is empty."""


class Scheduler:
    def __init__(self, capacity=16):
        self.capacity = capacity
        self.condition = threading.Condition()
        self.requests = []
        self.completed = 0
        self.succeeded = 0
        self.failed = 0
        self.cancelled = 0
        self.last_seconds = None
        self.last_tokens_per_second = None
        self.last_inference = None

    def submit(self, owner, request_id=None, concurrent=False, *, background=False, idle_only=False,
               inactivity_only=False, slots=1):
        if request_id is not None:validate_request_id(request_id)
        if type(slots) is not int or not 1 <= slots <= 4:
            slots = 1
        with self.condition:
            background = background or idle_only
            if idle_only and self.requests:
                raise InteractiveBusy("Le moteur est déjà utilisé.")
            owned = [r for r in self.requests if r['owner'] == owner
                     and (background or not r.get('idle_only'))]
            if owned and (not concurrent or len(owned) >= 4 or any(not r.get('concurrent') for r in owned)):
                raise ValueError('Une demande de ce client est déjà en cours ou en attente.')
            if len(self.requests) >= self.capacity:
                raise ValueError('La file est pleine. Réessayer plus tard.')
            if request_id and any(r['id'] == request_id and r['owner'] == owner for r in self.requests):
                raise ValueError('Identifiant de demande déjà utilisé.')
            item = {'id': request_id or secrets.token_hex(16), 'owner': owner, 'created': time.time(), 'started': None,
                    'cancelled': False, 'concurrent': concurrent, 'background': background, 'slots': slots}
            if inactivity_only:
                item['inactivity_only'] = True
            if idle_only:
                item['idle_only'] = True
                item['idle_until'] = time.monotonic() + 1
            index = len(self.requests)
            if not item['background']:
                for pending in self.requests:
                    if pending.get('idle_only') and pending['started'] is not None:
                        pending['preempted'] = True
                        pending['cancelled'] = True
                        if pending.get('abort'):
                            pending['abort']()
                index = next((i for i, pending in enumerate(self.requests)
                              if pending['started'] is None and pending['background']), index)
            self.requests.insert(index, item)
            self.condition.notify_all()
            return item

    def position(self, item):
        with self.condition:
            return self.requests.index(item) if item in self.requests else -1

    def cancel(self, owner, request_id=None):
        with self.condition:
            for item in list(self.requests):
                if item['owner'] == owner and (request_id is None or item['id']==request_id):
                    item['cancelled'] = True
                    if item.get('abort'):
                        item['abort']()
                    if item['started'] is None:
                        self.requests.remove(item)
                        self.cancelled += 1
            self.condition.notify_all()

    def _admissible(self, item):
        """First waiting item only; concurrent items share slots, everything else drains."""
        pending = next((r for r in self.requests if r['started'] is None), None)
        if pending is not item:
            return False
        active = [r for r in self.requests if r['started'] is not None]
        slots = item.get('slots', 1)
        if not active:
            return True
        if slots <= 1 or any(r.get('slots', 1) <= 1 for r in active):
            return False
        return len(active) < min([slots, *(r.get('slots', 1) for r in active)])

    def wait(self, item, valid, heartbeat):
        deadline = None if item.get('inactivity_only') else time.monotonic() + 900
        while True:
            if not valid():
                raise ValueError('Accès désactivé.')
            with self.condition:
                if item['cancelled'] or item not in self.requests:
                    raise ValueError('Demande annulée ou accès désactivé.')
                idle_until = item.get('idle_until')
                if idle_until is not None and (time.monotonic() >= idle_until
                                              or not self.requests or self.requests[0] is not item):
                    raise InteractiveBusy("Une autre demande utilise le moteur.")
                if self._admissible(item):
                    item['started'] = time.time()
                    item['progress'] = item['started']
                    return
                if deadline is not None and time.monotonic() >= deadline:
                    raise ValueError('Attente maximale de 15 minutes dépassée.')
                position = self.position(item)
            heartbeat(position)
            with self.condition:
                self.condition.wait(1)

    def progress(self,item):
        with self.condition:item['progress']=time.time()

    def fragment(self, item):
        with self.condition:
            now = time.time()
            item.setdefault('first_fragment', now)
            item['progress'] = now

    def usage(self, item, usage):
        if not isinstance(usage, dict):
            return
        for field in ('prompt_tokens', 'completion_tokens'):
            value = usage.get(field)
            if type(value) is int and value >= 0:
                item[field] = value

    def track_local(self, item, port, key):
        with self.condition:
            if item.get('slots', 1) > 1:
                # /metrics covers the whole engine: one slot cannot claim another's work.
                item.pop('engine_probe', None)
                item.pop('engine_started', None)
                item.pop('engine_counts', None)
                return
            item['engine_probe'] = lambda: _local_counters(port, key)
            item['engine_contact'] = time.time()
            item.pop('engine_started', None)
            item.pop('engine_counts', None)

    def prompt_progress(self, item, processed):
        """Record native prompt progress for a concurrent item; repeats never count as a fragment."""
        if type(processed) is not int or processed < 0:
            return
        with self.condition:
            if item.get('slots', 1) <= 1 or item['cancelled'] or item['started'] is None:
                return
            if processed <= item.get('prompt_processed', 0):
                return
            item['prompt_processed'] = processed
            item['progress'] = time.time()

    def expire(self):
        with self.condition:
            probes = [(item, item['engine_probe']) for item in self.requests
                      if 'engine_probe' in item and not item['cancelled']
                      and time.time() - item['progress'] >= 20]
        for item, probe in probes:
            counters = probe()
            elapsed = counters.get('elapsed_s')
            state = counters.get('state')
            count = counters.get('prompt_read' if state == 'reading' else 'generated')
            if (state not in ('reading', 'generating') or type(elapsed) not in (int, float)
                    or not math.isfinite(elapsed) or elapsed < 0 or type(count) is not int or count < 0):
                continue
            with self.condition:
                if item not in self.requests or item.get('engine_probe') is not probe or item['cancelled']:
                    continue
                now = time.time()
                engine_started = now - elapsed
                if engine_started < item['engine_contact'] - 2:
                    continue
                if abs(item.setdefault('engine_started', engine_started) - engine_started) > 2:
                    continue
                counts = item.setdefault('engine_counts', {})
                if count > counts.get(state, 0):
                    counts[state] = count
                    item['progress'] = now
        with self.condition:
            for item in list(self.requests):
                if item['started'] is None or item.get('provider_timeout'):
                    continue
                now = time.time()
                stalled = now - item.get('progress', item['started']) > STALL_SECONDS
                expired = not item.get('inactivity_only') and now - item['started'] > 900
                if stalled or expired:
                    item['stop_reason'] = 'stalled' if stalled else 'deadline'
                    self.cancel(item['owner'],item['id'])

    def finish(self, item):
        with self.condition:
            if item in self.requests:
                self.requests.remove(item)
            if item['started']:
                self.completed += 1
                if item['cancelled']: self.cancelled += 1
                elif item.get('succeeded'): self.succeeded += 1
                else: self.failed += 1
                self.last_seconds = round(time.time() - item['started'], 2)
                self.last_inference = {
                    'route': item.get('route', 'local'),
                    'queue_seconds': round(max(0, item['started'] - item['created']), 3),
                    'first_fragment_seconds': round(max(0, item['first_fragment'] - item['started']), 3)
                    if 'first_fragment' in item else None,
                    'last_progress_seconds': round(max(0, item['progress'] - item['started']), 3),
                    'prompt_tokens': item.get('prompt_tokens'),
                    'completion_tokens': item.get('completion_tokens'),
                    'outcome': ('preempted' if item.get('preempted')
                                else item.get('stop_reason', 'cancelled') if item['cancelled']
                                else FINISH_REASONS.get(item.get('finish_reason'), 'completed' if item.get('succeeded')
                                                        else 'provider_error' if item.get('backend_error') else 'incomplete')),
                }
            self.condition.notify_all()

    def snapshot(self, owner=None):
        with self.condition:
            return {'active': sum(r['started'] is not None for r in self.requests),
                    'waiting': sum(r['started'] is None for r in self.requests),
                    'completed': self.completed, 'succeeded':self.succeeded, 'failed':self.failed, 'cancelled':self.cancelled,
                    'last_seconds': self.last_seconds, 'tokens_per_second':self.last_tokens_per_second,
                    **({'last_inference': self.last_inference} if owner is None else {}),
                    'requests': [{'id': r['id'], 'position': i, 'started': r['started'], 'cancelled': r['cancelled']}
                                 for i, r in enumerate(self.requests) if owner is None or r['owner'] == owner]}
