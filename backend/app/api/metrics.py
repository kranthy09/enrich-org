"""GET /metrics/{run_id}. Derives the metrics snapshot from the same
run_summary() query runs.py uses — captured/trusted/flagged/discarded are a
relabeling of valid/flagged/rejected/failed for the metrics-view vocabulary
in docs/blueprints/Structure.md's MetricsView, not a second source of truth.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from app.models.api import MetricsSnapshot

router = APIRouter()


@router.get("/metrics/{run_id}", response_model=MetricsSnapshot)
def get_metrics(run_id: str, request: Request) -> MetricsSnapshot:
    state = request.app.state.core
    summary = state.checkpoint.run_summary(run_id)
    if summary is None:
        raise HTTPException(status_code=404, detail=f"no such run: {run_id}")

    captured = summary["valid"] + summary["flagged"] + summary["rejected"] + summary["failed"]
    discarded = summary["rejected"] + summary["failed"]
    reject_rate = (discarded / captured) if captured else 0.0

    return MetricsSnapshot(
        run_id=run_id,
        captured=captured,
        trusted=summary["valid"],
        flagged=summary["flagged"],
        discarded=discarded,
        reject_rate=round(reject_rate, 4),
        reason_breakdown=summary["reason_breakdown"],
    )
