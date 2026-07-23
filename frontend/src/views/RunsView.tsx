import { Link } from "react-router-dom";
import { useCreateRun, useRuns } from "../api/hooks";
import { OutcomeBadge } from "../components/OutcomeBadge";
import { ProgressBar } from "../components/ProgressBar";
import { formatDateTime, formatRelativeTime } from "../lib/format";
import { ApiError } from "../api/client";
import type { RunSummary } from "../api/client";

function processedCount(run: RunSummary) {
  return run.valid + run.flagged + run.rejected + run.failed;
}

export function RunsView() {
  const { data: runs, isLoading, error } = useRuns();
  const createRun = useCreateRun();

  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 16 }}>
        <h1 style={{ fontSize: 20, margin: 0 }}>Runs</h1>
        <button
          onClick={() => createRun.mutate({})}
          disabled={createRun.isPending}
          style={{
            background: "var(--series-1)",
            color: "#fff",
            border: "none",
            borderRadius: 6,
            padding: "8px 14px",
            fontSize: 14,
            fontWeight: 600,
            opacity: createRun.isPending ? 0.6 : 1,
          }}
        >
          {createRun.isPending ? "Starting…" : "Start new run"}
        </button>
      </div>

      {createRun.isError && (
        <div style={{ color: "var(--status-critical)", fontSize: 13, marginBottom: 12 }}>
          {createRun.error instanceof ApiError ? createRun.error.detail : "Failed to start run"}
        </div>
      )}

      {isLoading && <p style={{ color: "var(--text-secondary)" }}>Loading…</p>}
      {error && <p style={{ color: "var(--status-critical)" }}>Failed to load runs.</p>}

      {runs && runs.length === 0 && (
        <p style={{ color: "var(--text-secondary)" }}>No runs yet — start one above.</p>
      )}

      <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        {runs?.map((run) => {
          const processed = processedCount(run);
          const isLive = !run.finished_at;
          return (
            <Link
              key={run.run_id}
              to={`/runs/${run.run_id}`}
              style={{
                display: "block",
                background: "var(--surface-1)",
                border: "1px solid var(--border)",
                borderRadius: 8,
                padding: "14px 18px",
                textDecoration: "none",
                color: "inherit",
              }}
            >
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", marginBottom: 8 }}>
                <div>
                  <code style={{ fontSize: 13 }}>{run.run_id.slice(0, 12)}</code>
                  <span style={{ marginLeft: 10, fontSize: 12, color: "var(--text-muted)" }}>
                    {formatDateTime(run.started_at)}
                  </span>
                </div>
                <span
                  style={{
                    fontSize: 12,
                    fontWeight: 600,
                    color: isLive ? "var(--status-warning)" : "var(--text-secondary)",
                  }}
                >
                  {isLive ? "● running" : `finished ${formatRelativeTime(run.finished_at)}`}
                </span>
              </div>

              <ProgressBar
                fraction={run.total ? processed / run.total : 0}
                color={isLive ? "var(--status-warning)" : "var(--series-1)"}
                label={`${processed} / ${run.total} processed`}
              />

              <div style={{ display: "flex", gap: 16, marginTop: 10, flexWrap: "wrap" }}>
                <span>
                  <OutcomeBadge outcome="valid" /> <b>{run.valid}</b>
                </span>
                <span>
                  <OutcomeBadge outcome="flagged" /> <b>{run.flagged}</b>
                </span>
                <span>
                  <OutcomeBadge outcome="rejected" /> <b>{run.rejected}</b>
                </span>
                <span>
                  <OutcomeBadge outcome="failed" /> <b>{run.failed}</b>
                </span>
              </div>
            </Link>
          );
        })}
      </div>
    </div>
  );
}
