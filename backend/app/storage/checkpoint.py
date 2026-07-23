"""Per-(run, domain) state in SQLite — same schema as
candidate/src/storage/checkpoint.py, extended with the read-side queries the
API needs (list runs, compute a live summary) that the CLI never had to do
since it only ever looked at one run.

Multiple threads touch this connection (the request thread and the
background run thread), so it's opened with check_same_thread=False; SQLite
itself serializes writes, and every write here is a single autocommit
statement, so no additional locking is needed for Phase 1's one-run-at-a-time
model.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from app.models.enrichment import EnrichmentResult

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY,
  started_at TEXT,
  finished_at TEXT,
  input_path TEXT,
  total INTEGER
);
CREATE TABLE IF NOT EXISTS results (
  run_id TEXT,
  customer_id TEXT,
  input_domain TEXT,
  canonical_domain TEXT,
  outcome TEXT,
  reason TEXT,
  attempts INTEGER,
  record_json TEXT,
  raw_ref TEXT,
  updated_at TEXT,
  PRIMARY KEY (run_id, customer_id)
);
CREATE INDEX IF NOT EXISTS idx_results_outcome ON results(run_id, outcome, reason);
CREATE INDEX IF NOT EXISTS idx_results_canonical ON results(canonical_domain);
CREATE TABLE IF NOT EXISTS domain_freshness (
  canonical_domain TEXT PRIMARY KEY,
  last_enriched_at TEXT,
  last_outcome TEXT
);
"""


class CheckpointStore:
    def __init__(self, db_path: Path) -> None:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(db_path, isolation_level=None, check_same_thread=False)
        self._conn.executescript(SCHEMA)

    def close(self) -> None:
        self._conn.close()

    # -- runs -----------------------------------------------------------------

    def start_run(self, run_id: str, started_at: str, input_path: str, total: int) -> None:
        self._conn.execute(
            "INSERT OR IGNORE INTO runs (run_id, started_at, finished_at, input_path, total) "
            "VALUES (?, ?, NULL, ?, ?)",
            (run_id, started_at, input_path, total),
        )

    def finish_run(self, run_id: str, finished_at: str) -> None:
        self._conn.execute(
            "UPDATE runs SET finished_at = ? WHERE run_id = ?", (finished_at, run_id)
        )

    def run_exists(self, run_id: str) -> bool:
        row = self._conn.execute("SELECT 1 FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        return row is not None

    def list_runs(self) -> list[dict]:
        """Every run, newest first, with live counts computed from results."""
        rows = self._conn.execute(
            "SELECT run_id, started_at, finished_at, total FROM runs ORDER BY started_at DESC"
        ).fetchall()
        return [self.run_summary(run_id) for (run_id, _, _, _) in rows]

    def run_summary(self, run_id: str) -> dict | None:
        header = self._conn.execute(
            "SELECT run_id, started_at, finished_at, total FROM runs WHERE run_id = ?",
            (run_id,),
        ).fetchone()
        if header is None:
            return None
        run_id, started_at, finished_at, total = header

        counts = {"valid": 0, "flagged": 0, "rejected": 0, "failed": 0}
        for outcome, n in self._conn.execute(
            "SELECT outcome, COUNT(*) FROM results WHERE run_id = ? GROUP BY outcome", (run_id,)
        ):
            counts[outcome] = n

        reason_breakdown = dict(
            self._conn.execute(
                "SELECT reason, COUNT(*) FROM results WHERE run_id = ? GROUP BY reason", (run_id,)
            ).fetchall()
        )
        processed = sum(counts.values())
        return {
            "run_id": run_id,
            "started_at": started_at,
            "finished_at": finished_at,
            "total": total if total else processed,
            "valid": counts["valid"],
            "flagged": counts["flagged"],
            "rejected": counts["rejected"],
            "failed": counts["failed"],
            "reason_breakdown": reason_breakdown,
        }

    # -- results ----------------------------------------------------------------

    def get_result(self, run_id: str, customer_id: str) -> EnrichmentResult | None:
        row = self._conn.execute(
            "SELECT customer_id, input_domain, canonical_domain, outcome, reason, "
            "attempts, record_json, raw_ref, updated_at FROM results "
            "WHERE run_id = ? AND customer_id = ?",
            (run_id, customer_id),
        ).fetchone()
        return self._row_to_result(row) if row else None

    def upsert_result(self, run_id: str, result: EnrichmentResult) -> None:
        record_json = result.record.model_dump_json() if result.record else None
        self._conn.execute(
            "INSERT INTO results (run_id, customer_id, input_domain, canonical_domain, "
            "outcome, reason, attempts, record_json, raw_ref, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(run_id, customer_id) DO UPDATE SET "
            "input_domain=excluded.input_domain, canonical_domain=excluded.canonical_domain, "
            "outcome=excluded.outcome, reason=excluded.reason, attempts=excluded.attempts, "
            "record_json=excluded.record_json, raw_ref=excluded.raw_ref, "
            "updated_at=excluded.updated_at",
            (
                run_id,
                result.customer_id,
                result.input_domain,
                result.canonical_domain,
                result.outcome.value,
                result.reason.value,
                result.attempts,
                record_json,
                result.raw_ref,
                result.updated_at,
            ),
        )
        if result.canonical_domain:
            self._conn.execute(
                "INSERT INTO domain_freshness (canonical_domain, last_enriched_at, last_outcome) "
                "VALUES (?, ?, ?) "
                "ON CONFLICT(canonical_domain) DO UPDATE SET "
                "last_enriched_at=excluded.last_enriched_at, last_outcome=excluded.last_outcome",
                (result.canonical_domain, result.updated_at, result.outcome.value),
            )

    def get_results(
        self, run_id: str, outcome: str | None = None, reason: str | None = None
    ) -> list[EnrichmentResult]:
        query = (
            "SELECT customer_id, input_domain, canonical_domain, outcome, reason, "
            "attempts, record_json, raw_ref, updated_at FROM results WHERE run_id = ?"
        )
        params: list = [run_id]
        if outcome is not None:
            query += " AND outcome = ?"
            params.append(outcome)
        if reason is not None:
            query += " AND reason = ?"
            params.append(reason)
        query += " ORDER BY customer_id"
        rows = self._conn.execute(query, params).fetchall()
        return [self._row_to_result(row) for row in rows]

    def count_in_progress(self, run_id: str) -> int:
        """Rows expected for this run that haven't landed yet — the closest
        thing Phase 1 has to a real queue depth (see api/health.py)."""
        header = self._conn.execute(
            "SELECT total FROM runs WHERE run_id = ?", (run_id,)
        ).fetchone()
        if header is None:
            return 0
        total = header[0] or 0
        done = self._conn.execute(
            "SELECT COUNT(*) FROM results WHERE run_id = ?", (run_id,)
        ).fetchone()[0]
        return max(total - done, 0)

    def latest_result_for_domain(self, canonical_domain: str) -> EnrichmentResult | None:
        row = self._conn.execute(
            "SELECT customer_id, input_domain, canonical_domain, outcome, reason, "
            "attempts, record_json, raw_ref, updated_at FROM results "
            "WHERE canonical_domain = ? AND outcome IN ('valid', 'flagged') "
            "ORDER BY updated_at DESC LIMIT 1",
            (canonical_domain,),
        ).fetchone()
        return self._row_to_result(row) if row else None

    @staticmethod
    def _row_to_result(row: tuple) -> EnrichmentResult:
        (
            customer_id,
            input_domain,
            canonical_domain,
            outcome,
            reason,
            attempts,
            record_json,
            raw_ref,
            updated_at,
        ) = row
        record = json.loads(record_json) if record_json else None
        return EnrichmentResult(
            customer_id=customer_id,
            input_domain=input_domain,
            canonical_domain=canonical_domain,
            outcome=outcome,
            reason=reason,
            attempts=attempts,
            record=record,
            raw_ref=raw_ref,
            updated_at=updated_at,
        )
