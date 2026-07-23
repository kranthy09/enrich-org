"""GET /runs/{run_id}/logs — SSE stream of per-domain events.

For a run that's still active, replays what's already landed in SQLite, then
subscribes to the run's live event queue and tails it until completion. For a
run that already finished (in this process or a prior one), just replays the
full result set once and closes. There's a small window between "read
existing rows" and "subscribe to the live queue" where a result could be
delivered twice to a client connecting mid-run; acceptable for Phase 1 — a
consumer can dedupe on customer_id — and not worth a distributed lock to
close for a single-process, one-run-at-a-time service.
"""
from __future__ import annotations

import json
import queue

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool

from app.deps import DONE

router = APIRouter()

_POLL_TIMEOUT_SECONDS = 15.0


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event)}\n\n"


async def _stream(request: Request, run_id: str):
    state = request.app.state.core

    for result in state.checkpoint.get_results(run_id):
        yield _sse(result.model_dump(mode="json"))

    handle = state.run_handles.get(run_id)
    if handle is None or handle.done:
        yield _sse({"type": "done"})
        return

    q: queue.Queue = handle.subscribe()
    while True:
        if await request.is_disconnected():
            return
        try:
            item = await run_in_threadpool(q.get, True, _POLL_TIMEOUT_SECONDS)
        except queue.Empty:
            yield ": keep-alive\n\n"
            continue
        if item is DONE:
            yield _sse({"type": "done"})
            return
        yield _sse(item)


@router.get("/runs/{run_id}/logs")
async def stream_logs(run_id: str, request: Request) -> StreamingResponse:
    state = request.app.state.core
    if not state.checkpoint.run_exists(run_id):
        raise HTTPException(status_code=404, detail=f"no such run: {run_id}")
    return StreamingResponse(_stream(request, run_id), media_type="text/event-stream")
