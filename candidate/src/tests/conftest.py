"""A tiny fake HTTP provider for tests that need real sockets (the runner
resume test) without depending on candidate/provider/server.py — keeps tests
fast, offline, and in full control of failure injection."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse, parse_qs

import pytest


class _CountingHandler(BaseHTTPRequestHandler):
    # class-level so the test can read it after the server thread handled requests
    call_counts: dict[str, int] = {}
    always_fail_domains: set[str] = set()

    def do_GET(self):  # noqa: N802 - stdlib API name
        parsed = urlparse(self.path)
        if parsed.path != "/v1/enrich":
            self.send_response(404)
            self.end_headers()
            return
        domain = parse_qs(parsed.query).get("domain", [None])[0]
        _CountingHandler.call_counts[domain] = _CountingHandler.call_counts.get(domain, 0) + 1

        if domain in _CountingHandler.always_fail_domains:
            body = json.dumps({"error": "upstream_error", "message": "backend unavailable"}).encode()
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

    def log_message(self, fmt, *args):  # silence stdlib access logs
        pass


@pytest.fixture
def fake_provider():
    _CountingHandler.call_counts = {}
    _CountingHandler.always_fail_domains = set()
    server = HTTPServer(("127.0.0.1", 0), _CountingHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    try:
        yield {
            "base_url": f"http://127.0.0.1:{port}",
            "call_counts": _CountingHandler.call_counts,
            "always_fail_domains": _CountingHandler.always_fail_domains,
        }
    finally:
        server.shutdown()
        thread.join(timeout=2)
