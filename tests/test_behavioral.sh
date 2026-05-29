#!/usr/bin/env bash
# Behavioral test driver.
#
# Scaffolds `behavior_bot` (mode=trades, state=yes, backtest=no), runs
# `uv sync --extra dev` to install pytest + asyncio + structlog + pydantic,
# runs the schema migration, drops the rendered behavioral_tests.py into
# the bot, and executes pytest.
#
# Asserts every behavioral invariant the bug hunt validated: cap=0 means
# "no position", killswitch parent auto-mkdir, mode self-transition is
# idempotent, ledger.record returns bool, double-resolve raises,
# missing-schema raises, alert worker survives send failures, payloads
# truncate under 4096 chars.

set -euo pipefail
shopt -s nullglob

WIREFRAME_DIR="$(cd "$(dirname "$0")/.." && pwd)"
WORKSPACE=$(mktemp -d)
trap 'rm -rf "$WORKSPACE"' EXIT

WIREFRAME_LINK="$WORKSPACE/(polymarket) trading bot wireframe"
ln -s "$WIREFRAME_DIR" "$WIREFRAME_LINK"

fail() { echo "FAIL: $*" >&2; exit 1; }
ok()   { echo "  ✓ $*"; }

echo "=== Behavioral test (Tier 2) ==="
echo "  workspace: $WORKSPACE"

# 1. Scaffold the bot
(cd "$WIREFRAME_LINK" && ./init.sh \
    --no-git \
    --name=behavior_bot \
    --mode=trades \
    --state=yes \
    --backtest=no >/dev/null) \
    || fail "init.sh failed"
ok "scaffolded behavior_bot"

BOT="$WORKSPACE/behavior_bot"

# 2. Install deps (includes pytest, pytest-asyncio, structlog, pydantic, etc.)
echo "  installing deps via uv sync --extra dev (this may take ~30s)..."
(cd "$BOT" && uv sync --extra dev >/dev/null 2>&1) \
    || fail "uv sync --extra dev failed"
ok "deps installed"

# 3. Run the schema migration end-to-end as a smoke test. The behavioral
# fixture mints its own DB, so this is purely a confidence check that
# migrate.py runs against a real generated bot without error.
(cd "$BOT" && uv run python scripts/migrate.py >/dev/null 2>&1) \
    || fail "migrate.py failed"
ok "migrate.py ran cleanly (F13 smoke)"

# 4. Drop the behavioral test file in. tests/ already exists in the bot,
# generated from scaffold/tests/. The pytest config in pyproject points
# testpaths at "tests".
mkdir -p "$BOT/tests"
cp "$WIREFRAME_DIR/tests/behavioral_tests.py" "$BOT/tests/test_behavioral.py"
ok "behavioral_tests.py copied into bot"

# 5. Run pytest
echo
echo "--- pytest output ---"
(cd "$BOT" && uv run pytest tests/test_behavioral.py -v --tb=short 2>&1) \
    || fail "behavioral pytest suite FAILED"
echo "---------------------"

echo
echo "=== BEHAVIORAL TEST PASS ==="
