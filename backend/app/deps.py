"""Process-wide state, created once by main.py's lifespan and injected into
every request via `Request.app.state.core`. Deliberately NOT a queue/worker
fleet (that's Phase 3) — Phase 1 runs one enrichment job at a time in a
background thread, which is enough to make every endpoint honest without
building infrastructure this scope doesn't need.

This is also what makes GET /health meaningful: the breaker and bucket here
are the *actual* ones every run shares, not fresh objects a naive per-request
health check would create and always find in a clean, uninformative state.
"""
from __future__ import annotations

import queue
import threading

from app.config import Settings
from app.pipeline.provider_client import ProviderClient
from app.ratelimit.breaker import CircuitBreaker
from app.ratelimit.token_bucket import TokenBucket
from app.storage.cache import FreshnessCache
from app.storage.checkpoint import CheckpointStore
from app.storage.raw_archive import RawArchive

DONE = object()  # sentinel pushed into a run's subscriber queues on completion


class RunHandle:
    """One in-flight run's live SSE fan-out. Multiple GET /runs/{id}/logs
    clients can subscribe to the same run; each gets its own queue so one
    slow reader can't block another."""

    def __init__(self, run_id: str) -> None:
        self.run_id = run_id
        self._subscribers: list[queue.Queue] = []
        self._lock = threading.Lock()
        self.done = False

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue()
        with self._lock:
            self._subscribers.append(q)
        return q

    def publish(self, event: dict) -> None:
        with self._lock:
            subs = list(self._subscribers)
        for q in subs:
            q.put_nowait(event)

    def mark_done(self) -> None:
        self.done = True
        with self._lock:
            subs = list(self._subscribers)
        for q in subs:
            q.put_nowait(DONE)


class AppState:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.checkpoint = CheckpointStore(settings.state_dir / "state.db")
        self.cache = FreshnessCache(self.checkpoint, settings.cache_ttl_days)
        self.archive = RawArchive(settings.state_dir / "raw")
        self.bucket = TokenBucket(settings.provider_rps)
        self.breaker = CircuitBreaker(settings.breaker_threshold, settings.breaker_cooldown_seconds)
        self.client = ProviderClient(settings, self.bucket, self.breaker, self.archive)

        self._lock = threading.Lock()
        self.active_run_id: str | None = None
        self.run_handles: dict[str, RunHandle] = {}

    def try_start(self, run_id: str) -> RunHandle | None:
        """Returns a RunHandle if this run was accepted, None if another run
        is already active (the caller should respond 409)."""
        with self._lock:
            if self.active_run_id is not None:
                return None
            self.active_run_id = run_id
            handle = RunHandle(run_id)
            self.run_handles[run_id] = handle
            return handle

    def finish(self, run_id: str) -> None:
        with self._lock:
            if self.active_run_id == run_id:
                self.active_run_id = None
        handle = self.run_handles.get(run_id)
        if handle is not None:
            handle.mark_done()

    def queue_depth(self) -> int:
        if self.active_run_id is None:
            return 0
        return self.checkpoint.count_in_progress(self.active_run_id)

    def close(self) -> None:
        self.checkpoint.close()
