#!/usr/bin/env bash
# End-to-end test: run init.sh, verify generated bot is well-formed.
# Does NOT require Polymarket credentials — uses --dry-run on doctor.sh.

set -euo pipefail

WIREFRAME_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$WIREFRAME_DIR"

# Temporarily move wireframe-side-cwd so init.sh writes into a fresh tmpdir
# by symlinking a tmp workspace + wireframe inside it.
WORKSPACE=$(mktemp -d)
# Single-quote so $WORKSPACE expands at trap-firing time; double-quote inside
# so a path with spaces still gets removed correctly.
trap 'rm -rf "$WORKSPACE"' EXIT
ln -s "$WIREFRAME_DIR" "$WORKSPACE/(polymarket) trading bot wireframe"

cd "$WORKSPACE/(polymarket) trading bot wireframe"

# Run init.sh non-interactively (no-git so we don't make commits in tmp)
./init.sh --no-git \
    --name=hello_bot \
    --mode=trades \
    --state=yes \
    --backtest=no \
    > /tmp/scaffold-output.log 2>&1 || {
        echo "FAIL: init.sh exited non-zero"
        cat /tmp/scaffold-output.log
        exit 1
    }

BOT="$WORKSPACE/hello_bot"

# --- Structural checks ---
declare -a expected=(
    "pyproject.toml"
    "README.md"
    "RUNBOOK.md"
    "CLAUDE.md"
    ".env.example"
    ".gitignore"
    "hello_bot.toml"
    "hello_bot.permissive.toml"
    "src/hello_bot/__init__.py"
    "src/hello_bot/config.py"
    "src/hello_bot/logging_setup.py"
    "src/hello_bot/supervisor.py"
    "src/hello_bot/health.py"
    "src/hello_bot/safety/mode.py"
    "src/hello_bot/safety/killswitch.py"
    "src/hello_bot/safety/exposure.py"
    "src/hello_bot/intent_log/ledger.py"
    "src/hello_bot/alerts/queue.py"
    "src/hello_bot/alerts/telegram.py"
    "src/hello_bot/alerts/events.py"
    "src/hello_bot/monitor/beacon.py"
    "src/hello_bot/cli/run.py"
    "src/hello_bot/db/migrations/001_init.sql"
    "src/hello_bot/venue/clob_client.py"
    "src/hello_bot/venue/activity_parser.py"
    "src/hello_bot/venue/position_reconciler.py"
    "src/hello_bot/venue/ws_fallback.py"
    "src/hello_bot/venue/wallet_ops.py"
    "scripts/doctor.sh"
    "scripts/migrate.py"
    "scripts/prune.py"
    "tests/conftest.py"
    ".scaffold-version"
)

for path in "${expected[@]}"; do
    if [ ! -e "$BOT/$path" ]; then
        echo "FAIL: missing $path in generated bot"
        exit 1
    fi
done
echo "PASS: all expected files present"

# --- Substitution checks ---
# No file should still contain {{bot_name}} or {{BOT_NAME_UPPER}}.
# grep -r exits 0 on match, 1 on no-match, >=2 on actual error. The previous
# `if grep ...` swallowed exit 2 as "no match" and passed the test on a real
# I/O failure — bisect with explicit exit-code handling.
set +e
grep -r "{{bot_name}}" "$BOT" --include="*.py" --include="*.toml" --include="*.sh" --include="*.md" --include="*.sql"
rc=$?
set -e
case $rc in
    0) echo "FAIL: found unsubstituted {{bot_name}} in generated bot"; exit 1 ;;
    1) : ;; # no match — pass
    *) echo "ERROR: grep failed with exit $rc"; exit 1 ;;
esac

set +e
grep -r "{{BOT_NAME_UPPER}}" "$BOT" --include="*.py" --include="*.toml" --include="*.sh" --include="*.md"
rc=$?
set -e
case $rc in
    0) echo "FAIL: found unsubstituted {{BOT_NAME_UPPER}} in generated bot"; exit 1 ;;
    1) : ;;
    *) echo "ERROR: grep failed with exit $rc"; exit 1 ;;
esac
echo "PASS: no unsubstituted placeholders"

# --- Python syntax checks ---
# Use process substitution so the loop body runs in the parent shell.
# With a pipeline (find | while), the loop runs in a subshell and `exit 1`
# only kills the subshell — the test would falsely PASS even on syntax errors.
while IFS= read -r -d '' f; do
    python3 -c "import ast; ast.parse(open('$f').read())" \
        || { echo "FAIL: $f has syntax error"; exit 1; }
done < <(find "$BOT/src" -name "*.py" -print0)
echo "PASS: all generated Python files parse"

# --- TOML check ---
python3 -c "import tomllib; tomllib.loads(open('$BOT/hello_bot.toml','rb').read().decode())" \
    || { echo "FAIL: hello_bot.toml is not valid TOML"; exit 1; }
python3 -c "import tomllib; tomllib.loads(open('$BOT/pyproject.toml','rb').read().decode())" \
    || { echo "FAIL: pyproject.toml is not valid TOML"; exit 1; }
echo "PASS: TOML files valid"

# --- Doctor.sh syntax check ---
bash -n "$BOT/scripts/doctor.sh" \
    || { echo "FAIL: doctor.sh has shell syntax error"; exit 1; }
echo "PASS: doctor.sh syntax OK"

# --- .scaffold-version check ---
[ -s "$BOT/.scaffold-version" ] || { echo "FAIL: .scaffold-version is empty"; exit 1; }
echo "PASS: .scaffold-version present and non-empty"

# Cleanup happens via trap

echo ""
echo "=== E2E SCAFFOLD TEST PASS ==="
