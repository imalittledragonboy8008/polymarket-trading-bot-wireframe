#!/usr/bin/env bash
# Test that pyproject.toml.tmpl renders to valid TOML after substitution
set -euo pipefail

cd "$(dirname "$0")/.."

tmpdir=$(mktemp -d)
trap 'rm -rf "$tmpdir"' EXIT

sed 's/{{bot_name}}/test_bot/g' scaffold/pyproject.toml.tmpl > "$tmpdir/pyproject.toml"

if ! python3 -c "import tomllib; tomllib.loads(open('$tmpdir/pyproject.toml','rb').read().decode())"; then
    echo "FAIL: rendered pyproject.toml is not valid TOML"
    exit 1
fi

# Verify substitution actually happened
if grep -q "{{bot_name}}" "$tmpdir/pyproject.toml"; then
    echo "FAIL: rendered pyproject.toml still contains unsubstituted {{bot_name}}"
    exit 1
fi

# Verify substituted name appears in project metadata
if ! grep -q '^name = "test_bot"' "$tmpdir/pyproject.toml"; then
    echo "FAIL: rendered pyproject.toml missing 'name = \"test_bot\"'"
    exit 1
fi

echo "PASS: pyproject.toml.tmpl renders correctly"
