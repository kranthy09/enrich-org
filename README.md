# Orbital — Engineering Take-Home + Platform Build

This repo contains two related but separate things:

1. **The take-home submission** — [`candidate/`](candidate/). A single-process
   pipeline that enriches company domains from an unreliable third-party
   provider, plus four written docs on trustworthiness and production
   readiness. This is the actual deliverable, scoped exactly as assigned.
2. **An extended platform build** — [`backend/`](backend/) (FastAPI) and
   [`frontend/`](frontend/) (React). Built afterward, as a genuine exploration
   of "what does this look like as a real service," using the same L1→L2→L3
   pipeline underneath. **Not part of the submission** — see
   [Submission details](#submission-details-what-actually-gets-sent) below
   for exactly why, and how the two are kept from bleeding into each other.

If you're reviewing this as the take-home: start at
[`candidate/README.md`](candidate/README.md) (the exercise as given) and
[`candidate/docs/`](candidate/docs/) (the four deliverables). Everything
below the fold is extra context, not required reading.

## Repo layout

| Path | What | Part of the submission? |
| ---- | ---- | ------------------------ |
| `candidate/` | Phase 0 — the pipeline, its tests, the scratch probe script, and the four written docs | **Yes — this is it** |
| `backend/` | Phase 1 — FastAPI wrapper over the same pipeline core (run/metrics/health/logs/trace endpoints) | No |
| `frontend/` | Phase 2 — React control room over that API (Runs / Run Detail / Health / Logs / Metrics) | No |
| `docs/blueprints/` | Design docs for the platform build (what/where/how/done-when) | No |
| `package_submission.sh` | Builds the actual submission zip from `candidate/` only | tooling |
| `make_candidate_zip.sh` | **Not ours to use** — this is Orbital's own script for sending the *blank* exercise to a candidate; see below | n/a |

## Submission details: what actually gets sent

Only `candidate/` — the exercise spec, the four docs, the input CSV, the
provider mock, and everything under `candidate/src/` (pipeline code, tests,
the probe script, and a real run's output as evidence it works).

**`make_candidate_zip.sh` is the wrong tool for this**, on purpose left
alone rather than repurposed: its manifest expects `candidate/src/.gitkeep`
and nothing else — it's Orbital's tool for packaging the *blank* take-home
to send *to* a candidate, not for a candidate to submit *completed* work.
Running it against this repo correctly refuses (every real file in
`candidate/src/` trips its "unexpected file" guard).

Instead, **[`package_submission.sh`](package_submission.sh)** builds the real
submission zip:

```bash
./package_submission.sh
# build/enrich-org-takehome-submission.zip — ~94 KB, 88 files
```

It zips `candidate/` verbatim (minus `__pycache__`/`.pytest_cache`) — nothing
from `backend/`, `frontend/`, or `docs/blueprints/` is included, so there's
no risk of the submission accidentally growing into "a framework," which the
exercise explicitly isn't asking for.

### How to check the submission actually works

Everything below runs from a clean clone with nothing but Python's standard
library plus `pydantic`:

```bash
# 1. start the mock provider
python3 candidate/provider/server.py &

# 2. run the pipeline against the real 60-domain input
cd candidate/src
python3 cli.py --input ../input/companies.csv --output-dir ../output
# prints: run <id>: 60 domains processed -> ../output/

# 3. read the results
cat ../output/run_summary.json      # counts + reason breakdown
head -3 ../output/enriched.jsonl    # one EnrichmentResult per line
ls ../output/raw/ | wc -l           # verbatim provider bodies, one per unique domain

# 4. prove it's resumable — kill it mid-run, then re-run the same command;
#    run_summary.json ends up identical either way, no duplicate rows

# 5. run the test suite
python3 -m pytest tests/ -v         # 29 tests: canonicalize, validate, resume idempotency

# 6. re-run the investigation's own probe script (needs the provider running)
python3 probe_provider.py           # reproduces every finding in INVESTIGATION.md live
```

The four written docs are in `candidate/docs/`: `INVESTIGATION.md`,
`OPERATIONS.md`, `DEBUG.md`, `ENGINEERING_NOTES.md`.

## The extended platform: what FE/BE actually are

Built after the take-home, using the same pipeline core, to explore the
"runs hourly against 40M" story concretely instead of just describing it.

### Backend (`backend/`) — FastAPI

Wraps the Phase 0 pipeline (`candidate/src/`'s L1/L2/L3, **ported, not
imported**, so the submission stays frozen) behind an HTTP API:

| Endpoint | What it does |
| -------- | ------------- |
| `POST /runs` | Starts a run (default CSV or an ad-hoc domain list); `202` + background execution; `409` if one's already running — one job at a time, on purpose |
| `GET /runs`, `GET /runs/{id}` | List runs / live summary for one |
| `GET /runs/{id}/domains?outcome=&reason=` | Per-domain results, filterable |
| `GET /runs/{id}/domains/{customer_id}/raw` | The verbatim provider body for one domain — the audit trail, over HTTP instead of SSH-and-read-a-file |
| `GET /runs/{id}/domains/{customer_id}/trace` | Reconstructs what L1/L2/L3 each decided for one domain, live, from already-archived data — nothing needed to be pre-recorded since L1/L3 are pure functions |
| `GET /metrics/{id}` | Captured / trusted / flagged / discarded + reject rate |
| `GET /health` | Real breaker state, queue depth, provider reachability, rate-budget headroom — not hard-coded |
| `GET /runs/{id}/logs` | SSE stream, tails a live run |

CORS is wired in (a real gap the first pass missed — see `backend/README.md`).
Full setup/run/test instructions: [`backend/README.md`](backend/README.md).

### Frontend (`frontend/`) — React control room

Five views over that API: **Runs** (list + progress + outcome counts),
**Run Detail** (per-domain table, filterable, pagination, expandable rows),
**Health**, **Logs** (SSE live tail), **Metrics** (KPIs + reject-rate trend
with a tripwire band, reason-code rows linking to filtered Logs).

Expanding a row in Run Detail shows three things previously invisible in any
UI: the full company record (only `confidence` ever made it into the table),
the raw provider response on demand, and a step-by-step trace of what L1, L2,
and L3 each decided and why. Types are generated from the backend's live
OpenAPI schema, never hand-written. Full setup/run instructions:
[`frontend/README.md`](frontend/README.md).

### Running the platform locally

Three terminals:

```bash
# 1
python3 candidate/provider/server.py

# 2
cd backend && python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt && uvicorn app.main:app --port 8000

# 3
cd frontend && nvm use 24 && npm install --legacy-peer-deps && npm run dev
```

Open http://127.0.0.1:5173. Backend interactive docs: http://127.0.0.1:8000/docs.

## Design docs (`docs/blueprints/`)

The platform build's own design docs — read
[`docs/blueprints/README.md`](docs/blueprints/README.md) first. Distinct from
`candidate/docs/`: those are the take-home's *written deliverables*
(investigation findings, operational reasoning); these are *build*
documents (what the platform does, where code lives, exact contracts, and
phase-gate checklists) reconciled against what was actually built, including
where reality diverged from the original plan.

## What we're actually looking for (from the original assignment)

Roughly a third of the take-home is building the pipeline. The rest is what
you *notice* while building it, and what you'd do about it in production —
see `candidate/README.md`'s scoring breakdown (implementation is 15%;
judgment and analysis are 55%). Questions about the exercise:
**anunay@withorbital.com**.
