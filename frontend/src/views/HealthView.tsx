import { useHealth } from "../api/hooks";
import { KpiCard } from "../components/KpiCard";
import { ProgressBar } from "../components/ProgressBar";
import { formatPercent } from "../lib/format";

const BREAKER_COLOR: Record<string, string> = {
  closed: "var(--status-good)",
  half_open: "var(--status-warning)",
  open: "var(--status-critical)",
};

export function HealthView() {
  const { data: health, isLoading, error } = useHealth();

  return (
    <div>
      <h1 style={{ fontSize: 20, marginBottom: 16 }}>Health</h1>

      {isLoading && <p style={{ color: "var(--text-secondary)" }}>Loading…</p>}
      {error && <p style={{ color: "var(--status-critical)" }}>Could not reach the API.</p>}

      {health && (
        <>
          <div style={{ display: "flex", gap: 12, flexWrap: "wrap", marginBottom: 20 }}>
            <KpiCard
              label="Provider"
              value={health.provider_reachable ? "Reachable" : "Unreachable"}
              accent={health.provider_reachable ? "var(--status-good)" : "var(--status-critical)"}
            />
            <KpiCard
              label="Circuit breaker"
              value={health.breaker_state}
              accent={BREAKER_COLOR[health.breaker_state] ?? "var(--text-primary)"}
            />
            <KpiCard label="Queue depth" value={health.queue_depth} hint="rows not yet processed in the active run" />
            <KpiCard label="Workers" value={health.workers} />
          </div>

          <div style={{ maxWidth: 360 }}>
            <ProgressBar
              fraction={health.rate_budget_headroom}
              color={health.rate_budget_headroom < 0.2 ? "var(--status-warning)" : "var(--series-1)"}
              label={`Rate budget headroom — ${formatPercent(health.rate_budget_headroom)} of capacity free`}
            />
          </div>
        </>
      )}
    </div>
  );
}
