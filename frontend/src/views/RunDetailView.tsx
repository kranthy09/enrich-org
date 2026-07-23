import { Fragment, useState, type CSSProperties } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { useRun, useRunDomains } from "../api/hooks";
import type { Outcome, ReasonCode } from "../api/client";
import { DomainDetailPanel } from "../components/DomainDetailPanel";
import { OutcomeBadge } from "../components/OutcomeBadge";
import { Pagination } from "../components/Pagination";
import { OUTCOME_ORDER, REASON_LABELS } from "../lib/outcome";
import { formatDateTime } from "../lib/format";

const PAGE_SIZE = 15;

export function RunDetailView() {
  const { runId } = useParams();
  const [params, setParams] = useSearchParams();
  const outcome = (params.get("outcome") as Outcome | null) ?? undefined;
  const reason = (params.get("reason") as ReasonCode | null) ?? undefined;
  const page = Math.max(1, Number(params.get("page")) || 1);
  const [expanded, setExpanded] = useState<string | null>(null);

  const { data: run } = useRun(runId);
  const { data: domains, isLoading } = useRunDomains(runId, { outcome, reason });

  const pageCount = domains ? Math.max(1, Math.ceil(domains.length / PAGE_SIZE)) : 1;
  const clampedPage = Math.min(page, pageCount);
  const pageDomains = domains?.slice((clampedPage - 1) * PAGE_SIZE, clampedPage * PAGE_SIZE);

  function setFilter(key: "outcome" | "reason", value: string) {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    next.delete("page"); // a new filter invalidates whatever page you were on
    setParams(next, { replace: true });
  }

  function setPage(next: number) {
    const nextParams = new URLSearchParams(params);
    if (next <= 1) nextParams.delete("page");
    else nextParams.set("page", String(next));
    setParams(nextParams, { replace: true });
  }

  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
        <h1 style={{ fontSize: 20, margin: 0 }}>
          Run <code style={{ fontSize: 16 }}>{runId?.slice(0, 12)}</code>
        </h1>
        {run && (
          <span style={{ fontSize: 13, color: "var(--text-secondary)" }}>
            {run.total} domains · {run.finished_at ? "finished" : "running"}
          </span>
        )}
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
      </div>

      {isLoading && <p style={{ color: "var(--text-secondary)" }}>Loading…</p>}

      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              <th></th>
              <th>Customer</th>
              <th>Input domain</th>
              <th>Canonical domain</th>
              <th>Outcome</th>
              <th>Reason</th>
              <th>Confidence</th>
              <th>Updated</th>
            </tr>
          </thead>
          <tbody>
            {pageDomains?.map((d) => {
              const isOpen = expanded === d.customer_id;
              return (
                <Fragment key={d.customer_id}>
                  <tr onClick={() => setExpanded(isOpen ? null : d.customer_id)} style={{ cursor: "pointer" }}>
                    <td style={{ color: "var(--text-muted)", width: 16 }}>{isOpen ? "▾" : "▸"}</td>
                    <td>{d.customer_id}</td>
                    <td>{d.input_domain || <span style={{ color: "var(--text-muted)" }}>(empty)</span>}</td>
                    <td>{d.canonical_domain ?? "—"}</td>
                    <td>
                      <OutcomeBadge outcome={d.outcome} />
                    </td>
                    <td>{REASON_LABELS[d.reason]}</td>
                    <td style={{ fontVariantNumeric: "tabular-nums" }}>
                      {d.record?.confidence != null ? d.record.confidence.toFixed(2) : "—"}
                    </td>
                    <td style={{ fontVariantNumeric: "tabular-nums" }}>{formatDateTime(d.updated_at)}</td>
                  </tr>
                  {isOpen && (
                    <tr>
                      <td colSpan={8} style={{ background: "var(--page-plane)" }}>
                        <DomainDetailPanel runId={runId!} result={d} />
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
        {domains && domains.length === 0 && !isLoading && (
          <p style={{ color: "var(--text-secondary)", padding: "16px 0" }}>No domains match this filter.</p>
        )}
      </div>

      {domains && domains.length > 0 && (
        <Pagination page={clampedPage} pageCount={pageCount} total={domains.length} pageSize={PAGE_SIZE} onChange={setPage} />
      )}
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
