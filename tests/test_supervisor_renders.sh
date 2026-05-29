#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

tmpdir=$(mktemp -d)
trap 'rm -rf "$tmpdir"' EXIT

for f in supervisor_variants/*.py; do
    out="$tmpdir/$(basename "$f")"
    sed 's/{{bot_name}}/test_bot/g' "$f" > "$out"
    python3 -c "import ast; ast.parse(open('$out').read())" \
        || { echo "FAIL: $f has syntax error"; exit 1; }
    grep -q "{{bot_name}}" "$out" && { echo "FAIL: unsubstituted {{bot_name}} in $f"; exit 1; } || true
done

echo "PASS: all supervisor variants render"
