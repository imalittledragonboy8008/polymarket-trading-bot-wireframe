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
    ./init.sh [--help] [--no-git]

Options:
    --help      Show this message and exit.
    --no-git    Skip auto git-init of the generated bot directory.

The script will prompt for:
    - Bot name (snake_case)
    - Bot mode (trades | observes_only)
    - Needs persistent state (yes | no)
    - Needs backtest harness (yes | no)

The generated bot directory is created as a sibling of this wireframe.
EOF
}

main() {
    local no_git=0
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --help|-h)
                print_help
                exit 0
                ;;
            --no-git)
                no_git=1
                shift
                ;;
            *)
                echo "Unknown option: $1" >&2
                print_help >&2
                exit 2
                ;;
        esac
    done

    echo "TODO: prompts and assembly (see Task 26)"
    echo "WIREFRAME_DIR=$WIREFRAME_DIR"
    echo "WORKSPACE_DIR=$WORKSPACE_DIR"
    echo "no_git=$no_git"
}

main "$@"
