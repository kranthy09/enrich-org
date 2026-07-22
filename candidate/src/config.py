"""Pipeline settings. Defaults chosen per docs/blueprints/Implementation.md §5.

Two are explicit, unverified assumptions — called out again in
candidate/docs/ENGINEERING_NOTES.md, not just here:
  - CONFIDENCE_FLOOR: below this, a valid-shaped record is still not trusted.
  - CACHE_TTL_DAYS: how long a prior enrichment is considered fresh enough to skip.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    provider_base_url: str = "http://127.0.0.1:8080"
    provider_rps: float = 100.0          # documented ceiling; shared token bucket size
    confidence_floor: float = 0.70       # ASSUMPTION — tune with real data
    max_retries: int = 3                 # per-domain retry ceiling for 429/502/timeout
    cache_ttl_days: int = 30             # ASSUMPTION — staleness horizon
    breaker_threshold: int = 20          # consecutive failures before breaker opens
    breaker_cooldown_seconds: float = 30.0
    batch_size: int = 25                 # provider batch max (unused in Phase 0 single-call path)
    # 8s, not 5s: probing found a domain with a legitimate ~6s response (tortoise-freight.com).
    # A 5s timeout would falsely mark real, slow-but-valid data as a timeout every time.
    request_timeout_seconds: float = 8.0


SETTINGS = Settings()
