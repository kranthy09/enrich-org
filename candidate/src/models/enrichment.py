"""The pipeline's own contract: every domain we touch ends up as exactly one
EnrichmentResult, in exactly one Outcome, with a ReasonCode explaining why."""
from __future__ import annotations

from enum import Enum

from pydantic import BaseModel

from .company import CompanyRecord


class Outcome(str, Enum):
    VALID = "valid"
    FLAGGED = "flagged"
    REJECTED = "rejected"
    FAILED = "failed"


class ReasonCode(str, Enum):
    OK = "ok"
    BAD_INPUT = "bad_input"
    ECHO_MISMATCH = "echo_mismatch"
    FABRICATED = "fabricated"
    LOW_CONFIDENCE = "low_confidence"
    SCHEMA_DRIFT = "schema_drift"
    RATE_LIMITED = "rate_limited"
    UPSTREAM = "upstream"
    TIMEOUT = "timeout"
    CIRCUIT_OPEN = "circuit_open"
    CLIENT_ERROR = "client_error"
    PARSE_ERROR = "parse_error"
    NOT_FOUND = "not_found"
    UNEXPECTED_STATUS = "unexpected_status"


class EnrichmentResult(BaseModel):
    customer_id: str
    input_domain: str                       # exactly what the CSV had
    canonical_domain: str | None = None      # after L1
    outcome: Outcome
    reason: ReasonCode
    attempts: int = 0
    record: CompanyRecord | None = None      # populated when valid/flagged
    raw_ref: str | None = None               # pointer into raw archive
    updated_at: str
