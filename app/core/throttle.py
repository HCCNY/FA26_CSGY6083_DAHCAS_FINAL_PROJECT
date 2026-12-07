"""A tiny in-memory limit on how often one client may do something.

Kept in this process only: fine for the demo's single server, and it resets on restart.
"""

import threading
import time
from collections import defaultdict, deque


class RateLimiter:
    def __init__(self, max_events: int, per_seconds: float):
        self.max_events = max_events
        self.per_seconds = per_seconds
        self._events: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        """Record an attempt by `key`; False if it has made too many recently."""
        now = time.monotonic()
        with self._lock:
            events = self._events[key]
            while events and now - events[0] > self.per_seconds:
                events.popleft()
            if len(events) >= self.max_events:
                return False
            events.append(now)
            return True
