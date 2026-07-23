import type { Outcome, ReasonCode } from "../api/client";

/**
 * The single source of outcome -> color/label/icon. Every view imports from
 * here — nothing else in the app is allowed to hard-code an outcome color,
 * so "valid" is the same green everywhere (Checklist.md Phase 2 gate).
 *
 * Colors are the dataviz skill's fixed status palette (good/warning/serious/
 * critical) — never themed, never reused for anything else. Status color is
 * never the only signal: every consumer must pair it with the icon + label,
 * not color alone (see components below).
 */
export const OUTCOME_META: Record<Outcome, { label: string; color: string; icon: string }> = {
  valid: { label: "Valid", color: "#0ca30c", icon: "●" },
  flagged: { label: "Flagged", color: "#fab219", icon: "▲" },
  rejected: { label: "Rejected", color: "#ec835a", icon: "■" },
  failed: { label: "Failed", color: "#d03b3b", icon: "✕" },
};

export const OUTCOME_ORDER: Outcome[] = ["valid", "flagged", "rejected", "failed"];

export const REASON_LABELS: Record<ReasonCode, string> = {
  ok: "OK",
  bad_input: "Bad input",
  echo_mismatch: "Echo mismatch",
  fabricated: "Fabricated",
  low_confidence: "Low confidence",
  schema_drift: "Schema drift",
  rate_limited: "Rate limited",
  upstream: "Upstream error",
  timeout: "Timeout",
  circuit_open: "Circuit open",
  client_error: "Client error",
  parse_error: "Parse error",
  not_found: "Not found",
  unexpected_status: "Unexpected status",
};
