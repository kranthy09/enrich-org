import { useState, type ReactNode } from "react";
import { useDomainRaw, useDomainTrace } from "../api/hooks";
import type { EnrichmentResult } from "../api/client";
import { ApiError } from "../api/client";
import { formatDateTime } from "../lib/format";
import { PipelineTrace } from "./PipelineTrace";

const fieldRowStyle = { display: "flex", gap: 10, padding: "3px 0", fontSize: 13 };
const labelStyle = { color: "var(--text-muted)", minWidth: 140, flexShrink: 0 };

function Field({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div style={fieldRowStyle}>
      <span style={labelStyle}>{label}</span>
      <span>{value ?? <span style={{ color: "var(--text-muted)" }}>—</span>}</span>
    </div>
  );
}

/** Expanded detail for one domain: every `CompanyRecord` field the table
 * doesn't have room for (only `confidence` is ever shown there), plus the
 * verbatim provider body on demand — previously reachable only by reading
 * `raw_ref` off the backend host's disk by hand. */
export function DomainDetailPanel({ runId, result }: { runId: string; result: EnrichmentResult }) {
  const [showRaw, setShowRaw] = useState(false);
  const [showTrace, setShowTrace] = useState(false);
  const raw = useDomainRaw(runId, result.customer_id, showRaw);
  const trace = useDomainTrace(runId, result.customer_id, showTrace);
  const record = result.record;

  return (
    <div style={{ padding: "12px 4px" }}>
    <div style={{ display: "flex", gap: 24, flexWrap: "wrap" }}>
      <div style={{ minWidth: 280, flex: "1 1 320px" }}>
        <div style={{ fontSize: 12, fontWeight: 600, color: "var(--text-secondary)", marginBottom: 6 }}>
          Company record
        </div>
        {record ? (
          <div>
            <Field label="Company name" value={record.company_name} />
            <Field label="Industry" value={record.industry} />
            <Field label="Employee count" value={record.employee_count} />
            <Field
              label="Annual revenue"
              value={record.annual_revenue_usd != null ? `$${record.annual_revenue_usd.toLocaleString()}` : null}
            />
            <Field label="Founded" value={record.founded_year} />
            <Field
              label="Address"
              value={
                record.address
                  ? [record.address.street, record.address.city, record.address.region, record.address.postal_code, record.address.country]
                      .filter(Boolean)
                      .join(", ")
                  : null
              }
            />
            <Field
              label="LinkedIn"
              value={
                record.linkedin_url ? (
                  <a href={record.linkedin_url} target="_blank" rel="noreferrer">
                    {record.linkedin_url}
                  </a>
                ) : null
              }
            />
            <Field label="Confidence" value={record.confidence?.toFixed(2)} />
            <Field label="Retrieved at" value={formatDateTime(record.retrieved_at)} />
          </div>
        ) : (
          <p style={{ fontSize: 13, color: "var(--text-muted)" }}>
            No record — outcome <code>{result.outcome}</code>, reason <code>{result.reason}</code>. This
            domain never produced data we kept.
          </p>
        )}
      </div>

      <div style={{ minWidth: 280, flex: "1 1 320px" }}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 6 }}>
          <span style={{ fontSize: 12, fontWeight: 600, color: "var(--text-secondary)" }}>
            Raw provider response
          </span>
          <button
            onClick={() => setShowRaw((v) => !v)}
            style={{
              background: "transparent",
              border: "1px solid var(--border)",
              borderRadius: 6,
              padding: "3px 8px",
              fontSize: 12,
              color: "var(--text-secondary)",
            }}
          >
            {showRaw ? "Hide" : "Show"}
          </button>
        </div>

        {showRaw && (
          <>
            {raw.isLoading && <p style={{ fontSize: 13, color: "var(--text-muted)" }}>Loading…</p>}
            {raw.isError && (
              <p style={{ fontSize: 13, color: "var(--status-serious)" }}>
                {raw.error instanceof ApiError ? raw.error.detail : "Failed to load raw response"}
              </p>
            )}
            {raw.data && (
              <pre
                style={{
                  fontSize: 12,
                  background: "var(--page-plane)",
                  border: "1px solid var(--border)",
                  borderRadius: 6,
                  padding: 10,
                  maxHeight: 280,
                  overflow: "auto",
                  margin: 0,
                }}
              >
                {JSON.stringify(raw.data, null, 2)}
              </pre>
            )}
          </>
        )}
      </div>
    </div>

    <div style={{ marginTop: 20, paddingTop: 16, borderTop: "1px solid var(--gridline)" }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 10 }}>
        <span style={{ fontSize: 12, fontWeight: 600, color: "var(--text-secondary)" }}>
          How this result was determined
        </span>
        <button
          onClick={() => setShowTrace((v) => !v)}
          style={{
            background: "transparent",
            border: "1px solid var(--border)",
            borderRadius: 6,
            padding: "3px 8px",
            fontSize: 12,
            color: "var(--text-secondary)",
          }}
        >
          {showTrace ? "Hide" : "Show"}
        </button>
      </div>

      {showTrace && (
        <>
          {trace.isLoading && <p style={{ fontSize: 13, color: "var(--text-muted)" }}>Loading…</p>}
          {trace.isError && (
            <p style={{ fontSize: 13, color: "var(--status-serious)" }}>
              {trace.error instanceof ApiError ? trace.error.detail : "Failed to load trace"}
            </p>
          )}
          {trace.data && <PipelineTrace trace={trace.data} />}
        </>
      )}
    </div>
    </div>
  );
}
