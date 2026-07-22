"""Phase 0 entry point.

    python cli.py --input ../input/companies.csv --output-dir ../output

Safe to re-run: the run_id is a stable hash of the input file's path, so a
second invocation against the same file resumes the same SQLite-backed run —
rows already valid/flagged are skipped, only failed/unattempted rows are
retried, and enriched.jsonl / run_summary.json are regenerated fresh from the
checkpoint DB (the actual source of truth) at the end of the invocation, so a
kill mid-run followed by a re-run can never leave those two files duplicated
or half-written.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from config import SETTINGS
from models.enrichment import Outcome
from pipeline.provider_client import ProviderClient
from pipeline.runner import Runner
from ratelimit.breaker import CircuitBreaker
from ratelimit.token_bucket import TokenBucket
from storage.cache import FreshnessCache
from storage.checkpoint import CheckpointStore
from storage.raw_archive import RawArchive


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _stable_run_id(input_path: Path) -> str:
    return hashlib.sha1(str(input_path.resolve()).encode()).hexdigest()[:16]


def _write_atomic(path: Path, content: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content)
    os.replace(tmp, path)


def _write_enriched_jsonl(path: Path, results) -> None:
    lines = [
        r.model_dump_json()
        for r in results
        if r.outcome in (Outcome.VALID, Outcome.FLAGGED)
    ]
    body = "\n".join(lines)
    _write_atomic(path, body + ("\n" if body else ""))


def _write_run_summary(path: Path, run_id: str, started_at: str, finished_at: str, results) -> None:
    counts = Counter(r.outcome.value for r in results)
    reason_breakdown = Counter(r.reason.value for r in results)
    summary = {
        "run_id": run_id,
        "started_at": started_at,
        "finished_at": finished_at,
        "total": len(results),
        "valid": counts.get("valid", 0),
        "flagged": counts.get("flagged", 0),
        "rejected": counts.get("rejected", 0),
        "failed": counts.get("failed", 0),
        "reason_breakdown": dict(reason_breakdown),
    }
    _write_atomic(path, json.dumps(summary, indent=2) + "\n")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Enrich company domains from companies.csv")
    parser.add_argument("--input", default="../input/companies.csv")
    parser.add_argument("--output-dir", default="../output")
    args = parser.parse_args(argv)

    input_path = Path(args.input)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    with input_path.open(newline="") as f:
        rows = list(csv.DictReader(f))

    run_id = _stable_run_id(input_path)

    checkpoint = CheckpointStore(output_dir / "state.db")
    cache = FreshnessCache(checkpoint, SETTINGS.cache_ttl_days)
    archive = RawArchive(output_dir / "raw")
    bucket = TokenBucket(SETTINGS.provider_rps)
    breaker = CircuitBreaker(SETTINGS.breaker_threshold, SETTINGS.breaker_cooldown_seconds)
    client = ProviderClient(SETTINGS, bucket, breaker, archive)
    runner = Runner(SETTINGS, checkpoint, cache, client)

    started_at = _now_iso()
    checkpoint.start_run(run_id, started_at, str(input_path), len(rows))

    runner.run(run_id, rows)

    finished_at = _now_iso()
    checkpoint.finish_run(run_id, finished_at)

    results = checkpoint.get_results(run_id)
    _write_enriched_jsonl(output_dir / "enriched.jsonl", results)
    _write_run_summary(output_dir / "run_summary.json", run_id, started_at, finished_at, results)
    checkpoint.close()

    print(f"run {run_id}: {len(results)} domains processed -> {output_dir}/")


if __name__ == "__main__":
    main()
