import type { components } from "./types.gen";

export type RunSummary = components["schemas"]["RunSummary"];
export type EnrichmentResult = components["schemas"]["EnrichmentResult"];
export type MetricsSnapshot = components["schemas"]["MetricsSnapshot"];
export type HealthStatus = components["schemas"]["HealthStatus"];
export type RunRequest = components["schemas"]["RunRequest"];
export type Outcome = components["schemas"]["Outcome"];
export type ReasonCode = components["schemas"]["ReasonCode"];
export type DomainTrace = components["schemas"]["DomainTrace"];

const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000";

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(`${status}: ${detail}`);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  // Content-Type is only set when there's a body. Setting it unconditionally
  // (even on GETs with no body) turns every request into a CORS "non-simple"
  // request, forcing a preflight OPTIONS round-trip the GETs don't need.
  const headers = init?.body ? { "Content-Type": "application/json", ...init.headers } : init?.headers;
  const res = await fetch(`${BASE_URL}${path}`, { ...init, headers });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = body.detail ?? detail;
    } catch {
      // response wasn't JSON — keep statusText
    }
    throw new ApiError(res.status, typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return res.json() as Promise<T>;
}

export const api = {
  baseUrl: BASE_URL,

  listRuns: () => request<RunSummary[]>("/runs"),

  getRun: (runId: string) => request<RunSummary>(`/runs/${runId}`),

  createRun: (body: RunRequest) =>
    request<RunSummary>("/runs", { method: "POST", body: JSON.stringify(body) }),

  getRunDomains: (runId: string, filters: { outcome?: Outcome; reason?: ReasonCode } = {}) => {
    const params = new URLSearchParams();
    if (filters.outcome) params.set("outcome", filters.outcome);
    if (filters.reason) params.set("reason", filters.reason);
    const qs = params.toString();
    return request<EnrichmentResult[]>(`/runs/${runId}/domains${qs ? `?${qs}` : ""}`);
  },

  getMetrics: (runId: string) => request<MetricsSnapshot>(`/metrics/${runId}`),

  // Deliberately untyped: this is the vendor's raw shape, unvalidated against
  // our own schema — the whole point is seeing exactly what they sent, drift
  // and all, not coercing it into one of our models.
  getDomainRaw: (runId: string, customerId: string) =>
    request<Record<string, unknown>>(`/runs/${runId}/domains/${customerId}/raw`),

  getDomainTrace: (runId: string, customerId: string) =>
    request<DomainTrace>(`/runs/${runId}/domains/${customerId}/trace`),

  getHealth: () => request<HealthStatus>("/health"),

  logsUrl: (runId: string) => `${BASE_URL}/runs/${runId}/logs`,
};
