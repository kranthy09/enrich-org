"""Turns a RunRequest into the (customer_id, domain) rows Runner expects."""
from __future__ import annotations

import csv
from pathlib import Path


def load_rows_from_csv(input_path: Path) -> list[dict]:
    with input_path.open(newline="") as f:
        return list(csv.DictReader(f))


def rows_from_domains(domains: list[str]) -> list[dict]:
    return [
        {"customer_id": f"AD-{i + 1}", "domain": domain, "last_enriched_at": ""}
        for i, domain in enumerate(domains)
    ]
