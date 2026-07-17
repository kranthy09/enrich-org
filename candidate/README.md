# Orbital — Senior Software Engineer Take-Home

Thanks for taking the time. This should take **about 4 hours**. Please don't
spend a full weekend on it — if you run out of time, write down what you would
have done next. We read that section carefully.

## Context

At Orbital we continuously enrich tens of millions of companies from external
data providers. Those providers are rate limited, inconsistent, occasionally
wrong, and they change without telling us.

Most of our engineering time is not spent calling the API. It's spent knowing
whether the data we got back is trustworthy, and proving where things broke when
it isn't.

This exercise reflects that. Building the pipeline is roughly a third of it.

## What you're given

```
provider/server.py      Local mock of our enrichment vendor. Run it, call it.
provider/API_DOCS.md    The vendor's official API documentation.
input/companies.csv     60 customer domains to enrich.
docs/                   Templates for your written deliverables.
src/                    Your code goes here.
```

Start the provider:

```bash
python provider/server.py     # http://127.0.0.1:8080, no dependencies
```

Sanity check:

```bash
curl "http://127.0.0.1:8080/v1/enrich?domain=acme-corp.com"
```

## A note on the spec

**This specification is deliberately incomplete, and some of what you've been
told is wrong.** The vendor's docs describe the API as the vendor's team
believes it behaves. Real provider docs are usually a little optimistic.

Treating the docs and the input file as ground truth is a choice, and we will
evaluate it as one.

## One rule, and we're trusting you on it

**Treat the provider as a black box. Please don't read `provider/server.py`.**

It's a mock, so its source is sitting right there — and reading it would tell you
the answers without telling you anything about how you'd have found them. That
would waste your afternoon and our time both.

Everything you need is in `API_DOCS.md` and in what the API actually does when
you call it. We will ask you *how* you found each thing, and "how" is the part
we're hiring for.

## Ground rules

- **Python preferred**, but use what you're fastest in.
- **Use any AI tooling you like** — Claude, GPT, Cursor, Codex, whatever. We use
  them daily and we're not testing whether you can type from memory. We are
  testing judgment, and we've designed this so that judgment is the thing being
  measured.
- Don't build a distributed system. A single process is fine.
- Libraries are fine. So is the standard library.

---

## Part 1 — The pipeline (build it)

Read `input/companies.csv`, enrich each company via the provider, write output.

Requirements:

- Produces an enriched output file (format your call — justify it).
- Survives provider failures without losing work.
- Can be re-run safely. If it dies halfway through, re-running it should not
  redo everything, and should not corrupt what's already there.
- Emits a run summary: what was processed, what succeeded, what didn't, and why.
- Finishes in a sensible amount of wall-clock time.

We are not looking for a framework. We're looking for code another engineer
could own on Monday.

## Part 2 — `docs/INVESTIGATION.md` (the important one)

Before, during, and after building: **investigate the provider.**

Document **at least five things you discovered about it that the docs don't tell
you.** For each finding:

1. **What** you found.
2. **How you found it** — the experiment, the query, the observation. Show us
   the method, not just the conclusion.
3. **Why it matters** at 40M companies/month.
4. **What your pipeline does about it** — including "nothing, deliberately, because…".
5. **How you'd detect it changing** in production.

A finding you *found* is worth more than a finding you *guessed*. Show your
work — a scratch script that probed the API is a perfectly good exhibit.

## Part 3 — `docs/OPERATIONS.md`

This now runs hourly against 40 million companies. You own the pager.

- What do you measure? Be specific — not "latency", but which latency, at which
  percentile, sliced how.
- What alerts fire, at what threshold, and what does the person do when woken?
- What breaks first as this scales 1000x? What's the second thing?
- Which of your metrics would have caught each finding from Part 2?

## Part 4 — `docs/DEBUG.md`

A real scenario. Don't write code for this one.

> Yesterday's run: 60 domains in, 93% enrichment success.
> Today's run: 60 domains in, 93% enrichment success.
> Every job green. No alerts fired.
> A customer emails: "half our companies are missing their data."

Write your investigation. We want to see:

- What you check **first**, and why that first.
- The specific queries/comparisons you'd run, and what result would mean what.
- Your hypotheses ranked by likelihood, and how you'd cheaply kill each one.
- How you'd tell "the pipeline is broken" apart from "the customer is wrong"
  apart from "the provider changed under us".

The customer might be wrong. Say so if you think so.

## Part 5 — `docs/ENGINEERING_NOTES.md`

- What did you trade away, and for what?
- What are you assuming that you did not verify?
- **What part of this are you least confident in?**
- **What did you change your mind about while building it?** What did you build
  first, get wrong, and redo?
- What did you deliberately not do?
- If you had one more week, what would you redesign — not add?

On AI: tell us where it sped you up, and **where you overruled it and why.** The
second half is the part we actually read.

---

## How we score this

| Weight | Area |
| ------ | ---- |
| 30% | **Engineering judgment** — trade-offs, what you questioned, what you refused to build |
| 25% | **Analytical thinking** — how you investigate and prove things |
| 20% | **Production thinking** — observability, invariants, failure modes |
| 15% | **Implementation** — correctness and clarity |
| 10% | **Communication** — could someone else own this |

Implementation is 15%. That is not a typo. A modest pipeline with sharp
investigation beats a polished one that trusted everything it was given.

## Submitting

Zip the repo (or send a git bundle / private repo link) with your code and the
four docs. Include anything scratch you used to probe the provider — we like
seeing that.

Questions are welcome: **anunay@withorbital.com**. Asking a good question about
the spec is a positive signal, not a negative one.
