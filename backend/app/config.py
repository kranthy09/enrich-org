"""Pipeline + service settings. The pipeline settings mirror
candidate/src/config.py exactly (same two flagged assumptions:
CONFIDENCE_FLOOR and CACHE_TTL_DAYS — see candidate/docs/ENGINEERING_NOTES.md
for why); this file adds the service-level settings Phase 0's CLI didn't
need (where the SQLite/raw-archive state lives, what input file backs a
default POST /runs call).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_ROOT.parent

# The Vite dev server's default port plus its preview-build port, both host
# forms (127.0.0.1 and localhost are different CORS origins even though they
# resolve to the same machine — browsers key strictly on the string).
DEFAULT_CORS_ORIGINS = (
    "http://127.0.0.1:5173",
    "http://localhost:5173",
    "http://127.0.0.1:4173",
    "http://localhost:4173",
)


@dataclass(frozen=True)
class Settings:
    provider_base_url: str = "http://127.0.0.1:8080"
    provider_rps: float = 100.0
    confidence_floor: float = 0.70       # ASSUMPTION — tune with real data
    max_retries: int = 3
    cache_ttl_days: int = 30             # ASSUMPTION — staleness horizon
    breaker_threshold: int = 20
    breaker_cooldown_seconds: float = 30.0
    batch_size: int = 25
    request_timeout_seconds: float = 8.0  # see Finding 6: tortoise-freight.com's real ~6s

    # Service-level, not part of the take-home core:
    state_dir: Path = BACKEND_ROOT / "var"
    default_input_path: Path = REPO_ROOT / "candidate" / "input" / "companies.csv"
    cors_origins: tuple[str, ...] = DEFAULT_CORS_ORIGINS


SETTINGS = Settings()
