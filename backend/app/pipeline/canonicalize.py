"""L1 — canonicalize. Pure function, no I/O.

Grounded in provider probing (see candidate/docs/INVESTIGATION.md):
  - matching is case-insensitive, so casing must be normalized before the call
    or 'ACME-CORP.COM' and 'acme-corp.com' are silently treated as different work.
  - 'www.x' resolves to a *different, fabricated* company than 'x' — the provider
    does no normalization on its side — so www must be stripped on ours, before
    the call, not patched up after the fact.
  - the provider fabricates a plausible 200 for garbage input instead of 404ing,
    so shape validation has to happen here; we can't rely on the provider to
    reject bad input for us.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

# One or more DNS labels (letters/digits/hyphen, not starting/ending with '-'),
# dot-separated, ending in an alphabetic TLD of at least 2 chars.
_DOMAIN_RE = re.compile(
    r"^(?!-)[a-z0-9-]{1,63}(?<!-)(\.(?!-)[a-z0-9-]{1,63}(?<!-))*\.[a-z]{2,}$"
)


@dataclass(frozen=True)
class CanonResult:
    ok: bool
    domain: str | None = None
    reason: str | None = None  # "bad_input" when not ok


def canonicalize(raw: str) -> CanonResult:
    if raw is None:
        return CanonResult(ok=False, reason="bad_input")

    value = raw.strip().lower()
    if not value:
        return CanonResult(ok=False, reason="bad_input")

    if "://" in value:
        value = urlsplit(value).netloc
    elif "/" in value:
        # bare "host/path" with no scheme
        value = value.split("/", 1)[0]

    if "@" in value:
        return CanonResult(ok=False, reason="bad_input")

    if value.startswith("www."):
        value = value[len("www."):]

    value = value.rstrip(".")

    if not _DOMAIN_RE.match(value):
        return CanonResult(ok=False, reason="bad_input")

    return CanonResult(ok=True, domain=value)
