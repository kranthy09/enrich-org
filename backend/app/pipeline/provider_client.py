"""L2 — provider client. HTTP only; knows nothing about validation (that's L3).

Every attempt's raw body is persisted to the raw archive before we do anything
with it — so a fabricated record or a schema change is provable from the archive
after the fact, not just from whatever the pipeline happened to log at the time.

Status handling covers 200 / 429 / 502-or-timeout / 400 per
docs/blueprints/Implementation.md's L2 pseudocode, plus an explicit 404 case.
The pseudocode treats 404 as something to lump into "unexpected_status" on the
theory the provider never emits it — but direct probing (not the vendor docs)
found two domains in candidate/input/companies.csv (quietfield-holdings.com,
nonexistent-vendor-xyz.com) that 404 reliably and deterministically, in both the
single and batch endpoints. So "the provider never 404s" is true for arbitrary
unseen/garbage domains (which it fabricates a 200 for instead) but false for
domains it has deliberately indexed as absent — worth a first-class reason code,
not a catch-all.
"""
from __future__ import annotations

import random
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from app.config import Settings
from app.models.enrichment import ReasonCode
from app.ratelimit.breaker import CircuitBreaker
from app.ratelimit.token_bucket import TokenBucket
from app.storage.raw_archive import RawArchive


@dataclass
class ProviderCall:
    ok: bool
    http_status: int | None
    raw_body: str | None
    reason: ReasonCode | None   # set when ok is False
    attempts: int
    raw_ref: str | None = None


class ProviderClient:
    def __init__(
        self,
        settings: Settings,
        bucket: TokenBucket,
        breaker: CircuitBreaker,
        archive: RawArchive,
    ) -> None:
        self._settings = settings
        self._bucket = bucket
        self._breaker = breaker
        self._archive = archive

    def enrich(self, canonical_domain: str) -> ProviderCall:
        if self._breaker.is_open():
            return ProviderCall(False, None, None, ReasonCode.CIRCUIT_OPEN, attempts=0)

        attempts = 0
        max_attempts = self._settings.max_retries + 1
        while attempts < max_attempts:
            attempts += 1
            self._bucket.acquire()

            status, body, retry_after, network_error = self._request(canonical_domain)

            if network_error is not None:
                self._breaker.record_failure()
                if attempts >= max_attempts:
                    reason = ReasonCode.TIMEOUT if network_error == "timeout" else ReasonCode.UPSTREAM
                    return ProviderCall(False, None, None, reason, attempts)
                self._sleep_backoff(attempts)
                continue

            raw_ref = self._archive.write(canonical_domain, body) if body is not None else None

            if status == 200:
                self._breaker.record_success()
                return ProviderCall(True, status, body, None, attempts, raw_ref)

            if status == 429:
                self._breaker.record_failure()
                if attempts >= max_attempts:
                    return ProviderCall(False, status, body, ReasonCode.RATE_LIMITED, attempts, raw_ref)
                time.sleep(retry_after if retry_after is not None else self._backoff_seconds(attempts))
                continue

            if status == 502:
                self._breaker.record_failure()
                if attempts >= max_attempts:
                    return ProviderCall(False, status, body, ReasonCode.UPSTREAM, attempts, raw_ref)
                self._sleep_backoff(attempts)
                continue

            if status == 400:
                self._breaker.record_failure()
                return ProviderCall(False, status, body, ReasonCode.CLIENT_ERROR, attempts, raw_ref)

            if status == 404:
                # A confirmed, deterministic outcome for domains the provider has
                # indexed as absent (see module docstring) — not a provider
                # malfunction, so it counts as a breaker success, not a failure.
                self._breaker.record_success()
                return ProviderCall(False, status, body, ReasonCode.NOT_FOUND, attempts, raw_ref)

            # truly unexpected status the docs and our probing don't explain
            self._breaker.record_failure()
            return ProviderCall(False, status, body, ReasonCode.UNEXPECTED_STATUS, attempts, raw_ref)

        # unreachable, but keeps type-checkers honest
        return ProviderCall(False, None, None, ReasonCode.UPSTREAM, attempts)

    def _request(self, canonical_domain: str):
        """Returns (status, body, retry_after, network_error)."""
        url = f"{self._settings.provider_base_url}/v1/enrich?{urllib.parse.urlencode({'domain': canonical_domain})}"
        try:
            req = urllib.request.Request(url, method="GET")
            with urllib.request.urlopen(req, timeout=self._settings.request_timeout_seconds) as resp:
                body = resp.read().decode("utf-8")
                return resp.status, body, None, None
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8")
            retry_after = None
            header = e.headers.get("Retry-After") if e.headers else None
            if header is not None:
                try:
                    retry_after = float(header)
                except ValueError:
                    retry_after = None
            return e.code, body, retry_after, None
        except TimeoutError:
            return None, None, None, "timeout"
        except urllib.error.URLError:
            return None, None, None, "conn_error"

    def _sleep_backoff(self, attempt: int) -> None:
        time.sleep(self._backoff_seconds(attempt))

    @staticmethod
    def _backoff_seconds(attempt: int) -> float:
        base = 0.25 * (2 ** (attempt - 1))
        jitter = random.uniform(0, base * 0.25)
        return base + jitter
