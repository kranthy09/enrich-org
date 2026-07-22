"""L3 — normalize & validate. Turns a raw provider body into a trust decision.
Knows nothing about HTTP or rate limits; only ever sees a body string plus the
domain we sent it for.

Trust checks, in order, and what real probing (not the vendor docs) says about
each:

  - echo_mismatch: response.domain must equal what we sent. Expected to be a
    near-dead check (the provider lowercases and echoes consistently), but it
    earned its keep on the very first real run: for
    very-long-subdomain-name-for-testing.enterprise-holdings-group.com the
    provider echoes back "very-long-subdomain-name-for-t" — silently
    truncated to 30 characters. Everything else in the response (company
    name, address, confidence) is built from the *un*truncated domain, so
    this isn't a whole-record fabrication, just a truncated echo field — and
    the only reason it's visible at all is that we check the echo.

  - fabricated: the blueprint's signature is company_name == titlecase(domain
    label, hyphens as spaces) with no suffix. Probing ~15 domains — garbage
    ones (randomdomain1.com), and real-looking ones already in companies.csv
    (acme-corp.com, cyberdyne-systems.net) alike — found the provider *always*
    appends a corporate-suffix token (Ltd / Group / LLC / GmbH / Co. / ...) to
    that title-cased label. The exact-match signature therefore fires on
    ~zero responses from this vendor: it's a real check with a real blind
    spot, not a bug. See candidate/docs/INVESTIGATION.md for the full write-up
    — the corollary finding is that this vendor's synthetic data is templated
    across the board, so company_name shape can't discriminate real from
    fabricated for this vendor the way the spec assumed it would.

  - low_confidence: confidence is a documented 0-1 field, but probing found
    confidence values as high as 0.95 on pure-garbage domains invented on the
    spot (never seen by the provider before) — so confidence measures the
    provider's *self-reported* certainty, not correctness. The floor still
    catches genuinely low-confidence responses (globex-industries.io returns
    confidence 0.0 with a null company_name, every time); it just isn't the
    fabrication detector the spec implies it could be.

  - schema_drift: extra="allow" on ProviderResponse captures unknown fields.
    Confirmed live: northwind-logistics.com deterministically returns an
    undocumented "employees" field *and omits* the documented
    "employee_count" field — a real schema mismatch, not a hypothetical.
    A second, nastier variant: pennywise-retail.com and goldleaf-capital.com
    deterministically return annual_revenue_usd as a currency-formatted
    *string* ("$34.5M") instead of an int. A strictly-typed field would make
    the whole response fail as a parse_error; instead the type mismatch on
    that one field is itself treated as drift, and the field is dropped from
    the record rather than guess-parsed.
"""
from __future__ import annotations

import json
from dataclasses import dataclass

from config import Settings
from models.company import CompanyRecord
from models.enrichment import ReasonCode
from models.provider import ProviderResponse


@dataclass
class ValidationOutcome:
    ok: bool                   # True -> VALID or FLAGGED; False -> REJECTED
    flagged: bool
    reason: ReasonCode
    record: CompanyRecord | None


def _title_cased_label(domain: str) -> str:
    label = domain.split(".", 1)[0]
    return label.replace("-", " ").replace("_", " ").title()


def _looks_fabricated(response: ProviderResponse, sent_domain: str) -> bool:
    if not response.company_name:
        return False
    return response.company_name == _title_cased_label(sent_domain)


def validate(sent_domain: str, raw_body: str, settings: Settings) -> ValidationOutcome:
    try:
        payload = json.loads(raw_body)
    except (json.JSONDecodeError, TypeError):
        return ValidationOutcome(False, False, ReasonCode.PARSE_ERROR, None)

    try:
        response = ProviderResponse.model_validate(payload)
    except Exception:
        return ValidationOutcome(False, False, ReasonCode.PARSE_ERROR, None)

    if response.domain is not None and response.domain != sent_domain:
        return ValidationOutcome(False, False, ReasonCode.ECHO_MISMATCH, None)

    if _looks_fabricated(response, sent_domain):
        return ValidationOutcome(False, False, ReasonCode.FABRICATED, None)

    # Compare the raw payload's *keys* (not the parsed values — an Optional
    # field that's legitimately null and a field that's simply absent both
    # collapse to None once parsed) against the documented field set.
    known = response.known_fields()
    payload_keys = set(payload.keys()) if isinstance(payload, dict) else set()
    extra_fields = payload_keys - known - {"error"}
    missing_fields = known - payload_keys

    # A field present with the wrong *type* (e.g. annual_revenue_usd as
    # "$34.5M" instead of an int) is drift too, just not a key-level one —
    # don't silently guess-parse it, drop it from the record and flag.
    revenue = response.annual_revenue_usd
    revenue_type_drift = isinstance(revenue, str)
    revenue_value = None if revenue_type_drift else revenue

    drift = bool(extra_fields) or bool(missing_fields) or revenue_type_drift

    record = CompanyRecord(
        domain=response.domain or sent_domain,
        company_name=response.company_name,
        industry=response.industry,
        employee_count=response.employee_count,
        annual_revenue_usd=revenue_value,
        founded_year=response.founded_year,
        address=response.address,
        linkedin_url=response.linkedin_url,
        confidence=response.confidence,
        retrieved_at=response.retrieved_at,
    )

    if response.confidence is None or response.confidence < settings.confidence_floor:
        return ValidationOutcome(True, True, ReasonCode.LOW_CONFIDENCE, record)

    if drift:
        return ValidationOutcome(True, True, ReasonCode.SCHEMA_DRIFT, record)

    return ValidationOutcome(True, False, ReasonCode.OK, record)
