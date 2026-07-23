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
  domains and wrong for 40M; two workers each independently assuming they
  own the full 100 req/s blows the ceiling by 2x with no single component
  aware it happened.
- **What I'd change before it does:** move the token bucket to a shared
  store and the checkpoint store to a proper server-based database *before*
  adding a second worker process — not after noticing 429s spike. The
  `ratelimit/`/`storage/` module boundaries already established in Phase 0/1
  exist specifically so this swap touches only those modules, never
  `pipeline/`.

This scope is deliberately **design, not code** — per
`docs/blueprints/Checklist.md`, Phase 3 is "design-complete, not necessarily
built," and standing up a real distributed system for a 60-domain take-home
would be exactly the over-engineering the exercise is scoring against. What
follows is the concrete approach for each piece, in the order I'd actually
build it — not a wish list.

### 1. Rate budget: one shared bucket, not one per worker

A Redis-backed token bucket, refilled at 100 tokens/sec (the documented
ceiling), checked-and-decremented via a single Lua script so the read-then-
write is atomic across concurrent workers — a plain `GET` then `SET` from two
processes is a race that lets both think they got the last token. Every
worker calls the same script against the same key; there is exactly one
source of truth for "how much budget is left," which is the whole point.

**Failure mode that matters:** what happens when Redis itself is unreachable?
Fail-open (let calls through) risks the vendor rate-limiting or blacklisting
us; fail-closed (block everything) guarantees we stay under the ceiling at
the cost of zero throughput until Redis recovers. I'd fail closed with a
short breaker-style cooldown — a burst over the vendor's limit is a worse
failure mode (429 storms, possible IP-level penalties) than a few minutes of
paused enrichment.

**Sizing consequence, not an independent choice:** the worker fleet size is
*capped by the token bucket*, not chosen for throughput. At 100 req/s, more
than a handful of workers is pure waste — they'd spend most of their time
blocked on `acquire()`. Fleet size should track queue depth (scale up when
the backlog grows) but never past the point where workers are
budget-starved; a fleet that "needs" 50 workers to keep up means the
constraint is the rate ceiling, not worker count, and no amount of scaling
fixes that.

### 2. Queue: at-least-once, idempotent by construction

A durable queue (Redis Streams with consumer groups, or SQS/Kafka at a
larger org) between the scheduler and the worker fleet. At-least-once, not
exactly-once — exactly-once delivery is expensive and, more importantly,
*unnecessary* here: the checkpoint write is already idempotent (Phase 0/1's
`(run_id, customer_id)` primary key + upsert, proven in
`test_runner_resume.py`). A worker that crashes after calling the provider
but before acknowledging the message gets redelivered the same domain; it
re-runs L1→L2→L3 and upserts the same row again. Dupes are tolerated by
design; corruption is structurally impossible because there is no code path
that appends instead of upserting.

The queue message is intentionally thin — `{customer_id, canonical_domain}`
— everything else (confidence floor, retry policy) lives in worker config,
not the message, so a config change doesn't require redriving the queue.

### 3. Scheduler: staleness, never "all 40M"

The real gap this phase surfaces: Phase 0/1's schema is *run-centric* — a
run processes a fixed input file. At 40M scale, enrichment is continuous,
not a batch job you re-invoke, so there has to be a durable **company
directory** (`customer_id → canonical_domain`) that exists independently of
any one run — otherwise a domain that's never been enriched has no row in
`domain_freshness` and the scheduler can never find it in the first place.

Each cycle, the scheduler selects the N most-stale rows — `last_enriched_at
IS NULL` (never touched, highest priority) or `last_enriched_at < now() -
CACHE_TTL_DAYS` — ordered oldest-first, capped at whatever the token bucket
can actually absorb this cycle (see §1). This is the mechanism that makes
"hourly against 40M" mean something achievable: instead of 40M calls, it's
whatever slice of 40M is actually stale, bounded by the provider's real
ceiling.

### 4. Cache: short-circuit before spending a token

Phase 0's `FreshnessCache` already does this and doesn't need to change —
it's a lookup by canonical domain against the most recent valid/flagged
result, gated by `CACHE_TTL_DAYS`. What Phase 3 adds is *where* it sits in
the pipeline: a worker checks the cache **before** calling `acquire()` on
the token bucket, not after. A domain the scheduler selected as "stale" that
turns out to already have a fresh record (e.g. re-enriched via a different
path since the scheduler snapshot was taken) costs nothing — no token spent,
no provider call made. This is what keeps the duplicate/aliased domains
finding (Finding 1) cheap at any scale, not just 60 rows.

### 5. Circuit breaker: shared state, provably stops burning budget

Phase 0's breaker (`ratelimit/breaker.py`) is a per-process state machine;
Phase 3 needs the same state machine backed by Redis so the *whole fleet*
learns about a provider outage at once, not each worker independently
walking its own failure count to the threshold. The proof this actually
stops burning budget isn't a vibe — it's a concrete assertion: once shared
state says `open`, `provider_client.enrich()` returns `CIRCUIT_OPEN`
immediately, with zero network I/O, for every worker checking that state —
verifiable the same way Phase 0's breaker is unit-tested today
(`ratelimit/breaker.py`'s state transitions), just against a shared store
instead of an in-process object.

### 6. Raw archive retention: a lifecycle policy, not application code

Object storage (S3 or equivalent) with a **lifecycle rule**, not a delete
function in `raw_archive.py`: Standard storage for ~90 days (the window
where "did the vendor change something" investigations actually happen),
transitioning to cold storage for 1-2 years for audit/compliance and
after-the-fact drift analysis (exactly what proved Finding 4's schema drift
in this exercise — having the raw body, not just the parsed record, is what
made that provable at all). The interface (`storage/raw_archive.py`'s
`write`/`read`) doesn't need a retention parameter — retention is
infrastructure-as-config against the bucket, not a code path the
application has to get right.

### 7. Checkpoint store: same shape, a server database

Postgres, same schema as `docs/blueprints/Implementation.md` §3 — the
`(run_id, customer_id)` primary key and upsert semantics carry over
unchanged, because that idempotency guarantee was never actually about
SQLite, it's a property of the schema design. What Postgres buys that
SQLite structurally can't: concurrent writers (SQLite serializes all writes
through one file lock — fine for one process, a hard ceiling for a fleet),
replication for HA, and the ability to partition the `results` table (by
month, or by a hash of `customer_id`) once "40M enrichments/month" turns
into a genuinely large accumulating table rather than one run's worth of
rows.

**Honest scope note:** this is the one piece I'd flag as needing the most
validation before trusting it at scale — the concurrent-writer story is
well-understood in the abstract, but the actual lock contention profile
under 40M/month write volume is something I'd want to load-test, not assume.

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
