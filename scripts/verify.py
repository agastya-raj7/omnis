"""Local core checks, or complete HTTP + PostgreSQL verification on the VM."""
import argparse
import importlib.util
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
parser = argparse.ArgumentParser()
parser.add_argument('--full', action='store_true')
args = parser.parse_args()
if args.full:
    missing = [m for m in ('fastapi','httpx','psycopg','psycopg_pool') if importlib.util.find_spec(m) is None]
    if missing or not os.environ.get('TEST_POSTGRES_URL'):
        raise SystemExit('Full verification requires installed HTTP/PostgreSQL dependencies and TEST_POSTGRES_URL.')
suite = unittest.defaultTestLoader.discover(str(ROOT / 'tests'))
result = unittest.TextTestRunner(verbosity=2).run(suite)
if args.full and result.skipped:
    raise SystemExit('Full verification failed: no skipped tests are permitted.')
if result.skipped:
    print(f'LIMITATION: {len(result.skipped)} tests skipped. Run bash scripts/check.sh --full on the VM.')
raise SystemExit(0 if result.wasSuccessful() else 1)
