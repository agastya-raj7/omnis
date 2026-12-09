#!/usr/bin/env bash
# Creates and validates a logical database backup. Store an additional copy off the VM.
set -euo pipefail
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
cd "$script_dir/.."
umask 077
mkdir -p backups
backup="backups/omnis-$(date -u +%Y%m%dT%H%M%S)-$$.dump"
partial="$backup.partial"
trap 'rm -f -- "$partial"' EXIT
docker compose exec -T db pg_dump -U attendance -d attendance --format=custom > "$partial"
docker compose exec -T db pg_restore --list < "$partial" > /dev/null
mv -- "$partial" "$backup"
echo "Backup created and archive validated: $backup"
echo 'A successful archive check is not a restore test; see docs/VM_HANDOFF.md.'
