# Investigation

All findings below came from HTTP calls against the running mock
(`python provider/server.py`) — `provider/server.py` was never read as source.
The full, runnable probe is `src/probe_provider.py`; run it with the provider
up (`python probe_provider.py` from `src/`) to reproduce every number here.

---

## Finding 1 — `www.` resolves to a *different, fabricated* company; case does not

**What I found:** `globex-industries.io` and `www.globex-industries.io` return
completely different bodies. The bare domain returns `company_name: null,
confidence: 0.0`. The `www.` version returns `company_name: "Www GmbH"` —
because the provider derives the name from the first DNS label of whatever
you sent it, and for the www-prefixed string that label is literally `"www"`.
Case, on the other hand, is fully normalized: `acme-corp.com` and
`ACME-CORP.COM` return byte-identical bodies.

**How I found it:** `probe_provider.py::case_insensitivity` and
`::www_prefix_is_a_different_company` — direct paired calls, diffing the
JSON bodies.

**Why it matters at 40M/month:** without stripping `www.` first, every
customer domain typed or scraped with a `www.` prefix silently enriches as
a nonsense company ("Www ..."), not an error you'd notice — it's a valid
200 with a confident-looking record.

**What my pipeline does about it:** L1 (`canonicalize.py`) strips a leading
`www.` and lowercases before any provider call, so `www.x` and `x` always
collapse to one canonical domain and hit the provider (or the cache) once.

**How I'd detect it changing:** a scheduled canary call to
`www.<known-good-domain>` and `<known-good-domain>`; alert if the two ever
stop differing (would mean the vendor started normalizing on their side —
harmless) or if the canonicalized version's result stops matching the
`www.`-stripped canary (would mean the label-derivation logic changed).

---

## Finding 2 — `404 not_found` is real, but only for domains the provider has deliberately indexed as absent — not for garbage

**What I found:** Two domains in `companies.csv` — `quietfield-holdings.com`
and `nonexistent-vendor-xyz.com` — return `404 {"error": "not_found"}` on
100% of repeated calls (10/10 each, tested). Every other unrecognized or
made-up domain I tried (`made-up-garbage-9182.com`, `randomdomain7.com`,
`phantom-works.co`, `broken-vendor.invalid`) returns `200` with a fabricated
record instead. I went in assuming — based on earlier, lighter probing —
that the provider *never* 404s for anything. That assumption was wrong, and
the correction changed the design: 404 needed its own first-class handling
in L2 rather than being folded into a generic "unexpected status" bucket.

**How I found it:** `probe_provider.py::not_found_is_real_but_narrow` — 10
repeated calls each against four different "unknown" domains, comparing
status-code distributions.

**Why it matters at 40M/month:** if you assume 404 never fires and treat any
non-200 as a transient failure to retry, you'll burn retry budget and delay
results on domains the vendor is telling you, plainly, it doesn't have. Worse,
if you assume the *opposite* — that 404 is reliable everywhere — you'll wrongly
reject domains that are just experiencing the general transient-fault rate
(Finding 5) as "confirmed absent" when a retry would have succeeded.

**What my pipeline does about it:** L2 (`provider_client.py`) treats 404 as
its own terminal, non-retryable outcome (`ReasonCode.NOT_FOUND`), mapped to
`REJECTED` — not `FAILED` — because it's the provider affirmatively answering,
not malfunctioning. It does *not* count against the circuit breaker.

**How I'd detect it changing:** track the `not_found` rate as its own time
series per run. A vendor that starts fabricating 200s for domains it used to
404 (or vice versa) shows up as a step-change in this rate with no
corresponding change in our input mix.

---

## Finding 3 — confidence does not correlate with authenticity; company names all follow one synthetic template

**What I found:** Pure-garbage, never-seen-before domains I invented on the
spot (`randomdomain1.com`, `aaa.com`) scored confidence as high as **0.95** —
higher than `acme-corp.com` itself (0.65, live and repeatable). Separately,
`company_name` for *every* domain I tried — garbage or real-looking —
follows the same template: title-case the first DNS label, then append a
corporate-flavor suffix (`Ltd`, `Group`, `LLC`, `GmbH`, `Co.`...). The
spec's suggested fabrication signature (`company_name == titlecase(domain
label)`, exact match, no suffix) is a real, cheap check to keep, but it
fires on essentially none of this vendor's actual traffic, because the
suffix is always there.

**How I found it:** `probe_provider.py::confidence_is_not_a_fabrication_signal`
and `::fabrication_naming_template` — side-by-side comparison of confidence
and name shape across garbage vs. companies.csv domains.

**Why it matters at 40M/month:** a pipeline that trusts high confidence as a
proxy for "this is real" will happily ingest fully-invented companies at a
40M scale with no internal signal telling it anything is wrong. Confidence
here measures the vendor's self-reported certainty in its own answer, not
whether that answer corresponds to a real company.

**What my pipeline does about it:** keeps the exact-match fabrication check
(cheap, zero observed false positives) but does **not** rely on it or on
confidence alone as a fabrication detector. The honest position, reflected in
the reason codes: nothing in this vendor's response shape reliably
distinguishes a real record from a synthetic one, except the deterministic
`not_found` for domains it has specifically indexed as absent (Finding 2).
That's a limitation to carry forward, not something the pipeline pretends to
solve.

**How I'd detect it changing:** if the vendor ever starts producing company
names that *don't* fit the title-case-plus-suffix template, or confidence
values that start correlating with an external ground truth (e.g. domains we
independently know are real vs. invented), that's a signal the underlying
data source changed — worth a periodic sample-and-eyeball check against a
small set of domains with known-true company data.

---

## Finding 4 — schema drift shows up two different ways: extra/missing keys, and a field changing *type*

**What I found:** `northwind-logistics.com` deterministically omits the
documented `employee_count` field and instead returns an undocumented
`employees` field. Separately, `pennywise-retail.com` and
`goldleaf-capital.com` deterministically return `annual_revenue_usd` as a
**currency-formatted string** (`"$34.5M"`) instead of an int. The second
form is nastier: a naively strict schema (`annual_revenue_usd: int`) doesn't
just lose a field, it throws out the *entire response* as unparseable, for
what is otherwise a perfectly good record.

**How I found it:** `probe_provider.py::schema_drift_is_real`, plus manually
diffing raw response keys against `API_DOCS.md`'s field table for every
domain in `companies.csv`.

**Why it matters at 40M/month:** an unannounced type change on one field
(much more likely than a wholesale format rewrite) can silently convert
"mostly fine, one field down" into "this customer's entire record vanished,"
if the parser isn't built to isolate the blast radius to the one field.

**What my pipeline does about it:** `ProviderResponse` uses `extra="allow"`
to capture unknown keys instead of dropping them, and `annual_revenue_usd`
is typed `int | str | None` so a type-drifted value doesn't blow up parsing.
L3 compares the raw JSON's keys (not the parsed model — a legitimately-null
optional field and an absent key both collapse to `None` after parsing,
so key-presence has to be checked pre-parse) against the documented set, and
separately checks whether `annual_revenue_usd` came back as a string. Either
signal flags `schema_drift`; the drifted field itself is dropped from the
record (not guess-parsed) rather than silently coerced.

**How I'd detect it changing:** the `schema_drift` reason-code rate as its
own metric (Finding 4 is 6/60 = 10% of this run) — a jump means either more
domains are drifting, or a new drift shape appeared that isn't one of these
two.

---

## Finding 5 — a low-but-nonzero rate of requests fail transiently, on *any* domain, confidence-independent

**What I found:** repeating the same call to `acme-corp.com` (a domain that
otherwise always succeeds) 150 times produced 4 `502 upstream_error`
responses — a ~2-3% baseline transient-failure rate that isn't specific to
any one domain. It's small enough to miss in a 60-domain run by chance, but
consistent under a larger sample.

**How I found it:** `probe_provider.py::injected_random_failure_rate` — 150
repeated calls to one known-good domain, tallying the status distribution.

**Why it matters at 40M/month:** 2-3% of 40M is 800K–1.2M failed calls a
month from this alone, before considering rate-limit or real outage effects.
Retrying without backoff at that volume would itself contribute to hitting
the rate ceiling.

**What my pipeline does about it:** L2 retries 502s with exponential backoff
plus jitter (`250ms * 2^n + jitter`, `MAX_RETRIES=3`), and only marks
`FAILED(upstream)` once retries are exhausted — at a 2-3% single-call rate,
essentially all of these resolve on the first retry.

**How I'd detect it changing:** track 502 rate as its own percentage of
total calls; alert if it moves outside a normal band (see OPERATIONS.md).

---

## Finding 6 — two domains are deliberately slow, one is a permanent hang

**What I found:** `molasses-media.co` (~3.5s) and `tortoise-freight.com`
(~6s) return valid `200` responses, every time, just slowly. `slowloris-systems.com`
never responds at all — it hung past a 12-second client timeout in every
trial. A naive 5-second request timeout would misclassify
`tortoise-freight.com`'s legitimate, if slow, data as a timeout on every
single attempt.

**How I found it:** `probe_provider.py::latency_outliers` — timed calls with
increasing client-side timeouts.

**Why it matters at 40M/month:** timeout tuning is a direct trade between
"give slow-but-real data a chance to arrive" and "don't let one hung domain
tie up a worker indefinitely." Get it wrong in either direction and you
either lose real data or waste capacity.

**What my pipeline does about it:** `request_timeout_seconds=8` — comfortably
above `tortoise-freight.com`'s ~6s, while still bounding the true hang.
`slowloris-systems.com` costs `MAX_RETRIES+1` × 8s ≈ 32 wasted seconds in
this run; acceptable for 60 domains, not acceptable unchanged at 40M (see
OPERATIONS.md's "what breaks first").

**How I'd detect it changing:** per-domain p50/p99 latency tracked over time
(not just aggregate) would show a domain moving from "always ~6s" to "always
times out," which aggregate latency percentiles alone would smear out.

---

## Finding 7 — ~9% of domains deterministically return a fully-empty record (null name, 0.0 confidence) — not an error, just "no data"

**What I found:** 5 of the 57 domains this run actually called
(`globex-industries.io`, `driftwood-interiors.com`, `starling-payments.io`,
`lumen-lighting.co`, `zephyr-hvac.com`) return `200` with `company_name: null`
and `confidence: 0.0`, every time — a distinct, repeatable "I have nothing"
signal, different from both a low-but-nonzero-confidence guess (e.g.
`flux-dynamics.io` at 0.31) and the hard `404` from Finding 2.

**How I found it:** noticed while reviewing the real pipeline run's flagged
output, then confirmed determinism by re-querying each of the five domains
directly.

**Why it matters at 40M/month:** this needs to be told apart from "the
provider is having a bad day" (Finding 5) and from "genuinely absent"
(Finding 2) — three different "no good data" shapes that all need their own
handling and their own metric, or they get averaged together into a
meaningless aggregate reject rate.

**What my pipeline does about it:** falls out of the existing confidence
floor — `confidence: 0.0 < 0.70` → `FLAGGED(low_confidence)` — but this is
worth calling out on its own because it's common enough (~9% of calls) and
distinct enough in shape (always paired with a null name) that it's really
its own category wearing the low-confidence flag's clothes.

**How I'd detect it changing:** a specific sub-metric — rate of
`confidence == 0.0 AND company_name is null` within the flagged bucket — so
this population is visible separately from ordinary low-confidence flags.

---

## Things I suspected but couldn't confirm

- Whether the ~2-3% transient-failure rate (Finding 5) and the "sometimes
  404, sometimes 200" behavior I initially (and incorrectly) attributed to
  `phantom-works.co` are the same underlying fault-injection mechanism, or
  two separate ones. A larger sample (150 calls) showed `phantom-works.co`
  behaving identically to `acme-corp.com` — ordinary domain, ordinary
  transient-fault rate — so my first small sample (n=6, two 404s in a row)
  was very likely just an unlucky draw, not a real domain-specific property.
  With more time I'd run a much larger sample (n=1000+) per domain to get a
  tighter confidence interval on the actual fault rate and rule out
  domain-specific flakiness definitively.
- Whether the batch endpoint (`/v1/enrich/batch`) shares the same rate
  budget as single lookups, or has a separate one — I confirmed it works and
  returns `{"error": "not_found"}` per-domain inline (matching the single
  endpoint's 404 domains), but didn't load-test it against the 100 req/s
  ceiling the way I did the single endpoint.
