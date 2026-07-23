# Platform Blueprints

Engineering blueprints for the Orbital company-enrichment platform. These describe
the **full-stack solution** ideated for the take-home: a React control room over a
FastAPI enrichment fleet, with a three-layer trust pipeline between our system and
an unreliable third-party provider.

These are build documents, distinct from `candidate/docs/` (the take-home's written
deliverables — Investigation, Operations, Debug, Engineering Notes).

## The four blueprints, and why they exist

| # | Document | Answers | Read it when |
| - | -------- | ------- | ------------ |
| 1 | [Features.md](./Features.md) | **What** the platform does — capability catalog from the operator's point of view | scoping, prioritising, agreeing on "what are we even building" |
| 2 | [Structure.md](./Structure.md) | **Where** each piece lives — the FE and BE directory layout, modules, and their boundaries | before creating files; when deciding where new code goes |
| 3 | [Implementation.md](./Implementation.md) | **How** to build it — the contracts, Pydantic models, DB schema, endpoints, and build order | while writing code; when you need the exact shape of a thing |
| 4 | [Checklist.md](./Checklist.md) | **Whether it's done** — phase gates, acceptance criteria, definition of done | at the end of each phase; before calling something finished |

Read them in order once; after that, jump to whichever answers your current question.

## The one constraint that shapes everything

"Runs hourly against 40M companies" implies **11,111 domains/sec**. The provider caps
at **100 req/s** (360k/hour single-lookup, 9M/hour even batched). You cannot re-enrich
40M every hour. The platform is therefore **staleness-driven** — `last_enriched_at`
decides who gets refreshed, and deterministic provider responses let a cache absorb the
rest. Every blueprint assumes this.

## Phasing

The take-home deliverable is a **single-process pipeline over 60 domains + four written
docs** — do not build a distributed system for it. These blueprints describe the target
platform; **Phase 0** in [Implementation.md](./Implementation.md) is the take-home-sized
slice that runs standalone. Later phases are the "scaling to 40M" story for
`OPERATIONS.md`, not code to ship this week.
