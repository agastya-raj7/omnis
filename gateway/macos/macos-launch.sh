#!/bin/bash
# Shared by the macOS .command launchers. No sudo, network changes or VPN secrets.
set -euo pipefail
cd -- "$(dirname -- "$0")"
finish() {
    omnis_status=$?
    if [ "$omnis_status" -ne 0 ]; then
        printf '\nGateway command failed. Read the message above and macOS-Guide.md.\n'
    fi
    if [ -t 0 ] && [ -t 1 ]; then
        printf '\nPress Return to close this window. '
        read -r _ || true
    fi
    return "$omnis_status"
}
trap finish EXIT
case "${1:-}" in
    install)
        omnis_python=''
        for candidate in python3.14 python3.13 python3.12 python3; do
            if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; assert sys.version_info >= (3,12)' >/dev/null 2>&1; then
                omnis_python=$(command -v "$candidate")
                break
            fi
        done
        if [ -z "$omnis_python" ]; then
            printf 'Python 3.12+ is required. Install an approved Python distribution, then run Install.command again.\n' >&2
            exit 1
        fi
        "$omnis_python" -m venv .venv
        .venv/bin/python -m pip install -r requirements.txt
        if [ ! -f gateway.json ]; then
            cp gateway.example.json gateway.json
        fi
        printf 'Installed. Edit gateway.json with your actual addresses, connect the VPN, then run Check.command.\n'
        ;;
    check|start)
        if [ ! -x .venv/bin/python ] || [ ! -f gateway.json ]; then
            printf 'Run Install.command first and configure gateway.json.\n' >&2
            exit 1
        fi
        if [ "$1" = check ]; then
            .venv/bin/python -m gateway.relay --config gateway.json --check
        else
            .venv/bin/python -m gateway.relay --config gateway.json
        fi
        ;;
    *) printf 'Usage: bash macos-launch.sh install|check|start\n' >&2; exit 2 ;;
esac
