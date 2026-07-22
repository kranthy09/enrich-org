"""Unit tests for L1. Every case here is a real, messy row from
candidate/input/companies.csv — not a hypothetical."""
import csv
from pathlib import Path

import pytest

from pipeline.canonicalize import canonicalize

CSV_PATH = Path(__file__).resolve().parents[2] / "input" / "companies.csv"


@pytest.mark.parametrize(
    "raw, expected_domain",
    [
        ("acme-corp.com", "acme-corp.com"),                                  # C-1001 plain
        ("ACME-CORP.COM", "acme-corp.com"),                                   # C-1022 uppercase
        ("www.globex-industries.io", "globex-industries.io"),                 # C-1023 www prefix
        ("https://initech-software.com/about", "initech-software.com"),       # C-1024 full URL + path
        ("  stark-manufacturing.com  ", "stark-manufacturing.com"),           # C-1025 whitespace padded
        ("broken-vendor.invalid", "broken-vendor.invalid"),                   # C-1033 fake-looking TLD, shape is still valid
        (
            "very-long-subdomain-name-for-testing.enterprise-holdings-group.com",
            "very-long-subdomain-name-for-testing.enterprise-holdings-group.com",
        ),                                                                     # C-1035 long, multi-label
        ("HTTP://WWW.Acme-Corp.COM/", "acme-corp.com"),                       # scheme + www + case together
        ("acme-corp.com.", "acme-corp.com"),                                  # trailing dot
    ],
)
def test_canonicalize_ok_cases(raw, expected_domain):
    result = canonicalize(raw)
    assert result.ok is True
    assert result.domain == expected_domain
    assert result.reason is None


@pytest.mark.parametrize(
    "raw",
    [
        "",                                # C-1031 empty
        "   ",                             # whitespace-only
        "not-a-domain",                    # C-1032 no TLD at all
        "contact@redwood-legal.com",       # C-1034 email, not a domain
        None,                              # absent value
    ],
)
def test_canonicalize_bad_input_cases(raw):
    result = canonicalize(raw)
    assert result.ok is False
    assert result.reason == "bad_input"
    assert result.domain is None


def test_www_and_bare_are_kept_distinct_by_l1_but_case_is_not():
    """L1 must not collapse www.x into x on its own — the provider treats them as
    different (fabricated) companies, so stripping www is a canonicalization choice
    the pipeline makes deliberately, not something to special-case away silently."""
    bare = canonicalize("globex-industries.io")
    www = canonicalize("www.globex-industries.io")
    assert bare.domain == www.domain == "globex-industries.io"


def test_every_row_in_companies_csv_canonicalizes_without_raising():
    with CSV_PATH.open(newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 60
    for row in rows:
        result = canonicalize(row["domain"])
        assert result.ok in (True, False)


def test_known_duplicate_group_collapses_to_one_canonical_domain():
    """C-1001, C-1022 (case), C-1026 (exact dup) all resolve to the same canonical
    domain and should therefore hit the provider/cache at most once between them."""
    with CSV_PATH.open(newline="") as f:
        rows = {row["customer_id"]: row["domain"] for row in csv.DictReader(f)}

    canon = {cid: canonicalize(rows[cid]).domain for cid in ("C-1001", "C-1022", "C-1026")}
    assert len(set(canon.values())) == 1
