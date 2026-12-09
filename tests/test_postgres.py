"""Optional real PostgreSQL suite, isolated in a random schema."""
import importlib.util
import os
import secrets
import unittest
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
import test_store
from attendance.store import Store

URL = os.environ.get('TEST_POSTGRES_URL', '')
AVAILABLE = bool(URL) and importlib.util.find_spec('psycopg_pool') is not None


@unittest.skipUnless(AVAILABLE, 'Set TEST_POSTGRES_URL and install psycopg dependencies')
class PostgresTests(test_store.StorageTests):
    def setUp(self):
        import psycopg
        from psycopg import sql
        self.schema = 'attendance_test_' + secrets.token_hex(8)
        with psycopg.connect(URL, autocommit=True) as db:
            db.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(self.schema)))
        parts = urlsplit(URL)
        query = dict(parse_qsl(parts.query))
        query['options'] = '-csearch_path=' + self.schema
        self.path = urlunsplit(parts._replace(query=urlencode(query)))
        self.store = Store(self.path)
        self.device = self.store.register({'id':'gate-1','name':'Main gate','site':'Factory'})

    def tearDown(self):
        import psycopg
        from psycopg import sql
        self.store.pool.close()
        with psycopg.connect(URL, autocommit=True) as db:
            db.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(self.schema)))
