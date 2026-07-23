# Debug

> Yesterday: 60 domains in, 93% success. Today: 60 domains in, 93% success.
> Every job green. No alerts fired.
> Customer: "half our companies are missing their data."
>
> No code. Just the investigation.

## What I check first, and why first

**Before anything else: what does "missing" mean to the customer — an absent
row, or a present row with empty fields?** These point at completely
different systems, and it costs nothing but a question (or five minutes
looking at whatever file/API response they're actually consuming) to find
out.

This is the first check specifically because of how *this* pipeline is
built: `enriched.jsonl` — deliberately, by design — contains only `valid` and
`flagged` outcomes. `rejected` and `failed` rows exist in the run's full
result set but never appear in that file. If the customer is reading
`enriched.jsonl` directly and expecting one row per company they submitted,
then *any* company that came back `rejected` (bad input, `not_found`, echo
mismatch, fabrication) or `failed` (timeout, rate-limited, upstream error)
looks to them exactly like "our company's data vanished" — because it did,
from their point of view, by a design decision they don't know about. That's
a completely different bug (or non-bug — arguably correct behavior, badly
communicated) than a provider-side data-quality regression.

Second-cheapest check, right after: pull *this customer's specific*
`customer_id`s out of both days' full result sets (not just `enriched.jsonl`
— the run's complete per-domain output, outcome and reason included) and
diff them row by row. "93% success, both days" is an aggregate over all 60
domains in the file. If this customer owns, say, 10 of those 60, their
personal miss rate could be 0%, 50%, or 100% independent of what the other
50 domains did — the aggregate is uninformative about any one customer's
experience, by construction.

## Hypotheses, ranked

| # | Hypothesis | Why plausible | Cheapest way to kill it | If confirmed |
| - | ---------- | -------------- | ------------------------ | -------------- |
| 1 | Customer is reading `enriched.jsonl` and expects one row per submitted company; `rejected`/`failed` rows are correctly absent from that file by design | This is exactly how the output is built — every rejected/failed domain is "missing" from `enriched.jsonl` on purpose | Check whether the customer's affected companies show up in the full result set (any outcome) vs. only in `enriched.jsonl` | Not a data bug — a communication/interface gap. Fix: ship `run_summary.json` and/or a full per-domain status export alongside `enriched.jsonl`, or document that absence from that file means rejected/failed, with the reason code |
| 2 | This customer's companies disproportionately land in `flagged` with nulled-out fields (schema drift dropping `annual_revenue_usd`, or the confirmed ~9% "null record" pattern — confidence 0.0, `company_name: null`) — present in the file, but functionally empty | Both patterns are real and reproducible against the live provider (INVESTIGATION.md Findings 4 & 7); nothing stops them from concentrating in one customer's book by chance or by domain characteristics | Pull this customer's rows from `enriched.jsonl`, check null-field rate specifically among their records vs. the run's overall null-field rate | Real data-quality issue, but on the provider's side and pre-existing — not a regression. Fix: surface field-level completeness per row, not just outcome, so "valid" doesn't imply "complete" |
| 3 | This is steady-state, not a regression — it's been true for longer than the 2-day window being compared, and the identical 93%/93% is coincidence, not evidence of stability | Aggregate alerts (see OPERATIONS.md) only fire on *change*; something that's been broken the same way for weeks produces a flat, healthy-looking trend line | Check this customer's outcome/reason history further back than 2 days, if available; ask when the customer first noticed vs. when they're reporting it | If their affected domains were *already* flagged/rejected a month ago, this was never "today's" incident — reset expectations with the customer and open the real fix as a data-quality backlog item, not an outage |
| 4 | Customer's own input list changed (re-submitted with `www.`/`https://` prefixes, renamed domains, or genuine duplicates) | Companies.csv itself contains exactly these messy-input shapes; a customer's list plausibly does too | Diff the customer's submitted domain list, today vs. the version we last successfully enriched against, for formatting changes | If confirmed, this is customer-side, but *we* still own explaining it clearly — "the customer might be wrong" doesn't mean the answer is "not our problem," it means the fix is communication, not code |
| 5 | A canonicalization collision — two distinct real companies mapping to the same canonical domain, so one silently overwrites/shadows the other in the cache | Would explain "half" cleanly if it hit one specific company; cheap to check, expensive if true | Query the checkpoint store for canonical domains associated with more than one distinct company_name across customer_ids in this customer's data | Would be a real pipeline bug in L1/cache; fix is in canonicalize.py or the cache key, and needs a regression test added immediately |

I'd check these roughly in this order because 1 through 3 cost nothing but a
query against data we already have, while 4 and 5 require pulling in
information (the customer's raw list, a targeted DB query) we don't have on
hand by default.

## The comparisons I'd run

- **Row-count reconciliation**: customer's submitted domain count vs. rows
  found for their `customer_id`s in the *full* result set (all outcomes) vs.
  rows found in `enriched.jsonl` alone. If (full result set) == (submitted
  count) but (`enriched.jsonl` rows) < (submitted count), that's hypothesis 1,
  confirmed, immediately.
- **Field-completeness rate**: among this customer's `enriched.jsonl` rows,
  what fraction have `company_name is null` or `annual_revenue_usd is null`,
  compared to the same rate across the full 60-domain run. A customer-specific
  rate far above the run-wide baseline points at hypothesis 2.
- **Reason-code distribution, this customer only, both days**: if it's
  identical both days, the underlying cause predates "today" (hypothesis 3).
  If it changed, something genuinely shifted between runs and the aggregate
  93%/93% match is coincidental (different domains landing in different
  buckets that happen to sum to the same total).
- **Domain-string diff**: this customer's submitted domains today vs. the
  last known-good list, looking specifically for the messy-input shapes
  companies.csv already demonstrates matter (`www.`, full URLs, casing,
  trailing whitespace) — confirms or kills hypothesis 4.

## Telling the three apart

- **The pipeline is broken:** the full result set (not just `enriched.jsonl`)
  shows the wrong outcome for domains that should be fine — e.g. a
  canonicalization collision (hypothesis 5), or a code path that drops valid
  rows before they reach either output file. This is the one case where
  re-running the exact same input through the pipeline in isolation and
  getting a *different* per-domain outcome than the logged run would prove
  it definitively.
- **The customer is wrong (or, more fairly, working from a different
  assumption than we documented):** the full result set is internally
  consistent and correctly reflects what the provider actually said —
  they're reading `enriched.jsonl` and assuming absence means failure-to-
  process rather than the specific reason it's absent (hypothesis 1), or
  their input list itself changed shape (hypothesis 4).
- **The provider changed under us:** this customer's specific domains show a
  reason-code pattern today that they didn't show historically — e.g. a
  cluster of domains newly returning `schema_drift` or the null-record
  pattern that were clean a week ago. This is the one outcome that should
  turn into a new INVESTIGATION.md-style finding and a new alert, not just a
  one-off answer to this customer.

## What I'd add afterward so this can't happen silently again

- A **per-customer** rollup, not just a per-run one — `reason_code_rate`
  sliced by customer, not only aggregated across all 60 domains, so one
  customer's book quietly degrading doesn't hide inside a stable-looking
  overall number.
- Ship (or at minimum make trivially queryable) the full per-domain result
  set, reason codes included, not only the `valid`/`flagged`-only
  `enriched.jsonl` — so "why is my company missing" has a self-serve answer
  that doesn't require someone with DB access to look it up.
- A field-completeness metric distinct from the outcome/reason metric —
  "valid" currently says nothing about how many fields are actually
  populated, and Finding 7 shows that gap is common enough (~9%) to matter.
