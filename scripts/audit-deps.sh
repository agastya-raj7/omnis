#!/usr/bin/env bash
# Dependency upkeep check for the running Omnis app container.
#   sudo bash scripts/audit-deps.sh
# 1. Lists Python libraries with a newer release (pip list --outdated).
# 2. Checks the exact installed versions against the OSV vulnerability database with pip-audit,
#    run in a throwaway python container (only package names + versions leave the server).
# To update: raise the bounds in requirements.txt, run `bash scripts/check.sh --full`, back up,
# then rebuild with `docker compose --profile matrix build --pull app matrix` and restart.
set -euo pipefail
# OMNIS_DIR is set by the root-owned copy in /usr/local/sbin (it cannot find the repo from its own path).
cd "${OMNIS_DIR:-$(dirname "$0")/..}"
freeze=$(docker compose exec -T app pip freeze 2>/dev/null)
pipver=$(docker compose exec -T app pip --version | awk '{print $2}')
echo "== Libraries with newer versions available"
docker compose exec -T app pip list --outdated --disable-pip-version-check 2>/dev/null || true
echo
echo "== Known vulnerabilities (OSV)"
printf '%s\npip==%s\n' "$freeze" "$pipver" | docker run --rm -i python:3.12-slim sh -c \
  'pip install -q --disable-pip-version-check pip-audit >/dev/null 2>&1 && cat > /tmp/r.txt && pip-audit -r /tmp/r.txt --no-deps --disable-pip --vulnerability-service osv --desc off' \
  && echo "No known vulnerabilities."
