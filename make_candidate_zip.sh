#!/usr/bin/env bash
# Packages the take-home for a candidate.
#
# Two independent guards, because the previous filename-grep version was
# security theatre: it happily shipped an internal file renamed to something
# innocuous, while printing "no internal files included".
#
#   1. MANIFEST  — the zip must contain exactly the expected files. Any extra
#                  file fails, whatever it is called.
#   2. CONTENT   — every file's *bytes* are scanned for the phrases in
#                  $PHRASE_FILE, so internal text pasted into an otherwise
#                  legitimate doc fails too. Skipped when that file is absent.
#
set -euo pipefail

cd "$(dirname "$0")"
OUT="build/orbital-sse-takehome.zip"
mkdir -p build
rm -f "$OUT"

[ -d candidate ] || { echo "FATAL: no candidate/ directory"; exit 1; }

# Exactly what a candidate is allowed to receive. Update deliberately.
EXPECTED_MANIFEST=$(cat <<'EOF'
candidate/README.md
candidate/docs/DEBUG.md
candidate/docs/ENGINEERING_NOTES.md
candidate/docs/INVESTIGATION.md
candidate/docs/OPERATIONS.md
candidate/input/companies.csv
candidate/provider/API_DOCS.md
candidate/provider/server.py
candidate/src/.gitkeep
EOF
)

# Phrases that must never appear inside a shipped file, one per line.
# Deliberately kept OUT of this script and out of the public mirror: the list
# itself describes internal material, so publishing it would leak the very thing
# it guards. Present in the internal repo; absent in the public one, where there
# is no internal material to leak and the manifest guard alone is enough.
PHRASE_FILE="${LEAK_PHRASE_FILE:-.leak-phrases}"

zip -r "$OUT" candidate \
  -x '*.pyc' '*/__pycache__/*' '*/.DS_Store' '*/.git/*' > /dev/null

fail() { echo; echo "FATAL: $1 — NOT SENDING"; rm -f "$OUT"; exit 1; }

# --- Guard 1: manifest -------------------------------------------------------
# Members ending in / are directories; ignore those.
ACTUAL_MANIFEST=$(unzip -Z1 "$OUT" | grep -v '/$' | sort)
EXPECTED_SORTED=$(echo "$EXPECTED_MANIFEST" | sort)

if [ "$ACTUAL_MANIFEST" != "$EXPECTED_SORTED" ]; then
  echo "Manifest mismatch."
  UNEXPECTED=$(comm -23 <(echo "$ACTUAL_MANIFEST") <(echo "$EXPECTED_SORTED") || true)
  MISSING=$(comm -13 <(echo "$ACTUAL_MANIFEST") <(echo "$EXPECTED_SORTED") || true)
  [ -n "$UNEXPECTED" ] && { echo "  UNEXPECTED (not allowed to ship):"; echo "$UNEXPECTED" | sed 's/^/    + /'; }
  [ -n "$MISSING" ]    && { echo "  MISSING (candidate needs these):";   echo "$MISSING"    | sed 's/^/    - /'; }
  fail "zip contents do not match the expected manifest"
fi

# --- Guard 2: content --------------------------------------------------------
CONTENT_SCAN="skipped (no $PHRASE_FILE — nothing internal to guard against)"
if [ -f "$PHRASE_FILE" ]; then
  LEAKED=0
  while IFS= read -r member; do
    CONTENT=$(unzip -p "$OUT" "$member" 2>/dev/null || true)
    while IFS= read -r phrase; do
      [ -z "$phrase" ] && continue
      case "$phrase" in \#*) continue ;; esac
      if printf '%s' "$CONTENT" | grep -qiF -- "$phrase"; then
        echo "  LEAK: $member contains an internal phrase"
        LEAKED=1
      fi
    done < "$PHRASE_FILE"
  done <<< "$ACTUAL_MANIFEST"
  [ "$LEAKED" -eq 0 ] || fail "internal content found inside candidate files"
  CONTENT_SCAN="no internal phrases inside any shipped file"
fi

# --- Report ------------------------------------------------------------------
echo "Built $OUT ($(du -h "$OUT" | cut -f1)) — $(echo "$ACTUAL_MANIFEST" | wc -l | tr -d ' ') files"
echo
echo "$ACTUAL_MANIFEST" | sed 's/^/  /'
echo
echo "Guards passed:"
echo "  [ok] manifest — no unexpected files"
echo "  [ok] content  — $CONTENT_SCAN"
[ -f "$PHRASE_FILE" ] && { echo; echo "Reminder: run the verification suite before sending."; }
exit 0
