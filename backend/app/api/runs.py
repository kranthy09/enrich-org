"""POST /runs, GET /runs, GET /runs/{id}, GET /runs/{id}/domains. Thin by
design: every handler parses the request, calls into `deps`/`pipeline`/
`storage`, and returns a Pydantic model — no business logic lives here.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response

from app.deps import AppState
from app.loader import load_rows_from_csv, rows_from_domains
from app.models.api import (
    ConfidenceCheckOut,
    DomainTrace,
    DriftCheckOut,
    EchoCheckOut,
    FabricationCheckOut,
    L1Trace,
    L2Trace,
    L3Trace,
    RunRequest,
    RunSummary,
)
from app.models.enrichment import EnrichmentResult, Outcome, ReasonCode
from app.pipeline.canonicalize import canonicalize
from app.pipeline.runner import Runner
from app.pipeline.validate import validate as run_l3_validate

router = APIRouter()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _state(request: Request) -> AppState:
    return request.app.state.core


def _execute_run(state: AppState, run_id: str, rows: list[dict]) -> None:
    handle = state.run_handles[run_id]

    def on_result(result: EnrichmentResult) -> None:
        handle.publish(result.model_dump(mode="json"))

    runner = Runner(state.settings, state.checkpoint, state.cache, state.client, on_result=on_result)
    try:
        runner.run(run_id, rows)
    finally:
        state.checkpoint.finish_run(run_id, _now())
        state.finish(run_id)


@router.post("/runs", response_model=RunSummary, status_code=202)
def create_run(body: RunRequest, background_tasks: BackgroundTasks, request: Request) -> RunSummary:
    state = _state(request)

    if body.domains:
        rows = rows_from_domains(body.domains)
        input_path = "<ad-hoc>"
    else:
        input_path = body.input_path or str(state.settings.default_input_path)
        try:
            rows = load_rows_from_csv(Path(input_path))
        except FileNotFoundError as exc:
            raise HTTPException(status_code=400, detail=f"input file not found: {input_path}") from exc

    run_id = uuid.uuid4().hex
    handle = state.try_start(run_id)
    if handle is None:
        raise HTTPException(
            status_code=409,
            detail=f"run {state.active_run_id} is already in progress; Phase 1 runs one at a time",
        )

    started_at = _now()
    state.checkpoint.start_run(run_id, started_at, input_path, len(rows))
    background_tasks.add_task(_execute_run, state, run_id, rows)

    return RunSummary(
        run_id=run_id,
        started_at=started_at,
        finished_at=None,
        total=len(rows),
        valid=0,
        flagged=0,
        rejected=0,
        failed=0,
        reason_breakdown={},
    )


@router.get("/runs", response_model=list[RunSummary])
def list_runs(request: Request) -> list[RunSummary]:
    return [RunSummary(**s) for s in _state(request).checkpoint.list_runs()]


@router.get("/runs/{run_id}", response_model=RunSummary)
def get_run(run_id: str, request: Request) -> RunSummary:
    summary = _state(request).checkpoint.run_summary(run_id)
    if summary is None:
        raise HTTPException(status_code=404, detail=f"no such run: {run_id}")
    return RunSummary(**summary)


@router.get("/runs/{run_id}/domains", response_model=list[EnrichmentResult])
def get_run_domains(
    run_id: str,
    request: Request,
    outcome: Outcome | None = None,
    reason: ReasonCode | None = None,
) -> list[EnrichmentResult]:
    state = _state(request)
    if not state.checkpoint.run_exists(run_id):
        raise HTTPException(status_code=404, detail=f"no such run: {run_id}")
    return state.checkpoint.get_results(
        run_id,
        outcome=outcome.value if outcome else None,
        reason=reason.value if reason else None,
    )


@router.get("/runs/{run_id}/domains/{customer_id}/raw")
def get_domain_raw(run_id: str, customer_id: str, request: Request) -> Response:
    """The verbatim provider body for one domain — the audit trail that made
    Finding 4's schema drift provable in the first place, previously reachable
    only by SSHing into the backend host and reading `raw_ref` off disk by
    hand. Returned as-is (not re-validated against our own schema): the whole
    point is seeing exactly what the vendor sent, drift and all.
    """
    state = _state(request)
    result = state.checkpoint.get_result(run_id, customer_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"no such domain in run: {customer_id}")
    if result.raw_ref is None:
        raise HTTPException(
            status_code=404,
            detail=(
                f"no raw body archived for {customer_id} (reason={result.reason.value}) — "
                "the provider was never called, or never returned a body to persist"
            ),
        )
    path = Path(result.raw_ref)
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"raw archive file missing on disk: {result.raw_ref}")
    return Response(content=path.read_text(), media_type="application/json")


_ERROR_STATUS_MAP = {
    "not_found": 404,
    "upstream_error": 502,
    "missing_domain": 400,
    "rate_limited": 429,
}

# Reason codes that only ever come out of validate() itself — every other
# reason is decided by L1 (bad_input) or L2 short-circuiting before a body
# ever reaches L3 (see get_domain_trace).
_L3_REASONS = {"ok", "low_confidence", "schema_drift", "echo_mismatch", "fabricated", "parse_error"}


def _infer_http_status(raw_text: str | None, reason: str) -> tuple[int | None, str]:
    """L2 never stored the literal status code — this reconstructs it from
    the one piece of hard evidence we do keep, the archived body itself,
    rather than guessing. Only falls back to reasoning about the reason code
    when there's no body to read at all (a call that never completed)."""
    if raw_text is None:
        if reason == "circuit_open":
            return None, "circuit breaker was open — the call was never made"
        if reason == "timeout":
            return None, "the request timed out before any status was received"
        return None, "no raw body was archived for this domain"
    try:
        payload = json.loads(raw_text)
    except (json.JSONDecodeError, TypeError):
        return None, "the archived body did not parse as JSON"
    error = payload.get("error") if isinstance(payload, dict) else None
    if error in _ERROR_STATUS_MAP:
        return _ERROR_STATUS_MAP[error], f'inferred from the archived body: {{"error": "{error}"}}'
    if error is not None:
        return None, f"archived body has an unrecognized error field: {error!r}"
    return 200, "inferred: the archived body has no error field and matches a normal record"


@router.get("/runs/{run_id}/domains/{customer_id}/trace", response_model=DomainTrace)
def get_domain_trace(run_id: str, customer_id: str, request: Request) -> DomainTrace:
    """Reconstructs what each layer did for one domain — not from a stored
    trace (nothing needed to be recorded ahead of time), but by re-deriving
    it: L1 (canonicalize) is pure, so it's just re-run on `input_domain`; L3
    (validate) is pure given `(canonical_domain, raw_body, settings)`, so
    it's re-run fresh against the already-archived raw body; L2's status is
    read off that same archived body's shape (see `_infer_http_status`). The
    only things read from storage are what genuinely can't be re-derived:
    `attempts` and whether the raw archive has a body at all.
    """
    state = _state(request)
    result = state.checkpoint.get_result(run_id, customer_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"no such domain in run: {customer_id}")

    canon = canonicalize(result.input_domain)
    l1 = L1Trace(
        input_domain=result.input_domain,
        ok=canon.ok,
        canonical_domain=canon.domain,
        reason=canon.reason,
    )

    raw_text: str | None = None
    if result.raw_ref is not None:
        path = Path(result.raw_ref)
        if path.exists():
            raw_text = path.read_text()

    reason_value = result.reason.value
    served_from_cache = result.attempts == 0 and reason_value not in ("bad_input", "circuit_open")
    http_status, status_source = _infer_http_status(raw_text, reason_value)
    l2 = L2Trace(
        reached=reason_value != "bad_input",
        served_from_cache=served_from_cache,
        attempts=result.attempts,
        http_status=http_status,
        status_source=status_source,
        raw_available=raw_text is not None,
    )

    # L3 only actually ran, in the real pipeline, when L2 came back "ok" —
    # e.g. a not_found or rate_limited row never reaches validate() at all
    # (runner.py short-circuits on `not call.ok`), even though a raw body may
    # still be archived (a 404's error body, say). Re-running validate() on
    # that body anyway would fabricate a trace the real run never produced —
    # so "reached" mirrors the reason code's own layer, not "is there a body."
    if reason_value == "bad_input":
        l3 = L3Trace(reached=False, decision="L1 rejected the input before any provider call was made")
    elif reason_value not in _L3_REASONS:
        l3 = L3Trace(
            reached=False,
            decision=f"L2 returned a terminal outcome (reason: {reason_value}) before any body reached L3",
        )
    elif raw_text is None or canon.domain is None:
        # Shouldn't happen for an L3 reason in practice, but fail honestly
        # rather than silently pretending L3 ran without a body to show for it.
        l3 = L3Trace(reached=False, decision="no archived body available to re-validate")
    else:
        outcome_check = run_l3_validate(canon.domain, raw_text, state.settings)
        t = outcome_check.trace
        l3 = L3Trace(
            reached=True,
            parse_ok=t.parse_ok,
            parse_error=t.parse_error,
            echo=EchoCheckOut(**vars(t.echo)) if t.echo else None,
            fabrication=FabricationCheckOut(**vars(t.fabrication)) if t.fabrication else None,
            drift=DriftCheckOut(**vars(t.drift)) if t.drift else None,
            confidence=ConfidenceCheckOut(**vars(t.confidence)) if t.confidence else None,
            decision=t.decision,
        )

    return DomainTrace(
        customer_id=result.customer_id,
        input_domain=result.input_domain,
        l1=l1,
        l2=l2,
        l3=l3,
        outcome=result.outcome.value,
        reason=result.reason.value,
    )
