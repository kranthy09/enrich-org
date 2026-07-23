# Engineering Notes

## Trade-offs

- **JSONL for `enriched.jsonl`, not a single JSON array.** A crash mid-write
  corrupts a JSON array; a JSONL file's worst case is one truncated trailing
  line, and every line before it is still valid. In this implementation the
  file is actually regenerated wholesale at the end of each invocation from
  the SQLite checkpoint (the real source of crash-safety — see below), so
  the append-friendliness isn't exercised today, but it's still the right
  choice for the artifact itself: streamable, greppable, diffable, and safe
  if a future version does write it incrementally.
- **SQLite as the actual source of truth, output files as derived
  artifacts.** I chose to regenerate `enriched.jsonl`/`run_summary.json` in
  full from the checkpoint DB at the end of every run, via a temp-file +
  atomic-rename, rather than appending to them incrementally during the run.
  That trades "you can tail the output file mid-run" for "the two output
  files can never end up half-written or duplicated relative to each
  other," which felt like the right trade for a 60-domain, minutes-long run.
  At 40M scale with a long-running job, you'd want incremental, streamed
  output too — that's a real gap, not a solved problem, in this
  implementation.
- **Dropped, not guess-parsed, drifted fields.** When `annual_revenue_usd`
  arrives as `"$34.5M"` instead of an int, I set it to `None` and flag
  `schema_drift` rather than parsing the string into a number. Parsing "$34.5M"
  into `34_500_000` is a two-minute regex, but it's a guess about the
  vendor's format that could be wrong in ways that are worse than a null
  (a silently wrong number is more dangerous downstream than a visibly
  missing one).
- **Single-call path only, not the batch endpoint.** `API_DOCS.md` documents
  `/v1/enrich/batch` (up to 25 domains/call), and Finding 2's investigation
  confirms it returns the same `not_found` shape as the single endpoint. I
  didn't wire it into Phase 0 — 60 domains at 100 req/s single-call doesn't
  need it, and batching only actually matters once the 40M/hour ceiling
  (docs/blueprints/README.md) is the binding constraint. Config carries
  `BATCH_SIZE=25` for that future, but it's unused code today, which is
  exactly why I didn't build more around it than the config value.

## Assumptions I did not verify

- **`CONFIDENCE_FLOOR=0.70`.** Carried over from the blueprint's suggested
  default, not derived from this run's data. Applied to this run's real
  confidence distribution, it flags 17 of 57 successfully-returned records
  (~30%) as low-confidence — which is either "working as intended" or "far
  too aggressive," and I genuinely don't know which without a ground-truth
  set of companies to check it against. Made worse by Finding 3: confidence
  doesn't correlate with authenticity for this vendor at all, so 0.70 is a
  threshold on a signal I can't independently validate means what it claims
  to mean.
- **`CACHE_TTL_DAYS=30`.** Also a carried-over default. I have zero signal
  from probing about how often this vendor's underlying data actually
  changes (firmographic data — employee counts, revenue — plausibly changes
  slowly; but I didn't, and structurally couldn't in a short investigation,
  observe the same domain's data change over time). 30 days is a guess that
  should be replaced with an observed drift rate before it drives real
  re-enrichment scheduling.
- **The transient-failure rate (Finding 5, ~2-3%) and the timeout tuning
  (Finding 6, 8s) are both single-session measurements**, not a rate I've
  watched hold steady over hours or days. Treat both as a starting point
  for alert thresholds (OPERATIONS.md), not a guaranteed baseline.

## What I'm least confident in

The entire trust layer's ability to actually catch a fabricated record. The
exact-match fabrication signature and the confidence floor are both real,
both implemented as specified, and both — per Finding 3 — largely useless
against *this* vendor's actual behavior, because its synthetic data all
follows one template regardless of whether the underlying domain is real.
I don't have a better mechanism to offer in its place within this scope
(cross-referencing a second data source is the honest answer, and it's out
of scope for a single-provider take-home). I'd rather say plainly that this
is a known, unsolved gap than imply the current checks solve a problem they
don't.

## What I changed my mind about

- **I initially inherited an "established, verified" claim — from this
  project's own prior working notes — that the provider *never* returns 404
  for garbage input.** Early in this session's probing, that held up.
  Deeper probing (10 repeated calls against several "unknown" domains,
  not just one or two) found two domains in `companies.csv`
  (`quietfield-holdings.com`, `nonexistent-vendor-xyz.com`) that 404
  reliably, every time. I rewrote L2's status handling to give 404 its own
  first-class, non-retryable, breaker-neutral path instead of folding it
  into a generic catch-all, specifically because the earlier assumption
  turned out to be wrong under more rigorous testing. This is the clearest
  example in this exercise of "the docs/prior notes are optimistic — verify
  it yourself" being true even when the prior notes claimed to already be
  HTTP-verified.
- **Relatedly, I first mis-attributed a domain (`phantom-works.co`) as
  specifically, individually flaky** — a small sample (6 calls) returned
  404 twice, then 200 four times. A larger sample (150 calls) showed it
  behaving identically to an ordinary domain (~2-3% transient 502, no 404
  at all). I'd built an early hypothesis around domain-specific flakiness
  that a bigger sample simply disproved. Left in INVESTIGATION.md as "things
  I suspected but couldn't confirm" rather than deleted, because the
  correction itself — small samples lie, especially near a ~2-3% event rate
  — is worth keeping visible.
- **Request timeout started at a guessed 5 seconds.** Measuring
  `tortoise-freight.com`'s latency directly (a real, consistent ~6s) showed
  that guess would have misclassified legitimate data as a timeout on every
  single attempt. Moved to 8 seconds only after measuring, not before.

## What I deliberately did not do

- **No FastAPI/React layers in this submission** — out of scope per the
  take-home's own instructions ("don't build a distributed system... we are
  not looking for a framework") and per `docs/blueprints/README.md`'s
  explicit phasing; Phase 0 (this directory) is the single-process slice
  that's actually being submitted. I did go on to build the Phase 1 API and
  Phase 2 control room as a separate exploration — they live in this repo's
  `backend/`/`frontend/`, not here, and deliberately aren't part of this
  submission's contents or its zip manifest. That's a boundary I kept on
  purpose, not an oversight: the scoring rubric weights implementation at
  15% precisely so that more code isn't mistaken for a better answer.
- No Redis-backed shared rate limiter or Postgres-backed checkpoint store —
  correct for a fleet of workers, meaningless for one process enriching 60
  domains. Kept the module boundaries (`ratelimit/`, `storage/`) isolated
  enough that swapping the backing store later doesn't touch `pipeline/`.
- No currency-string parsing for the drifted `annual_revenue_usd` field (see
  trade-offs above) — dropping beats guessing.
- No attempt to reverse-engineer the provider's random-fault-injection or
  fabrication-template logic beyond what's observable over HTTP — the
  exercise's one rule is to never read `provider/server.py`, and I didn't.

## With one more week, I'd redesign — not add

The trust model itself. Right now "valid" means "confidence above a
threshold and no detected drift," which Finding 3 shows is a fairly weak
guarantee against this specific vendor. Given a week, I'd want to redesign
around field-level confidence/completeness (a record can be 80% trustworthy
and 20% null, and today's single `outcome` per row can't express that) and
around treating the vendor's `confidence` field as one weak signal among
several rather than the primary trust gate — ideally blended with our own
historical agreement rate for that domain (does this domain's data change
implausibly often between calls?) once there's enough history to compute one.
That's a redesign of what "trust" means in this system, not a new check
bolted onto the existing four-outcome model.

## AI usage

**Where it sped me up:** scaffolding the layered structure (Pydantic models,
config, the L1/L2/L3 module boundaries) from the blueprint docs quickly;
writing the SQLite checkpoint schema and upsert logic; building the in-
process fake HTTP server used for the crash-and-resume test, which would
have been the most tedious part to hand-write.

**Where I overruled it, and why:** this project's own prior working notes
(`CLAUDE.md`), themselves AI-summarized findings from earlier probing,
stated as "established, verified via HTTP" that the provider never returns
404 and that repeat calls are deterministic without qualification. Both
turned out to be incomplete once I re-verified them with a larger, more
deliberate sample in this session — 404 is real for two specific
deliberately-indexed-absent domains, and determinism holds in the steady
state but coexists with a small, real transient-fault rate. I didn't accept
either claim at face value a second time just because it was labeled
"established"; the correction changed actual code (L2's 404 handling) and
is written up as its own investigation finding rather than quietly patched
over.
