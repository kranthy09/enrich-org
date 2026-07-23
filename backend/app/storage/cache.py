"""Fresh-record cache keyed by canonical domain. Ported from
candidate/src/storage/cache.py — see that file for the rationale."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.models.enrichment import EnrichmentResult
from app.storage.checkpoint import CheckpointStore


class FreshnessCache:
    def __init__(self, store: CheckpointStore, ttl_days: int) -> None:
        self._store = store
        self._ttl = timedelta(days=ttl_days)

    def get(self, canonical_domain: str) -> EnrichmentResult | None:
        result = self._store.latest_result_for_domain(canonical_domain)
        if result is None:
            return None
        updated_at = datetime.fromisoformat(result.updated_at)
        if datetime.now(timezone.utc) - updated_at > self._ttl:
            return None
        return result
