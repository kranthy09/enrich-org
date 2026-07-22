# Structure

> **Purpose of this document.** *Where* each piece lives and where the boundaries are — the
> directory layout for both backend and frontend, what each module owns, and the rule for
> where new code goes. It does not say how to build (that's [Implementation.md](./Implementation.md))
> or what the features are (that's [Features.md](./Features.md)).

## Guiding rule

**The three layers are three modules, and they never leak into each other.** L1 knows nothing
about HTTP; L2 knows nothing about validation; L3 knows nothing about rate limits. This is what
lets you test each layer in isolation and reason about a failure by its layer.

---

## Repository layout (target)

```
enrich-org/
├── candidate/                  # take-home deliverable (unchanged)
│   ├── docs/                   #   Investigation / Operations / Debug / Engineering Notes
│   ├── input/companies.csv     #   the 60 domains
│   └── provider/               #   mock provider — reached only via HTTP, never read as source
├── docs/blueprints/            # THIS blueprint set
├── backend/                    # FastAPI service + pipeline (Python)
├── frontend/                   # React control room (TypeScript)
└── infra/                      # compose / env / migrations (later phases)
```

---

## Backend (`backend/`)

```
backend/
├── pyproject.toml
├── app/
│   ├── main.py                 # FastAPI app factory, router mount, lifespan
│   ├── config.py               # Settings (Pydantic BaseSettings): rate limit, floors, TTLs, DB URL
│   │
│   ├── models/                 # Pydantic — the contracts everything speaks
│   │   ├── company.py          #   CompanyRecord, Address (our internal shape)
│   │   ├── provider.py         #   ProviderResponse (vendor shape, tolerant parsing)
│   │   ├── enrichment.py       #   EnrichmentResult, Outcome enum, ReasonCode enum
│   │   └── api.py              #   Run, RunSummary, MetricsSnapshot, HealthStatus (API responses)
│   │
│   ├── pipeline/               # THE CORE — three layers, one per file
│   │   ├── canonicalize.py     #   L1: domain → canonical domain | RejectReason
│   │   ├── provider_client.py  #   L2: HTTP, retries, backoff (uses ratelimit/ + breaker)
│   │   ├── validate.py         #   L3: ProviderResponse → EnrichmentResult (+ trust checks)
│   │   └── runner.py           #   orchestrates L1→L2→L3 per domain; the resumable loop
│   │
│   ├── ratelimit/
│   │   ├── token_bucket.py     #   shared budget (in-memory for Phase 0, Redis for fleet)
│   │   └── breaker.py          #   circuit breaker state machine
│   │
│   ├── storage/
│   │   ├── checkpoint.py       #   per-(run,domain) state — SQLite Phase 0, Postgres later
│   │   ├── cache.py            #   fresh-record cache keyed by canonical domain
│   │   └── raw_archive.py      #   verbatim raw bodies (filesystem Phase 0, S3 later)
│   │
│   ├── api/                    # FastAPI routers — thin, no business logic
│   │   ├── runs.py             #   POST /runs, GET /runs, GET /runs/{id}, GET /runs/{id}/domains
│   │   ├── metrics.py          #   GET /metrics/{run_id}
│   │   ├── health.py           #   GET /health, GET /health/provider
│   │   └── logs.py             #   GET /runs/{id}/logs  (SSE stream)
│   │
│   ├── scheduler/
│   │   └── stale_selector.py   #   picks the refresh slice by last_enriched_at
│   │
│   └── observability/
│       ├── metrics.py          #   Prometheus counters/histograms per layer
│       └── logging.py          #   structured per-domain logging
│
├── cli.py                      # `python -m backend.cli run --input ... --output ...`  (Phase 0 entry)
└── tests/
    ├── test_canonicalize.py    #   pure, no network — the highest-value tests
    ├── test_validate.py        #   fabrication/echo/confidence/drift cases
    ├── test_runner_resume.py   #   crash-and-resume idempotency
    └── conftest.py             #   fake provider fixtures
```

**Boundaries that matter**
- `api/` routers are thin: parse request → call a `pipeline`/`storage` function → return a Pydantic
  model. No business logic in routers.
- `pipeline/` is pure orchestration + logic; it depends on `ratelimit/`, `storage/`, `models/` —
  never on `api/`.
- `models/` depends on nothing. Everything depends on it.
- Swapping SQLite→Postgres or filesystem→S3 touches only `storage/`, because nothing else knows the
  backend.

---

## Frontend (`frontend/`)

```
frontend/
├── package.json
├── src/
│   ├── main.tsx
│   ├── api/
│   │   ├── client.ts           # fetch wrapper, base URL, error normalisation
│   │   ├── types.gen.ts        # GENERATED from backend OpenAPI — do not hand-edit
│   │   └── hooks.ts            # React Query hooks: useRuns, useRun, useMetrics, useHealth
│   │
│   ├── views/
│   │   ├── RunsView.tsx        # list + progress + four outcome counts
│   │   ├── RunDetailView.tsx   # per-domain table, filter by outcome/reason
│   │   ├── HealthView.tsx      # breaker, provider p99, queue depth, budget headroom
│   │   ├── LogsView.tsx        # SSE live tail, filters
│   │   └── MetricsView.tsx     # captured/trusted/flagged/discarded + reject-rate trend
│   │
│   ├── components/
│   │   ├── OutcomeBadge.tsx    # valid/flagged/rejected/failed pill (single source of colour)
│   │   ├── KpiCard.tsx
│   │   ├── ProgressBar.tsx
│   │   └── TrendChart.tsx
│   │
│   └── lib/
│       ├── format.ts           # number/date/percent formatting (tabular nums)
│       └── outcome.ts          # outcome → colour/label map, mirrors backend enums
```

**Boundaries that matter**
- `api/types.gen.ts` is generated from the backend OpenAPI schema. The frontend never invents its
  own idea of a `Run` or `Outcome` — a backend contract change surfaces as a TypeScript error.
- `views/` fetch (via `hooks.ts`) and compose; `components/` are presentational and stateless.
- Outcome colours/labels live in exactly one place (`lib/outcome.ts`) so `valid` is the same green
  everywhere.

---

## The contract seam

The backend's Pydantic models in `models/api.py` → OpenAPI schema → `frontend/src/api/types.gen.ts`
is the **single seam** between the two halves. Get the Pydantic models right (see
[Implementation.md](./Implementation.md) §2) and the frontend types follow for free.
