#!/usr/bin/env bash
# Test that init.sh --help prints usage and exits 0
set -euo pipefail

cd "$(dirname "$0")/.."

output=$(./init.sh --help 2>&1) || true
exit_code=$?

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
