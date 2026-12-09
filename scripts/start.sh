#!/usr/bin/env bash
# Non-destructive startup: preserve .env, volumes and stored attendance records.
set -euo pipefail
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
cd "$script_dir/.."
command -v docker >/dev/null || { echo 'Docker Engine is required. See docs/VM_HANDOFF.md.' >&2; exit 1; }
docker compose version >/dev/null
docker info >/dev/null
command -v python3 >/dev/null || { echo 'Python 3 is required to generate configuration.' >&2; exit 1; }
umask 077
python3 - <<'PY'
from pathlib import Path
import re
import secrets
p = Path('.env')
if not p.exists():
    with p.open('x') as output:
        output.write(f'ADMIN_TOKEN={secrets.token_hex(32)}\nPOSTGRES_PASSWORD={secrets.token_hex(32)}\n')
    p.chmod(0o600)
    print('Created private .env with independent random secrets.')
else:
    values = dict(line.split('=', 1) for line in p.read_text().splitlines()
                  if line.strip() and not line.lstrip().startswith('#') and '=' in line)
    if not re.fullmatch(r'[A-Za-z0-9_-]{32,}', values.get('ADMIN_TOKEN', '')):
        raise SystemExit('Existing .env has an invalid or placeholder ADMIN_TOKEN; update it manually.')
    if not re.fullmatch(r'[A-Fa-f0-9]{32,}', values.get('POSTGRES_PASSWORD', '')):
        raise SystemExit('Existing .env must contain a generated hex POSTGRES_PASSWORD; do not change an established DB password without migration.')
    p.chmod(0o600)
    print('Reusing existing .env; credentials and database volume will be preserved.')
PY
docker compose config --quiet
docker compose up --build -d --wait --wait-timeout 180
echo 'Omnis is running on http://127.0.0.1:8080 on this VM.'
echo 'Next: bash scripts/check.sh --full'
echo 'Administrator token: read ADMIN_TOKEN from .env privately. Do not paste it into chat.'
