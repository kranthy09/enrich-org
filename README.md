# Orbital — Data Platform Take-Home

This is the take-home exercise for **Senior Software Engineer, Data Platform** at
Orbital.

## Start here

**→ [`candidate/README.md`](candidate/README.md)** — the exercise, the
deliverables, and how it's scored.

```bash
git clone https://github.com/careerswithorbital/data-platform-takehome
cd data-platform-takehome
python candidate/provider/server.py        # the mock provider, no dependencies
curl "http://127.0.0.1:8080/v1/enrich?domain=acme-corp.com"
```

## What's in here

| Path | What |
| ---- | ---- |
| `candidate/README.md` | **The exercise.** Read this first. |
| `candidate/provider/` | A mock enrichment provider you run locally, plus its API docs. |
| `candidate/input/` | The companies to enrich. |
| `candidate/docs/` | Templates for your written deliverables. |
| `candidate/src/` | Your code goes here. |
| `make_candidate_zip.sh` | How we package this for sending. You can ignore it. |

## What we're actually looking for

Roughly a third of this is building the pipeline. The rest is what you *notice*
while building it, and what you'd do about it in production.

Use any AI tooling you like — we do, daily, and we're not testing whether you can
type from memory. We're testing judgment, and the exercise is designed so that
judgment is what gets measured.

Questions about the exercise are welcome and count in your favour:
**anunay@withorbital.com**
