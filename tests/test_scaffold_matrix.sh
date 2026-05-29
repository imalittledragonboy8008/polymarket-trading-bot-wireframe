#!/usr/bin/env bash
# Matrix scaffold test: every combination of --mode, --state, --backtest.
# Asserts: bot scaffolds, conditional strip is correct, all generated
# Python parses, all shell scripts pass `bash -n`.
#
# Does NOT run `uv sync` or `ruff`/`mypy` (those require network + deps).
# Run those separately on a single generated bot if you want deeper checks.

set -euo pipefail
shopt -s nullglob

WIREFRAME_DIR="$(cd "$(dirname "$0")/.." && pwd)"
WORKSPACE=$(mktemp -d)
trap 'rm -rf "$WORKSPACE"' EXIT

# init.sh writes bots as siblings of the wireframe dir, so we symlink the
# wireframe into the workspace under its real name.
WIREFRAME_LINK="$WORKSPACE/(polymarket) trading bot wireframe"
ln -s "$WIREFRAME_DIR" "$WIREFRAME_LINK"

fail() { echo "FAIL: $*" >&2; exit 1; }
ok()   { echo "  ✓ $*"; }

# Run an init.sh invocation and assert structure based on flags.
run_case() {
    local mode="$1" state="$2" backtest="$3"
    local name="bot_${mode}_${state}_${backtest}"
    local bot="$WORKSPACE/$name"

    echo
    echo "=== mode=$mode state=$state backtest=$backtest ==="

    (cd "$WIREFRAME_LINK" && ./init.sh \
        --no-git \
        --name="$name" \
        --mode="$mode" \
        --state="$state" \
        --backtest="$backtest" >/dev/null) \
        || fail "init.sh failed for $name"
    ok "init.sh succeeded"

    # Always-present files
    for f in pyproject.toml "src/$name/__init__.py" "src/$name/config.py" \
             "src/$name/supervisor.py" "src/$name/safety/killswitch.py" \
             "src/$name/safety/mode.py" "scripts/doctor.sh" .scaffold-version
    do
        [ -e "$bot/$f" ] || fail "missing $f"
    done
    ok "always-present files present"

    # observes_only: exposure.py + intent_log/ should be stripped;
    # killswitch.py MUST remain (supervisor imports it).
    if [ "$mode" = "observes_only" ]; then
        [ ! -e "$bot/src/$name/safety/exposure.py" ] \
            || fail "exposure.py not stripped in observes_only mode"
        [ ! -e "$bot/src/$name/intent_log" ] \
            || fail "intent_log/ not stripped in observes_only mode"
        [ -e "$bot/src/$name/safety/killswitch.py" ] \
            || fail "killswitch.py was stripped in observes_only mode (regression of F52)"
        ok "observes_only strip correct"
    else
        [ -e "$bot/src/$name/safety/exposure.py" ] \
            || fail "exposure.py missing in trades mode"
        [ -e "$bot/src/$name/intent_log/ledger.py" ] \
            || fail "intent_log/ledger.py missing in trades mode"
        ok "trades mode retains exposure + intent_log"
    fi

    # state=no: db/ + migrate.py + prune.py stripped
    if [ "$state" = "no" ]; then
        [ ! -e "$bot/src/$name/db" ] \
            || fail "db/ not stripped in state=no"
        [ ! -e "$bot/scripts/migrate.py" ] \
            || fail "migrate.py not stripped in state=no"
        [ ! -e "$bot/scripts/prune.py" ] \
            || fail "prune.py not stripped in state=no"
        ok "state=no strip correct"
    else
        [ -e "$bot/scripts/migrate.py" ] \
            || fail "migrate.py missing in state=yes"
        ok "state=yes retains db tooling"
    fi

    # backtest=yes: backtest/ added
    if [ "$backtest" = "yes" ]; then
        [ -d "$bot/backtest" ] \
            || fail "backtest/ not generated when backtest=yes"
        [ -d "$bot/fixtures/recorded" ] \
            || fail "fixtures/recorded/ not generated when backtest=yes"
        ok "backtest=yes scaffolded"
    else
        [ ! -e "$bot/backtest" ] \
            || fail "backtest/ present when backtest=no"
        ok "backtest=no correct"
    fi

    # Every generated .py parses
    while IFS= read -r -d '' f; do
        python3 -c 'import sys, ast; ast.parse(open(sys.argv[1]).read())' "$f" \
            || fail "syntax error in $f"
    done < <(find "$bot" -name "*.py" -print0)
    ok "all generated Python parses"

    # Every shell script passes bash -n
    while IFS= read -r -d '' f; do
        bash -n "$f" || fail "bash syntax error in $f"
    done < <(find "$bot" -name "*.sh" -print0)
    ok "all generated shell passes bash -n"

    # No leftover {{bot_name}} or {{BOT_NAME_UPPER}} placeholders
    set +e
    grep -rE "\{\{bot_name\}\}|\{\{BOT_NAME_UPPER\}\}" "$bot" \
        --include="*.py" --include="*.toml" --include="*.sh" \
        --include="*.md" --include="*.sql" >/dev/null
    rc=$?
    set -e
    case $rc in
        0) fail "found unsubstituted {{bot_name}} or {{BOT_NAME_UPPER}} in $bot" ;;
        1) ok "no unsubstituted placeholders" ;;
        *) fail "grep error (exit $rc)" ;;
    esac

    # Import smoke: every package __init__ + supervisor.py + config.py
    # must import cleanly using a stub sys.path injection.
    # We don't have deps installed (no `uv sync`), so we only test
    # syntactic + import-statement well-formedness with importlib's
    # `parse` -- not a real import. ast.parse above already covers it.

    # Critical cross-file invariant: supervisor.py must not reference
    # any module that was stripped for this configuration.
    if [ "$mode" = "observes_only" ]; then
        # Supervisor still imports Killswitch; assert that's the only safety
        # import (no Exposure references).
        if grep -E "safety\.exposure|from .*\.intent_log" \
                "$bot/src/$name/supervisor.py" >/dev/null
        then
            fail "supervisor.py references stripped module in observes_only mode"
        fi
        ok "supervisor.py has no references to stripped modules"
    fi
}

echo "Matrix scaffold test — 2 modes × 2 state × 2 backtest = 8 cases"

cases_passed=0
for mode in trades observes_only; do
    for state in yes no; do
        for backtest in yes no; do
            run_case "$mode" "$state" "$backtest"
            cases_passed=$((cases_passed + 1))
        done
    done
done

echo
echo "=== MATRIX SCAFFOLD TEST PASS ($cases_passed / 8 cases) ==="
