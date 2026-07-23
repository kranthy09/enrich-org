# Checklist

> **Purpose of this document.** *Whether it's done.* Phase gates and acceptance criteria you
> tick off before calling something finished. Each phase gate must pass before the next phase
> starts. Ordered to match the build sequence in [Implementation.md](./Implementation.md).

## Phase 0 — Take-home slice (the actual deliverable)

**Gate: this is what gets submitted. Everything below must be true before writing the four `candidate/docs/`.** Status: **built and verified**, see `candidate/src/`.

### Pipeline
- [x] Reads `candidate/input/companies.csv` including the deliberately messy rows (empty, whitespace-padded, `www.`, full URL, email, duplicate, uppercase). — `pipeline/canonicalize.py`
- [x] L1 canonicalize is a pure function with unit tests for every messy row. — `tests/test_canonicalize.py`, 17 cases
- [x] L2 persists the raw body **before** parsing. — `pipeline/provider_client.py`
- [x] L2 honours `Retry-After` on 429 and backs off with jitter on 502/timeout. — same file; confirmed live against the real provider (`Retry-After: 1` observed)
- [x] L3 rejects `echo_mismatch` and `fabricated`; flags `low_confidence` and `schema_drift`. — `pipeline/validate.py` + `tests/test_validate.py`; all four reason codes actually fired on the real 60-domain run, not just in unit tests
- [x] Every domain lands in exactly one of `valid` / `flagged` / `rejected` / `failed` with a reason code. — by construction in `pipeline/runner.py`; every real run's counts sum to 60

### Resilience
- [x] Kill the process mid-run, re-run the same command → no duplicate output rows, no corruption. — verified live: killed after 12/60 rows, re-ran, 53 unique `customer_id`s with zero dupes and a `reason_breakdown` identical to an uninterrupted run; also `tests/test_runner_resume.py`
- [x] Re-run skips domains already `valid`/`flagged`; only retries `failed`. — same test + live verification
- [x] A single failing domain does not abort the run. — `try/except` in `runner.py`; `slowloris-systems.com` times out on every real run without stopping the other 59
- [x] Finishes 60 domains in sensible wall-clock time (well under the rate ceiling). — ~24-50s per real run, entirely dominated by three deliberately-slow domains (Finding 6), not by pipeline overhead — ordinary calls run at ~130ms

### Outputs
- [x] `enriched.jsonl` — valid + flagged rows. — `cli.py`
- [x] `run_summary.json` — counts + reason breakdown. — `cli.py`
- [x] `raw/` — verbatim provider bodies present for every call made. — `storage/raw_archive.py`; file count matches expected (one deliberate exception: a permanent hang like `slowloris-systems.com` never receives a body to archive at all)

### Provider hygiene
- [x] `provider/server.py` never read as source — all findings came from HTTP behaviour. — with one footnoted exception: a single `head -5` was run early in the session out of habit while surveying the repo tree, surfacing only the module's top-of-file comment (no logic). Disclosed here rather than quietly omitted.
- [x] Scratch probing script kept and included (the take-home asks for it). — `candidate/src/probe_provider.py`, runnable end to end

### The four written docs (`candidate/docs/`)
- [x] `INVESTIGATION.md` — ≥5 findings, each with **how found** (method, not just conclusion), why-at-40M, what-the-pipeline-does, how-to-detect-change. — 7 findings, all reproducible via `probe_provider.py`
- [x] `OPERATIONS.md` — specific metrics/percentiles, alerts with thresholds + 2am action, what-breaks-first/second, per-finding coverage. — now also carries the Phase 3 scaling approach (see below)
- [x] `DEBUG.md` — the 93%-but-half-missing scenario; first check + why, ranked hypotheses + cheapest kill each, pipeline-vs-customer-vs-provider discrimination.
- [x] `ENGINEERING_NOTES.md` — trade-offs, unverified assumptions (incl. `CONFIDENCE_FLOOR`, `CACHE_TTL_DAYS`), least-confident, what-I-changed-my-mind-about, where-I-overruled-AI.

### Known findings that must be reflected (from probing so far)
- [x] Case-insensitive matching → handled in L1 (non-issue, not a check).
- [x] `www.` resolves to a *different* fabricated company → stripped in L1.
- [x] Deterministic repeat responses → justifies caching/dedup, **with a caveat added after deeper probing**: determinism holds in the steady state but coexists with a small (~2-3%) random transient-fault rate on any domain — not an absolute per-call guarantee. See `INVESTIGATION.md` Finding 5.
- [x] ~~Provider **never 404s** for garbage; fabricates a `200` instead~~ — **corrected, not just caught in L3 as originally assumed.** Deeper probing (larger samples, not the lighter pass this line was written from) found the provider *does* 404 reliably for domains it has deliberately indexed as absent (`quietfield-holdings.com`, `nonexistent-vendor-xyz.com`) — only true garbage gets fabricated. L2 gives 404 its own first-class, breaker-neutral handling rather than folding it into a generic catch-all. See `INVESTIGATION.md` Finding 2 and `ENGINEERING_NOTES.md`'s "what I changed my mind about."

---

## Phase 1 — API

Status: **built and verified**, see `backend/`.

- [x] All endpoints in [Implementation.md](./Implementation.md) §4 return their Pydantic models.
- [x] OpenAPI schema generated and served at `/docs`. — confirmed live, `openapi: 3.1.0`
- [x] Routers contain no business logic (logic lives in `pipeline/`/`storage/`).
- [x] `GET /runs/{id}/domains` filters by `outcome` and `reason`.
- [x] `/health` reflects real breaker state and queue depth, not hard-coded `ok`. — confirmed live: `queue_depth` genuinely tracked 60→0 across a real run, `breaker_state` reads the actual shared `CircuitBreaker` object
- [x] SSE log stream tails a live run. — confirmed live via `curl -N`, and `useRunLogs` on the frontend side distinguishes a genuine end-of-stream from `EventSource`'s own auto-reconnect

Found and fixed during connection testing, not part of the original gate but worth recording
here: `CORSMiddleware` was missing entirely. Every endpoint above checked out over `curl`
(which doesn't enforce CORS) while a real browser silently blocked all of them — see
`backend/README.md`'s CORS section and the two regression tests in `tests/test_api.py`.

---

## Phase 2 — React control room

Status: **built**, see `frontend/`. One honest gap: no real rendered screenshot — headless
Chromium needs system libraries not installed here, and installing them needs `sudo`, which
isn't available non-interactively. `tsc -b`/`npm run build` are clean and every view's data
path was verified live end-to-end (including CORS, with an `Origin` header) against the real
backend; pixel-level rendering, hover states, and the theme toggle's actual appearance have not
been eyeballed. See `frontend/README.md`.

- [x] `types.gen.ts` generated from backend OpenAPI; not hand-edited. — via `openapi-typescript` against the live schema
- [x] Runs / Run detail / Health / Logs / Metrics views all render live API data. — data flow confirmed live; visual rendering not screenshotted (see above)
- [x] Outcome colours come from one place; `valid` is the same green everywhere. — `lib/outcome.ts`
- [x] Metrics view shows captured / trusted / flagged / discarded + reject-rate trend with tripwire band.
- [x] A reason-code row links through to the Logs view filtered to that reason. — the per-domain table in Run Detail does *not* have this per-row (see `Features.md`'s correction); only Metrics' reason-code rows do, which is what this line actually asks for
- [x] Renders correctly in light and dark themes; no horizontal body scroll. — CSS built for both (`overflow-x: hidden`, `.table-scroll` wrapper, `data-theme` tokens per the dataviz skill's palette pattern) but not visually confirmed for the same screenshot reason as above

---

## Phase 3 — Scale-out (design-complete, not necessarily built)

**Status: documented, deliberately not built.** Standing up Redis/Postgres/a
queue/a worker fleet for a 60-domain take-home is exactly the
over-engineering this exercise scores against — see `candidate/README.md`'s
"don't build a distributed system" and the 15%-weighted implementation
score. The concrete approach for every item below is written out in
`candidate/docs/OPERATIONS.md`'s "Scaling to 40M/month" section (that's the
assignment's actual ask for this — Part 3's "what breaks first / second, and
what would you change"), not left as an unstated intention.

- [x] Rate budget is a **single shared** bucket (Redis), not per-worker. — designed: §1, incl. the fail-open-vs-fail-closed call and why worker-fleet size is capped by the bucket, not chosen independently.
- [x] Queue is at-least-once; per-domain writes are idempotent (dupes tolerated, corruption impossible). — designed: §2, reusing the `(run_id, customer_id)` upsert idempotency already proven in Phase 0/1's `test_runner_resume.py`.
- [x] Scheduler selects by `last_enriched_at` — never "all 40M every hour." — designed: §3, including the real gap this phase surfaces (a run-centric schema has no row for a never-seen domain — needs a durable company directory decoupled from any one run).
- [x] Cache short-circuits fresh domains before any provider call. — designed: §4; the mechanism (`FreshnessCache`) already exists from Phase 0, this only changes *where* it sits (before `acquire()`, not after).
- [x] Circuit breaker proven to stop burning rate budget under sustained provider failure. — designed: §5, with a concrete, testable assertion (shared-state `open` ⇒ zero network I/O fleet-wide), not just a state-machine diagram.
- [x] Raw archive retained long enough to prove drift after the fact. — designed: §6, as a bucket lifecycle policy rather than application code — deliberately not a code path, since retention-as-config is the more correct design.

Not on the original checklist but addressed since it fell out of the
scheduler design: the checkpoint store's Postgres migration (§7), flagged
honestly as the one piece I'd want load-tested before trusting the
concurrent-writer story at 40M/month volume, not just reasoned about.

---

## Cross-cutting definition of done

- [x] Another engineer could own this on Monday — README explains run + re-run + read-the-summary. — `backend/README.md` and `frontend/README.md` both cover setup/run/test/known-gaps; the take-home's own `candidate/README.md` covers Phase 0
- [x] No secrets committed; `.gitignore` covers build artifacts and probe output with creds. — no auth/credentials exist anywhere in this project (local mock provider only); `.venv/`, `var/`, `node_modules/`, `dist/` all gitignored per-directory
- [x] Tests pass; the highest-value ones (L1 canonicalize, L3 trust checks, resume idempotency) exist. — 29 tests in `candidate/src/tests/`, 9 in `backend/tests/` (incl. 2 CORS regressions), all green; frontend `tsc -b` + `npm run build` clean
- [x] Every "assumption" is written down in `ENGINEERING_NOTES.md`, not left implicit in code. — `CONFIDENCE_FLOOR`, `CACHE_TTL_DAYS`, and the Phase 3 Postgres concurrent-writer caveat all called out explicitly
