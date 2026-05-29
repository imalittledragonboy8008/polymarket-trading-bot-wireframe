#!/usr/bin/env bash
set -euo pipefail
shopt -s nullglob
cd "$(dirname "$0")/.."

tmpdir=$(mktemp -d)
# Single-quote the trap body so $tmpdir is expanded when the trap fires,
# not when the trap is installed — and double-quote inside to handle spaces
# in the path.
trap 'rm -rf "$tmpdir"' EXIT

found=0
for f in archetypes/*.tmpl; do
    found=$((found + 1))
    out="$tmpdir/$(basename "${f%.tmpl}")"
    sed 's/{{bot_name}}/test_bot/g; s/{{BOT_NAME_UPPER}}/TEST_BOT/g' "$f" > "$out"
    # Pass path via argv to avoid shell-quoting issues in the path.
    python3 -c 'import sys,tomllib; tomllib.loads(open(sys.argv[1],"rb").read().decode())' "$out" \
        || { echo "FAIL: $f does not render to valid TOML"; exit 1; }
done

if [ "$found" -eq 0 ]; then
    echo "FAIL: no archetypes/*.tmpl files found"
    exit 1
fi

echo "PASS: all archetypes render to valid TOML"
