"""Transactional, ordered migrations for both new and existing pilot databases."""
import hashlib
from pathlib import Path

MIGRATIONS = Path(__file__).with_name('migrations')


def apply(db, postgres=False):
    if postgres:
        db.execute('SELECT pg_advisory_xact_lock(730180250)')
    else:
        db.execute('BEGIN IMMEDIATE')
    db.execute('CREATE TABLE IF NOT EXISTS schema_migrations '
               '(version INTEGER PRIMARY KEY, checksum TEXT NOT NULL, applied_at TEXT NOT NULL)')
    applied = {row['version']: row['checksum'] for row in db.execute(
        'SELECT version,checksum FROM schema_migrations').fetchall()}
    files = sorted(MIGRATIONS.glob('[0-9][0-9][0-9]_*.sql'))
    available = {int(file.name.split('_')[0]) for file in files}
    if set(applied) - available:
        raise RuntimeError('Database schema is newer than this application')
    for file in files:
        version = int(file.name.split('_')[0])
        content = file.read_text()
        checksum = hashlib.sha256(content.encode()).hexdigest()
        if version in applied:
            if applied[version] != checksum:
                raise RuntimeError('Applied migration checksum changed')
            continue
        # Migration 001 adopts the original bootstrap tables without replacing data.
        if not postgres:
            content = content.replace('BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY', 'INTEGER PRIMARY KEY')
        for statement in content.split(';'):
            if statement.strip():
                db.execute(statement)
        from .store import now
        db.execute('INSERT INTO schema_migrations VALUES(?,?,?)', (version, checksum, now()))
