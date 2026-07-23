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

## Backend (`backend/`) — as actually built

```
backend/
├── requirements.txt            # not pyproject.toml — its own venv (see backend/README.md);
│                                 the ambient env's starlette/httpx versions are mutually
│                                 incompatible for TestClient, unrelated to this project
├── app/
│   ├── main.py                 # FastAPI app factory, router mount, lifespan, CORSMiddleware
│   ├── config.py               # Settings: a plain frozen dataclass, not Pydantic BaseSettings —
│   │                              no env-var loading was needed yet, so BaseSettings would have
│   │                              been unused ceremony; revisit if/when config needs env overrides
│   ├── deps.py                 # NOT in the original plan: AppState (the long-lived breaker/
│   │                              bucket/checkpoint singletons every request shares — this is
│   │                              what makes /health real instead of always-clean) + RunHandle
│   │                              (per-run SSE fan-out) + the one-run-at-a-time lock
│   ├── loader.py               # NOT in the original plan: RunRequest → rows (CSV or ad-hoc
│   │                              domain list) — small enough it didn't need its own module in
│   │                              the original design, but `runs.py` was cleaner with it split out
│   │
│   ├── models/                 # Pydantic — the contracts everything speaks
│   │   ├── company.py          #   CompanyRecord, Address (our internal shape)
│   │   ├── provider.py         #   ProviderResponse (vendor shape, tolerant parsing)
│   │   ├── enrichment.py       #   EnrichmentResult, Outcome enum, ReasonCode enum
│   │   └── api.py              #   RunRequest, RunSummary, MetricsSnapshot, HealthStatus
│   │
│   ├── pipeline/               # THE CORE — ported from candidate/src/, not imported (that
│   │   │                         directory is the frozen take-home submission); one real change:
│   │   │                         Runner takes an on_result callback so logs.py can tail a live run
│   │   ├── canonicalize.py     #   L1: domain → canonical domain | RejectReason
│   │   ├── provider_client.py  #   L2: HTTP, retries, backoff (uses ratelimit/ + breaker)
│   │   ├── validate.py         #   L3: ProviderResponse → EnrichmentResult (+ trust checks)
│   │   └── runner.py           #   orchestrates L1→L2→L3 per domain; the resumable loop
│   │
│   ├── ratelimit/
│   │   ├── token_bucket.py     #   shared budget — in-memory Phase 0/1; Redis-backed fleet
│   │   │                         version is Phase 3 design (candidate/docs/OPERATIONS.md §1),
│   │   │                         not built
│   │   └── breaker.py          #   circuit breaker state machine (same Phase 3 note applies)
│   │
│   ├── storage/
│   │   ├── checkpoint.py       #   per-(run,domain) state, SQLite — extended past the Phase 0
│   │   │                         shape with list_runs()/run_summary()/count_in_progress() for
│   │   │                         the API's read side; Postgres swap is Phase 3 design
│   │   │                         (OPERATIONS.md §7), not built
│   │   ├── cache.py            #   fresh-record cache keyed by canonical domain
│   │   └── raw_archive.py      #   verbatim raw bodies, filesystem — S3 + lifecycle policy is
│   │                              Phase 3 design (OPERATIONS.md §6), not built
│   │
│   └── api/                    # FastAPI routers — thin, no business logic
│       ├── runs.py             #   POST /runs, GET /runs, GET /runs/{id}, GET /runs/{id}/domains
│       ├── metrics.py          #   GET /metrics/{run_id}
│       ├── health.py           #   GET /health (real breaker/bucket/provider-probe state)
│       └── logs.py             #   GET /runs/{id}/logs  (SSE stream)
│
└── tests/
    ├── test_api.py             #   endpoint tests incl. CORS regression, one-run-at-a-time 409
    ├── test_deps.py            #   AppState's try_start lock, tested directly (not through
    │                              HTTP — Starlette's TestClient runs BackgroundTasks to
    │                              completion before a call returns, so it can't observe two
    │                              requests genuinely overlapping)
    └── conftest.py             #   fake provider fixture (same pattern as candidate/src/tests/)
```

**Not built, and not in this tree:** `scheduler/` (staleness selection) and `observability/`
(Prometheus/structured logging) from the original plan are Phase 3 scope —
`candidate/docs/OPERATIONS.md`'s "Scaling to 40M/month" section covers the scheduler design
(§3) and the metrics/alert catalog earlier in that same doc covers observability; neither has
code here. `cli.py` isn't in `backend/` — the Phase 0 CLI entry point is
`candidate/src/cli.py`, since `candidate/` (not `backend/`) is where the take-home spec says
the pipeline code goes; `backend/`'s only entry point is `app/main.py` (the FastAPI app).

**Boundaries that matter**
- `api/` routers are thin: parse request → call a `pipeline`/`storage` function → return a Pydantic
  model. No business logic in routers.
- `pipeline/` is pure orchestration + logic; it depends on `ratelimit/`, `storage/`, `models/` —
  never on `api/`.
- `models/` depends on nothing. Everything depends on it.
- Swapping SQLite→Postgres or filesystem→S3 touches only `storage/`, because nothing else knows the
  backend.

---

## Frontend (`frontend/`) — as actually built

```
frontend/
├── package.json                # needs Node ≥20.19/≥22.12 (Vite 8) — ambient system Node is
│                                  v16, so this uses nvm; see frontend/README.md
├── .env.example                # VITE_API_BASE_URL, defaults to http://127.0.0.1:8000 if unset
├── src/
│   ├── main.tsx
│   ├── App.tsx                 # NOT in the original plan as its own line: router shell
│   │                              (BrowserRouter/Routes), QueryClientProvider, nav + theme
│   │                              toggle — where views actually get mounted
│   ├── api/
│   │   ├── client.ts           # fetch wrapper, base URL, error normalisation — GETs omit
│   │   │                         Content-Type so they stay CORS-"simple" (no preflight)
│   │   ├── types.gen.ts        # GENERATED from the live backend OpenAPI schema — do not
│   │   │                         hand-edit; regenerate via `npx openapi-typescript`
│   │   └── hooks.ts            # useRuns, useRun, useRunDomains, useMetrics, useHealth,
│   │                              useCreateRun, and useRunLogs (SSE — not React Query, a real
│   │                              open connection; distinguishes EventSource auto-reconnect
│   │                              from a genuine end-of-stream via readyState)
│   │
│   ├── views/
│   │   ├── RunsView.tsx        # list + progress + four outcome counts + start-run action
│   │   ├── RunDetailView.tsx   # per-domain table, filter by outcome/reason (as URL params)
│   │   ├── HealthView.tsx      # provider reachable, breaker state, queue depth, budget
│   │   │                         headroom — no provider-latency figure; see Features.md
│   │   ├── LogsView.tsx        # SSE live tail, filters, reason-code deep-link target
│   │   └── MetricsView.tsx     # captured/trusted/flagged/discarded + reject-rate trend with
│   │                              tripwire band + reason-code rows linking to Logs
│   │
│   ├── components/
│   │   ├── OutcomeBadge.tsx    # valid/flagged/rejected/failed pill (single source of colour)
│   │   ├── KpiCard.tsx
│   │   ├── ProgressBar.tsx
│   │   ├── TrendChart.tsx
│   │   └── ThemeToggle.tsx     # NOT in the original plan: manual light/dark override,
│   │                              stamps data-theme on <html>, persisted to localStorage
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
