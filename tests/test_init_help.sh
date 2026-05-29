#!/usr/bin/env bash
# Test that init.sh --help prints usage and exits 0
set -euo pipefail

cd "$(dirname "$0")/.."

# Capture real exit code — wrap in set +e/set -e so `set -euo pipefail`
# at the top doesn't kill us before we can inspect $?. Previously this used
# `|| true` which forced exit_code=0 and made the next assertion vacuous.
set +e
output=$(./init.sh --help 2>&1)
exit_code=$?
set -e

if [ $exit_code -ne 0 ]; then
    echo "FAIL: --help should exit 0, got $exit_code"
    exit 1
fi

if ! echo "$output" | grep -q "Polymarket Trading Bot Wireframe"; then
    echo "FAIL: --help output missing wireframe identification"
    echo "Got: $output"
    exit 1
fi

if ! echo "$output" | grep -q "Usage:"; then
    echo "FAIL: --help output missing Usage section"
    exit 1
fi

echo "PASS: init.sh --help works"
