#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

tmpdir=$(mktemp -d)
trap 'rm -rf "$tmpdir"' EXIT

sed 's/{{bot_name}}/test_bot/g' scaffold/src/{{bot_name}}/logging_setup.py > "$tmpdir/logging_setup.py"

python3 -c "import ast; ast.parse(open('$tmpdir/logging_setup.py').read())" || {
    echo "FAIL: logging_setup.py has syntax error"
    exit 1
}

grep -q "{{bot_name}}" "$tmpdir/logging_setup.py" && {
    echo "FAIL: unsubstituted {{bot_name}} remains"
    exit 1
} || true

echo "PASS: logging_setup.py renders"
