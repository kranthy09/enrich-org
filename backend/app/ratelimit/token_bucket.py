"""Shared rate budget. In-memory for Phase 0 (single process); the Phase 3 story
swaps this for a Redis-backed bucket so a fleet of workers shares one ceiling
instead of each worker independently assuming it owns the full 100 req/s.

acquire() blocks and never raises — rate limiting is backpressure, not an error.
"""
from __future__ import annotations

import threading
import time


class TokenBucket:
    def __init__(self, rate_per_second: float, burst: float | None = None) -> None:
        self._rate = rate_per_second
        self._capacity = burst if burst is not None else rate_per_second
        self._tokens = self._capacity
        self._last_refill = time.monotonic()
        self._lock = threading.Lock()

    def _refill(self) -> None:
        now = time.monotonic()
        elapsed = now - self._last_refill
        self._tokens = min(self._capacity, self._tokens + elapsed * self._rate)
        self._last_refill = now

    def acquire(self, tokens: float = 1.0) -> None:
        while True:
            with self._lock:
                self._refill()
                if self._tokens >= tokens:
                    self._tokens -= tokens
                    return
                deficit = tokens - self._tokens
                wait_time = deficit / self._rate
            time.sleep(wait_time)

    def headroom(self) -> float:
        """Fraction of capacity currently available, without consuming any —
        for /health, not for acquiring."""
        with self._lock:
            self._refill()
            return self._tokens / self._capacity if self._capacity else 0.0
