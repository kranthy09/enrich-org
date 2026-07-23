"""Orchestrates L1 -> L2 -> L3 for one CSV of domains. The resumable loop: for
each row, checkpoint first (skip if already valid/flagged for this run), then
cache (reuse a fresh record for the same canonical domain without spending a
provider call — this is what makes the CSV's duplicate rows, and the www/case
variants that canonicalize to the same domain, cost at most one call between
them), then the real L2->L3 path.

A single domain's unexpected exception is caught and turned into a FAILED
result rather than aborting the run — sixty domains means one bad domain must
never take the other fifty-nine down with it.
"""
from __future__ import annotations

import traceback
from datetime import datetime, timezone

from config import Settings
from models.enrichment import EnrichmentResult, Outcome, ReasonCode
from pipeline.canonicalize import canonicalize
from pipeline.provider_client import ProviderClient
from pipeline.validate import validate
from storage.cache import FreshnessCache
from storage.checkpoint import CheckpointStore


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Runner:
    def __init__(
        self,
        settings: Settings,
        checkpoint: CheckpointStore,
        cache: FreshnessCache,
        client: ProviderClient,
    ) -> None:
        self._settings = settings
        self._checkpoint = checkpoint
        self._cache = cache
        self._client = client

    def run(self, run_id: str, rows: list[dict]) -> None:
        for row in rows:
            customer_id = row["customer_id"]
            existing = self._checkpoint.get_result(run_id, customer_id)
            if existing is not None and existing.outcome in (Outcome.VALID, Outcome.FLAGGED):
                continue  # already good from a prior (possibly crashed) run

            try:
                result = self._process(customer_id, row["domain"])
            except Exception:  # noqa: BLE001 - one bad domain can't sink the run
                result = EnrichmentResult(
                    customer_id=customer_id,
                    input_domain=row["domain"],
                    canonical_domain=None,
                    outcome=Outcome.FAILED,
                    reason=ReasonCode.UNEXPECTED_STATUS,
                    attempts=0,
                    record=None,
                    raw_ref=None,
                    updated_at=_now(),
                )
                traceback.print_exc()

            self._checkpoint.upsert_result(run_id, result)

    def _process(self, customer_id: str, input_domain: str) -> EnrichmentResult:
        canon = canonicalize(input_domain)
        if not canon.ok:
            return EnrichmentResult(
                customer_id=customer_id,
                input_domain=input_domain,
                canonical_domain=None,
                outcome=Outcome.REJECTED,
                reason=ReasonCode.BAD_INPUT,
                attempts=0,
                record=None,
                raw_ref=None,
                updated_at=_now(),
            )
        domain = canon.domain

        cached = self._cache.get(domain)
        if cached is not None:
            return EnrichmentResult(
                customer_id=customer_id,
                input_domain=input_domain,
                canonical_domain=domain,
                outcome=cached.outcome,
                reason=cached.reason,
                attempts=0,
                record=cached.record,
                raw_ref=cached.raw_ref,
                updated_at=_now(),
            )

        call = self._client.enrich(domain)
        if not call.ok:
            outcome = Outcome.REJECTED if call.reason == ReasonCode.NOT_FOUND else Outcome.FAILED
            return EnrichmentResult(
                customer_id=customer_id,
                input_domain=input_domain,
                canonical_domain=domain,
                outcome=outcome,
                reason=call.reason,
                attempts=call.attempts,
                record=None,
                raw_ref=call.raw_ref,
                updated_at=_now(),
            )

        outcome_check = validate(domain, call.raw_body, self._settings)
        if not outcome_check.ok:
            return EnrichmentResult(
                customer_id=customer_id,
                input_domain=input_domain,
                canonical_domain=domain,
                outcome=Outcome.REJECTED,
                reason=outcome_check.reason,
                attempts=call.attempts,
                record=None,
                raw_ref=call.raw_ref,
                updated_at=_now(),
            )

        outcome = Outcome.FLAGGED if outcome_check.flagged else Outcome.VALID
        return EnrichmentResult(
            customer_id=customer_id,
            input_domain=input_domain,
            canonical_domain=domain,
            outcome=outcome,
            reason=outcome_check.reason,
            attempts=call.attempts,
            record=outcome_check.record,
            raw_ref=call.raw_ref,
            updated_at=_now(),
        )
