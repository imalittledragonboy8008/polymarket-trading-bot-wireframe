#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

tmpdir=$(mktemp -d)
trap "rm -rf $tmpdir" EXIT

for f in archetypes/*.tmpl; do
    out="$tmpdir/$(basename ${f%.tmpl})"
    sed 's/{{bot_name}}/test_bot/g; s/{{BOT_NAME_UPPER}}/TEST_BOT/g' "$f" > "$out"
    python3 -c "import tomllib; tomllib.loads(open('$out').read())" \
        || { echo "FAIL: $f does not render to valid TOML"; exit 1; }
done

echo "PASS: all archetypes render to valid TOML"
