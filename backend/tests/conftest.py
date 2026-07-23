"""Fake HTTP provider (same approach as candidate/src/tests/conftest.py) plus
a TestClient wired to a fresh AppState per test, so tests don't share SQLite
state or a rate-limited real provider.
"""
from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


class _CountingHandler(BaseHTTPRequestHandler):
    call_counts: dict[str, int] = {}
    always_fail_domains: set[str] = set()
    not_found_domains: set[str] = set()
    slow_domains: dict[str, float] = {}

    def do_GET(self):  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            body = b'{"status": "ok"}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if parsed.path != "/v1/enrich":
            self.send_response(404)
            self.end_headers()
            return
        domain = parse_qs(parsed.query).get("domain", [None])[0]
        _CountingHandler.call_counts[domain] = _CountingHandler.call_counts.get(domain, 0) + 1

        if domain in _CountingHandler.slow_domains:
            time.sleep(_CountingHandler.slow_domains[domain])

        if domain in _CountingHandler.not_found_domains:
            body = json.dumps({"error": "not_found"}).encode()
            self.send_response(404)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if domain in _CountingHandler.always_fail_domains:
            body = json.dumps({"error": "upstream_error"}).encode()
            self.send_response(502)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        payload = {
            "domain": domain,
            "company_name": f"{domain.split('.')[0].title()} Test Co",
            "industry": "Testing",
            "employee_count": 10,
            "annual_revenue_usd": 100000,
            "founded_year": 2020,
            "address": None,
            "linkedin_url": None,
            "confidence": 0.95,
            "retrieved_at": "2026-01-01T00:00:00Z",
        }
        body = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        pass


@pytest.fixture
def fake_provider():
    _CountingHandler.call_counts = {}
    _CountingHandler.always_fail_domains = set()
    _CountingHandler.not_found_domains = set()
    _CountingHandler.slow_domains = {}
    server = HTTPServer(("127.0.0.1", 0), _CountingHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    try:
        yield {
            "base_url": f"http://127.0.0.1:{port}",
            "call_counts": _CountingHandler.call_counts,
            "always_fail_domains": _CountingHandler.always_fail_domains,
            "not_found_domains": _CountingHandler.not_found_domains,
            "slow_domains": _CountingHandler.slow_domains,
        }
    finally:
        server.shutdown()
        thread.join(timeout=2)


@pytest.fixture
def client(tmp_path, fake_provider):
    settings = Settings(
        provider_base_url=fake_provider["base_url"],
        max_retries=1,
        request_timeout_seconds=2.0,
        breaker_threshold=1000,
        state_dir=tmp_path / "var",
    )
    app = create_app(settings)
    with TestClient(app) as c:
        yield c
