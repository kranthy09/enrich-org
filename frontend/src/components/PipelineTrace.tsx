import type { ReactNode } from "react";
import type { DomainTrace, Outcome } from "../api/client";
import { OutcomeBadge } from "./OutcomeBadge";

type StepStatus = "good" | "warning" | "serious" | "critical" | "muted";

// Mirrors lib/outcome.ts's OUTCOME_META mapping — same status roles, just
// keyed for step-marker lookup here rather than badge rendering.
const OUTCOME_STATUS: Record<Outcome, StepStatus> = {
  valid: "good",
  flagged: "warning",
  rejected: "serious",
  failed: "critical",
};

const STATUS_COLOR: Record<StepStatus, string> = {
  good: "var(--status-good)",
  warning: "var(--status-warning)",
  serious: "var(--status-serious)",
  critical: "var(--status-critical)",
  muted: "var(--text-muted)",
};

const STATUS_ICON: Record<StepStatus, string> = {
  good: "✓",
  warning: "▲",
  serious: "■",
  critical: "✕",
  muted: "–",
};

function Marker({ status }: { status: StepStatus }) {
  return (
    <div
      style={{
        width: 22,
        height: 22,
        borderRadius: "50%",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        fontSize: 11,
        fontWeight: 700,
        flexShrink: 0,
        color: status === "muted" ? "var(--text-muted)" : "#fff",
        background: status === "muted" ? "var(--gridline)" : STATUS_COLOR[status],
      }}
      aria-hidden="true"
    >
      {STATUS_ICON[status]}
    </div>
  );
}

function Step({
  title,
  status,
  last = false,
  children,
}: {
  title: string;
  status: StepStatus;
  last?: boolean;
  children: ReactNode;
}) {
  return (
    <div style={{ display: "flex", gap: 12 }}>
      <div style={{ display: "flex", flexDirection: "column", alignItems: "center" }}>
        <Marker status={status} />
        {!last && <div style={{ flex: 1, width: 2, background: "var(--gridline)", minHeight: 12 }} />}
      </div>
      <div style={{ paddingBottom: last ? 0 : 18, flex: 1, minWidth: 0 }}>
        <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 4 }}>{title}</div>
        <div style={{ fontSize: 12.5, color: "var(--text-secondary)", lineHeight: 1.6 }}>{children}</div>
      </div>
    </div>
  );
}

function Check({ ok, label }: { ok: boolean; label: ReactNode }) {
  return (
    <div style={{ display: "flex", gap: 6, alignItems: "flex-start" }}>
      <span style={{ color: ok ? "var(--status-good)" : "var(--status-serious)", flexShrink: 0 }}>
        {ok ? "✓" : "✕"}
      </span>
      <span>{label}</span>
    </div>
  );
}

const L3_WARNING_REASONS = new Set(["low_confidence", "schema_drift"]);

/** Walks a domain's result back through L1 -> L2 -> L3 -> outcome, showing
 * what each layer actually decided. Nothing here is a stored trace — L1 and
 * L3 are pure functions re-run live by the backend against the archived raw
 * body, and L2's status is read off that same body's shape. See
 * `backend/app/api/runs.py::get_domain_trace` for why that's both accurate
 * and required no new storage. */
export function PipelineTrace({ trace }: { trace: DomainTrace }) {
  const l3Status: StepStatus = !trace.l3.reached
    ? "muted"
    : trace.reason === "ok"
      ? "good"
      : L3_WARNING_REASONS.has(trace.reason)
        ? "warning"
        : "serious";

  const l2Status: StepStatus = !trace.l2.reached
    ? "muted"
    : trace.l3.reached
      ? "good"
      : trace.outcome === "rejected"
        ? "serious"
        : "critical";

  return (
    <div>
      <Step title="L1 — Canonicalize" status={trace.l1.ok ? "good" : "serious"}>
        <code>{trace.l1.input_domain || "(empty)"}</code>
        {trace.l1.ok ? (
          <>
            {" "}
            → <code>{trace.l1.canonical_domain}</code>
          </>
        ) : (
          <> — rejected: not a valid domain shape (reason: {trace.l1.reason})</>
        )}
      </Step>

      <Step title="L2 — Call provider" status={l2Status}>
        {!trace.l2.reached ? (
          <span>L1 rejected this domain before any provider call was made.</span>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 3 }}>
            <div>
              {trace.l2.served_from_cache
                ? "Served from cache — no provider call made this time."
                : `Called the provider (${trace.l2.attempts} attempt${trace.l2.attempts === 1 ? "" : "s"}).`}
            </div>
            <div>
              Status: <b>{trace.l2.http_status ?? "unknown"}</b>{" "}
              <span style={{ color: "var(--text-muted)" }}>({trace.l2.status_source})</span>
            </div>
          </div>
        )}
      </Step>

      <Step title="L3 — Validate" status={l3Status}>
        {!trace.l3.reached ? (
          <span>{trace.l3.decision}</span>
        ) : trace.l3.parse_ok === false ? (
          <span>Body failed to parse: {trace.l3.parse_error}</span>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
            {trace.l3.echo && (
              <Check
                ok={trace.l3.echo.matched}
                label={
                  <>
                    echo check — sent <code>{trace.l3.echo.sent_domain}</code>, got back{" "}
                    <code>{trace.l3.echo.response_domain ?? "—"}</code>
                  </>
                }
              />
            )}
            {trace.l3.fabrication && (
              <Check
                ok={!trace.l3.fabrication.matched_signature}
                label={
                  <>
                    fabrication check — company_name{" "}
                    <code>{trace.l3.fabrication.actual_company_name ?? "—"}</code> vs. template{" "}
                    <code>{trace.l3.fabrication.expected_if_fabricated}</code>
                  </>
                }
              />
            )}
            {trace.l3.confidence && (
              <Check
                ok={trace.l3.confidence.passed}
                label={
                  <>
                    confidence <b>{trace.l3.confidence.value?.toFixed(2) ?? "—"}</b> vs. floor{" "}
                    <b>{trace.l3.confidence.floor.toFixed(2)}</b>
                  </>
                }
              />
            )}
            {trace.l3.drift && (
              <Check
                ok={!trace.l3.drift.drifted}
                label={
                  trace.l3.drift.drifted ? (
                    <>
                      schema drift —{" "}
                      {trace.l3.drift.extra_fields.length > 0 && (
                        <>extra: {trace.l3.drift.extra_fields.map((f) => <code key={f}>{f}</code>)} </>
                      )}
                      {trace.l3.drift.missing_fields.length > 0 && (
                        <>missing: {trace.l3.drift.missing_fields.map((f) => <code key={f}>{f}</code>)} </>
                      )}
                      {trace.l3.drift.revenue_type_drift && <>revenue field had the wrong type</>}
                    </>
                  ) : (
                    "no schema drift"
                  )
                }
              />
            )}
            <div style={{ marginTop: 2, color: "var(--text-muted)" }}>{trace.l3.decision}</div>
          </div>
        )}
      </Step>

      <Step title="Result" status={OUTCOME_STATUS[trace.outcome]} last>
        <OutcomeBadge outcome={trace.outcome} /> <span style={{ marginLeft: 6 }}>{trace.reason}</span>
      </Step>
    </div>
  );
}
