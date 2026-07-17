"""
Acme Data Provider — local mock service.

Run:
    python provider/server.py            # listens on http://127.0.0.1:8080

Zero dependencies. Python 3.9+.

See provider/API_DOCS.md for the API contract.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HOST = "127.0.0.1"
PORT = int(os.environ.get("PORT", "8080"))

# ---------------------------------------------------------------------------
# Deterministic fake company database.
#
# Every domain the provider has ever heard of maps to a stable company record
# derived from a hash of the domain. This keeps the provider reproducible
# across restarts without shipping a fixture file.
# ---------------------------------------------------------------------------

INDUSTRIES = [
    "Logistics", "SaaS", "Manufacturing", "Retail", "Healthcare",
    "Financial Services", "Construction", "Hospitality", "Education", "Energy",
]

CITIES = [
    ("Austin", "TX", "US"), ("Denver", "CO", "US"), ("Portland", "OR", "US"),
    ("Bristol", "England", "GB"), ("Leeds", "England", "GB"),
    ("Toronto", "ON", "CA"), ("Dublin", "Leinster", "IE"),
    ("Munich", "Bayern", "DE"), ("Lyon", "ARA", "FR"), ("Perth", "WA", "AU"),
]

SUFFIXES = ["Inc.", "LLC", "Ltd", "GmbH", "Group", "Holdings", "Co."]


def _seed(domain: str) -> int:
    return int(hashlib.sha256(domain.encode("utf-8")).hexdigest()[:12], 16)


def _titleize(domain: str) -> str:
    stem = domain.split(".")[0]
    words = [w for w in stem.replace("_", "-").split("-") if w]
    return " ".join(w.capitalize() for w in words) or stem


def build_company(domain: str) -> dict:
    """Stable record for a domain. Pure function of the domain string."""
    rng = random.Random(_seed(domain))
    city, region, country = rng.choice(CITIES)
    founded = rng.randint(1972, 2021)
    employees = rng.choice([4, 11, 27, 48, 96, 180, 340, 620, 1100, 2400, 5800])
    return {
        "domain": domain,
        "company_name": f"{_titleize(domain)} {rng.choice(SUFFIXES)}",
        "industry": rng.choice(INDUSTRIES),
        "employee_count": employees,
        "annual_revenue_usd": employees * rng.randint(80_000, 240_000),
        "founded_year": founded,
        "address": {
            "street": f"{rng.randint(1, 4800)} {rng.choice(['Oak', 'Main', 'Cedar', 'Kings', 'Mill'])} {rng.choice(['St', 'Ave', 'Rd', 'Way'])}",
            "city": city,
            "region": region,
            "country": country,
            "postal_code": f"{rng.randint(10000, 99999)}",
        },
        "linkedin_url": f"https://www.linkedin.com/company/{domain.split('.')[0]}",
        "confidence": round(rng.uniform(0.62, 0.99), 2),
        "retrieved_at": None,  # filled per-response
    }


# ---------------------------------------------------------------------------
# Behaviour engine.
#
# NOTE TO SELF (provider team): the flags below model the real upstream's
# quirks. Do not "fix" them here — the pipeline is supposed to survive them.
# ---------------------------------------------------------------------------

KNOWN_UNKNOWN = {
    # Genuinely not in the provider's index. Always 404.
    "quietfield-holdings.com",
    "nonexistent-vendor-xyz.com",
}

# Transient miss: 404 for the first N lookups, then found.
TRANSIENT_404 = {"phantom-works.co": 3}

# Returns a *different* employee_count / revenue on every single call.
NONDETERMINISTIC = {"flux-dynamics.io"}

# Returns `employees` instead of `employee_count` (upstream schema drift).
SCHEMA_DRIFT = {"northwind-logistics.com", "bluepeak-analytics.io"}

# Takes ~45s to respond.
VERY_SLOW = {"slowloris-systems.com": 45.0}

# Moderately slow (2-6s) — enough to matter at volume.
SLOW_ISH = {"tortoise-freight.com": 6.0, "molasses-media.co": 3.5}

# Serves a snapshot frozen at process start for the first 5 minutes.
STALE_FOR_5_MIN = {"cachedrock-partners.com"}

# annual_revenue_usd comes back as a display string, not a number.
REVENUE_AS_STRING = {"pennywise-retail.com", "goldleaf-capital.com"}

_start_time = time.time()
_transient_counts: dict[str, int] = {}
_lock = threading.Lock()

# Documented rate limit is 100 req/s (see API_DOCS.md). Reality:
_REAL_RATE_LIMIT_PER_SEC = 60
_request_times: deque[float] = deque()

_DOMAIN_ECHO_MAX_LEN = 30  # longer domains get silently truncated in the echo


def _rate_limited() -> bool:
    now = time.time()
    with _lock:
        while _request_times and now - _request_times[0] > 1.0:
            _request_times.popleft()
        if len(_request_times) >= _REAL_RATE_LIMIT_PER_SEC:
            return True
        _request_times.append(now)
        return False


def _iso_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def enrich(domain) -> tuple[int, dict, dict]:
    """Return (status_code, body, extra_headers) for a single domain lookup."""
    headers: dict[str, str] = {}

    if not isinstance(domain, str):
        return 400, {"error": "invalid_domain", "message": "domain must be a string"}, headers

    key = domain.strip().lower()

    if not key:
        return 400, {"error": "missing_domain", "message": "domain is required"}, headers

    if key in KNOWN_UNKNOWN:
        return 404, {"error": "not_found", "domain": domain}, headers

    if key in TRANSIENT_404:
        with _lock:
            seen = _transient_counts.get(key, 0)
            _transient_counts[key] = seen + 1
        if seen < TRANSIENT_404[key]:
            return 404, {"error": "not_found", "domain": domain}, headers

    if key in VERY_SLOW:
        time.sleep(VERY_SLOW[key])
    elif key in SLOW_ISH:
        time.sleep(SLOW_ISH[key])
    else:
        time.sleep(random.uniform(0.03, 0.22))  # normal upstream jitter

    h = _seed(key)

    # ~2% of *calls* (not domains) blip. Transient: a retry succeeds.
    if random.random() < 0.02:
        return 502, {"error": "upstream_error", "message": "provider backend unavailable"}, headers

    record = build_company(key)
    record["retrieved_at"] = _iso_now()

    if key in STALE_FOR_5_MIN and (time.time() - _start_time) < 300:
        record["retrieved_at"] = time.strftime(
            "%Y-%m-%dT%H:%M:%SZ", time.gmtime(_start_time - 86400)
        )
        headers["X-Cache"] = "HIT"

    if key in NONDETERMINISTIC:
        record["employee_count"] = random.randint(50, 5000)
        record["annual_revenue_usd"] = record["employee_count"] * random.randint(80_000, 240_000)
        record["confidence"] = round(random.uniform(0.3, 0.99), 2)

    # ~5%: a 200 with a null company_name. Upstream calls this "partial coverage".
    if h % 20 == 0:
        record["company_name"] = None
        record["confidence"] = 0.0

    # ~14%: address object omitted entirely.
    if h % 7 == 0:
        record.pop("address", None)

    if key in SCHEMA_DRIFT:
        record["employees"] = record.pop("employee_count")

    if key in REVENUE_AS_STRING:
        record["annual_revenue_usd"] = f"${record['annual_revenue_usd'] / 1_000_000:.1f}M"

    # The echoed domain is silently truncated past 30 chars.
    if len(record["domain"]) > _DOMAIN_ECHO_MAX_LEN:
        record["domain"] = record["domain"][:_DOMAIN_ECHO_MAX_LEN]

    return 200, record, headers


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # quieter console
        pass

    def _send(self, status: int, body: dict, headers: dict | None = None):
        payload = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(payload)

    def _guard(self, fn):
        """Any unhandled error must still produce an HTTP response.

        Without this, an exception inside a handler lets socketserver close the
        socket with no status line — the caller sees a connection reset and the
        console prints a traceback containing local filesystem paths.
        """
        try:
            fn()
        except Exception:
            try:
                self._send(500, {"error": "internal_error"})
            except Exception:
                pass

    def do_GET(self):
        self._guard(self._handle_get)

    def do_POST(self):
        self._guard(self._handle_post)

    def _handle_get(self):
        parsed = urlparse(self.path)

        if parsed.path == "/health":
            self._send(200, {"status": "ok", "uptime_s": round(time.time() - _start_time, 1)})
            return

        if parsed.path != "/v1/enrich":
            self._send(404, {"error": "unknown_endpoint", "path": parsed.path})
            return

        if _rate_limited():
            # Retry-After is present only about half the time. Upstream bug.
            extra = {"Retry-After": "1"} if random.random() < 0.5 else {}
            self._send(429, {"error": "rate_limited", "message": "too many requests"}, extra)
            return

        params = parse_qs(parsed.query)
        domain = (params.get("domain") or [""])[0]
        status, body, headers = enrich(domain)
        self._send(status, body, headers)

    def _handle_post(self):
        parsed = urlparse(self.path)
        if parsed.path != "/v1/enrich/batch":
            self._send(404, {"error": "unknown_endpoint", "path": parsed.path})
            return

        if _rate_limited():
            extra = {"Retry-After": "1"} if random.random() < 0.5 else {}
            self._send(429, {"error": "rate_limited", "message": "too many requests"}, extra)
            return

        length = int(self.headers.get("Content-Length") or 0)
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            self._send(400, {"error": "bad_json"})
            return

        domains = payload.get("domains") or []
        if not isinstance(domains, list) or len(domains) > 25:
            self._send(400, {"error": "invalid_request", "message": "domains must be a list of <=25"})
            return
        if not all(isinstance(d, str) for d in domains):
            self._send(400, {"error": "invalid_request", "message": "domains must all be strings"})
            return

        results = []
        for d in domains:
            status, body, _ = enrich(d)
            results.append(body if status == 200 else {"domain": d, "error": body.get("error")})

        # Results come back in whatever order the upstream shards answered in.
        random.shuffle(results)
        self._send(200, {"results": results})


def main():
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Acme Data Provider listening on http://{HOST}:{PORT}")
    print("  GET  /v1/enrich?domain=example.com")
    print("  POST /v1/enrich/batch   {\"domains\": [...]}")
    print("  GET  /health")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nshutting down")
        server.shutdown()


if __name__ == "__main__":
    main()
