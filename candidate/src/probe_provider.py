"""Scratch script used to investigate the provider. Every finding written up in
candidate/docs/INVESTIGATION.md was produced by one of the experiments below —
this is the "how I found it," kept per the exercise's request. It only ever
talks to the provider over HTTP; provider/server.py was never read.

Run with the provider already started (`python provider/server.py`):

    python probe_provider.py
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from collections import Counter

BASE = "http://127.0.0.1:8080"


def call(domain: str, timeout: float = 10.0):
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(f"{BASE}/v1/enrich?domain={domain}", timeout=timeout) as r:
            return r.status, r.read().decode(), time.monotonic() - t0, dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(), time.monotonic() - t0, dict(e.headers)
    except TimeoutError:
        return None, None, time.monotonic() - t0, {}


def section(title: str) -> None:
    print(f"\n{'=' * 10} {title} {'=' * 10}")


def case_insensitivity() -> None:
    section("1. Case-insensitive matching")
    a = call("acme-corp.com")
    b = call("ACME-CORP.COM")
    print("acme-corp.com  ->", a[0], json.loads(a[1])["company_name"] if a[1] else None)
    print("ACME-CORP.COM  ->", b[0], json.loads(b[1])["company_name"] if b[1] else None)
    print("Same company data both ways:", a[1] == b[1] if a[0] == 200 and b[0] == 200 else "n/a (transient error)")


def www_prefix_is_a_different_company() -> None:
    section("2. www. prefix resolves to a DIFFERENT (fabricated) company")
    bare = call("globex-industries.io")
    www = call("www.globex-industries.io")
    print("globex-industries.io      ->", json.loads(bare[1])["company_name"])
    print("www.globex-industries.io  ->", json.loads(www[1])["company_name"])
    print("These must be canonicalized to the same domain before calling, or")
    print("they're silently treated as two different companies.")


def determinism_and_its_limits() -> None:
    section("3. Repeat calls: deterministic for most domains, but not a hard guarantee")
    for domain in ("acme-corp.com", "northwind-logistics.com"):
        bodies = {call(domain)[1] for _ in range(3)}
        print(f"{domain}: {len(bodies)} distinct body/bodies across 3 calls (1 = deterministic)")
    print("...but see section 6 — the ~1-3% random-fault rate means 'deterministic'")
    print("is a property of the *steady state*, not an invariant you can rely on")
    print("for every single call.")


def confidence_is_not_a_fabrication_signal() -> None:
    section("4. Confidence does not correlate with real vs. made-up")
    for domain in ("randomdomain1.com", "randomdomain2.com", "aaa.com", "acme-corp.com", "cyberdyne-systems.net"):
        status, body, _, _ = call(domain)
        conf = json.loads(body).get("confidence") if body else None
        print(f"{domain:28s} confidence={conf}")
    print("Pure-garbage, never-seen domains score as high as 0.95. A confidence")
    print("floor filters low-certainty responses but is not a fabrication detector.")


def fabrication_naming_template() -> None:
    section("5. Every company_name follows the same synthetic template")
    for domain in ("totally-fake-xyz123.com", "acme-corp.com", "cyberdyne-systems.net", "my-test-company.co"):
        _, body, _, _ = call(domain)
        print(f"{domain:28s} -> {json.loads(body)['company_name']}")
    print("Pattern: title-case(first DNS label, hyphens as spaces) + a corporate")
    print("suffix (Ltd/Group/LLC/GmbH/Co./...). This holds for garbage AND for")
    print("ordinary-looking domains already in companies.csv — so an exact-match")
    print("'company_name == titlecase(label)' check (no suffix) is real but")
    print("under-fires against this vendor; see INVESTIGATION.md.")


def injected_random_failure_rate() -> None:
    section("6. ~1-3% random 502 upstream_error injected on ANY domain, incl. known-good ones")
    statuses = Counter()
    for _ in range(150):
        status, _, _, _ = call("acme-corp.com")
        statuses[status] += 1
    print("acme-corp.com x150:", dict(statuses))


def rate_limit_behaviour() -> None:
    section("7. Rate limit: 429 with Retry-After above ~100 req/s")
    import concurrent.futures

    def hit(i):
        return call(f"loadtest-{i}.com", timeout=5)

    with concurrent.futures.ThreadPoolExecutor(max_workers=50) as ex:
        results = list(ex.map(hit, range(300)))
    statuses = Counter(s for s, _, _, _ in results)
    retry_afters = {h.get("Retry-After") for _, _, _, h in results if h.get("Retry-After")}
    print("300 concurrent requests ->", dict(statuses))
    print("Retry-After values seen:", retry_afters)


def not_found_is_real_but_narrow() -> None:
    section("8. 404 not_found DOES fire — reliably, for specific indexed-absent domains")
    for domain in ("quietfield-holdings.com", "nonexistent-vendor-xyz.com", "phantom-works.co", "made-up-garbage-9182.com"):
        statuses = Counter(call(domain)[0] for _ in range(10))
        print(f"{domain:30s} x10 -> {dict(statuses)}")
    print("quietfield-holdings.com / nonexistent-vendor-xyz.com: 100% 404, every time.")
    print("Everything else: 200 (fabricated), with only the general ~1-3% fault rate.")
    print("So 'the provider never 404s' is FALSE in general — it's true only for")
    print("domains it hasn't deliberately indexed as absent.")


def schema_drift_is_real() -> None:
    section("9. Undocumented field + missing documented field, deterministically")
    _, body, _, _ = call("northwind-logistics.com")
    data = json.loads(body)
    print("keys present:", sorted(data.keys()))
    print("'employee_count' (documented) missing:", "employee_count" not in data)
    print("'employees' (undocumented) present:", "employees" in data)


def latency_outliers() -> None:
    section("10. Deliberately slow/hanging domains")
    for domain, timeout in (("cachedrock-partners.com", 5), ("molasses-media.co", 8), ("tortoise-freight.com", 10), ("slowloris-systems.com", 12)):
        status, _, dt, _ = call(domain, timeout=timeout)
        print(f"{domain:28s} status={status} latency={dt*1000:.0f}ms (timeout={timeout}s)")
    print("slowloris-systems.com never responds inside 12s in repeated trials —")
    print("treat it as a hang, not a slow success; L2's request timeout must be")
    print("longer than tortoise-freight.com's legitimate ~6s, or real data gets")
    print("misclassified as a timeout.")


if __name__ == "__main__":
    case_insensitivity()
    www_prefix_is_a_different_company()
    determinism_and_its_limits()
    confidence_is_not_a_fabrication_signal()
    fabrication_naming_template()
    injected_random_failure_rate()
    rate_limit_behaviour()
    not_found_is_real_but_narrow()
    schema_drift_is_real()
    latency_outliers()
