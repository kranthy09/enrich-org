# Features

> **Purpose of this document.** The capability catalog — *what* the platform does,
> described from the point of view of the people who use it (the operator on the pager,
> the engineer debugging a customer complaint), not how it's coded. If a feature isn't
> here, it isn't in scope. Structure, contracts, and build order live in the other three
> blueprints.

The platform enriches company records from an unreliable third-party provider and, more
importantly, **tells you whether the data it got back can be trusted and proves where it
broke when it can't.** Enrichment is a third of the value; trust and observability are the
rest.

---

## 1. The enrichment pipeline (backend core)

### 1.1 Three-layer trust pipeline
Every domain flows through three separable layers. The split exists because normalising the
provider's response alone fixes neither a domain we looked up *wrong* nor data the provider
*made up*.

- **L1 — Canonicalize (before the call).** Strip scheme (`https://`), path, and a leading
  `www.`; trim whitespace; lowercase. De-duplicate within a run. Rejects structurally
  impossible input before spending a provider call on it.
- **L2 — Call the provider (the black box).** Rate-limited, retried, circuit-broken. The raw
  response is persisted verbatim *before* any transformation.
- **L3 — Normalize & validate (before we trust it).** Map the vendor shape into our internal
  `CompanyRecord`; then apply trust checks: domain-echo match, confidence floor, fabrication
  signature, schema-drift detection.

### 1.2 Outcome classification
Every domain lands in exactly one terminal state, and the reason is always recorded:

| State | Meaning | Written to output? |
| ----- | ------- | ------------------ |
| `valid` | Passed all trust checks | Yes, as trusted |
| `flagged` | Usable but suspect (low confidence, schema drift) | Yes, marked for review |
| `rejected` | Provider answered, but we don't believe it (echo mismatch, fabrication, bad input) | No |
| `failed` | We never got a usable answer (rate-limited out, upstream 5xx, timeout, parse error) | No, retryable next run |

### 1.3 Resilience & correctness
- **Idempotent, resumable runs.** State is checkpointed per `(run, domain)`. A crash mid-run
  loses nothing; a re-run skips what already succeeded and never duplicates or corrupts output.
- **Provider-failure isolation.** A failing domain fails that row, not the run.
- **Deterministic-response caching.** Identical domains return identical records, so fresh
  records are served from cache and never re-fetched within TTL.
- **Run summary.** Every run emits counts (processed / valid / flagged / rejected / failed) with
  reason breakdowns.

### 1.4 Rate limiting & backpressure
- Shared, fleet-wide **token bucket** at the provider's 100 req/s ceiling — not per-worker.
- `429` honours `Retry-After` exactly; `502`/timeout uses exponential backoff with jitter.
- **Circuit breaker** opens on sustained provider failure to stop burning the rate budget.
- **Batch endpoint** (25 domains/call) used to amortise the rate budget where possible.

### 1.5 Staleness-driven scheduling
- Refresh is scheduled by `last_enriched_at`, not "everything, every hour" — the only way the
  40M/month target fits inside a 100 req/s ceiling.

---

## 2. The API (FastAPI)

- **Trigger a run** — `POST /runs` (optionally scoped to a domain slice); enqueues work.
- **Run status & detail** — list runs, per-run progress, per-domain outcomes filterable by state
  and reason code.
- **Metrics** — captured / trusted / flagged / discarded, with trend series and reason breakdown.
- **Health** — provider reachability, circuit-breaker state, queue depth, worker count, rate-budget
  headroom.
- **Logs** — structured, per-domain, streamable (SSE) and filterable by domain / level / reason.
- **Typed contract** — every response is a Pydantic model; the frontend's TypeScript types are
  generated from the OpenAPI schema, so a backend field change is a compile error, not a blank cell.

---

## 3. The control room (React)

The frontend is **read-only over the API** — it never touches the provider or the store directly.
Reruns are triggered *through* the API, never around it.

- **Runs view.** Is the hourly run healthy? Progress bar + the four outcome counts per run.
- **Run detail.** Per-domain table, filterable by outcome and reason (as URL query params, so
  the filter is a shareable link, not just client-side state).
- **Health view.** "Our fault vs. the provider's fault," fast — provider reachability, breaker
  state, queue depth, rate-budget headroom. (Provider latency percentiles are a metrics/alerting
  concern — see `OPERATIONS.md`'s `provider_latency_ms` — not part of the live `/health` contract
  itself, which is a point-in-time snapshot, not a time series.)
- **Logs view.** Live tail via SSE; filter by domain, level, reason code — the debugging surface.
- **Metrics view (the point of the frontend).** *Of everything we captured, what did we trust, flag,
  and throw away — and why.* Reject-rate trend with a tripwire band, because two green-lit jobs can
  still hide "half the customer's data is missing." Each reason-code row links straight through to
  the Logs view pre-filtered to that reason — this is the concrete deep-link, not the per-domain
  table (see Run detail, above).

---

## 4. Observability & data integrity

- **Per-layer metrics** — counters and latency histograms at L1/L2/L3 (see `OPERATIONS.md` for the
  full metric/alert catalog).
- **Raw-response archive.** Every provider body kept verbatim and cheap — the only way to *prove*
  drift after the fact.
- **Drift detection.** Unknown or missing provider fields raise a signal rather than silently
  vanishing.
- **Audit trail.** For any domain, on any run: what we sent, what came back raw, what we decided,
  and why.

---

## Explicitly out of scope (for now)

- Multi-provider fan-out / provider failover — single provider only.
- Writing enriched data back to the provider or to customer systems.
- Auth/RBAC beyond a single-tenant operator surface (edge handles TLS + throttle).
- Anything that makes this a "framework." We build a system another engineer can own on Monday.

See [Structure.md](./Structure.md) for where each of these features lives in code.
