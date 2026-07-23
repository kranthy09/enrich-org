import type { ReactNode } from "react";

/** Stat-tile contract (dataviz skill): label (sentence case, no trailing
 * colon), value (semibold, proportional figures), optional hint. Exactly the
 * pieces a KPI row needs — no delta/sparkline here, TrendChart owns that. */
export function KpiCard({
  label,
  value,
  hint,
  accent,
}: {
  label: string;
  value: ReactNode;
  hint?: string;
  accent?: string;
}) {
  return (
    <div
      style={{
        background: "var(--surface-1)",
        border: "1px solid var(--border)",
        borderRadius: 8,
        padding: "14px 18px",
        minWidth: 130,
        flex: "1 1 130px",
      }}
    >
      <div
        style={{
          fontSize: 12,
          color: "var(--text-muted)",
          textTransform: "uppercase",
          letterSpacing: "0.04em",
        }}
      >
        {label}
      </div>
      <div
        style={{
          fontSize: 28,
          fontWeight: 600,
          marginTop: 4,
          color: accent ?? "var(--text-primary)",
        }}
      >
        {value}
      </div>
      {hint && <div style={{ fontSize: 12, color: "var(--text-secondary)", marginTop: 4 }}>{hint}</div>}
    </div>
  );
}
