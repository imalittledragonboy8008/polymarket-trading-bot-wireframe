#!/usr/bin/env bash
# Polymarket Trading Bot Wireframe — init.sh
# Scaffolds a new Polymarket bot directory from this wireframe.

set -euo pipefail

WIREFRAME_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKSPACE_DIR="$(cd "$WIREFRAME_DIR/.." && pwd)"

print_help() {
    cat <<'EOF'
Polymarket Trading Bot Wireframe — init.sh

Usage:
    ./init.sh [--help] [--no-git] [--name=NAME] [--mode=trades|observes_only]
              [--state=yes|no] [--backtest=yes|no]

Options:
    --help              Show this message and exit.
    --no-git            Skip auto git-init of the generated bot directory.
    --name=NAME         Bot name (snake_case). If omitted, prompts.
    --mode=MODE         trades | observes_only. If omitted, prompts.
    --state=yes|no      Generate db/ + migrations. If omitted, prompts.
    --backtest=yes|no   Generate backtest harness stub. If omitted, prompts.

The generated bot directory is created as a sibling of this wireframe.
EOF
}

prompt() {
    local var_name=$1 prompt_text=$2 default=${3:-}
    local current_value="${!var_name:-}"
    if [ -n "$current_value" ]; then
        return  # already set via --flag
    fi
    if [ -n "$default" ]; then
        read -r -p "$prompt_text [$default]: " input
        # printf -v avoids exec'ing user input as shell (no eval).
        printf -v "$var_name" '%s' "${input:-$default}"
    else
        read -r -p "$prompt_text: " input
        printf -v "$var_name" '%s' "$input"
    fi
}

upper() { echo "$1" | tr '[:lower:]' '[:upper:]'; }

main() {
    local no_git=0
    local bot_name=""
    local bot_mode=""
    local needs_state=""
    local needs_backtest=""

    while [[ $# -gt 0 ]]; do
        case "$1" in
            --help|-h) print_help; exit 0 ;;
            --no-git) no_git=1; shift ;;
            --name=*) bot_name="${1#--name=}"; shift ;;
            --mode=*) bot_mode="${1#--mode=}"; shift ;;
            --state=*) needs_state="${1#--state=}"; shift ;;
            --backtest=*) needs_backtest="${1#--backtest=}"; shift ;;
            *) echo "Unknown option: $1" >&2; print_help >&2; exit 2 ;;
        esac
    done

    prompt bot_name "Bot name (snake_case)"
    prompt bot_mode "Bot mode (trades | observes_only)" "trades"
    prompt needs_state "Needs persistent state (yes | no)" "yes"
    prompt needs_backtest "Needs backtest harness (yes | no)" "no"

    # Validate
    [[ "$bot_name" =~ ^[a-z][a-z0-9_]*$ ]] \
        || { echo "ERROR: bot_name must be snake_case (lowercase, digits, underscores)" >&2; exit 1; }
    [[ "$bot_mode" =~ ^(trades|observes_only)$ ]] \
        || { echo "ERROR: bot_mode must be 'trades' or 'observes_only'" >&2; exit 1; }
    [[ "$needs_state" =~ ^(yes|no)$ ]] \
        || { echo "ERROR: needs_state must be 'yes' or 'no'" >&2; exit 1; }
    [[ "$needs_backtest" =~ ^(yes|no)$ ]] \
        || { echo "ERROR: needs_backtest must be 'yes' or 'no'" >&2; exit 1; }

    local bot_name_upper
    bot_name_upper=$(upper "$bot_name")

    local target_dir="$WORKSPACE_DIR/$bot_name"
    [ -e "$target_dir" ] \
        && { echo "ERROR: $target_dir already exists" >&2; exit 1; }

    echo "Creating $target_dir ..."
    mkdir -p "$target_dir"

    # Roll back partial scaffolds — a failure mid-scaffold leaves a corrupt
    # tree that init.sh's own "already exists" check would later trip over.
    trap 'echo "ERROR: scaffold failed; rolling back $target_dir" >&2; rm -rf "$target_dir"' ERR

    # 1. Copy scaffold/, doing {{bot_name}} -> $bot_name and {{BOT_NAME_UPPER}} -> $bot_name_upper
    #    Also rename src/{{bot_name}}/ directory and *.tmpl files.
    (cd "$WIREFRAME_DIR/scaffold" && find . -type f | while read -r f; do
        # Compute destination path with {{bot_name}} substituted
        dest_rel="${f//\{\{bot_name\}\}/$bot_name}"
        dest_rel="${dest_rel%.tmpl}"  # strip .tmpl suffix
        dest="$target_dir/$dest_rel"
        mkdir -p "$(dirname "$dest")"
        sed -e "s/{{bot_name}}/$bot_name/g" \
            -e "s/{{BOT_NAME_UPPER}}/$bot_name_upper/g" \
            "$f" > "$dest"
        # Preserve executable bit for shell scripts
        if [ -x "$f" ]; then chmod +x "$dest"; fi
    done)
    # Ensure scripts are executable regardless of source-side bits — Windows
    # checkouts strip the +x bit, so the loop's `[ -x "$f" ]` check above is
    # not enough to guarantee a runnable scaffold.
    for script in "$target_dir/scripts/doctor.sh" "$target_dir/scripts/migrate.py" "$target_dir/scripts/prune.py"; do
        [ -f "$script" ] && chmod +x "$script"
    done
    echo "  ✓ Copied scaffold/ → $bot_name/ (substituted {{bot_name}}, {{BOT_NAME_UPPER}})"

    # 2. Copy venue_toolkit/ → src/$bot_name/venue/
    mkdir -p "$target_dir/src/$bot_name/venue"
    cp "$WIREFRAME_DIR"/venue_toolkit/*.py "$target_dir/src/$bot_name/venue/"
    cp "$WIREFRAME_DIR/venue_toolkit/README.md" "$target_dir/src/$bot_name/venue/README.md"
    touch "$target_dir/src/$bot_name/venue/__init__.py"
    echo "  ✓ Copied venue_toolkit/ → src/$bot_name/venue/"

    # 3. Copy supervisor_variants/reactive_poller.py → src/$bot_name/supervisor.py
    #    (v0.1: only this variant available; future versions ask)
    sed -e "s/{{bot_name}}/$bot_name/g" \
        -e "s/{{BOT_NAME_UPPER}}/$bot_name_upper/g" \
        "$WIREFRAME_DIR/supervisor_variants/reactive_poller.py" \
        > "$target_dir/src/$bot_name/supervisor.py"
    echo "  ✓ Copied supervisor_variants/reactive_poller.py → src/$bot_name/supervisor.py"

    # 4. Generate config from copytrader archetype (v0.1: only archetype)
    sed -e "s/{{bot_name}}/$bot_name/g" \
        -e "s/{{BOT_NAME_UPPER}}/$bot_name_upper/g" \
        "$WIREFRAME_DIR/archetypes/copytrader.toml.tmpl" \
        > "$target_dir/$bot_name.toml"
    sed -e "s/{{bot_name}}/$bot_name/g" \
        -e "s/{{BOT_NAME_UPPER}}/$bot_name_upper/g" \
        "$WIREFRAME_DIR/archetypes/copytrader.permissive.toml.tmpl" \
        > "$target_dir/$bot_name.permissive.toml"
    echo "  ✓ Generated config from archetypes/copytrader.toml.tmpl"

    # 5. Conditional: strip exposure + intent_log for observer mode.
    #    NOTE: killswitch.py is intentionally kept — supervisor.py imports
    #    Killswitch unconditionally (see supervisor_variants/reactive_poller.py),
    #    and the killswitch is a harmless file-existence check that's just as
    #    useful in observer mode as in trades mode. Stripping it would break
    #    the import.
    if [ "$bot_mode" = "observes_only" ]; then
        rm -f "$target_dir/src/$bot_name/safety/exposure.py"
        rm -rf "$target_dir/src/$bot_name/intent_log"
        echo "  ✓ Stripped exposure, intent_log (mode=observes_only; killswitch retained)"
    fi

    # 6. Conditional: strip db/ + migrations if no state
    if [ "$needs_state" = "no" ]; then
        rm -rf "$target_dir/src/$bot_name/db"
        rm -f "$target_dir/scripts/migrate.py" "$target_dir/scripts/prune.py"
        echo "  ✓ Stripped db/, migrate.py, prune.py (state=no)"
    fi

    # 7. Backtest stub (only if requested)
    if [ "$needs_backtest" = "yes" ]; then
        mkdir -p "$target_dir/backtest" "$target_dir/fixtures/recorded"
        cat > "$target_dir/backtest/README.md" <<EOF
# $bot_name backtest harness

Stub generated by the wireframe. Implement \`replayer.py\` to replay recorded fixtures.
EOF
        touch "$target_dir/backtest/__init__.py"
        touch "$target_dir/backtest/replayer.py"
        touch "$target_dir/fixtures/recorded/.gitkeep"
        echo "  ✓ Generated backtest/ stub (backtest=yes)"
    fi

    # 8. Record wireframe provenance
    local wireframe_sha
    # "no-git" (rather than the ambiguous "unknown") signals to downstream
    # tooling that the wireframe wasn't checked out as a git repo.
    wireframe_sha=$(cd "$WIREFRAME_DIR" && git rev-parse --short HEAD 2>/dev/null || echo "no-git")
    echo "$wireframe_sha" > "$target_dir/.scaffold-version"
    echo "  ✓ Recorded wireframe SHA $wireframe_sha in .scaffold-version"

    # 9. Optional git init
    if [ "$no_git" = "0" ]; then
        (cd "$target_dir" && git init -q && git add . \
            && git commit -q -m "chore: scaffold from polymarket wireframe @ $wireframe_sha")
        echo "  ✓ Initialized git repo, made initial commit"
    fi

    # Disarm rollback trap — scaffold completed successfully.
    trap - ERR

    cat <<EOF

Next steps:
  cd "$target_dir"
  cp .env.example .env  # fill in PRIVATE_KEY, TELEGRAM_BOT_TOKEN, PROXY_WALLET
  uv sync
  ./scripts/doctor.sh

EOF
}

main "$@"
