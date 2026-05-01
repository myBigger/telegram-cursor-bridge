"""In-memory rate limiting."""

from __future__ import annotations

import time
from collections import defaultdict, deque


class RateLimiter:
    def __init__(self, *, max_events_per_minute: int) -> None:
        self._max = max_events_per_minute
        self._events: dict[int, deque[float]] = defaultdict(deque)

    def allow(self, user_id: int) -> bool:
        now = time.time()
        q = self._events[user_id]
        while q and now - q[0] > 60.0:
            q.popleft()
        if len(q) >= self._max:
            return False
        q.append(now)
        return True
