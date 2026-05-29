#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

tmpdir=$(mktemp -d)
trap 'rm -rf "$tmpdir"' EXIT

mkdir -p "$tmpdir/test_bot"
sed 's/{{bot_name}}/test_bot/g' "scaffold/src/{{bot_name}}/config.py" > "$tmpdir/test_bot/config.py"

# Verify Python parses the rendered file
if ! python3 -c "import ast; ast.parse(open('$tmpdir/test_bot/config.py').read())"; then
    echo "FAIL: rendered config.py has syntax error"
    exit 1
fi

# Verify no unsubstituted placeholders remain
if grep -q "{{bot_name}}" "$tmpdir/test_bot/config.py"; then
    echo "FAIL: config.py still contains {{bot_name}}"
    exit 1
fi

echo "PASS: config.py renders to valid Python"
