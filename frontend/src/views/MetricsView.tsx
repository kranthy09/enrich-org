import { useMemo } from "react";
import { Link, useParams } from "react-router-dom";
import { useMetrics, useRuns } from "../api/hooks";
import { KpiCard } from "../components/KpiCard";
import { TrendChart, type TrendPoint } from "../components/TrendChart";
import { REASON_LABELS } from "../lib/outcome";
import { formatDateTime, formatPercent } from "../lib/format";
import type { ReasonCode } from "../api/client";

function median(values: number[]): number {
  if (values.length === 0) return 0;
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

export function MetricsView() {
  const { runId } = useParams();
  const { data: metrics } = useMetrics(runId);
  const { data: runs } = useRuns();

  const trend: TrendPoint[] = useMemo(() => {
    if (!runs) return [];
    return [...runs]
      .filter((r) => r.total > 0)
      .sort((a, b) => a.started_at.localeCompare(b.started_at))
      .map((r) => ({
        x: formatDateTime(r.started_at),
        y: (r.rejected + r.failed) / r.total,
      }));
  }, [runs]);

  // Tripwire: 2x the trailing median reject rate, per OPERATIONS.md's alert
  // framing — falls back to a flat 30% until there's enough run history to
  // compute a meaningful median (single-run-at-a-time means "history" here
  // is "previous runs of this same 60-domain file", not 7 trailing days).
  const tripwire = useMemo(() => {
    const rates = trend.map((p) => p.y);
    return rates.length >= 3 ? median(rates) * 2 : 0.3;
  }, [trend]);

  const reasonRows = useMemo(() => {
    if (!metrics) return [];
    return Object.entries(metrics.reason_breakdown)
      .filter(([code]) => code !== "ok")
      .sort(([, a], [, b]) => b - a) as [ReasonCode, number][];
  }, [metrics]);

  return (
    <div>
      <h1 style={{ fontSize: 20, marginBottom: 16 }}>Metrics</h1>

      {metrics && (
        <>
          <div style={{ display: "flex", gap: 12, flexWrap: "wrap", marginBottom: 24 }}>
            <KpiCard label="Captured" value={metrics.captured} />
            <KpiCard label="Trusted" value={metrics.trusted} accent="var(--status-good)" />
            <KpiCard label="Flagged" value={metrics.flagged} accent="var(--status-warning)" />
            <KpiCard label="Discarded" value={metrics.discarded} accent="var(--status-critical)" />
            <KpiCard label="Reject rate" value={formatPercent(metrics.reject_rate)} />
          </div>

          <div
            style={{
              background: "var(--surface-1)",
              border: "1px solid var(--border)",
              borderRadius: 8,
              padding: 16,
              marginBottom: 24,
            }}
          >
            <TrendChart title="Reject rate across runs" data={trend} tripwireThreshold={tripwire} />
          </div>

          <h2 style={{ fontSize: 15, marginBottom: 8 }}>Reason codes</h2>
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Reason</th>
                  <th>Count</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {reasonRows.map(([code, count]) => (
                  <tr key={code}>
                    <td>{REASON_LABELS[code]}</td>
                    <td style={{ fontVariantNumeric: "tabular-nums" }}>{count}</td>
                    <td>
                      <Link to={`/runs/${runId}/logs?reason=${code}`} style={{ fontSize: 13 }}>
                        View in Logs →
                      </Link>
                    </td>
                  </tr>
                ))}
                {reasonRows.length === 0 && (
                  <tr>
                    <td colSpan={3} style={{ color: "var(--text-muted)" }}>
                      No non-OK reason codes yet.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}
