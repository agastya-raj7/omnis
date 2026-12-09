"""Restore a pilot backup to a fresh disposable database and compare every table.

Run after scripts/backup.sh on a quiet pilot database:
    sudo python3 scripts/restore_check.py
Source writes during comparison may cause a mismatch; source data is never changed.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import secrets
import subprocess

ROOT = Path(__file__).resolve().parent.parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path)
    args = parser.parse_args()
    archives = list((ROOT / 'backups').glob('*.dump'))
    if args.archive:
        archive = args.archive.resolve()
    elif archives:
        archive = max(archives, key=lambda p: p.stat().st_mtime)
    else:
        raise SystemExit('No logical database backup found; run scripts/backup.sh first.')
    database = 'omnis_restore_test_' + datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S') + '_' + secrets.token_hex(4)
    prefix = ['docker', 'compose', 'exec', '-T', 'db']

    def command(arguments, **kwargs):
        return subprocess.run(prefix + arguments, cwd=ROOT, check=True, capture_output=True, **kwargs)

    def fingerprint(name):
        result = {}
        tables = command(['psql', '-U', 'attendance', '-d', name, '-Atc',
            "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename"]).stdout.decode().splitlines()
        for table in tables:
            # Identifiers come from the database catalog and are quoted, never shell-interpolated.
            quoted = '"' + table.replace('"', '""') + '"'
            query = f"SELECT COUNT(*),md5(COALESCE(string_agg(md5(row_to_json(t)::text),'' ORDER BY row_to_json(t)::text),'')) FROM {quoted} t"
            count, digest = command(['psql', '-U', 'attendance', '-d', name, '-Atc', query]).stdout.decode().strip().split('|')
            result[table] = {'rows': int(count), 'digest': digest}
        return result

    source = fingerprint('attendance')
    # createdb must succeed before cleanup is armed: never remove a pre-existing database.
    command(['createdb', '-U', 'attendance', database])
    try:
        with archive.open('rb') as stream:
            command(['pg_restore', '-U', 'attendance', '-d', database, '--exit-on-error'], stdin=stream)
        restored = fingerprint(database)
        if source != restored or source != fingerprint('attendance'):
            raise RuntimeError('Restore/live comparison differs; check for source writes or a stale archive.')
        for table in ('punches', 'deliveries', 'audit'):
            query = f'SELECT last_value,is_called FROM {table}_id_seq'
            if command(['psql', '-U', 'attendance', '-d', 'attendance', '-Atc', query]).stdout != command(
                    ['psql', '-U', 'attendance', '-d', database, '-Atc', query]).stdout:
                raise RuntimeError('Restored identity sequence differs')
        result = {'archive': archive.name, 'archive_bytes': archive.stat().st_size, 'test_database': database,
                  'tables': restored, 'full_row_digests_match': True, 'identity_sequences_match': True}
    finally:
        command(['dropdb', '-U', 'attendance', database])
    result['test_database_removed'] = True
    target = ROOT / 'docs/verification/management-restore.json'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
