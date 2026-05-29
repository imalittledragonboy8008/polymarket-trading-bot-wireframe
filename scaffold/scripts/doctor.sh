#!/usr/bin/env bash
# {{bot_name}} doctor — environment + venue connectivity check.
#
# Usage:
#   ./scripts/doctor.sh            # full check
#   ./scripts/doctor.sh --dry-run  # skip network calls (used in tests)

set -euo pipefail

DRY_RUN=0
for arg in "$@"; do
    case "$arg" in
        --dry-run) DRY_RUN=1 ;;
    esac
done

ok()   { printf "  \033[32m✓\033[0m %s\n" "$1"; }
fail() { printf "  \033[31m✗\033[0m %s\n" "$1"; exit 1; }

echo "=== {{bot_name}} doctor ==="

# 1. uv installed
command -v uv >/dev/null || fail "uv not installed (https://docs.astral.sh/uv/)"
ok "uv installed"

# 2. .venv exists
[ -d .venv ] || fail ".venv/ missing — run 'uv sync'"
ok ".venv/ present"

# 3. .env exists
[ -f .env ] || fail ".env missing — copy .env.example and fill in"
ok ".env present"

# 4. Required env vars
# Parse .env line-by-line instead of sourcing it, so a hostile .env can't
# execute arbitrary shell (e.g. `FOO=$(rm -rf $HOME)`).
while IFS='=' read -r key value || [ -n "$key" ]; do
    # Skip blank lines and comments
    [[ -z "$key" || "$key" =~ ^[[:space:]]*# ]] && continue
    # Strip surrounding whitespace and optional quotes
    key="${key//[[:space:]]/}"
    value="${value%\"}"
    value="${value#\"}"
    value="${value%\'}"
    value="${value#\'}"
    # Only export safe-looking keys (uppercase + digits + underscore)
    if [[ "$key" =~ ^[A-Z][A-Z0-9_]*$ ]]; then
        export "$key=$value"
    fi
done < .env

for v in PRIVATE_KEY PROXY_WALLET TELEGRAM_BOT_TOKEN TELEGRAM_CHAT_ID; do
    [ -n "${!v:-}" ] || fail "$v is empty in .env"
    ok "$v set"
done

# 5. Config parses
uv run python -c "from {{bot_name}}.config import load_config; load_config()" \
    || fail "config.py failed to load"
ok "config.py loads"

# 6. Venue connectivity (skip in --dry-run)
if [ "$DRY_RUN" = "0" ]; then
    uv run python -c "
import sys
from {{bot_name}}.venue.clob_client import ping
sys.exit(0 if ping() else 1)
" || fail "Polymarket CLOB ping failed"
    ok "Polymarket CLOB reachable"
else
    echo "  ⊘ Polymarket CLOB check (skipped: --dry-run)"
fi

echo "=== OK ==="
