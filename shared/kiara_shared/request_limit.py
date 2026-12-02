"""In-process admission budgets for credential exchange endpoints."""

from collections import defaultdict, deque
from math import ceil
from threading import Lock
from time import monotonic


class RequestLimit:
    def __init__(self, *, per_peer, total, seconds):
        self.per_peer = per_peer
        self.total = total
        self.seconds = seconds
        self.lock = Lock()
        self.events = deque()
        self.by_peer = defaultdict(deque)

    def retry_after(self, peer):
        with self.lock:
            now = monotonic()
            cutoff = now - self.seconds
            while self.events and self.events[0][0] <= cutoff:
                _, stale_peer = self.events.popleft()
                history = self.by_peer[stale_peer]
                history.popleft()
                if not history:
                    del self.by_peer[stale_peer]
            history = self.by_peer.get(peer)
            retry_at = now
            if len(self.events) >= self.total:
                retry_at = self.events[0][0] + self.seconds
            if history and len(history) >= self.per_peer:
                retry_at = max(retry_at, history[0] + self.seconds)
            if retry_at > now:
                return ceil(retry_at - now)
            self.events.append((now, peer))
            self.by_peer[peer].append(now)
            return None
