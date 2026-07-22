# Operations

> This runs hourly against 40 million companies. You own the pager.

## The constraint everything below is shaped by

"Hourly against 40M" implies 11,111 domains/sec. The provider caps at 100
req/s single-lookup (360K/hour) or ~9M/hour batched (25/call × 100 req/s).
**You cannot re-enrich 40M companies every hour, full stop** — not with more
workers, not with retries tuned differently. The only way this works is
staleness-driven selection (`last_enriched_at` decides who gets touched this
hour) plus a cache that short-circuits anything still fresh, so the 9M/hour
ceiling is spent on the highest-value slice, not spread thin across
everything.

## What I measure

| Metric | Type | Why it exists | What a bad value looks like |
| ------ | ---- | -------------- | ---------------------------- |
| `provider_latency_ms` (p50 / p95 / p99), tagged by outcome | histogram | distinguishes ordinary latency from the deliberately-slow-domain tail (Finding 6) | p50 baseline is ~130ms; p99 climbing toward the 8s request timeout means real domains are starting to look like `tortoise-freight.com` |
| `provider_status_rate`, tagged by HTTP status | counter/rate | separates 200 / 429 / 502 / 404 / other, because each means something different | 502 rate rising above ~3% (baseline from Finding 5) without a matching rate-limit signal means the vendor itself is degrading, not us |
| `reason_code_rate`, tagged by reason | counter/rate | the reject/flag rate is meaningless as one number — `not_found`, `fabricated`, `low_confidence`, `schema_drift`, `echo_mismatch` are different failure classes with different owners | any single reason's share of total jumping outside its historical band (see per-finding table below) |
| `null_record_rate` (`confidence==0.0 AND company_name is null`) | counter/rate | Finding 7's "no data" signal is common (~9%) enough to deserve its own line, not be buried inside `low_confidence` | a step change up means more of the customer base has genuinely un-enriched domains, which is a data-coverage problem, not a pipeline bug |
| `rate_limit_headroom` (tokens available / bucket capacity) | gauge | the single shared budget that all workers draw from — see Phase 3 in the blueprints | headroom pinned near 0 continuously (not just in bursts) means demand exceeds the 100 req/s ceiling |
| `breaker_state` | gauge (closed/half_open/open) | whether we're actively burning calls into a broken provider | `open` for more than a few minutes |
| `cache_hit_rate` | gauge | the mechanism that makes "hourly against 40M" possible at all | a sustained drop means either TTL is too short or something is churning `last_enriched_at` unnecessarily |
| `stale_backlog_size` (domains past TTL, not yet re-enriched) | gauge | the queue that staleness-based scheduling is managing | growing without bound means the 9M/hour ceiling is falling behind churn |

## Alerts

| Alert | Threshold | Why this threshold | What the on-call does at 2am |
| ----- | --------- | ------------------- | ------------------------------ |
| Reject rate spike | total `rejected` rate > 2× the trailing 7-day median for 15 min | one bad domain doesn't move a 40M-domain aggregate; a real spike means something changed upstream or in our own canonicalization | check `reason_code_rate` breakdown first — if it's concentrated in one reason code, jump to that reason's row below; if spread evenly, suspect a provider-wide change |
| `not_found` rate step-change | moves outside ±3 percentage points of its 7-day baseline | Finding 2: this is a deliberate vendor signal, so a shift means their index changed, not noise | diff today's not_found domain list against yesterday's — newly-not-found domains that used to resolve is the headline signal (see DEBUG.md) |
| `fabricated`/echo_mismatch rate > 0 sustained (not a one-off) | any nonzero rate over the trailing hour, since Finding 1/3 puts the observed baseline near zero | these are supposed to be rare; sustained nonzero means the vendor's fabrication or truncation behavior (Finding 1's www case, Finding 1's 30-char echo truncation) got more common, or started applying somewhere new | pull the raw archive entries for a sample of the flagged domains and diff shape against the last known-good baseline |
| `schema_drift` rate jump | > 1.5× the 7-day median | Finding 4 says two independent drift shapes already exist at ~10% combined; a further jump means a third shape, or drift spreading to more domains | grab 5 raw bodies from the newly-drifting domains, diff field-by-field against `API_DOCS.md` |
| 502 rate above 5% for 10+ min | vs. the ~2-3% measured baseline (Finding 5) | this is the earliest signal of a real provider-side incident vs. background noise | check breaker state; if not yet open, watch it — if it opens, this stops being urgent (breaker is doing its job) and becomes "wait and retry later" |
| Breaker open > 5 min | — | past this, we're not calling the provider at all, and the backlog (`stale_backlog_size`) is growing unserved | page — this is a provider outage, not a code bug; check provider status page / vendor comms, don't restart workers |
| Rate-limit headroom pinned near 0 for 30+ min outside a scheduled full-refresh window | — | means our own demand exceeds 100 req/s sustained, which will show up as 429s and wasted retry budget | check whether a backfill/reprocessing job is running concurrently with the scheduled hourly run; they must share the same token bucket, not each assume 100 req/s |
| p99 provider latency > 6s (tortoise-freight.com's baseline) for a growing share of calls | — | means "just a couple of known-slow domains" (Finding 6) is turning into "the vendor got slower broadly" | if it's a growing set of *different* domains each hour, it's provider-wide; if it's the same domains repeatedly, it's their per-domain behavior, not an incident |

## Dashboards

First screen, top to bottom: (1) this hour's run summary — total / valid /
flagged / rejected / failed as one glance, (2) `reason_code_rate` breakdown
as a stacked bar so no single reason can hide inside an aggregate, (3)
`breaker_state` + `rate_limit_headroom` side by side (both answer "are we
even able to talk to the provider right now"), (4) `stale_backlog_size` trend
(the thing that tells you if 40M/hour is actually being kept up with). Whoever
is paged should be able to answer "is this us, the customer, or the vendor"
(DEBUG.md) from this screen alone, without querying the database.

## Invariants

- Every domain that enters a run ends in exactly one of
  `valid`/`flagged`/`rejected`/`failed`, each with a non-`ok` reason unless
  `valid` — checked in `test_runner_resume.py` and by construction in
  `runner.py` (every code path returns a fully-populated `EnrichmentResult`).
- Re-running a killed job never produces two rows for the same
  `(run_id, customer_id)` — enforced by the SQLite primary key, verified by
  `test_runner_resume.py` and manually against the real 60-domain file.
- The raw archive has a body for every response actually *received* (not
  every attempt — a permanent hang like `slowloris-systems.com` never
  receives a body to archive) — this is a monitor, not currently a hard test:
  compare `raw/` file count against `attempts` sums where `outcome != failed`.
- The token bucket is the only path to the provider — nothing calls
  `urlopen` directly outside `provider_client.py`, so the rate ceiling can't
  be silently bypassed by new code (a code-review invariant, not a runtime
  check in Phase 0; Phase 3's shared Redis bucket makes it enforceable
  across a whole fleet, not just one process).

## Scaling to 40M/month

- **Breaks first:** the rate ceiling itself. At 9M/hour batched maximum, a
  naive "enrich everyone, every hour" design is off by ~4.4x even in the
  best case (batched, zero waste). This is why staleness-based scheduling
  isn't an optimization — it's the only way the system works at all.
- **Breaks second:** a single in-memory token bucket and a single SQLite
  file, the moment there's more than one worker process. Phase 0's
  concurrency model (one process, one bucket, one DB) is correct for 60
  domains and wrong for 40M; Phase 3's Redis-backed shared bucket and
  Postgres-backed checkpoint store exist specifically because two workers
  each assuming they own the full 100 req/s would blow the ceiling by 2x
  with no single component aware it happened.
- **What I'd change before it does:** move the token bucket to Redis and the
  checkpoint store to Postgres before adding a second worker process — not
  after noticing 429s spike. Both are called out as Phase 3 in
  `docs/blueprints/Implementation.md`; the take-home scope deliberately
  doesn't build them, but the seam (`ratelimit/`, `storage/` as isolated
  modules) exists so swapping the backing store doesn't touch `pipeline/`.

## Coverage of my Part 2 findings

| Finding | Caught by |
| ------- | --------- |
| 1 — www / case | not directly alerted (L1 prevents it from ever reaching the provider as a distinct domain); a canary check (described in the finding) would catch the *behavior* changing |
| 2 — 404 is real but narrow | `not_found` rate step-change alert |
| 3 — confidence/fabrication don't discriminate | **not caught by any metric here** — this is a real gap: nothing in the current metric set would notice if the vendor started returning higher-quality fabricated names. Worth flagging honestly rather than pretending a metric covers it. |
| 4 — schema drift (both shapes) | `schema_drift` rate jump alert |
| 5 — transient 502 baseline | 502-rate-above-5% alert |
| 6 — slow/hanging domains | p99 latency alert |
| 7 — null-record rate | `null_record_rate` metric (no dedicated alert yet — trailing indicator, not an actionable page) |

Finding 3 having no alert coverage is the honest answer, not an oversight I'm
papering over: I don't have a metric that would catch a *better-disguised*
fabrication, because nothing in the response shape currently distinguishes
one from a real record. The only thing standing between us and quietly
ingesting synthetic data is the vendor continuing to use the same template.
