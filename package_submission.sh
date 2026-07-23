#!/usr/bin/env bash
# Packages candidate/ — and only candidate/ — into a zip ready to send for
# the take-home submission.
#
# NOT the same thing as make_candidate_zip.sh: that script is Orbital's own
# tool for sending the *blank* exercise out to a candidate (its manifest
# expects candidate/src/.gitkeep and nothing else — every real implementation
# file in this repo would trip its "UNEXPECTED file" guard and it would
# refuse to build). This script is the other direction: packaging *completed*
# work for submission. It also doesn't depend on the `zip` CLI (not installed
# in this environment) — it uses Python's stdlib zipfile module instead.
set -euo pipefail
cd "$(dirname "$0")"

OUT_DIR="build"
OUT_NAME="enrich-org-takehome-submission.zip"
mkdir -p "$OUT_DIR"

python3 - "$OUT_DIR/$OUT_NAME" <<'PYEOF'
import sys
import zipfile
from pathlib import Path

out_path = Path(sys.argv[1])
root = Path("candidate")
exclude_dirs = {"__pycache__", ".pytest_cache"}

files = [
    p for p in root.rglob("*")
    if p.is_file()
    and p.suffix != ".pyc"
    and not any(part in exclude_dirs for part in p.parts)
]

with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
    for f in sorted(files):
        zf.write(f, arcname=f.as_posix())

print(f"{out_path} — {out_path.stat().st_size / 1024:.0f} KB, {len(files)} files")
PYEOF

echo
echo "Contents:"
python3 -c "
import zipfile, sys
with zipfile.ZipFile('$OUT_DIR/$OUT_NAME') as zf:
    for n in sorted(zf.namelist()):
        print(' ', n)
"
