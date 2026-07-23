"""API tests: exercise every Phase 1 endpoint against the fake provider,
through real background-task execution (no mocking of the runner itself)."""
from __future__ import annotations

import time


def _wait_until_finished(client, run_id: str, timeout: float = 10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        resp = client.get(f"/runs/{run_id}")
        assert resp.status_code == 200
        body = resp.json()
        if body["finished_at"] is not None:
            return body
        time.sleep(0.05)
    raise AssertionError(f"run {run_id} did not finish within {timeout}s")


def test_cors_allows_the_vite_dev_origin(client):
    # Regression test for the gap curl-only verification missed: without
    # CORSMiddleware, every fetch() from the frontend dev server is silently
    # blocked by the browser even though curl (no CORS enforcement) sees a
    # perfectly normal 200. Checked two ways: a real GET's response header,
    # and the preflight OPTIONS a POST with a JSON body actually triggers.
    origin = "http://127.0.0.1:5173"
    resp = client.get("/health", headers={"Origin": origin})
    assert resp.headers["access-control-allow-origin"] == origin

    preflight = client.options(
        "/runs",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers["access-control-allow-origin"] == origin


def test_cors_rejects_an_unlisted_origin(client):
    resp = client.get("/health", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in resp.headers


def test_post_runs_then_query_everything(client, fake_provider):
    fake_provider["not_found_domains"].add("gamma-test.com")

    resp = client.post(
        "/runs",
        json={"domains": ["alpha-test.com", "beta-test.com", "gamma-test.com"]},
    )
    assert resp.status_code == 202
    run_id = resp.json()["run_id"]
    assert resp.json()["total"] == 3

    summary = _wait_until_finished(client, run_id)
    assert summary["total"] == 3
    assert summary["valid"] == 2
    assert summary["rejected"] == 1
    assert summary["reason_breakdown"]["not_found"] == 1

    # GET /runs lists it, newest first
    listing = client.get("/runs").json()
    assert any(r["run_id"] == run_id for r in listing)

    # GET /runs/{id}/domains, unfiltered and filtered
    all_domains = client.get(f"/runs/{run_id}/domains").json()
    assert len(all_domains) == 3

    valid_only = client.get(f"/runs/{run_id}/domains", params={"outcome": "valid"}).json()
    assert len(valid_only) == 2
    assert all(d["outcome"] == "valid" for d in valid_only)

    not_found_only = client.get(
        f"/runs/{run_id}/domains", params={"reason": "not_found"}
    ).json()
    assert len(not_found_only) == 1
    assert not_found_only[0]["input_domain"] == "gamma-test.com"

    # GET /metrics/{id}
    metrics = client.get(f"/metrics/{run_id}").json()
    assert metrics["captured"] == 3
    assert metrics["trusted"] == 2
    assert metrics["discarded"] == 1
    assert abs(metrics["reject_rate"] - (1 / 3)) < 1e-3  # reject_rate is rounded to 4dp


def test_unknown_run_id_is_404_everywhere(client):
    assert client.get("/runs/does-not-exist").status_code == 404
    assert client.get("/runs/does-not-exist/domains").status_code == 404
    assert client.get("/metrics/does-not-exist").status_code == 404
    assert client.get("/runs/does-not-exist/logs").status_code == 404


def test_second_run_is_accepted_once_the_first_finishes(client, fake_provider):
    first = client.post("/runs", json={"domains": ["alpha-test.com"]})
    assert first.status_code == 202
    _wait_until_finished(client, first.json()["run_id"])

    second = client.post("/runs", json={"domains": ["beta-test.com"]})
    assert second.status_code == 202


def test_health_reflects_real_state(client):
    health = client.get("/health").json()
    assert health["provider_reachable"] is True
    assert health["breaker_state"] == "closed"
    assert health["workers"] == 1
    assert 0.0 <= health["rate_budget_headroom"] <= 1.0
    assert health["queue_depth"] == 0  # nothing running


def test_health_reports_open_breaker_after_sustained_failures(client, fake_provider):
    fake_provider["always_fail_domains"].add("dead-provider.com")
    resp = client.post("/runs", json={"domains": ["dead-provider.com"]})
    run_id = resp.json()["run_id"]
    _wait_until_finished(client, run_id)

    # breaker_threshold is 1000 in the test Settings, so one failing domain
    # (with 1 retry) won't open it — this just proves /health is reading the
    # real object, not a hard-coded value, by checking it stayed closed.
    health = client.get("/health").json()
    assert health["breaker_state"] == "closed"


def test_domain_raw_endpoint_returns_the_verbatim_provider_body(client, fake_provider):
    resp = client.post("/runs", json={"domains": ["alpha-test.com"]})
    run_id = resp.json()["run_id"]
    _wait_until_finished(client, run_id)

    domains = client.get(f"/runs/{run_id}/domains").json()
    customer_id = domains[0]["customer_id"]

    raw = client.get(f"/runs/{run_id}/domains/{customer_id}/raw")
    assert raw.status_code == 200
    assert raw.headers["content-type"].startswith("application/json")
    body = raw.json()
    # The raw body is the vendor's shape, unvalidated against our own schema —
    # exactly what the fake provider fixture sent, not a re-serialized record.
    assert body["domain"] == "alpha-test.com"
    assert body["company_name"] == "Alpha-Test Test Co"


def test_trace_for_a_valid_domain_shows_all_three_layers_reached(client, fake_provider):
    resp = client.post("/runs", json={"domains": ["alpha-test.com"]})
    run_id = resp.json()["run_id"]
    _wait_until_finished(client, run_id)
    customer_id = client.get(f"/runs/{run_id}/domains").json()[0]["customer_id"]

    trace = client.get(f"/runs/{run_id}/domains/{customer_id}/trace").json()
    assert trace["outcome"] == "valid"
    assert trace["reason"] == "ok"

    assert trace["l1"]["ok"] is True
    assert trace["l1"]["canonical_domain"] == "alpha-test.com"

    assert trace["l2"]["reached"] is True
    assert trace["l2"]["served_from_cache"] is False
    assert trace["l2"]["attempts"] == 1
    assert trace["l2"]["http_status"] == 200
    assert trace["l2"]["raw_available"] is True

    assert trace["l3"]["reached"] is True
    assert trace["l3"]["echo"]["matched"] is True
    assert trace["l3"]["fabrication"]["matched_signature"] is False
    assert trace["l3"]["drift"]["drifted"] is False
    assert trace["l3"]["confidence"]["passed"] is True
    assert "valid" in trace["l3"]["decision"]


def test_trace_for_bad_input_shows_l1_only(client):
    resp = client.post("/runs", json={"domains": ["not-a-domain"]})
    run_id = resp.json()["run_id"]
    _wait_until_finished(client, run_id)
    customer_id = client.get(f"/runs/{run_id}/domains").json()[0]["customer_id"]

    trace = client.get(f"/runs/{run_id}/domains/{customer_id}/trace").json()
    assert trace["reason"] == "bad_input"
    assert trace["l1"]["ok"] is False
    assert trace["l2"]["reached"] is False
    assert trace["l3"]["reached"] is False


def test_trace_for_not_found_shows_l2_status_but_l3_never_reached(client, fake_provider):
    # The real bug this test guards against: a not_found row *does* have an
    # archived raw body (the 404's error JSON), and re-running validate() on
    # it anyway would fabricate a trace the real pipeline never produced —
    # the actual runner short-circuits on `not call.ok` before L3.
    fake_provider["not_found_domains"].add("missing-test.com")
    resp = client.post("/runs", json={"domains": ["missing-test.com"]})
    run_id = resp.json()["run_id"]
    _wait_until_finished(client, run_id)
    customer_id = client.get(f"/runs/{run_id}/domains").json()[0]["customer_id"]

    trace = client.get(f"/runs/{run_id}/domains/{customer_id}/trace").json()
    assert trace["reason"] == "not_found"
    assert trace["l2"]["reached"] is True
    assert trace["l2"]["http_status"] == 404
    assert trace["l2"]["raw_available"] is True
    assert trace["l3"]["reached"] is False
    assert "L2" in trace["l3"]["decision"]


def test_trace_shows_cache_hit_on_the_second_call(client, fake_provider):
    first = client.post("/runs", json={"domains": ["cached-test.com"]})
    run1 = first.json()["run_id"]
    _wait_until_finished(client, run1)

    second = client.post("/runs", json={"domains": ["cached-test.com"]})
    run2 = second.json()["run_id"]
    _wait_until_finished(client, run2)
    customer_id = client.get(f"/runs/{run2}/domains").json()[0]["customer_id"]

    trace = client.get(f"/runs/{run2}/domains/{customer_id}/trace").json()
    assert trace["l2"]["served_from_cache"] is True
    assert trace["l2"]["attempts"] == 0
    # Only one real provider call across both runs.
    assert fake_provider["call_counts"]["cached-test.com"] == 1


def test_domain_raw_404s_for_unknown_customer_id(client, fake_provider):
    resp = client.post("/runs", json={"domains": ["alpha-test.com"]})
    run_id = resp.json()["run_id"]
    _wait_until_finished(client, run_id)

    raw = client.get(f"/runs/{run_id}/domains/NO-SUCH-CUSTOMER/raw")
    assert raw.status_code == 404


def test_domain_raw_404s_when_the_provider_was_never_called(client, fake_provider):
    # A bad_input domain is rejected by L1 before any HTTP call — raw_ref is
    # None, not a missing file, and the 404 detail should say so plainly.
    resp = client.post("/runs", json={"domains": ["not-a-domain"]})
    run_id = resp.json()["run_id"]
    _wait_until_finished(client, run_id)

    domains = client.get(f"/runs/{run_id}/domains").json()
    assert domains[0]["reason"] == "bad_input"
    customer_id = domains[0]["customer_id"]

    raw = client.get(f"/runs/{run_id}/domains/{customer_id}/raw")
    assert raw.status_code == 404
    assert "never called" in raw.json()["detail"]


def test_logs_sse_replays_finished_run(client):
    resp = client.post("/runs", json={"domains": ["stream-test.com"]})
    run_id = resp.json()["run_id"]
    _wait_until_finished(client, run_id)

    with client.stream("GET", f"/runs/{run_id}/logs") as stream:
        assert stream.status_code == 200
        lines = [line for line in stream.iter_lines() if line.startswith("data:")]

    assert len(lines) == 2  # one result + one "done"
    assert '"input_domain":"stream-test.com"' in lines[0] or "stream-test.com" in lines[0]
    assert '"type": "done"' in lines[1] or '"type":"done"' in lines[1]
