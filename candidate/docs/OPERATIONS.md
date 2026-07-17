# Operations

> This runs hourly against 40 million companies. You own the pager.

## What I measure

<Be specific. Not "latency" — which latency, which percentile, sliced how.>

| Metric | Type | Why it exists | What a bad value looks like |
| ------ | ---- | ------------- | --------------------------- |

## Alerts

| Alert | Threshold | Why this threshold | What the on-call does at 2am |
| ----- | --------- | ------------------ | ---------------------------- |

## Dashboards

<What's on the first screen, in what order, and who reads it.>

## Invariants

<What must always be true of this pipeline's output? How is each one checked —
in code, in a test, or by a monitor?>

## Scaling to 40M/month

- What breaks first:
- What breaks second:
- What I'd change before it does:

## Coverage of my Part 2 findings

<For each finding in INVESTIGATION.md: which metric or alert here would have
caught it? Be honest about the ones nothing catches.>
