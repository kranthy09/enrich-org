# Checklist

> **Purpose of this document.** *Whether it's done.* Phase gates and acceptance criteria you
> tick off before calling something finished. Each phase gate must pass before the next phase
> starts. Ordered to match the build sequence in [Implementation.md](./Implementation.md).

## Phase 0 — Take-home slice (the actual deliverable)

**Gate: this is what gets submitted. Everything below must be true before writing the four `candidate/docs/`.**

### Pipeline
- [ ] Reads `candidate/input/companies.csv` including the deliberately messy rows (empty, whitespace-padded, `www.`, full URL, email, duplicate, uppercase).
- [ ] L1 canonicalize is a pure function with unit tests for every messy row.
- [ ] L2 persists the raw body **before** parsing.
- [ ] L2 honours `Retry-After` on 429 and backs off with jitter on 502/timeout.
- [ ] L3 rejects `echo_mismatch` and `fabricated`; flags `low_confidence` and `schema_drift`.
- [ ] Every domain lands in exactly one of `valid` / `flagged` / `rejected` / `failed` with a reason code.

### Resilience
- [ ] Kill the process mid-run, re-run the same command → no duplicate output rows, no corruption.
- [ ] Re-run skips domains already `valid`/`flagged`; only retries `failed`.
- [ ] A single failing domain does not abort the run.
- [ ] Finishes 60 domains in sensible wall-clock time (well under the rate ceiling).

### Outputs
- [ ] `enriched.jsonl` — valid + flagged rows.
- [ ] `run_summary.json` — counts + reason breakdown.
- [ ] `raw/` — verbatim provider bodies present for every call made.

### Provider hygiene
- [ ] `provider/server.py` never read as source — all findings came from HTTP behaviour.
- [ ] Scratch probing script kept and included (the take-home asks for it).

### The four written docs (`candidate/docs/`)
- [ ] `INVESTIGATION.md` — ≥5 findings, each with **how found** (method, not just conclusion), why-at-40M, what-the-pipeline-does, how-to-detect-change.
- [ ] `OPERATIONS.md` — specific metrics/percentiles, alerts with thresholds + 2am action, what-breaks-first/second, per-finding coverage.
- [ ] `DEBUG.md` — the 93%-but-half-missing scenario; first check + why, ranked hypotheses + cheapest kill each, pipeline-vs-customer-vs-provider discrimination.
- [ ] `ENGINEERING_NOTES.md` — trade-offs, unverified assumptions (incl. `CONFIDENCE_FLOOR`, `CACHE_TTL_DAYS`), least-confident, what-I-changed-my-mind-about, where-I-overruled-AI.

### Known findings that must be reflected (from probing so far)
- [ ] Case-insensitive matching → handled in L1 (non-issue, not a check).
- [ ] `www.` resolves to a *different* fabricated company → stripped in L1.
- [ ] Deterministic repeat responses → justifies caching/dedup.
- [ ] Provider **never 404s** for garbage; fabricates a `200` instead → caught in L3, not assumed from docs.

---

## Phase 1 — API

- [ ] All endpoints in [Implementation.md](./Implementation.md) §4 return their Pydantic models.
- [ ] OpenAPI schema generated and served at `/docs`.
- [ ] Routers contain no business logic (logic lives in `pipeline/`/`storage/`).
- [ ] `GET /runs/{id}/domains` filters by `outcome` and `reason`.
- [ ] `/health` reflects real breaker state and queue depth, not hard-coded `ok`.
- [ ] SSE log stream tails a live run.

---

## Phase 2 — React control room

- [ ] `types.gen.ts` generated from backend OpenAPI; not hand-edited.
- [ ] Runs / Run detail / Health / Logs / Metrics views all render live API data.
- [ ] Outcome colours come from one place; `valid` is the same green everywhere.
- [ ] Metrics view shows captured / trusted / flagged / discarded + reject-rate trend with tripwire band.
- [ ] A reason-code row links through to the Logs view filtered to that reason.
- [ ] Renders correctly in light and dark themes; no horizontal body scroll.

---

## Phase 3 — Scale-out (design-complete, not necessarily built)

- [ ] Rate budget is a **single shared** bucket (Redis), not per-worker.
- [ ] Queue is at-least-once; per-domain writes are idempotent (dupes tolerated, corruption impossible).
- [ ] Scheduler selects by `last_enriched_at` — never "all 40M every hour."
- [ ] Cache short-circuits fresh domains before any provider call.
- [ ] Circuit breaker proven to stop burning rate budget under sustained provider failure.
- [ ] Raw archive retained long enough to prove drift after the fact.

---

## Cross-cutting definition of done

- [ ] Another engineer could own this on Monday — README explains run + re-run + read-the-summary.
- [ ] No secrets committed; `.gitignore` covers build artifacts and probe output with creds.
- [ ] Tests pass; the highest-value ones (L1 canonicalize, L3 trust checks, resume idempotency) exist.
- [ ] Every "assumption" is written down in `ENGINEERING_NOTES.md`, not left implicit in code.
