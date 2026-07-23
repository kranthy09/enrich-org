"""Verbatim raw-body archive. Filesystem for Phase 0, S3 for the fleet — the point is
that L2 persists exactly what the provider sent, before any parsing, so a schema
change or a fabrication can be proven after the fact from the audit trail rather
than argued about from memory.
"""
from __future__ import annotations

from pathlib import Path


class RawArchive:
    def __init__(self, root: Path) -> None:
        self._root = root
        self._root.mkdir(parents=True, exist_ok=True)

    def _path_for(self, canonical_domain: str) -> Path:
        return self._root / f"{canonical_domain}.json"

    def write(self, canonical_domain: str, raw_body: str) -> str:
        path = self._path_for(canonical_domain)
        path.write_text(raw_body)
        return str(path)

    def read(self, canonical_domain: str) -> str | None:
        path = self._path_for(canonical_domain)
        return path.read_text() if path.exists() else None
