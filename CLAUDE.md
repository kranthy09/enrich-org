# CLAUDE.md — engineering-takehome

## What this repo is
Orbital's take-home for **Senior Software Engineer, Data Platform**. Build a pipeline that
enriches company domains from an unreliable third-party provider, and — more importantly —
investigate the provider, prove data trustworthiness, and think about production operations.
Scoring weights judgment (30%) and analysis (25%) far above implementation (15%).

- `candidate/README.md` — the exercise spec (5 parts).
- `candidate/input/companies.csv` — 60 domains, deliberately including messy rows.
- `candidate/provider/` — mock provider + `API_DOCS.md`. **Never read `server.py` as source** —
  all provider knowledge must come from HTTP behaviour (a hard rule of the exercise).
- `candidate/docs/` — the four written deliverables (Investigation / Operations / Debug / Engineering Notes).
- `docs/blueprints/` — platform build blueprints (Features / Structure / Implementation / Checklist).

## The solution we're building
A **three-layer trust pipeline**, optionally fronted by a React + FastAPI + Pydantic control room:
1. **L1 Canonicalize** — fix the domain before the call (strip scheme/`www.`/path, trim, lowercase, dedupe).
2. **L2 Call provider** — rate-limit, retry, circuit-break; persist raw body verbatim before parsing.
3. **L3 Normalize & validate** — map to internal `CompanyRecord`; trust checks (echo match, confidence floor, fabrication signature, schema drift).
Outcomes: `valid` / `flagged` / `rejected` / `failed`, each with a reason code.

Full design + diagrams were ideated in-session; the blueprints in `docs/blueprints/` are the
authoritative build spec. Read `docs/blueprints/README.md` first.

## Findings from probing the provider (established, verified via HTTP)
- Matching is **case-insensitive** (`ACME-CORP.COM` == `acme-corp.com`).
- `www.` prefix resolves to a **different, fabricated** company — no normalization on their side.
- Repeat calls are **deterministic in the steady state**, but that coexists with a small
  (~2-3%, measured over 150 calls to a known-good domain) random transient-502 fault rate on
  *any* domain — "deterministic" is not an absolute guarantee per call.
- **Correction (superseding the two lines below, both wrong as originally stated):** the
  provider **does** return real, 100%-reproducible `404 not_found` for domains it has
  deliberately indexed as absent (`quietfield-holdings.com`, `nonexistent-vendor-xyz.com` in
  companies.csv — confirmed 10/10 repeat calls each). It fabricates a plausible `200` only for
  domains it hasn't specifically indexed as missing (true garbage/unseen input). The original
  claim "provider never returns 404" was based on lighter probing and did not hold up under a
  larger, more deliberate sample — see `candidate/docs/INVESTIGATION.md` Finding 2 and
  `candidate/docs/ENGINEERING_NOTES.md`'s "what I changed my mind about" for the full story.
- Company-name fabrication follows one template regardless of whether the domain is real:
  title-case(first DNS label) + a corporate suffix (Ltd/Group/LLC/GmbH/...). Confidence does
  **not** correlate with authenticity — garbage domains score as high as 0.95. See
  INVESTIGATION.md Finding 3.
- Schema drift confirmed in two independent shapes: extra/missing keys (`employees` instead of
  `employee_count`), and a field changing *type* (`annual_revenue_usd` as `"$34.5M"` string
  instead of int). See INVESTIGATION.md Finding 4.
- Two domains are deliberately slow (~3.5s, ~6s) and one hangs permanently
  (`slowloris-systems.com`) — request timeout must exceed the slow-but-legitimate ~6s case.
  See INVESTIGATION.md Finding 6.

## The constraint that shapes production design
"Hourly against 40M" = 11,111 req/s, but the provider caps at **100 req/s** (360k/hr single,
9M/hr batched). Can't re-enrich everything hourly → design is **staleness-driven** via
`last_enriched_at` + deterministic-response caching.

## Working agreements
- Take-home deliverable = **single-process** pipeline over 60 domains + 4 docs. Do NOT build a
  distributed system for the submission; the full platform is the "scaling" story for OPERATIONS.md.
- Keep provider access black-box; keep a scratch probe script (the exercise wants to see it).
- Write assumptions down in ENGINEERING_NOTES.md (esp. `CONFIDENCE_FLOOR=0.70`, `CACHE_TTL_DAYS=30`).
- Git: work on `platform/docs` branch. `origin` = git@github.com:kranthy09/enrich-org.git (our own
  repo — push freely). Project dir is `/home/kranthi/Projects/enrich-org`. The original Orbital
  upstream remote was removed; we work on our own repo now.

## Contact for spec questions
anunay@withorbital.com (asking good questions is scored positively).
