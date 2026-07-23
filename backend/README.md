# backend — Phase 1 API

FastAPI wrapper over the Phase 0 enrichment core (`candidate/src/`, ported
into `app/` with one addition — `Runner` takes an `on_result` callback so the
SSE log endpoint can tail a live run). See `docs/blueprints/` for the full
design; this is Phase 1 specifically: one process, one run at a time,
SQLite-backed, no queue/worker fleet (that's Phase 3).

## Setup

Uses its own venv — the ambient environment's `starlette`/`httpx` versions
are mutually incompatible for `TestClient`, and this avoids touching
packages shared with other projects.

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Run it

```bash
# terminal 1
python3 ../candidate/provider/server.py

# terminal 2
cd backend && source .venv/bin/activate
uvicorn app.main:app --port 8000
```

Interactive API docs: http://127.0.0.1:8000/docs

```bash
curl -X POST http://127.0.0.1:8000/runs -H 'Content-Type: application/json' -d '{}'
# {"run_id": "...", ...} — defaults to candidate/input/companies.csv

curl http://127.0.0.1:8000/runs                       # list runs
curl http://127.0.0.1:8000/runs/<run_id>               # live summary
curl "http://127.0.0.1:8000/runs/<run_id>/domains?outcome=rejected"
curl http://127.0.0.1:8000/metrics/<run_id>
curl http://127.0.0.1:8000/health
curl -N http://127.0.0.1:8000/runs/<run_id>/logs        # SSE, tails a live run
```

`POST /runs` also accepts `{"domains": ["a.com", "b.com"]}` for an ad-hoc
slice instead of the default CSV. A second `POST /runs` while one is active
returns `409` — Phase 1 runs one job at a time on purpose.

## Test

```bash
source .venv/bin/activate
python -m pytest tests/ -v
```

## Known Phase 1 simplifications (deliberate, not oversights)

- `queue_depth` in `/health` is "rows not yet processed in the active run,"
  not a real queue depth — there's no queue yet, just one background task.
- SSE has a small window, on connect mid-run, where a result could replay
  twice (once from the DB read, once from the live queue). Fine for a
  single-consumer control room; would need a sequence number to close for
  real multi-consumer use.
- `state_dir` (SQLite + raw archive) is local disk, per-process — same
  swap-to-Postgres/S3 story as Phase 0, deferred to Phase 3.

## CORS

`app/main.py` adds `CORSMiddleware` with an explicit origin allowlist
(`Settings.cors_origins` — the Vite dev/preview ports, `app/config.py`). This
was a real gap in the first Phase 1 pass: every endpoint checked out fine
over `curl` (curl doesn't enforce CORS), but the browser silently blocked
every `fetch`/`EventSource` call from the frontend dev server until this was
added — `curl`-based verification cannot catch a CORS bug, only an actual
browser (or a CORS-aware client with an `Origin` header) can. Regression
tests: `tests/test_api.py::test_cors_allows_the_vite_dev_origin` and
`::test_cors_rejects_an_unlisted_origin`.
