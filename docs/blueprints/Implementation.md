# Implementation

> **Purpose of this document.** *How* to build it — the exact contracts (Pydantic models,
> enums, DB schema, API endpoints), the per-layer logic, and the order to build in. This is
> the document you keep open while writing code. It assumes you've read
> [Features.md](./Features.md) (what) and [Structure.md](./Structure.md) (where).

## Build order (phases)

Build in this order; each phase is runnable and testable before the next.

- **Phase 0 — Take-home slice.** Single process, SQLite, filesystem raw archive, in-memory
  token bucket. `candidate/src/cli.py` reads `companies.csv`, runs L1→L2→L3, writes
  `enriched.jsonl` + `run_summary.json`. **This is the deliverable.** No FastAPI, no React
  needed to satisfy the take-home. **Built** — see `candidate/src/`.
- **Phase 1 — API over the same core.** Wrap the Phase 0 pipeline in FastAPI; add run/metrics/
  health/logs endpoints reading the same SQLite state. **Built** — see `backend/`. Two things
  the take-home-scale core didn't need that this phase added: `CORSMiddleware` (the browser
  enforces it even though `curl`-based verification can't see the gap — see
  `backend/README.md`'s CORS section) and a one-run-at-a-time lock (`POST /runs` while one is
  active returns `409` — there's no queue yet, just one background task, so this is an honest
  limit rather than a pretend one).
- **Phase 2 — React control room.** Generate types from OpenAPI; build the five views. **Built**
  — see `frontend/`.
- **Phase 3 — Scale-out.** Swap SQLite→Postgres, in-memory bucket→Redis, filesystem→S3, add the
  queue + worker fleet + scheduler. This is the `OPERATIONS.md` story, not week-one code —
  **design only, deliberately not built**; the concrete approach for every piece is written out
  in `candidate/docs/OPERATIONS.md`'s "Scaling to 40M/month" section, matching
  `Checklist.md`'s own framing for this phase.

---

## 1. The three layers, precisely

### L1 — Canonicalize (`pipeline/canonicalize.py`)
Pure function, no I/O. `canonicalize(raw: str) -> CanonResult`.

```
1. strip whitespace
2. lowercase
3. if it contains "://" → parse and take netloc; drop path/query/fragment
4. strip a single leading "www."
5. strip a trailing "."
6. validate shape: must look like a registrable domain (label(s) + TLD, no "@", no spaces)
   → if not: CanonResult(ok=False, reason=BAD_INPUT)
7. return CanonResult(ok=True, domain=<canonical>)
```
Grounded in probing: the provider is case-insensitive, treats `www.x` as a *different* company,
and echoes garbage back as a fabricated record — so canonicalisation must happen **before** the
call, not after.

### L2 — Provider client (`pipeline/provider_client.py`)
`enrich(domain) -> ProviderCall` where `ProviderCall` carries `{raw_body, http_status, error}`.

```
acquire token from shared bucket           # blocks, never errors — backpressure
if breaker.is_open(): return FAILED(circuit_open)
resp = GET /v1/enrich?domain=...
persist raw body to raw_archive BEFORE parsing
match resp.status:
  200 -> return ProviderCall(raw, 200)
  429 -> honour Retry-After; retry up to MAX_RETRIES; else FAILED(rate_limited)
  502 / timeout / conn-reset -> backoff 250ms*2^n + jitter; retry; else FAILED(upstream)
  400 -> FAILED(client_error)   # our bug — non-retryable, log loudly
  other -> FAILED(unexpected_status)
record success/failure with breaker
```

### L3 — Normalize & validate (`pipeline/validate.py`)
`validate(sent_domain, call: ProviderCall) -> EnrichmentResult`.

```
parse raw into ProviderResponse (tolerant: unknown fields captured, not dropped)
  → parse error: EnrichmentResult(FAILED, parse_error)
if unknown/missing fields vs known schema → drift signal (still continue)
if response.domain != sent_domain          → REJECTED(echo_mismatch)
if looks_fabricated(response, sent_domain) → REJECTED(fabricated)
   # fabrication signature: company_name == titlecase(sent_domain-without-tld)
map ProviderResponse → CompanyRecord
if response.confidence < CONFIDENCE_FLOOR   → FLAGGED(low_confidence)
if drift signal raised                      → FLAGGED(schema_drift)
else                                        → VALID
```

The runner (`pipeline/runner.py`) ties them together and is the resumable loop: for each
canonical domain, check checkpoint (skip if already `valid`/`flagged`), check cache, else
L2→L3, then persist state + update `last_enriched_at` on success.

---

## 2. Contracts (Pydantic v2)

These are the seam. Get them right and both the storage layer and the frontend types follow.

```python
# models/enrichment.py
from enum import Enum
from pydantic import BaseModel

class Outcome(str, Enum):
    VALID = "valid"; FLAGGED = "flagged"; REJECTED = "rejected"; FAILED = "failed"

class ReasonCode(str, Enum):
    OK = "ok"
    BAD_INPUT = "bad_input"
    ECHO_MISMATCH = "echo_mismatch"
    FABRICATED = "fabricated"
    LOW_CONFIDENCE = "low_confidence"
    SCHEMA_DRIFT = "schema_drift"
    RATE_LIMITED = "rate_limited"
    UPSTREAM = "upstream"
    TIMEOUT = "timeout"
    CIRCUIT_OPEN = "circuit_open"
    CLIENT_ERROR = "client_error"
    PARSE_ERROR = "parse_error"

class Address(BaseModel):
    street: str | None = None; city: str | None = None
    region: str | None = None; country: str | None = None; postal_code: str | None = None

class CompanyRecord(BaseModel):          # OUR internal shape
    domain: str
    company_name: str | None = None
    industry: str | None = None
    employee_count: int | None = None
    annual_revenue_usd: int | None = None
    founded_year: int | None = None
    address: Address | None = None
    linkedin_url: str | None = None
    confidence: float | None = None
    retrieved_at: str | None = None

class EnrichmentResult(BaseModel):
    customer_id: str
    input_domain: str                    # exactly what the CSV had
    canonical_domain: str | None          # after L1
    outcome: Outcome
    reason: ReasonCode
    attempts: int
    record: CompanyRecord | None = None   # populated when valid/flagged
    raw_ref: str | None = None            # pointer into raw archive
    updated_at: str
```

```python
# models/provider.py — vendor shape, deliberately tolerant
from pydantic import BaseModel, ConfigDict
class ProviderResponse(BaseModel):
    model_config = ConfigDict(extra="allow")   # capture unknown fields → drift detection
    domain: str | None = None
    company_name: str | None = None
    annual_revenue_usd: int | str | None = None  # not just int — see below
    # ... remaining documented fields, all Optional (docs are "optimistic")
    error: str | None = None                    # for {"error": "not_found"} bodies
```

`annual_revenue_usd` being `int | str | None` rather than a strict `int` isn't
speculative tolerance — it's a confirmed live finding (`candidate/docs/INVESTIGATION.md`
Finding 4): two domains deterministically return this field as a currency-formatted
string (`"$34.5M"`). A strict `int` type would fail Pydantic validation for the *entire*
response over one field; the type mismatch is instead treated as its own `schema_drift`
signal in L3, and the field is dropped from the record rather than guess-parsed.

```python
# models/api.py — API responses (become the frontend's generated types)
class RunRequest(BaseModel):                # this file's own addition — the blueprint
    input_path: str | None = None            # didn't originally pin down POST /runs's body
    domains: list[str] | None = None         # shape beyond "optional domain slice / input ref"

class RunSummary(BaseModel):
    run_id: str; started_at: str; finished_at: str | None
    total: int; valid: int; flagged: int; rejected: int; failed: int
    reason_breakdown: dict[str, int]

class MetricsSnapshot(BaseModel):
    run_id: str
    captured: int; trusted: int; flagged: int; discarded: int
    reject_rate: float
    reason_breakdown: dict[str, int]

class HealthStatus(BaseModel):
    provider_reachable: bool; breaker_state: str
    queue_depth: int; workers: int; rate_budget_headroom: float
```

---

## 3. Storage schema (Phase 0 SQLite → Phase 3 Postgres, same shape)

```sql
CREATE TABLE runs (
  run_id TEXT PRIMARY KEY, started_at TEXT, finished_at TEXT,
  input_path TEXT, total INTEGER
);
CREATE TABLE results (
  run_id TEXT, customer_id TEXT, input_domain TEXT, canonical_domain TEXT,
  outcome TEXT, reason TEXT, attempts INTEGER,
  record_json TEXT, raw_ref TEXT, updated_at TEXT,
  PRIMARY KEY (run_id, customer_id)          -- idempotency: re-run upserts, never duplicates
);
CREATE INDEX idx_results_outcome ON results(run_id, outcome, reason);
CREATE TABLE domain_freshness (               -- powers staleness scheduling
  canonical_domain TEXT PRIMARY KEY, last_enriched_at TEXT, last_outcome TEXT
);
```

Idempotency comes from the `(run_id, customer_id)` primary key + upsert: a re-run of a crashed
job re-processes only rows not already `valid`/`flagged`, and writing a row twice overwrites
rather than duplicates.

---

## 4. API endpoints (Phase 1)

| Method | Path | Returns | Notes |
| ------ | ---- | ------- | ----- |
| `POST` | `/runs` | `RunSummary` (`202 Accepted`) | body: `RunRequest` (`input_path` or ad-hoc `domains`); runs in a background task, not a real queue yet — `409` if another run is already active (Phase 1 is one-run-at-a-time by design, not by accident) |
| `GET`  | `/runs` | `list[RunSummary]` | newest first |
| `GET`  | `/runs/{id}` | `RunSummary` | live counts |
| `GET`  | `/runs/{id}/domains?outcome=&reason=` | `list[EnrichmentResult]` | filterable — powers Run detail |
| `GET`  | `/metrics/{id}` | `MetricsSnapshot` | captured/trusted/flagged/discarded |
| `GET`  | `/runs/{id}/logs` | SSE stream | per-domain structured events; replays what's already landed, then tails live |
| `GET`  | `/health` | `HealthStatus` | provider + breaker + queue + budget — all real, shared, process-wide objects (`app/deps.py`), not fresh-per-request ones |

Routers stay thin (see [Structure.md](./Structure.md)); all logic is in `pipeline/`/`storage/`.
`CORSMiddleware` is mounted in `app/main.py` with an explicit origin allowlist
(`Settings.cors_origins`) — without it every one of these endpoints 200s over `curl` but is
silently blocked by an actual browser; see `backend/README.md`'s CORS section.

---

## 5. Config (`config.py`)

Built as a plain frozen `dataclass`, not Pydantic `BaseSettings` as originally planned — nothing
here needed env-var loading yet, so `BaseSettings` would have been unused ceremony. Revisit if
config ever needs runtime overrides (e.g. a real deployment's `PROVIDER_BASE_URL`).

| Setting | Default | Why |
| ------- | ------- | --- |
| `provider_base_url` | `http://127.0.0.1:8080` | where the mock provider listens |
| `provider_rps` | `100` | documented ceiling; the shared bucket's size |
| `confidence_floor` | `0.70` | below → `flagged`, not trusted. **Assumption — tune with data.** |
| `max_retries` | `3` | per-domain retry ceiling for 429/502 |
| `cache_ttl_days` | `30` | staleness horizon; drives re-enrichment. **Assumption — unverified.** |
| `breaker_threshold` | `20` consecutive fails | opens the circuit |
| `breaker_cooldown_seconds` | `30.0` | how long `open` holds before probing `half_open` |
| `batch_size` | `25` | provider batch max (unused — Phase 0/1 only ever call single-lookup) |
| `request_timeout_seconds` | `8.0` | not the originally-guessed `5.0` — raised after measuring `tortoise-freight.com`'s real ~6s latency; 5s would have misclassified real, slow data as a timeout on every attempt (Finding 6) |
| `state_dir` | `backend/var/` | where the backend's own SQLite + raw archive live (not in the original plan — the CLI didn't need a service-level state directory) |
| `default_input_path` | `candidate/input/companies.csv` | what `POST /runs` reads when no `input_path`/`domains` is given |
| `cors_origins` | Vite's dev + preview ports | not in the original plan at all — see §4's CORS note |

Both assumptions above must be called out in `candidate/docs/ENGINEERING_NOTES.md`.

---

## 6. Output artifacts (Phase 0)

- `enriched.jsonl` — one `EnrichmentResult` per line for `valid` + `flagged` (JSONL chosen:
  append-friendly, streamable, survives partial writes, one bad line doesn't corrupt the file).
- `run_summary.json` — a single `RunSummary`.
- `raw/<canonical_domain>.json` — verbatim provider bodies (the audit trail).

Justify the JSONL choice in the take-home write-up; it's a deliberate trade against a single
JSON array (which a crash mid-write corrupts).
