import type { CSSProperties } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { useRunLogs } from "../api/hooks";
import type { Outcome, ReasonCode } from "../api/client";
import { OutcomeBadge } from "../components/OutcomeBadge";
import { OUTCOME_ORDER, REASON_LABELS } from "../lib/outcome";
import { formatDateTime } from "../lib/format";

export function LogsView() {
  const { runId } = useParams();
  const [params, setParams] = useSearchParams();
  const outcome = (params.get("outcome") as Outcome | null) ?? undefined;
  const reason = (params.get("reason") as ReasonCode | null) ?? undefined;

  const { events, done, reconnecting } = useRunLogs(runId);

  const filtered = events.filter((e) => (!outcome || e.outcome === outcome) && (!reason || e.reason === reason));

  function setFilter(key: "outcome" | "reason", value: string) {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    setParams(next, { replace: true });
  }

  const statusLabel = done ? "stream closed" : reconnecting ? "● reconnecting…" : "● live";
  const statusColor = done
    ? "var(--text-secondary)"
    : reconnecting
      ? "var(--status-serious)"
      : "var(--status-warning)";

  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
        <h1 style={{ fontSize: 20, margin: 0 }}>Logs</h1>
        <span style={{ fontSize: 13, fontWeight: 600, color: statusColor }}>{statusLabel}</span>
      </div>

      <div style={{ display: "flex", gap: 10, marginBottom: 16 }}>
        <select value={outcome ?? ""} onChange={(e) => setFilter("outcome", e.target.value)} style={selectStyle}>
          <option value="">All outcomes</option>
          {OUTCOME_ORDER.map((o) => (
            <option key={o} value={o}>
              {o}
            </option>
          ))}
        </select>
        <select value={reason ?? ""} onChange={(e) => setFilter("reason", e.target.value)} style={selectStyle}>
          <option value="">All reasons</option>
          {Object.entries(REASON_LABELS).map(([code, label]) => (
            <option key={code} value={code}>
              {label}
            </option>
          ))}
        </select>
        <span style={{ fontSize: 12, color: "var(--text-muted)", alignSelf: "center" }}>
          {filtered.length} / {events.length} shown
        </span>
      </div>

      <div
        style={{
          display: "flex",
          flexDirection: "column",
          gap: 6,
          maxHeight: 560,
          overflowY: "auto",
          border: "1px solid var(--border)",
          borderRadius: 8,
          padding: 10,
          background: "var(--surface-1)",
        }}
      >
        {filtered.length === 0 && (
          <p style={{ color: "var(--text-muted)", fontSize: 13, margin: "8px 0" }}>
            {events.length === 0 ? "Waiting for events…" : "No events match this filter."}
          </p>
        )}
        {[...filtered].reverse().map((e) => (
          <div
            key={e.customer_id}
            style={{
              display: "flex",
              alignItems: "center",
              gap: 10,
              fontSize: 13,
              padding: "6px 8px",
              borderBottom: "1px solid var(--gridline)",
            }}
          >
            <span style={{ color: "var(--text-muted)", fontVariantNumeric: "tabular-nums", minWidth: 150 }}>
              {formatDateTime(e.updated_at)}
            </span>
            <code style={{ minWidth: 70 }}>{e.customer_id}</code>
            <span style={{ flex: 1, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
              {e.input_domain}
            </span>
            <OutcomeBadge outcome={e.outcome} />
            <span style={{ color: "var(--text-secondary)", minWidth: 110 }}>{REASON_LABELS[e.reason]}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

const selectStyle: CSSProperties = {
  background: "var(--surface-1)",
  border: "1px solid var(--border)",
  borderRadius: 6,
  padding: "6px 10px",
  fontSize: 13,
  color: "var(--text-primary)",
};
