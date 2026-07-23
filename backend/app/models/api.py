"""API response contracts — the seam that would become
frontend/src/api/types.gen.ts in Phase 2. Shapes match
docs/blueprints/Implementation.md §2 exactly; RunRequest is this file's
own addition (the blueprint doesn't pin down POST /runs's body shape beyond
"optional domain slice / input ref")."""
from __future__ import annotations

from pydantic import BaseModel

from app.models.enrichment import Outcome, ReasonCode


class RunRequest(BaseModel):
    input_path: str | None = None    # defaults to Settings.default_input_path
    domains: list[str] | None = None  # ad-hoc slice; overrides input_path if given


class RunSummary(BaseModel):
    run_id: str
    started_at: str
    finished_at: str | None
    total: int
    valid: int
    flagged: int
    rejected: int
    failed: int
    reason_breakdown: dict[str, int]


class MetricsSnapshot(BaseModel):
    run_id: str
    captured: int    # rows processed so far, any outcome
    trusted: int     # valid
    flagged: int
    discarded: int   # rejected + failed
    reject_rate: float
    reason_breakdown: dict[str, int]


class HealthStatus(BaseModel):
    provider_reachable: bool
    breaker_state: str
    queue_depth: int
    workers: int
    rate_budget_headroom: float


# --- GET /runs/{id}/domains/{customer_id}/trace -----------------------------
# Not from the original blueprint — added to answer "how did we get this
# result": each layer's contribution, reconstructed rather than newly
# recorded (see app/pipeline/validate.py and api/runs.py's trace endpoint for
# why nothing needed to be stored ahead of time to make this possible).


class L1Trace(BaseModel):
    input_domain: str
    ok: bool
    canonical_domain: str | None
    reason: str | None  # "bad_input" when not ok


class L2Trace(BaseModel):
    reached: bool               # False only when L1 rejected before any call
    served_from_cache: bool     # derivable: attempts==0 and not bad_input/circuit_open
    attempts: int
    http_status: int | None     # inferred, not stored — see status_source
    status_source: str          # how http_status was determined, in plain language
    raw_available: bool


class EchoCheckOut(BaseModel):
    sent_domain: str
    response_domain: str | None
    matched: bool


class FabricationCheckOut(BaseModel):
    expected_if_fabricated: str
    actual_company_name: str | None
    matched_signature: bool


class DriftCheckOut(BaseModel):
    known_fields: list[str]
    extra_fields: list[str]
    missing_fields: list[str]
    revenue_type_drift: bool
    drifted: bool


class ConfidenceCheckOut(BaseModel):
    value: float | None
    floor: float
    passed: bool


class L3Trace(BaseModel):
    reached: bool                              # False when L2 never returned a body
    parse_ok: bool | None = None
    parse_error: str | None = None
    echo: EchoCheckOut | None = None
    fabrication: FabricationCheckOut | None = None
    drift: DriftCheckOut | None = None
    confidence: ConfidenceCheckOut | None = None
    decision: str | None = None                # one-liner: which check fired


class DomainTrace(BaseModel):
    customer_id: str
    input_domain: str
    l1: L1Trace
    l2: L2Trace
    l3: L3Trace
    outcome: Outcome
    reason: ReasonCode
