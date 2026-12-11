"""Device network policy, address tracking, proxy trust and failed-authentication lockout."""
import base64
import importlib.util
import os
import tempfile
import unittest
from unittest.mock import patch

available = all(importlib.util.find_spec(m) for m in ('fastapi', 'httpx'))
IDENTITY = {'device-type': '8', 'serial-no': 'AABBCCDDEEFF'}
PROXY = '172.18.0.1'


class FakeClock:
    def __init__(self):
        self.value = 1000.0

    def __call__(self):
        return self.value


class PolicyParsingTests(unittest.TestCase):
    def test_lan_networks_validation(self):
        from attendance.netpolicy import parse_lan_networks
        self.assertEqual([str(n) for n in parse_lan_networks()], ['192.168.0.0/21'])
        self.assertEqual([str(n) for n in parse_lan_networks(' 10.20.0.0/16, 192.168.0.0/21 ,fd00::/64')],
                         ['10.20.0.0/16', '192.168.0.0/21', 'fd00::/64'])
        for bad in ('0.0.0.0/0', '8.8.8.0/24', '203.0.113.0/24', '192.168.0.1/21', 'office', '',
                    '192.0.0.0/8', '172.0.0.0/8', '::/0', '100.64.0.0/10', '127.0.0.0/8', ','.join(['10.0.0.0/24'] * 33)):
            with self.subTest(bad=bad), self.assertRaises(RuntimeError):
                parse_lan_networks(bad)

    def test_trusted_proxy_validation(self):
        from attendance.netpolicy import parse_lan_networks, parse_trusted_proxies
        lan = parse_lan_networks()
        self.assertEqual(parse_trusted_proxies('', lan), ())
        self.assertEqual([str(n) for n in parse_trusted_proxies('172.18.0.1, 127.0.0.1', lan)], ['172.18.0.1/32', '127.0.0.1/32'])
        # Too broad, public, malformed, or overlapping the terminal LAN (would let terminals spoof).
        for bad in ('0.0.0.0/0', '172.18.0.0/16', '203.0.113.1', '8.8.8.8', 'proxy', '192.168.0.195', '192.168.5.0/24'):
            with self.subTest(bad=bad), self.assertRaises(RuntimeError):
                parse_trusted_proxies(bad, lan)

    def test_throttle_memory_is_bounded(self):
        from attendance.netpolicy import AuthThrottle
        throttle = AuthThrottle(max_entries=100)
        for i in range(5000):
            throttle.failure(throttle.keys(f'10.{i // 65536}.{i // 256 % 256}.{i % 256}', f'dev-{i}', f'{i:012X}'))
        self.assertLessEqual(len(throttle.entries), 100)
        self.assertEqual(throttle.audits, {})

    def test_throttle_window_cooldown_and_success(self):
        from attendance.netpolicy import AuthThrottle
        clock = FakeClock()
        throttle = AuthThrottle(clock=clock)
        keys = throttle.keys('203.0.113.5', 'matrix-1')
        for _ in range(9):
            throttle.failure(keys)
        self.assertEqual(throttle.retry_after(keys), 0)
        clock.value += 601  # Window expired: counting starts again.
        for _ in range(9):
            throttle.failure(keys)
        self.assertEqual(throttle.retry_after(keys), 0)
        throttle.failure(keys)
        self.assertEqual(throttle.retry_after(keys), 900)
        clock.value += 900.5
        self.assertEqual(throttle.retry_after(keys), 0)


@unittest.skipUnless(available, 'FastAPI/httpx unavailable; install requirements-dev.txt')
class NetworkSecurityTests(unittest.TestCase):
    extra_env = {'OMNIS_TRUSTED_PROXIES': PROXY}

    def setUp(self):
        from fastapi.testclient import TestClient
        from attendance.server import create_app
        self.temp = tempfile.TemporaryDirectory()
        env = {'ADMIN_TOKEN': 'a' * 64, 'DATABASE_URL': self.database_url(), 'OMNIS_TOKEN_API': '1', **self.extra_env}
        self.env = patch.dict(os.environ, env)
        self.env.start()
        for name in ('OMNIS_LAN_NETWORKS',):
            os.environ.pop(name, None)
        self.client = TestClient(create_app())
        self.client.__enter__()
        self.auth = {'Authorization': 'Bearer ' + 'a' * 64}
        self.client.post('/api/sites', headers=self.auth, json={'name': 'Test'})
        response = self.client.post('/api/matrix/devices', headers=self.auth, json={
            'id': 'matrix-1', 'name': 'Pilot', 'site': 'Test', 'model': 'ARGO FACEE', 'firmware': 'V01R22.01',
            'serial_no': 'AABBCCDDEEFF', 'device_type': 8, 'address': '192.168.5.80'})
        self.assertEqual(response.status_code, 201)
        self.token = response.json()['token']
        self.basic = self.basic_auth('matrix-1', self.token)
        self.clock = FakeClock()
        self.devices = []

    def database_url(self):
        return f'sqlite:///{self.temp.name}/test.db'

    def tearDown(self):
        for device in self.devices:
            device.__exit__(None, None, None)
        self.client.__exit__(None, None, None)
        self.env.stop()
        self.temp.cleanup()

    @staticmethod
    def basic_auth(user, password):
        return {'Authorization': 'Basic ' + base64.b64encode(f'{user}:{password}'.encode()).decode()}

    def device_app(self):
        """One device listener process (shared throttle state) for the whole test."""
        from attendance.server import create_device_app
        app = create_device_app()
        return app

    def connect(self, app, ip, https=False):
        from fastapi.testclient import TestClient
        client = TestClient(app, client=(ip, 40000), base_url='https://omnis.test' if https else 'http://testserver')
        client.__enter__()
        app.state.matrix_throttle.clock = self.clock
        self.devices.append(client)
        return client

    def terminal(self):
        return self.client.get('/api/matrix/devices', headers=self.auth).json()[0]

    def audits(self, action):
        return [row for row in self.client.get('/api/audit', headers=self.auth).json() if row['action'] == action]

    def login(self, client, headers=None, identity=IDENTITY, **kwargs):
        return client.post('/matrix/push/login', data=identity, headers=headers or self.basic, **kwargs)

    def test_lan_mode_follows_dhcp_change_inside_trusted_networks(self):
        app = self.device_app()
        first = self.connect(app, '192.168.5.80')
        self.assertIn('status=1', self.login(first).text)
        self.assertEqual(self.audits('matrix.address_changed'), [])
        moved = self.connect(app, '192.168.5.190')
        self.assertIn('status=1', self.login(moved).text)
        terminal = self.terminal()
        self.assertEqual((terminal['address'], terminal['previous_address'], terminal['last_peer_ip']),
                         ('192.168.5.190', '192.168.5.80', '192.168.5.190'))
        self.assertTrue(terminal['address_changed_at'])
        changes = self.audits('matrix.address_changed')
        self.assertEqual(len(changes), 1)
        self.assertIn('192.168.5.80 -> 192.168.5.190', changes[0]['detail'])
        # Further polls from the same address do not write another change.
        for _ in range(3):
            self.assertIn('<status>1</status>', moved.post('/matrix/push/poll', data=IDENTITY, headers=self.basic).text)
        self.assertEqual(len(self.audits('matrix.address_changed')), 1)
        self.assertEqual(self.terminal()['address_changed_at'], terminal['address_changed_at'])
        # Another subnet inside 192.168.0.0/21 is still the office network.
        self.assertIn('status=1', self.login(self.connect(app, '192.168.0.44')).text)
        self.assertEqual(self.terminal()['previous_address'], '192.168.5.190')

    def test_lan_mode_rejects_outside_trusted_networks(self):
        app = self.device_app()
        for ip in ('203.0.113.5', '192.168.9.80', '10.1.2.3', PROXY):
            with self.subTest(ip=ip):
                response = self.login(self.connect(app, ip))
                self.assertEqual(response.status_code, 401)
        self.assertEqual(self.terminal()['address'], '192.168.5.80')
        rejected = self.audits('matrix.auth_rejected')
        self.assertEqual(len(rejected), 1)  # Throttled: one row per terminal per 5 minutes.
        self.assertIn('source=203.0.113.5 reason=wrong_network attempts=1', rejected[0]['detail'])
        self.assertNotIn(self.token, rejected[0]['detail'])
        summary = self.terminal()['rejected_attempts']
        self.assertEqual((summary['count'], summary['last_source'], summary['last_reason']), (1, '203.0.113.5', 'wrong_network'))

    def test_configured_lan_networks_are_enforced(self):
        from attendance.server import create_device_app
        with patch.dict(os.environ, {'OMNIS_LAN_NETWORKS': '10.50.0.0/16'}):
            app = create_device_app()
        self.assertEqual(self.login(self.connect(app, '192.168.5.80')).status_code, 401)
        self.assertIn('status=1', self.login(self.connect(app, '10.50.3.4')).text)
        self.assertEqual(self.terminal()['address'], '10.50.3.4')

    def test_invalid_network_configuration_fails_at_startup(self):
        from attendance.server import create_app, create_device_app
        for env in ({'OMNIS_LAN_NETWORKS': '0.0.0.0/0'}, {'OMNIS_LAN_NETWORKS': '8.8.8.0/24'},
                    {'OMNIS_TRUSTED_PROXIES': '192.168.0.195'}, {'OMNIS_TRUSTED_PROXIES': '*'}):
            with self.subTest(env=env), patch.dict(os.environ, env), self.assertRaises(RuntimeError):
                create_device_app()
            with patch.dict(os.environ, env), self.assertRaises(RuntimeError):
                create_app()

    def test_internet_mode_requires_https_and_follows_public_addresses(self):
        self.client.put('/api/matrix/devices/matrix-1/connection', headers=self.auth, json={'connection_mode': 'internet'})
        app = self.device_app()
        self.assertEqual(self.login(self.connect(app, '203.0.113.10')).status_code, 401)
        for ip in ('203.0.113.10', '198.51.100.20'):
            self.assertIn('status=1', self.login(self.connect(app, ip, https=True)).text)
            self.assertEqual(self.terminal()['address'], ip)
        self.assertEqual(self.terminal()['previous_address'], '203.0.113.10')
        self.assertIn('reason=not_https', self.audits('matrix.auth_rejected')[0]['detail'])

    def test_trusted_proxy_supplies_client_ip_and_https(self):
        self.client.put('/api/matrix/devices/matrix-1/connection', headers=self.auth, json={'connection_mode': 'internet'})
        app = self.device_app()
        nginx = self.connect(app, PROXY)
        headers = {**self.basic, 'X-Forwarded-For': '203.0.113.77', 'X-Forwarded-Proto': 'https'}
        self.assertIn('status=1', self.login(nginx, headers).text)
        self.assertEqual(self.terminal()['address'], '203.0.113.77')
        # Without the HTTPS header the same proxied request is plain HTTP and rejected.
        self.assertEqual(self.login(nginx, {**self.basic, 'X-Forwarded-For': '203.0.113.77'}).status_code, 401)

    def test_lan_terminal_through_trusted_proxy_uses_forwarded_address(self):
        app = self.device_app()
        nginx = self.connect(app, PROXY)
        office = {**self.basic, 'X-Forwarded-For': '192.168.5.200', 'X-Forwarded-Proto': 'https'}
        self.assertIn('status=1', self.login(nginx, office).text)
        self.assertEqual(self.terminal()['address'], '192.168.5.200')
        # Proxy without X-Forwarded-For stays the bridge gateway, which is never a LAN address.
        self.assertEqual(self.login(nginx).status_code, 401)
        # Right-most entry is the one nginx appended; a client-supplied left entry is ignored.
        spoof = {**self.basic, 'X-Forwarded-For': '192.168.5.81, 203.0.113.9', 'X-Forwarded-Proto': 'https'}
        self.assertEqual(self.login(nginx, spoof).status_code, 401)

    def test_direct_clients_cannot_spoof_forwarded_headers(self):
        app = self.device_app()
        # LAN-mode terminal: an Internet peer claiming an office IP is still the Internet peer.
        attacker = self.connect(app, '203.0.113.9')
        spoof = {**self.basic, 'X-Forwarded-For': '192.168.5.80', 'X-Forwarded-Proto': 'https'}
        self.assertEqual(self.login(attacker, spoof).status_code, 401)
        # Internet-mode terminal: a direct LAN client cannot claim HTTPS or another address.
        self.client.put('/api/matrix/devices/matrix-1/connection', headers=self.auth, json={'connection_mode': 'internet'})
        direct = self.connect(app, '192.168.5.80')
        self.assertEqual(self.login(direct, spoof).status_code, 401)
        self.assertIn('status=1', self.login(self.connect(app, '192.168.5.80', https=True), spoof).text)
        self.assertEqual(self.terminal()['address'], '192.168.5.80')
        # With no trusted proxy configured, even the gateway address is not trusted.
        from attendance.server import create_device_app
        with patch.dict(os.environ, {'OMNIS_TRUSTED_PROXIES': ''}):
            untrusted = self.connect(create_device_app(), PROXY)
        self.assertEqual(self.login(untrusted, {**self.basic, 'X-Forwarded-For': '203.0.113.1', 'X-Forwarded-Proto': 'https'}).status_code, 401)

    def test_lockout_after_failures_is_uniform_and_clears_on_success(self):
        app = self.device_app()
        attacker = self.connect(app, '203.0.113.50')
        wrong = self.basic_auth('matrix-1', 'wrong')
        bodies = set()
        variants = [(attacker, wrong, IDENTITY), (attacker, self.basic, IDENTITY),  # bad password / wrong network
                    (self.connect(app, '192.168.5.80'), self.basic, {**IDENTITY, 'serial-no': '000000000001'})]
        for client, headers, identity in variants:
            response = self.login(client, headers, identity)
            self.assertEqual(response.status_code, 401)
            bodies.add((response.text, tuple(sorted((k, v) for k, v in response.headers.items() if k != 'content-length'))))
        self.assertEqual(len(bodies), 1)  # No hint about which part failed.
        for _ in range(25):  # Per-IP limit is 30 failures; identity (terminal ID/serial) locks are not enforced.
            self.assertEqual(self.login(attacker, wrong).status_code, 401)
        # The attacker never locks the terminal ID: the real terminal signs in from another address meanwhile.
        self.assertIn('status=1', self.login(self.connect(app, '192.168.5.82')).text)
        # An unknown ID is indistinguishable from a known one with a wrong password.
        unknown = self.login(attacker, self.basic_auth('ghost', 'x'))
        self.assertEqual((unknown.status_code, unknown.text), (401, next(iter(bodies))[0]))
        for _ in range(2):
            self.assertEqual(self.login(attacker, wrong).status_code, 401)
        locked = self.login(attacker, self.basic)  # Correct credentials are not even checked while the IP is locked.
        self.assertEqual(locked.status_code, 429)
        self.assertTrue(1 <= int(locked.headers['Retry-After']) <= 900)
        self.assertEqual(self.login(attacker, wrong).text, locked.text)
        self.clock.value += 901
        # A fresh office IP that never authenticated: the device-ID lock has expired, success clears counters.
        office = self.connect(app, '192.168.5.81')
        self.assertIn('status=1', self.login(office).text)
        for _ in range(9):
            self.assertEqual(self.login(attacker, wrong).status_code, 401)
        self.assertIn('status=1', self.login(office).text)
        for _ in range(9):
            self.assertEqual(self.login(attacker, wrong).status_code, 401)
        self.assertIn('status=1', self.login(office).text)  # Counter was cleared, so 9+9 never locked.

    def test_remote_attacker_cannot_lock_out_terminal_at_its_known_address(self):
        app = self.device_app()
        terminal = self.connect(app, '192.168.5.80')
        self.assertIn('status=1', self.login(terminal).text)
        wrong = self.basic_auth('matrix-1', 'wrong')
        for i in range(12):
            self.connect(app, f'198.51.100.{i + 1}')  # distinct IPs so the per-IP lock does not trigger
            self.login(self.devices[-1], wrong)
        # Naming a terminal's ID with wrong passwords locks nobody else out, even at a new address (e.g. after a restart).
        self.assertIn('status=1', self.login(self.connect(app, '192.168.5.99')).text)
        self.assertIn('status=1', self.login(terminal).text)

    def test_ipv6_addresses_share_one_counter_per_64_and_locks_survive_floods(self):
        from attendance.netpolicy import AuthThrottle
        throttle = AuthThrottle(max_entries=16, clock=self.clock)
        self.assertEqual(throttle.keys('2001:db8:1:2::1'), throttle.keys('2001:db8:1:2:ffff::9'))
        self.assertNotEqual(throttle.keys('2001:db8:1:2::1'), throttle.keys('2001:db8:1:3::1'))
        self.assertEqual(throttle.keys('203.0.113.5'), [('ip', '203.0.113.5')])
        for i in range(30):  # rotating inside one /64 still reaches the per-address limit
            throttle.failure(throttle.keys(f'2001:db8:1:2::{i + 1:x}'))
        self.assertTrue(throttle.retry_after(throttle.keys('2001:db8:1:2::abcd')))
        for i in range(200):  # a flood of other addresses does not flush the active lock
            throttle.failure(throttle.keys(f'198.51.100.{i % 250 + 1}'))
        self.assertTrue(throttle.retry_after(throttle.keys('2001:db8:1:2::abcd')))
        self.assertLessEqual(len(throttle.entries), 16)

    def test_per_ip_lockout_and_credentialless_challenge(self):
        app = self.device_app()
        probe = self.connect(app, '203.0.113.60')
        for _ in range(50):  # Credential-less challenge requests are not failures.
            self.assertEqual(probe.post('/matrix/push/login', data=IDENTITY).status_code, 401)
        for i in range(30):
            self.assertEqual(self.login(probe, self.basic_auth(f'guess-{i}', 'x')).status_code, 401)
        self.assertEqual(self.login(probe, self.basic_auth('guess-new', 'x')).status_code, 429)
        self.assertEqual(probe.post('/matrix/push/login', data=IDENTITY, headers={'Authorization': 'Basic !!'}).status_code, 429)
        self.assertLessEqual(len(app.state.matrix_throttle.entries), 4096)

    def test_rejection_audit_is_throttled_and_reported(self):
        app = self.device_app()
        attacker = self.connect(app, '203.0.113.70')
        wrong = self.basic_auth('matrix-1', 'wrong')
        for _ in range(5):
            self.login(attacker, wrong)
        for i in range(5):
            self.login(attacker, self.basic_auth(f'unknown-{i}', 'x'))
        self.assertEqual(len(self.audits('matrix.auth_rejected')), 2)  # one for matrix-1, one for all unknown IDs
        self.clock.value += 301
        self.login(self.connect(app, '203.0.113.71'), wrong)
        rows = self.audits('matrix.auth_rejected')
        self.assertEqual(len(rows), 3)
        self.assertIn('source=203.0.113.71 reason=bad_credentials attempts=5', rows[0]['detail'])
        summary = self.terminal()['rejected_attempts']
        self.assertEqual((summary['count'], summary['last_source'], summary['last_reason']), (6, '203.0.113.71', 'bad_credentials'))
        report = self.client.get('/api/matrix/auth-rejections', headers=self.auth).json()
        self.assertEqual(report['terminals']['matrix-1']['count'], 6)
        self.assertEqual(report['unknown_terminal']['count'], 1)
        self.assertEqual(self.client.get('/api/matrix/auth-rejections?hours=0', headers=self.auth).status_code, 400)
        self.assertEqual(self.client.get('/api/matrix/network-policy', headers=self.auth).json(), {'lan_networks': ['192.168.0.0/21']})

    def test_unchanged_address_poll_does_not_update_matrix_row(self):
        app = self.device_app()
        client = self.connect(app, '192.168.5.80')
        self.assertIn('status=1', self.login(client).text)
        from attendance.store import Store
        statements = []
        original = Store.connect

        from contextlib import contextmanager

        @contextmanager
        def traced(store):
            with original(store) as db:
                execute = db.execute

                class Proxy:
                    def __getattr__(self, name):
                        return getattr(db, name)

                    def execute(self, sql, *args):
                        statements.append(sql)
                        return execute(sql, *args)
                yield Proxy()
        with patch.object(Store, 'connect', traced):
            self.assertIn('<status>1</status>', client.post('/matrix/push/poll', data=IDENTITY, headers=self.basic).text)
        self.assertTrue(statements)
        self.assertFalse([s for s in statements if s.lstrip().upper().startswith('UPDATE MATRIX_DEVICES')])
        self.assertFalse([s for s in statements if 'INSERT INTO audit' in s])

    # ------------------------------------------------------------- admin portal throttling
    def portal(self, ip):
        from fastapi.testclient import TestClient
        from attendance.server import create_app
        app = create_app()
        client = TestClient(app, client=(ip, 50000))
        client.__enter__()
        app.state.admin_throttle.clock = self.clock
        self.devices.append(client)
        return app, client

    def test_admin_token_lockout_per_ip(self):
        app, attacker = self.portal('203.0.113.80')
        bad = {'Authorization': 'Bearer ' + 'b' * 64}
        for _ in range(30):  # Signed-out portal requests present no token and are not counted.
            self.assertEqual(attacker.get('/api/summary').status_code, 401)
            self.assertEqual(attacker.get('/api/summary', headers={'Authorization': 'Bearer '}).status_code, 401)
        first = attacker.get('/api/summary', headers=bad)
        self.assertEqual(first.status_code, 401)
        for header in ({'Authorization': 'Basic eDp5'}, {'Authorization': 'Bearer short'}):
            self.assertEqual(attacker.get('/api/summary', headers=header).text, first.text)
        for _ in range(7):
            self.assertEqual(attacker.get('/api/matrix/devices', headers=bad).status_code, 401)
        locked = attacker.get('/api/summary', headers=self.auth)  # Correct token not compared while locked.
        self.assertEqual(locked.status_code, 429)
        self.assertTrue(1 <= int(locked.headers['Retry-After']) <= 900)
        self.assertEqual(attacker.get('/api/summary', headers=bad).text, locked.text)
        self.assertNotIn('b' * 64, locked.text)
        # Another IP with the correct token is unaffected.
        from fastapi.testclient import TestClient
        office = TestClient(app, client=('192.168.1.20', 50001))
        office.__enter__()
        self.devices.append(office)
        self.assertEqual(office.get('/api/summary', headers=self.auth).status_code, 200)
        self.clock.value += 901
        self.assertEqual(attacker.get('/api/summary', headers=self.auth).status_code, 200)

    def test_admin_lockout_uses_real_ip_behind_trusted_proxy_only(self):
        app, nginx = self.portal(PROXY)
        bad = {'Authorization': 'Bearer wrong'}
        for _ in range(10):
            nginx.get('/api/summary', headers={**bad, 'X-Forwarded-For': '203.0.113.90'})
        self.assertEqual(nginx.get('/api/summary', headers={**self.auth, 'X-Forwarded-For': '203.0.113.90'}).status_code, 429)
        self.assertEqual(nginx.get('/api/summary', headers={**self.auth, 'X-Forwarded-For': '203.0.113.91'}).status_code, 200)
        # A direct (untrusted) client cannot rotate X-Forwarded-For to escape its own lockout.
        from fastapi.testclient import TestClient
        direct = TestClient(app, client=('203.0.113.92', 50002))
        direct.__enter__()
        self.devices.append(direct)
        for i in range(10):
            direct.get('/api/summary', headers={**bad, 'X-Forwarded-For': f'198.51.100.{i}'})
        self.assertEqual(direct.get('/api/summary', headers={**self.auth, 'X-Forwarded-For': '198.51.100.200'}).status_code, 429)

    def test_admin_throttle_memory_bound(self):
        app, _ = self.portal('127.0.0.1')
        throttle = app.state.admin_throttle
        throttle.max_entries = 50
        for i in range(500):
            throttle.failure(throttle.keys(f'198.51.{i // 256}.{i % 256}'))
        self.assertLessEqual(len(throttle.entries), 50)


@unittest.skipUnless(available and os.environ.get('TEST_POSTGRES_URL') and importlib.util.find_spec('psycopg_pool'),
                     'PostgreSQL network-security tests require TEST_POSTGRES_URL and dependencies')
class PostgresNetworkSecurityTests(NetworkSecurityTests):
    def database_url(self):
        import secrets
        import psycopg
        from psycopg import sql
        from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
        self.schema = 'attendance_test_net_' + secrets.token_hex(8)
        self.base_url = os.environ['TEST_POSTGRES_URL']
        with psycopg.connect(self.base_url, autocommit=True) as db:
            db.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(self.schema)))
        parts = urlsplit(self.base_url)
        query = dict(parse_qsl(parts.query))
        query['options'] = '-csearch_path=' + self.schema
        return urlunsplit(parts._replace(query=urlencode(query)))

    def tearDown(self):
        super().tearDown()
        import psycopg
        from psycopg import sql
        with psycopg.connect(self.base_url, autocommit=True) as db:
            db.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(self.schema)))
