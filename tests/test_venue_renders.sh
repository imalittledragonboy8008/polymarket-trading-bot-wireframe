#!/usr/bin/env bash
# Verifies all venue_toolkit/*.py files parse as valid Python.
set -euo pipefail
cd "$(dirname "$0")/.."

for f in venue_toolkit/*.py; do
    python3 -c "import ast; ast.parse(open('$f').read())" \
        || { echo "FAIL: $f has syntax error"; exit 1; }
done

echo "PASS: all venue_toolkit/*.py parse"
