"""Unit tests for L3. The drift and low-confidence fixtures are real captured
response bodies from probing the provider (see candidate/docs/INVESTIGATION.md);
the echo-mismatch and fabricated fixtures are synthetic because the live
provider never actually produces either shape (see validate.py's docstring for
why the fabrication signature in particular doesn't fire against this vendor).
"""
import json

from config import SETTINGS
from models.enrichment import ReasonCode
from pipeline.validate import validate

# Real captured shape, confidence bumped above the floor to isolate the
# "otherwise-clean response" case from the (very real, see below) low-confidence
# case — acme-corp.com's actual live confidence is 0.65, which is its own test.
ACME_OK = json.dumps({
    "domain": "acme-corp.com",
    "company_name": "Acme Corp Group",
    "industry": "Energy",
    "employee_count": 4,
    "annual_revenue_usd": 413132,
    "founded_year": 1989,
    "address": {"street": "3380 Mill Rd", "city": "Leeds", "region": "England",
                "country": "GB", "postal_code": "54981"},
    "linkedin_url": "https://www.linkedin.com/company/acme-corp",
    "confidence": 0.90,
    "retrieved_at": "2026-07-22T20:43:09Z",
})

# The exact live confidence the provider actually returned for acme-corp.com.
ACME_LIVE_CONFIDENCE = 0.65

# Captured live: employee_count is absent, an undocumented "employees" field
# is present instead. Confidence bumped above the floor to isolate the drift
# signal — the real body has confidence 0.67, which trips low_confidence
# first per the spec's check order (see test below for that combined case).
NORTHWIND_DRIFT = json.dumps({
    "domain": "northwind-logistics.com",
    "company_name": "Northwind Logistics Group",
    "industry": "Healthcare",
    "annual_revenue_usd": 514562400,
    "founded_year": 1995,
    "address": {"street": "1020 Oak Way", "city": "Portland", "region": "OR",
                "country": "US", "postal_code": "96157"},
    "linkedin_url": "https://www.linkedin.com/company/northwind-logistics",
    "confidence": 0.85,
    "retrieved_at": "2026-07-22T20:43:29Z",
    "employees": 2400,
})

# The exact live body: drift AND low confidence both apply.
NORTHWIND_DRIFT_AND_LOW_CONFIDENCE = NORTHWIND_DRIFT.replace('"confidence": 0.85', '"confidence": 0.67')

# Captured live: null name, zero confidence, otherwise complete and on-schema.
GLOBEX_LOW_CONFIDENCE = json.dumps({
    "domain": "globex-industries.io",
    "company_name": None,
    "industry": "Retail",
    "employee_count": 4,
    "annual_revenue_usd": 448588,
    "founded_year": 1991,
    "address": {"street": "2027 Cedar Ave", "city": "Bristol", "region": "England",
                "country": "GB", "postal_code": "79529"},
    "linkedin_url": "https://www.linkedin.com/company/globex-industries",
    "confidence": 0.0,
    "retrieved_at": "2026-07-22T20:43:28Z",
})


def test_valid_response_passes_through():
    outcome = validate("acme-corp.com", ACME_OK, SETTINGS)
    assert outcome.ok is True
    assert outcome.flagged is False
    assert outcome.reason == ReasonCode.OK
    assert outcome.record.company_name == "Acme Corp Group"


def test_schema_drift_flags_extra_and_missing_fields():
    outcome = validate("northwind-logistics.com", NORTHWIND_DRIFT, SETTINGS)
    assert outcome.ok is True
    assert outcome.flagged is True
    assert outcome.reason == ReasonCode.SCHEMA_DRIFT
    assert outcome.record.employee_count is None  # dropped: not part of our schema


def test_low_confidence_flags():
    outcome = validate("globex-industries.io", GLOBEX_LOW_CONFIDENCE, SETTINGS)
    assert outcome.ok is True
    assert outcome.flagged is True
    assert outcome.reason == ReasonCode.LOW_CONFIDENCE


def test_acme_corp_live_confidence_is_actually_below_the_floor():
    """Not a hypothetical: acme-corp.com's real, repeatable live confidence is
    0.65, below CONFIDENCE_FLOOR=0.70 — an ordinary-looking domain from our
    own input file gets flagged, which is exactly why confidence turned out
    not to be a reliable fabrication signal (see validate.py's docstring)."""
    body = ACME_OK.replace('"confidence": 0.9', f'"confidence": {ACME_LIVE_CONFIDENCE}')
    outcome = validate("acme-corp.com", body, SETTINGS)
    assert outcome.reason == ReasonCode.LOW_CONFIDENCE


def test_low_confidence_takes_priority_over_drift_when_both_apply():
    """northwind-logistics.com's real body has both problems at once. The spec
    checks confidence first, so that's the reason code that wins — the drift
    is real but doesn't get surfaced as the primary reason."""
    outcome = validate("northwind-logistics.com", NORTHWIND_DRIFT_AND_LOW_CONFIDENCE, SETTINGS)
    assert outcome.reason == ReasonCode.LOW_CONFIDENCE


def test_echo_mismatch_is_rejected():
    body = json.dumps({"domain": "totally-different.com", "confidence": 0.9})
    outcome = validate("acme-corp.com", body, SETTINGS)
    assert outcome.ok is False
    assert outcome.reason == ReasonCode.ECHO_MISMATCH
    assert outcome.record is None


def test_fabrication_signature_is_rejected():
    # Exact title-case-of-label, no suffix — the literal spec signature.
    body = json.dumps({"domain": "acme-corp.com", "company_name": "Acme Corp", "confidence": 0.9})
    outcome = validate("acme-corp.com", body, SETTINGS)
    assert outcome.ok is False
    assert outcome.reason == ReasonCode.FABRICATED
    assert outcome.record is None


def test_fabrication_signature_does_not_false_positive_on_suffixed_names():
    # This is the live-vendor shape: title-cased label *plus* a corporate
    # suffix. Confirmed by probing to be how ~all live responses look,
    # including ones for perfectly ordinary domains — so this must NOT trip
    # the fabrication check, or every response would be rejected.
    body = json.dumps({"domain": "acme-corp.com", "company_name": "Acme Corp Group", "confidence": 0.9})
    outcome = validate("acme-corp.com", body, SETTINGS)
    assert outcome.reason != ReasonCode.FABRICATED


def test_currency_string_revenue_is_drift_not_a_parse_error():
    """Captured live from pennywise-retail.com: annual_revenue_usd shows up as
    a formatted currency string instead of an int. That must not blow up the
    whole response as a parse_error — it's drift on one field, and the field
    itself is dropped rather than guess-parsed."""
    body = json.dumps({
        "domain": "pennywise-retail.com",
        "company_name": "Pennywise Retail GmbH",
        "annual_revenue_usd": "$34.5M",
        "confidence": 0.90,
    })
    outcome = validate("pennywise-retail.com", body, SETTINGS)
    assert outcome.ok is True
    assert outcome.reason == ReasonCode.SCHEMA_DRIFT
    assert outcome.record.annual_revenue_usd is None


def test_parse_error_on_malformed_body():
    outcome = validate("acme-corp.com", "{not json", SETTINGS)
    assert outcome.ok is False
    assert outcome.reason == ReasonCode.PARSE_ERROR
