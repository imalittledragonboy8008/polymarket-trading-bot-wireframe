#!/usr/bin/env bash
# Verifies all venue_toolkit/*.py files parse as valid Python.
set -euo pipefail
# nullglob: empty glob expands to nothing, so the for-loop is skipped instead
# of iterating over the literal pattern "venue_toolkit/*.py" and failing later.
shopt -s nullglob
cd "$(dirname "$0")/.."

for f in venue_toolkit/*.py; do
    python3 -c "import ast; ast.parse(open('$f').read())" \
        || { echo "FAIL: $f has syntax error"; exit 1; }
done

echo "PASS: all venue_toolkit/*.py parse"
