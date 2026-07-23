"""GET /health. Reflects the actual shared breaker/bucket singletons every
run uses (see app/deps.py) plus a live, cheap probe of the provider's own
/health — nothing here is hard-coded "ok".
"""
from __future__ import annotations

import urllib.error
import urllib.request

from fastapi import APIRouter, Request

from app.models.api import HealthStatus

router = APIRouter()

_PROBE_TIMEOUT_SECONDS = 2.0


def _provider_reachable(base_url: str) -> bool:
    try:
        with urllib.request.urlopen(f"{base_url}/health", timeout=_PROBE_TIMEOUT_SECONDS) as resp:
            return resp.status == 200
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


@router.get("/health", response_model=HealthStatus)
def get_health(request: Request) -> HealthStatus:
    state = request.app.state.core
    return HealthStatus(
        provider_reachable=_provider_reachable(state.settings.provider_base_url),
        breaker_state=state.breaker.state.value,
        queue_depth=state.queue_depth(),
        workers=1,  # Phase 1: one background-task worker; see ENGINEERING_NOTES-equivalent below
        rate_budget_headroom=round(state.bucket.headroom(), 4),
    )
