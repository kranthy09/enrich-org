"""Fresh-record cache keyed by canonical domain. Backed by the same checkpoint
store: a domain enriched recently (within CACHE_TTL_DAYS) short-circuits before
any provider call, regardless of which customer_id or run asked for it. This is
what makes the duplicate rows in companies.csv (case variants, www variants,
exact repeats) cost at most one provider call between them, and is the mechanism
that keeps hourly-against-40M from meaning "call the provider 40M times an hour" —
see docs/blueprints/README.md's rate-budget constraint.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from models.enrichment import EnrichmentResult
from storage.checkpoint import CheckpointStore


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
