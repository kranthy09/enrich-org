# frontend — Phase 2 control room

React + TypeScript control room over the Phase 1 API. Five views: Runs, Run
Detail, Health, Logs, Metrics — see `docs/blueprints/Structure.md` for the
target layout this follows.

## Setup

Needs Node ≥ 20.19 or ≥ 22.12 (Vite 8's requirement) — the ambient system
Node is v16, so use nvm:

```bash
cd frontend
nvm use 24   # or any installed version satisfying the range above
npm install --legacy-peer-deps   # openapi-typescript's peer range lags this project's TS version
```

## Run it

Needs the provider and backend running first:

```bash
# terminal 1
python3 ../candidate/provider/server.py
# terminal 2
cd ../backend && source .venv/bin/activate && uvicorn app.main:app --port 8000
# terminal 3
cd frontend && npm run dev
```

Open http://127.0.0.1:5173.

## Regenerating types.gen.ts

`src/api/types.gen.ts` is generated from the backend's live OpenAPI schema —
never hand-edited. Regenerate after any backend contract change:

```bash
curl -s http://127.0.0.1:8000/openapi.json -o /tmp/openapi.json
npx openapi-typescript /tmp/openapi.json -o src/api/types.gen.ts
```

## Design notes

- Outcome/reason color and label come from exactly one place —
  `src/lib/outcome.ts` — consumed by every view and component. `valid` is
  the same green everywhere.
- Colors are the dataviz skill's fixed status palette (good/warning/serious/
  critical for valid/flagged/rejected/failed) and its single sequential blue
  for the reject-rate trend line. Status color is never shown without the
  icon + label alongside it.
- The reject-rate "trend" is computed run-over-run from `GET /runs`, since
  Phase 1 runs one job at a time — there's no intra-run time series yet.
  Tripwire threshold is 2× the trailing median once ≥3 runs exist, else a
  flat 30% placeholder.
- Filters on Run Detail and Logs live in the URL (`?outcome=&reason=`), which
  is what makes a Metrics reason-code row a real link to a pre-filtered Logs
  view rather than a client-side-only filter. Run Detail's page number lives
  in the URL too (`?page=`), reset whenever a filter changes.
- No horizontal body scroll: `overflow-x: hidden` on `html`/`body`; wide
  tables scroll in their own `.table-scroll` container instead.
- **Run Detail rows expand** (`DomainDetailPanel.tsx`) into three things the
  table has no room for: the full `CompanyRecord` (the table only ever shows
  `confidence`), the raw provider response on demand
  (`GET .../domains/{id}/raw`), and a step-by-step trace of what L1, L2, and
  L3 each decided (`PipelineTrace.tsx`, backed by `GET .../domains/{id}/trace`).
  Both the raw and trace panels are lazy — fetched only when a user actually
  opens them, not for every row up front.

## FE↔BE connection gaps found and fixed

The first Phase 1/2 pass verified every backend endpoint with `curl` and
called it connected — but curl doesn't enforce CORS, and a browser does.
Three real gaps surfaced once "connect the frontend" was taken literally:

1. **No CORS on the backend at all.** Every `fetch`/`EventSource` call from
   `http://127.0.0.1:5173` to `http://127.0.0.1:8000` is a different origin;
   without `CORSMiddleware` the browser blocks it silently (or the POST's
   preflight `OPTIONS` 405s — this actually happened against the live
   server, visible in `backend`'s access log). Fixed in
   `backend/app/main.py` + `Settings.cors_origins`.
2. **Every request forced a CORS preflight, even plain GETs**, because
   `api/client.ts` always sent `Content-Type: application/json` regardless
   of whether there was a body. Fixed to only set it when `init.body` is
   present — GETs are now "simple" requests with no preflight round-trip.
3. **SSE error handling couldn't tell "the run finished" from "the
   connection dropped."** `EventSource` auto-retries a dropped connection by
   design; the original `onerror` handler called it `done` either way. Fixed
   in `useRunLogs` to check `readyState` — `CLOSED` means done, anything
   else means the browser is already retrying, surfaced in `LogsView` as a
   distinct "reconnecting" state rather than a false "stream closed."

## Known gap in this verification pass

I could not get a real rendered screenshot: headless Chromium (via
Playwright) needs system libraries (`libatk-1.0.so.0` and friends) that
aren't installed, and installing them needs `sudo`, which isn't available
non-interactively here. What **is** verified: `tsc -b` type-checks clean,
`npm run build` produces a working production bundle, and every view's data
hooks were checked against the real running backend (Phase 1's endpoints,
proven live in `backend/README.md`). Layout, theme-toggle appearance, and
hover states have **not** been visually confirmed. Since this machine has a
desktop environment, the fastest path to closing that gap is opening
http://127.0.0.1:5173 in a real browser yourself — or run
`sudo apt-get install -y libatk1.0-0 libatk-bridge2.0-0 libcups2 libxdamage1
libgbm1 libpango-1.0-0 libcairo2 libasound2` (or `npx playwright
install-deps`) once and I can screenshot it on request.
