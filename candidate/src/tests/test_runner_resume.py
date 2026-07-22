"""Crash-and-resume idempotency: kill the process mid-run, re-run the same
command, and nothing should be duplicated, corrupted, or needlessly re-fetched.
"""
from __future__ import annotations

from pathlib import Path

from config import Settings
from pipeline.provider_client import ProviderClient
from pipeline.runner import Runner
from ratelimit.breaker import CircuitBreaker
from ratelimit.token_bucket import TokenBucket
from storage.cache import FreshnessCache
from storage.checkpoint import CheckpointStore
from storage.raw_archive import RawArchive

ROWS = [
    {"customer_id": "C-1", "domain": "alpha-test.com", "last_enriched_at": ""},
    {"customer_id": "C-2", "domain": "beta-test.com", "last_enriched_at": ""},
    {"customer_id": "C-3", "domain": "gamma-test.com", "last_enriched_at": ""},   # always fails
    {"customer_id": "C-4", "domain": "delta-test.com", "last_enriched_at": ""},
    {"customer_id": "C-5", "domain": "ALPHA-TEST.COM", "last_enriched_at": ""},  # dup of C-1, different case
]


def _build_runner(tmp_path: Path, fake_provider) -> tuple[Runner, CheckpointStore]:
    settings = Settings(
        provider_base_url=fake_provider["base_url"],
        max_retries=1,
        request_timeout_seconds=2.0,
        breaker_threshold=1000,  # don't let the breaker mask the retry behavior in this test
    )
    checkpoint = CheckpointStore(tmp_path / "state.db")
    cache = FreshnessCache(checkpoint, settings.cache_ttl_days)
    archive = RawArchive(tmp_path / "raw")
    bucket = TokenBucket(settings.provider_rps)
    breaker = CircuitBreaker(settings.breaker_threshold, settings.breaker_cooldown_seconds)
    client = ProviderClient(settings, bucket, breaker, archive)
    return Runner(settings, checkpoint, cache, client), checkpoint


def test_resume_skips_completed_and_retries_failed_without_duplicating(tmp_path, fake_provider):
    fake_provider["always_fail_domains"].add("gamma-test.com")
    run_id = "test-run"

    # First "process": only gets partway through before being "killed".
    runner, checkpoint = _build_runner(tmp_path, fake_provider)
    runner.run(run_id, ROWS[:3])
    checkpoint.close()

    mid_results = {r.customer_id: r for r in CheckpointStore(tmp_path / "state.db").get_results(run_id)}
    assert mid_results["C-1"].outcome.value == "valid"
    assert mid_results["C-2"].outcome.value == "valid"
    assert mid_results["C-3"].outcome.value == "failed"
    assert "C-4" not in mid_results
    calls_after_first_pass = dict(fake_provider["call_counts"])
    assert calls_after_first_pass.get("alpha-test.com") == 1

    # The transient upstream issue clears up before the retry.
    fake_provider["always_fail_domains"].discard("gamma-test.com")

    # "Re-run the same command": fresh Runner/CheckpointStore instances, same
    # backing DB, full row list — simulates re-invoking the CLI after a kill.
    runner2, checkpoint2 = _build_runner(tmp_path, fake_provider)
    runner2.run(run_id, ROWS)
    checkpoint2.close()

    final = {r.customer_id: r for r in CheckpointStore(tmp_path / "state.db").get_results(run_id)}

    # Every row landed exactly once — no duplicate rows for any customer_id.
    assert len(final) == len(ROWS)

    # Already-valid rows were not re-fetched from the provider.
    assert fake_provider["call_counts"]["alpha-test.com"] == 1
    assert fake_provider["call_counts"]["beta-test.com"] == 1

    # The previously-failed domain was retried on the second pass and now succeeds.
    assert final["C-3"].outcome.value == "valid"
    assert fake_provider["call_counts"]["gamma-test.com"] >= 2  # first pass + retry pass

    # The row that only appeared in the second pass got processed.
    assert final["C-4"].outcome.value == "valid"

    # C-5 is a same-domain, different-case duplicate of C-1: it must resolve to
    # the same canonical domain and be served from cache, not a fresh call.
    assert final["C-5"].canonical_domain == final["C-1"].canonical_domain == "alpha-test.com"
    assert fake_provider["call_counts"]["alpha-test.com"] == 1


def test_rerun_with_no_new_work_makes_no_provider_calls(tmp_path, fake_provider):
    run_id = "test-run-2"
    runner, checkpoint = _build_runner(tmp_path, fake_provider)
    runner.run(run_id, ROWS[:2])
    checkpoint.close()

    runner2, checkpoint2 = _build_runner(tmp_path, fake_provider)
    runner2.run(run_id, ROWS[:2])
    checkpoint2.close()

    assert fake_provider["call_counts"]["alpha-test.com"] == 1
    assert fake_provider["call_counts"]["beta-test.com"] == 1
