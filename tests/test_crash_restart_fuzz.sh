#!/usr/bin/env bash
# Tier 3 — crash/restart idempotency fuzz.
#
# Scaffolds fuzz_bot via init.sh, drops in fuzz_runner.py, then runs N
# spawn-sleep-SIGKILL cycles. After cycles, runs --recover-only to drain
# stragglers, then invokes fuzz_audit.py over (intent.db, venue.jsonl).
#
# Defends F9 (record returns bool on dup) and F19 (resolve raises on
# double-resolve) under real SIGKILL conditions, not just unit-test
# simulation.
#
# Knobs (env-overridable):
#   TIER3_CYCLES=20           number of spawn/kill cycles
#   TIER3_MIN_RUN_MS=100      min subprocess lifetime before SIGKILL
#   TIER3_MAX_RUN_MS=2000     max subprocess lifetime before SIGKILL
#   TIER3_TICK_MS=25          bot's per-tick sleep
#   TIER3_MAX_SEQ=10000       total intent ceiling (shared across cycles)

set -euo pipefail
shopt -s nullglob

CYCLES=${TIER3_CYCLES:-20}
MIN_RUN_MS=${TIER3_MIN_RUN_MS:-100}
MAX_RUN_MS=${TIER3_MAX_RUN_MS:-2000}
TICK_INTERVAL_MS=${TIER3_TICK_MS:-25}
MAX_SEQ=${TIER3_MAX_SEQ:-10000}

WIREFRAME_DIR="$(cd "$(dirname "$0")/.." && pwd)"
WORKSPACE=$(mktemp -d)
trap 'rm -rf "$WORKSPACE"' EXIT

WIREFRAME_LINK="$WORKSPACE/(polymarket) trading bot wireframe"
ln -s "$WIREFRAME_DIR" "$WIREFRAME_LINK"

fail() { echo "FAIL: $*" >&2; exit 1; }
ok()   { echo "  ✓ $*"; }

echo "=== Crash/restart fuzz (Tier 3) ==="
echo "  workspace: $WORKSPACE"
echo "  cycles=$CYCLES, run_ms=[$MIN_RUN_MS, $MAX_RUN_MS], tick_ms=$TICK_INTERVAL_MS, max_seq=$MAX_SEQ"

# 1. Scaffold fuzz_bot
(cd "$WIREFRAME_LINK" && ./init.sh \
    --no-git \
    --name=fuzz_bot \
    --mode=trades \
    --state=yes \
    --backtest=no >/dev/null) \
    || fail "init.sh failed"
ok "scaffolded fuzz_bot"

BOT="$WORKSPACE/fuzz_bot"

# 2. uv sync (~10s on first run, cached after)
echo "  installing deps via uv sync --extra dev..."
(cd "$BOT" && uv sync --extra dev >/dev/null 2>&1) \
    || fail "uv sync --extra dev failed"
ok "deps installed"

# 3. Run migration to create the ledger schema
(cd "$BOT" && uv run python scripts/migrate.py >/dev/null) \
    || fail "migrate.py failed"
ok "migrated db schema"

# 4. Render fuzz_runner.py.tmpl into the bot
sed 's/{{bot_name}}/fuzz_bot/g' "$WIREFRAME_DIR/tests/fuzz_runner.py.tmpl" \
    > "$BOT/tests/fuzz_runner.py"
ok "fuzz_runner.py rendered into bot"

# 5. Smoke: --self-test of the rendered runner (catches template bugs before
#    we burn 60 seconds on the cycle loop)
(cd "$BOT" && uv run python tests/fuzz_runner.py --self-test >/dev/null) \
    || fail "fuzz_runner --self-test failed"
ok "runner self-test passed"

# 6. Cycle loop
echo
echo "--- cycle loop ($CYCLES cycles) ---"
for ((i=1; i<=CYCLES; i++)); do
    RUN_MS=$(python3 -c "import random; print(random.randint($MIN_RUN_MS, $MAX_RUN_MS))")

    (cd "$BOT" && uv run python tests/fuzz_runner.py \
        --db data/fuzz_bot.sqlite \
        --venue state/venue_orders.jsonl \
        --tick-ms "$TICK_INTERVAL_MS" \
        --max-seq "$MAX_SEQ" \
        >/tmp/tier3-cycle-$i.log 2>&1) &
    PID=$!

    # Sleep RUN_MS milliseconds, then SIGKILL
    python3 -c "import time; time.sleep($RUN_MS/1000.0)"
    kill -KILL "$PID" 2>/dev/null || true
    wait "$PID" 2>/dev/null || true

    printf "  cycle %2d/%d: SIGKILL after %4dms\n" "$i" "$CYCLES" "$RUN_MS"
done

# 7. Final clean recover-only pass to drain straggler pending intents
echo
(cd "$BOT" && uv run python tests/fuzz_runner.py \
    --db data/fuzz_bot.sqlite \
    --venue state/venue_orders.jsonl \
    --recover-only) \
    || fail "final recover-only pass failed"
ok "final recover-only pass drained stragglers"

# 8. Audit
echo
echo "--- audit ---"
uv run python "$WIREFRAME_DIR/tests/fuzz_audit.py" \
    "$BOT/data/fuzz_bot.sqlite" \
    "$BOT/state/venue_orders.jsonl" \
    || fail "AUDIT FAILED — see invariant report above"
ok "audit passed"

echo
echo "=== TIER 3 PASS ==="
