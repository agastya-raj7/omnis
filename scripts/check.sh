#!/usr/bin/env bash
set -euo pipefail
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
cd "$script_dir/.."
case "${1:-}" in
  --full)
    docker compose config --quiet
    docker compose --profile tools run --build --rm verify
    docker compose exec -T app python -c 'import urllib.request; print(urllib.request.urlopen("http://127.0.0.1:8080/healthz", timeout=5).read().decode())'
    ;;
  '')
    python3 scripts/verify.py
    if command -v node >/dev/null; then node --check static/app.js; fi
    ;;
  *) echo 'Usage: bash scripts/check.sh [--full]' >&2; exit 2;;
esac
