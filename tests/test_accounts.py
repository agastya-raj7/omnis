"""Named accounts, roles, site scope, TOTP sign-in and email settings."""
import importlib.util
import os
import tempfile
import time
import unittest
from unittest.mock import patch

available = all(importlib.util.find_spec(m) for m in ('fastapi', 'httpx', 'segno', 'cryptography'))
H = {'X-Omnis-Request': '1'}
PASSWORD = 'Correct-horse-battery-9'


@unittest.skipUnless(available, 'FastAPI/httpx/segno/cryptography unavailable; install requirements-dev.txt')
class AccountTests(unittest.TestCase):
    token_api = '1'

    def setUp(self):
        from fastapi.testclient import TestClient
        from attendance.server import create_app
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {'ADMIN_TOKEN': 'a' * 64, 'DATABASE_URL': self.database_url(),
                                           'OMNIS_TOKEN_API': self.token_api})
        self.env.start()
        self.app = create_app()
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.admin = {'Authorization': 'Bearer ' + 'a' * 64}
        for contractor in ('Acme', 'Other', 'Acme, Sons'):
            self.client.post('/api/contractors', headers=self.admin, json={'name': contractor})
        self.step = int(time.time()) // 30
        self.secrets = {}

    def database_url(self):
        if not hasattr(self, '_url'):
            self._url = f'sqlite:///{self.temp.name}/test.db'
        return self._url

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.env.stop()
        self.temp.cleanup()

    def store(self):
        return self.client.app_state['store'] if hasattr(self.client, 'app_state') else None

    def new_client(self):
        from fastapi.testclient import TestClient
        return TestClient(self.app)

    def code(self, email, offset=0):
        from attendance.accounts import totp_at
        return totp_at(self.secrets[email], self.step + offset)

    def setup_link(self, response):
        url = response.json().get('setup_url') or response.json().get('url')
        self.assertTrue(url, response.text)
        return url.split('token=')[1]

    def make_user(self, email, role, **extra):
        body = {'email': email, 'name': extra.pop('name', email.split('@')[0].title()), 'role': role, **extra}
        if role != 'owner' and 'sites' not in body and 'all_sites' not in body:
            body['all_sites'] = True
        response = self.client.post('/api/users', headers=self.admin, json=body)
        self.assertEqual(response.status_code, 201, response.text)
        self.assertFalse(response.json()['email_sent'])  # no SMTP configured in tests
        token = self.setup_link(response)
        browser = self.new_client()
        self.assertEqual(browser.get('/api/auth/link', params={'token': token}).json()['email'], email)
        self.assertEqual(browser.post('/api/auth/link', headers=H, json={'token': token, 'password': PASSWORD}).status_code, 200)
        self.assertEqual(browser.post('/api/auth/link', headers=H, json={'token': token, 'password': PASSWORD}).status_code, 404)
        return response.json()['user'], browser

    def sign_in(self, browser, email, offset=0, first=False):
        response = browser.post('/api/auth/login', headers=H, json={'email': email, 'password': PASSWORD})
        self.assertEqual(response.status_code, 200, response.text)
        if response.json()['stage'] == 'mfa_setup':
            info = browser.get('/api/auth/mfa/setup').json()
            self.secrets[email] = info['secret']
            self.assertTrue(browser.get('/api/auth/mfa/qr.svg').text.startswith('<svg'))
            done = browser.post('/api/auth/mfa/setup', headers=H, json={'code': self.code(email, offset)})
            self.assertEqual(done.status_code, 200, done.text)
            self.assertEqual(len(done.json()['recovery_codes']), 10)
            return done.json()['recovery_codes']
        done = browser.post('/api/auth/mfa', headers=H, json={'code': self.code(email, offset)})
        self.assertEqual(done.status_code, 200, done.text)
        return None

    def person(self, email, role, **extra):
        user, browser = self.make_user(email, role, **extra)
        codes = self.sign_in(browser, email)
        return user, browser, codes

    # ------------------------------------------------------------------ sign-in flow
    def test_invite_password_rules_mfa_enrolment_and_session(self):
        response = self.client.post('/api/users', headers=self.admin, json={'email': 'Owner@Parason.com', 'name': 'Asha Owner', 'role': 'owner'})
        token = self.setup_link(response)
        browser = self.new_client()
        for weak in ('short', 'password1234', 'Ashaowner-2026-x', 'owner-strong-pw-1'):
            self.assertEqual(browser.post('/api/auth/link', headers=H, json={'token': token, 'password': weak}).status_code, 400, weak)
        self.assertEqual(browser.post('/api/auth/link', json={'token': token, 'password': PASSWORD}).status_code, 403)  # CSRF header
        self.assertEqual(browser.post('/api/auth/link', headers=H, json={'token': token, 'password': PASSWORD}).status_code, 200)
        self.assertEqual(browser.get('/api/auth/me').status_code, 401)
        # Password alone never reaches the API.
        browser.post('/api/auth/login', headers=H, json={'email': 'owner@parason.com', 'password': PASSWORD})
        self.assertEqual(browser.get('/api/auth/me').status_code, 401)
        self.assertEqual(browser.get('/api/employees').status_code, 401)
        info = browser.get('/api/auth/mfa/setup').json()
        self.secrets['owner@parason.com'] = info['secret']
        self.assertEqual(browser.post('/api/auth/mfa/setup', headers=H, json={'code': '000000'}).status_code, 400)
        done = browser.post('/api/auth/mfa/setup', headers=H, json={'code': self.code('owner@parason.com')})
        self.assertEqual(done.status_code, 200, done.text)
        codes = done.json()['recovery_codes']
        me = browser.get('/api/auth/me').json()
        self.assertEqual((me['email'], me['role'], me['sites']), ('owner@parason.com', 'owner', None))
        self.assertIn('users.manage', me['permissions'])
        cookie = browser.cookies.get('omnis_session')
        self.assertTrue(cookie)
        # Writes with the cookie need the custom header.
        self.assertEqual(browser.post('/api/sites', json={'name': 'Plant'}).status_code, 403)
        self.assertEqual(browser.post('/api/sites', headers=H, json={'name': 'Plant'}).status_code, 201)
        # Next sign-in: replaying the same TOTP step is refused; a recovery code works once.
        second = self.new_client()
        second.post('/api/auth/login', headers=H, json={'email': 'owner@parason.com', 'password': PASSWORD})
        self.assertEqual(second.post('/api/auth/mfa', headers=H, json={'code': self.code('owner@parason.com')}).status_code, 401)
        self.assertEqual(second.post('/api/auth/mfa', headers=H, json={'code': codes[0].lower()}).status_code, 200)
        third = self.new_client()
        third.post('/api/auth/login', headers=H, json={'email': 'owner@parason.com', 'password': PASSWORD})
        self.assertEqual(third.post('/api/auth/mfa', headers=H, json={'code': codes[0]}).status_code, 401)
        self.assertEqual(third.post('/api/auth/mfa', headers=H, json={'code': self.code('owner@parason.com', 1)}).status_code, 200)
        profile = third.get('/api/profile').json()
        self.assertEqual(profile['recovery_codes_left'], 9)
        self.assertEqual(len(profile['sessions']), 3)
        self.assertEqual(third.post('/api/profile/sessions/end-others', headers=H).status_code, 200)
        self.assertEqual(browser.get('/api/auth/me').status_code, 401)
        self.assertEqual(third.post('/api/auth/logout', headers=H).status_code, 200)
        self.assertEqual(third.get('/api/auth/me').status_code, 401)
        # The audit log names the person.
        actions = {(r['action'], r['actor']) for r in self.client.get('/api/audit', headers=self.admin).json()}
        self.assertIn(('site.created', 'owner@parason.com'), actions)
        self.assertIn(('auth.recovery_code_used', 'owner@parason.com'), actions)
        self.assertIn(('auth.signed_in', 'owner@parason.com'), actions)

    def test_wrong_password_and_code_lockout_and_unlock(self):
        user, browser, _ = self.person('hr@parason.com', 'hr_admin')
        other = self.new_client()
        for _ in range(5):
            self.assertEqual(other.post('/api/auth/login', headers=H, json={'email': 'hr@parason.com', 'password': 'Wrong-password-123'}).status_code, 401)
        locked = other.post('/api/auth/login', headers=H, json={'email': 'hr@parason.com', 'password': PASSWORD})
        self.assertEqual(locked.status_code, 401)
        self.assertIn('locked', locked.json()['detail'])
        unknown = other.post('/api/auth/login', headers=H, json={'email': 'nobody@parason.com', 'password': PASSWORD})
        self.assertEqual(unknown.json()['detail'], 'Email or password is incorrect')
        self.assertEqual(self.client.post(f"/api/users/{user['id']}/unlock", headers=self.admin).status_code, 200)
        other.post('/api/auth/login', headers=H, json={'email': 'hr@parason.com', 'password': PASSWORD})
        for _ in range(5):
            self.assertEqual(other.post('/api/auth/mfa', headers=H, json={'code': '123456'}).status_code, 401)
        self.assertIn('locked', other.post('/api/auth/login', headers=H, json={'email': 'hr@parason.com', 'password': PASSWORD}).json()['detail'])

    def test_password_reentry_does_not_reset_the_code_lock(self):
        """Security review 2026-12-11: sign in, 4 wrong codes, sign in again ... must still lock at 5."""
        hr, _, _ = self.person('hr@parason.com', 'hr_admin')
        attacker = self.new_client()
        login = {'email': 'hr@parason.com', 'password': PASSWORD}
        self.assertEqual(attacker.post('/api/auth/login', headers=H, json=login).status_code, 200)
        for _ in range(4):
            self.assertEqual(attacker.post('/api/auth/mfa', headers=H, json={'code': '123456'}).status_code, 401)
        self.assertEqual(attacker.post('/api/auth/login', headers=H, json=login).status_code, 200)  # password again
        self.assertEqual(attacker.post('/api/auth/mfa', headers=H, json={'code': '123456'}).status_code, 401)  # 5th in total
        locked = attacker.post('/api/auth/login', headers=H, json=login)
        self.assertEqual(locked.status_code, 401)
        self.assertIn('locked', locked.json()['detail'])
        # A full sign-in clears the code counter: 4 wrong, 1 right, then 4 wrong again never locks.
        self.assertEqual(self.client.post(f"/api/users/{hr['id']}/unlock", headers=self.admin).status_code, 200)
        self.assertEqual(attacker.post('/api/auth/login', headers=H, json=login).status_code, 200)
        for _ in range(4):
            self.assertEqual(attacker.post('/api/auth/mfa', headers=H, json={'code': '123456'}).status_code, 401)
        self.assertEqual(attacker.post('/api/auth/mfa', headers=H, json={'code': self.code('hr@parason.com', 1)}).status_code, 200)
        self.assertEqual(attacker.post('/api/auth/login', headers=H, json=login).status_code, 200)
        for _ in range(4):  # counter restarted at the full sign-in, so these four do not lock
            self.assertEqual(attacker.post('/api/auth/mfa', headers=H, json={'code': '123456'}).status_code, 401)
        self.assertEqual(attacker.post('/api/auth/login', headers=H, json=login).status_code, 200)

    def test_stranger_cannot_lock_the_user_out_at_their_own_address(self):
        """Wrong passwords from an unknown address lock that route only; the user's known address still works."""
        from fastapi.testclient import TestClient
        self.person('hr@parason.com', 'hr_admin')  # full sign-in from the default test address
        stranger = TestClient(self.app, client=('203.0.113.77', 40000))
        login = {'email': 'hr@parason.com', 'password': PASSWORD}
        for _ in range(5):
            self.assertEqual(stranger.post('/api/auth/login', headers=H, json={**login, 'password': 'Wrong-password-123'}).status_code, 401)
        self.assertIn('locked', stranger.post('/api/auth/login', headers=H, json=login).json()['detail'])
        home = self.new_client()
        self.assertEqual(home.post('/api/auth/login', headers=H, json=login).status_code, 200)
        self.assertEqual(home.post('/api/auth/mfa', headers=H, json={'code': self.code('hr@parason.com', 1)}).status_code, 200)
        # Wrong passwords from the known address are still limited, on their own counter.
        for _ in range(5):
            self.assertEqual(home.post('/api/auth/login', headers=H, json={**login, 'password': 'Wrong-password-123'}).status_code, 401)
        self.assertIn('locked', home.post('/api/auth/login', headers=H, json=login).json()['detail'])

    def test_signed_in_session_cannot_guess_password_or_code_without_limit(self):
        """Security review 2026-12-11: five wrong guesses inside a session end that session."""
        _, browser, _ = self.person('hr@parason.com', 'hr_admin')
        for _ in range(4):
            self.assertEqual(browser.post('/api/profile/recovery-codes', headers=H, json={'code': '000000'}).status_code, 403)
        self.assertEqual(browser.get('/api/auth/me').status_code, 200)
        self.assertEqual(browser.post('/api/profile/password', headers=H, json={'current_password': 'Wrong-password-123', 'new_password': 'Another-Good-Pass-9'}).status_code, 403)
        self.assertEqual(browser.get('/api/auth/me').status_code, 401)  # fifth wrong guess ended the session
        self.assertIn('auth.session_ended', [r['action'] for r in self.client.get('/api/audit', headers=self.admin).json()])
        # Malformed input is refused cleanly, not with a server error.
        fresh = self.new_client()
        self.assertEqual(fresh.post('/api/auth/login', headers=H, json={'email': 1, 'password': 5}).status_code, 401)
        self.assertEqual(fresh.post('/api/auth/login', headers=H, json={'email': 'hr@parason.com', 'password': PASSWORD}).status_code, 200)
        self.assertEqual(fresh.post('/api/auth/mfa', headers=H, json={'code': ['1']}).status_code, 401)

    def test_nul_bytes_and_deep_json_are_refused_cleanly(self):
        """Black-box fuzzing 2026-12-11: these produced HTTP 500 on PostgreSQL."""
        for path in ('/api/employees?search=%00', '/api/employees/%00', '/api/punches?employee_id=a%00b', '/api/audit?action=%00'):
            self.assertEqual(self.client.get(path, headers=self.admin).status_code, 400, path)
        J = {**self.admin, 'Content-Type': 'application/json'}
        for body in (b'[' * 100000, b'{"name":"a\\u0000b"}', b'{"name":"a\x00b"}'):
            self.assertEqual(self.client.post('/api/sites', headers=J, content=body).status_code, 400, body[:20])
        self.assertEqual(self.client.post('/api/auth/login', headers={**H, 'Content-Type': 'application/json'}, content=b'[' * 100000).status_code, 400)

    def test_session_idle_timeout(self):
        _, browser, _ = self.person('view@parason.com', 'viewer')
        self.assertEqual(browser.get('/api/auth/me').status_code, 200)
        from attendance.store import Store
        url = self.database_url()
        db = Store(url.removeprefix('sqlite:///') if url.startswith('sqlite') else url)
        with db.connect() as connection:
            connection.execute("UPDATE user_sessions SET last_seen='2020-01-01T00:00:00.000000+00:00'")
        if db.pool:
            db.pool.close()
        self.assertEqual(browser.get('/api/auth/me').status_code, 401)

    # ------------------------------------------------------------------ roles and scope
    def test_roles_permissions_and_site_scope(self):
        for site in ('North', 'South'):
            self.client.post('/api/sites', headers=self.admin, json={'name': site})
        for emp, site, contractor in (('N1', 'North', 'Acme'), ('N2', 'North', 'Other'), ('S1', 'South', 'Acme')):
            self.assertEqual(self.client.post('/api/employees', headers=self.admin,
                json={'id': emp, 'name': 'Person ' + emp, 'site': site, 'contractor_name': contractor}).status_code, 201)
        self.assertEqual(self.client.post('/api/employees', headers=self.admin, json={'id': 'X', 'name': 'X', 'site': 'Nowhere'}).status_code, 400)
        _, hr, _ = self.person('hr@parason.com', 'hr_admin', sites=['North'])
        ids = [e['id'] for e in hr.get('/api/employees').json()['items']]
        self.assertEqual(ids, ['N1', 'N2'])
        self.assertEqual(hr.get('/api/employees/S1').status_code, 404)
        self.assertEqual(hr.put('/api/employees/S1', headers=H, json={'name': 'x', 'site': 'South', 'version': 1}).status_code, 404)
        self.assertEqual(hr.post('/api/employees', headers=H, json={'id': 'S2', 'name': 'x', 'site': 'South'}).status_code, 403)
        self.assertEqual(hr.post('/api/employees', headers=H, json={'id': 'N3', 'name': 'x', 'site': 'North'}).status_code, 201)
        self.assertEqual(hr.post('/api/sites', headers=H, json={'name': 'East'}).status_code, 403)
        self.assertEqual(hr.get('/api/users').status_code, 403)
        self.assertEqual(hr.get('/api/employees/N1/delete-check').status_code, 403)
        self.assertEqual(hr.post('/api/employees/N1/delete', headers=H, json={'confirm': 'N1'}).status_code, 403)
        self.assertEqual(hr.get('/api/audit').status_code, 403)
        self.assertEqual(hr.post('/api/matrix/devices', headers=H, json={}).status_code, 403)
        self.assertEqual([s['name'] for s in hr.get('/api/sites').json()], ['North'])
        self.assertEqual(hr.get('/api/punches.csv').status_code, 200)  # HR export on by default
        _, operator, _ = self.person('desk@parason.com', 'enrolment_operator', sites=['South'])
        self.assertEqual([e['id'] for e in operator.get('/api/employees').json()['items']], ['S1'])
        self.assertEqual(operator.put('/api/employees/S1', headers=H, json={'name': 'x', 'site': 'South', 'version': 1}).status_code, 403)
        self.assertEqual(operator.get('/api/reports/attendance').status_code, 403)
        _, viewer, _ = self.person('acme@parason.com', 'viewer', all_sites=True, contractor_name='Acme')
        self.assertEqual(viewer.get('/api/employees').status_code, 403)
        self.assertEqual(viewer.get('/api/punches.csv').status_code, 403)  # export off by default for viewers
        self.assertEqual([e['id'] for e in viewer.get('/api/reports/filter-options').json()['employees']], ['N1', 'S1'])
        self.assertEqual(viewer.get('/api/reports/attendance').status_code, 200)
        _, tech, _ = self.person('it@parason.com', 'terminal_manager', sites=['North'])
        self.assertEqual(tech.post('/api/employees', headers=H, json={'id': 'N9', 'name': 'x', 'site': 'North'}).status_code, 403)
        self.assertEqual(tech.post('/api/matrix/devices', headers=H, json={'id': 'm-south', 'name': 'S', 'site': 'South', 'model': 'ARGO FACEE',
            'firmware': 'V', 'serial_no': 'AABBCCDDEEF1', 'device_type': 8, 'address': '192.168.5.81'}).status_code, 403)
        self.assertEqual(tech.post('/api/matrix/devices', headers=H, json={'id': 'm-north', 'name': 'N', 'site': 'North', 'model': 'ARGO FACEE',
            'firmware': 'V', 'serial_no': 'AABBCCDDEEF2', 'device_type': 8, 'address': '192.168.5.82'}).status_code, 201)
        self.client.post('/api/sites', headers=self.admin, json={'name': 'West'})
        self.client.post('/api/matrix/devices', headers=self.admin, json={'id': 'm-west', 'name': 'W', 'site': 'West', 'model': 'ARGO FACEE',
            'firmware': 'V', 'serial_no': 'AABBCCDDEEF3', 'device_type': 8, 'address': '192.168.5.83'})
        self.assertEqual([d['device_id'] for d in tech.get('/api/matrix/devices').json()], ['m-north'])
        # Security review 2026-12-11: the MAC (a terminal sign-in factor) and network internals go only to terminal managers.
        self.assertEqual(tech.get('/api/matrix/devices').json()[0]['serial_no'], 'AABBCCDDEEF2')
        _, watcher, _ = self.person('watch@parason.com', 'viewer', sites=['North'])
        seen = watcher.get('/api/matrix/devices').json()
        self.assertEqual([(d['device_id'], d['serial_no'], d['last_peer_ip'], d['generation']) for d in seen], [('m-north', '', None, '')])
        self.assertEqual(watcher.get('/api/matrix/auth-rejections').json()['unknown_terminal'], None)
        self.assertEqual(tech.put('/api/matrix/devices/m-west/commands', headers=H, json={'enabled': True}).status_code, 404)

    def test_owner_safeguards_and_access_change_ends_sessions(self):
        owner, owner_browser, _ = self.person('boss@parason.com', 'owner')
        user, hr, _ = self.person('hr@parason.com', 'hr_admin')
        self.assertEqual(owner_browser.put(f"/api/users/{owner['id']}", headers=H, json={'role': 'viewer'}).status_code, 409)
        self.assertEqual(owner_browser.put(f"/api/users/{owner['id']}", headers=H, json={'active': False}).status_code, 409)
        # Token principal cannot remove the last owner either.
        self.assertEqual(self.client.put(f"/api/users/{owner['id']}", headers=self.admin, json={'role': 'viewer'}).status_code, 409)
        self.assertEqual(hr.get('/api/auth/me').status_code, 200)
        changed = owner_browser.put(f"/api/users/{user['id']}", headers=H, json={'role': 'viewer', 'all_sites': True})
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(hr.get('/api/auth/me').status_code, 401)
        self.assertEqual(owner_browser.put(f"/api/users/{user['id']}", headers=H, json={'sites': [], 'all_sites': False}).status_code, 400)
        self.assertEqual(owner_browser.post(f"/api/users/{user['id']}/reset-mfa", headers=H).status_code, 200)
        self.assertFalse([u for u in owner_browser.get('/api/users').json()['items'] if u['id'] == user['id']][0]['mfa_enabled'])
        again = self.new_client()
        self.assertEqual(again.post('/api/auth/login', headers=H, json={'email': 'hr@parason.com', 'password': PASSWORD}).json()['stage'], 'mfa_setup')
        self.assertEqual(owner_browser.put(f"/api/users/{user['id']}", headers=H, json={'active': False}).status_code, 200)
        refused = self.new_client().post('/api/auth/login', headers=H, json={'email': 'hr@parason.com', 'password': PASSWORD})
        self.assertIn('deactivated', refused.json()['detail'])

    def test_every_portal_api_route_requires_a_permission_or_is_public_by_design(self):
        public = {'/healthz', '/api/auth/login', '/api/auth/mfa', '/api/auth/mfa/email', '/api/auth/mfa/setup', '/api/auth/mfa/qr.svg',
                  '/api/auth/logout', '/api/auth/link', '/api/auth/forgot', '/api/simulator/{device_id}/events'}
        signed_in = {'/api/auth/me', '/api/profile', '/api/profile/password', '/api/profile/recovery-codes',
                     '/api/profile/sessions/end-others', '/api/sites', '/api/contractors'}
        from fastapi.routing import APIRoute
        unguarded = []
        for route in self.app.routes:
            if not isinstance(route, APIRoute) or not route.path.startswith('/api/'):
                continue
            calls = [d.call for d in route.dependant.dependencies]
            guarded = any(hasattr(c, 'permissions') for c in calls)
            if not guarded and route.path not in public | signed_in:
                unguarded.append(route.path)
            if route.path in signed_in:
                self.assertEqual(self.new_client().get(route.path).status_code if 'GET' in route.methods else 401, 401, route.path)
        self.assertEqual(unguarded, [])

    def test_employee_multiple_sites_and_group(self):
        for site in ('North', 'South', 'East'):
            self.client.post('/api/sites', headers=self.admin, json={'name': site})
        made = self.client.post('/api/employees', headers=self.admin, json={'id': 'M1', 'name': 'Multi Site', 'sites': ['South', 'North'], 'employee_group': 'worker'})
        self.assertEqual(made.status_code, 201, made.text)
        self.assertEqual((made.json()['sites'], made.json()['site'], made.json()['employee_group']), (['South', 'North'], 'South', 'worker'))
        self.assertEqual(self.client.post('/api/employees', headers=self.admin, json={'id': 'M2', 'name': 'x', 'sites': [], 'employee_group': 'staff'}).status_code, 400)
        self.assertEqual(self.client.post('/api/employees', headers=self.admin, json={'id': 'M2', 'name': 'x', 'sites': ['North', 'Nowhere']}).status_code, 400)
        self.assertEqual(self.client.post('/api/employees', headers=self.admin, json={'id': 'M2', 'name': 'x', 'sites': ['North'], 'employee_group': 'manager'}).status_code, 400)
        listed = [e for e in self.client.get('/api/employees', headers=self.admin).json()['items'] if e['id'] == 'M1'][0]
        self.assertEqual((listed['sites'], listed['employee_group']), (['South', 'North'], 'worker'))
        # A North-only HR Admin sees the employee through the second site and can edit, but cannot drop South.
        _, hr, _ = self.person('hr@parason.com', 'hr_admin', sites=['North', 'East'])
        self.assertEqual(hr.get('/api/employees/M1').status_code, 200)
        self.assertEqual(hr.get('/api/employees/M1').json()['sites'], ['South', 'North'])
        edited = hr.put('/api/employees/M1', headers=H, json={'name': 'Multi Site', 'sites': ['North', 'East'], 'employee_group': 'staff', 'version': 1})
        self.assertEqual(edited.status_code, 200, edited.text)
        self.assertEqual((sorted(edited.json()['sites']), edited.json()['site'], edited.json()['employee_group']), (['East', 'North', 'South'], 'South', 'staff'))
        self.assertEqual(hr.put('/api/employees/M1', headers=H, json={'name': 'Multi Site', 'sites': ['West'], 'version': 2}).status_code, 400)
        _, east, _ = self.person('east@parason.com', 'viewer', sites=['East'])
        self.assertEqual([e['id'] for e in east.get('/api/reports/filter-options').json()['employees']], ['M1'])
        # Renaming a site updates employee sites too.
        self.client.put('/api/sites/North', headers=self.admin, json={'name': 'North Plant'})
        self.assertIn('North Plant', self.client.get('/api/employees/M1', headers=self.admin).json()['sites'])
        self.assertEqual([s['employees'] for s in self.client.get('/api/sites', headers=self.admin).json() if s['name'] == 'South'], [1])

    def test_contractor_master_list(self):
        A = self.admin
        self.assertEqual(self.client.get('/api/contractors').status_code, 401)
        self.assertEqual(self.client.post('/api/contractors', headers=A, json={'name': 'acme'}).status_code, 409)
        self.assertEqual(self.client.post('/api/contractors', headers=A, json={'name': '  '}).status_code, 400)
        self.assertEqual(self.client.post('/api/contractors', headers=A, json={'name': 'Shree  Manpower'}).json()['name'], 'Shree Manpower')
        self.client.post('/api/sites', headers=A, json={'name': 'North'})
        new = lambda emp, contractor: self.client.post('/api/employees', headers=A, json={'id': emp, 'name': 'Person ' + emp, 'site': 'North', 'contractor_name': contractor})
        self.assertEqual(new('C1', 'Nobody Ltd').status_code, 400)
        self.assertEqual(new('C1', 'Shree Manpower').status_code, 201)
        self.assertEqual(new('C2', '').status_code, 201)
        _, viewer, _ = self.person('shree@parason.com', 'viewer', all_sites=True, contractor_name='Shree Manpower')
        self.assertEqual([c['name'] for c in viewer.get('/api/contractors').json()], ['Shree Manpower'])
        self.assertNotIn('employees', viewer.get('/api/contractors').json()[0])
        self.assertEqual(viewer.post('/api/contractors', json={'name': 'X'}).status_code, 403)
        row = next(c for c in self.client.get('/api/contractors', headers=A).json() if c['name'] == 'Shree Manpower')
        self.assertEqual((row['employees'], row['users'], row['active']), (1, 1, 1))
        # Rename follows employees and users.
        self.assertEqual(self.client.put('/api/contractors/Shree Manpower', headers=A, json={'name': 'Other'}).status_code, 409)
        self.assertEqual(self.client.put('/api/contractors/Shree Manpower', headers=A, json={'name': 'Shree Services'}).status_code, 200)
        self.assertEqual(self.client.get('/api/employees/C1', headers=A).json()['contractor_name'], 'Shree Services')
        self.assertEqual([c['name'] for c in viewer.get('/api/contractors').json()], ['Shree Services'])
        self.assertEqual(self.client.put('/api/contractors/Missing', headers=A, json={'active': False}).status_code, 404)
        # Inactive: existing people keep it, nobody new can take it.
        self.assertEqual(self.client.put('/api/contractors/Shree Services', headers=A, json={'active': False}).status_code, 200)
        self.assertEqual(new('C3', 'Shree Services').status_code, 400)
        current = self.client.get('/api/employees/C1', headers=A).json()
        keep = self.client.put('/api/employees/C1', headers=A, json={'name': 'Renamed', 'site': 'North', 'contractor_name': 'Shree Services', 'version': current['version']})
        self.assertEqual(keep.status_code, 200)
        actions = [r['action'] for r in self.client.get('/api/audit', headers=A).json()]
        for action in ('contractor.created', 'contractor.renamed', 'contractor.deactivated'):
            self.assertIn(action, actions)

    def test_employee_column_filters_and_export(self):
        """Spreadsheet-style column filters on the employee list, and the Excel export of the list as shown."""
        import io
        from openpyxl import load_workbook
        for site in ('North', 'South'):
            self.client.post('/api/sites', headers=self.admin, json={'name': site})
        people = (('E1', 'Asha', ['North'], 'worker', 'Acme, Sons', True), ('E2', 'Bala', ['South'], 'staff', '', True),
                  ('E3', '=1+1', ['North', 'South'], '', 'Other', True), ('E4', 'Dev', ['South'], 'worker', 'Acme, Sons', False))
        for emp, name, sites, group, contractor, active in people:
            body = {'id': emp, 'name': name, 'sites': sites, 'employee_group': group, 'contractor_name': contractor}
            self.assertEqual(self.client.post('/api/employees', headers=self.admin, json=body).status_code, 201)
            if not active:
                self.assertEqual(self.client.put(f'/api/employees/{emp}', headers=self.admin, json={**body, 'active': False, 'version': 1}).status_code, 200)
        self.client.post('/api/matrix/devices', headers=self.admin, json={'id': 'm-north', 'name': 'Gate N', 'site': 'North', 'model': 'ARGO FACEE',
                         'firmware': 'V', 'serial_no': 'AABBCCDDEEF2', 'device_type': 8, 'address': '192.168.5.82'})
        from attendance.store import Store
        url = self.database_url()
        db = Store(url.removeprefix('sqlite:///') if url.startswith('sqlite') else url)
        with db.connect() as connection:
            for emp, user in (('E1', '1'), ('E3', '3')):
                connection.execute('INSERT INTO employee_devices(device_id,employee_id,terminal_user_id,reference_id) VALUES(?,?,?,?)', ('m-north', emp, user, int(user)))
            connection.execute("INSERT INTO device_operations(id,device_id,employee_id,kind,state,parameters,employee_version,created_at,updated_at) "
                               "VALUES('op1','m-north','E1','enroll_face','succeeded','{}',1,'2026-12-01T00:00:00.000000+00:00','2026-12-01T00:00:00.000000+00:00')")
        if db.pool:
            db.pool.close()

        def ids(query, client=None, headers=None):
            response = (client or self.client).get('/api/employees?' + query, headers=self.admin if client is None else headers)
            self.assertEqual(response.status_code, 200, response.text)
            return [e['id'] for e in response.json()['items']]
        self.assertEqual(ids(''), ['E1', 'E2', 'E3', 'E4'])
        self.assertEqual(ids('groups=worker'), ['E1', 'E4'])
        self.assertEqual(ids('groups=staff&groups=none'), ['E2', 'E3'])
        self.assertEqual(ids('contractors=Acme%2C%20Sons'), ['E1', 'E4'])   # a comma inside a name is one value
        self.assertEqual(ids('contractors=&contractors=Other'), ['E2', 'E3'])   # blank = no contractor
        self.assertEqual(ids('sites=North'), ['E1', 'E3'])
        self.assertEqual(ids('sites=North&sites=South'), ['E1', 'E2', 'E3', 'E4'])
        self.assertEqual(ids('status=inactive'), ['E4'])
        self.assertEqual(ids('status=active&status=inactive'), ['E1', 'E2', 'E3', 'E4'])
        self.assertEqual(ids('terminals=face'), ['E1'])
        self.assertEqual(ids('terminals=pending'), ['E3'])
        self.assertEqual(ids('terminals=none'), ['E2', 'E4'])
        self.assertEqual(ids('terminals=none&terminals=face&status=active'), ['E1', 'E2'])
        self.assertEqual(ids('groups=worker&sites=South&search=dev'), ['E4'])
        # Paging keeps working when the terminal state is filtered.
        first = self.client.get('/api/employees?terminals=none&terminals=pending&limit=2', headers=self.admin).json()
        self.assertEqual(([e['id'] for e in first['items']], first['next']), (['E2', 'E3'], 'E3'))
        self.assertEqual(ids('terminals=none&terminals=pending&limit=2&after=E3'), ['E4'])
        for bad in ('groups=manager', 'status=maybe', 'terminals=x', 'sites=' + 'x' * 201):
            self.assertEqual(self.client.get('/api/employees?' + bad, headers=self.admin).status_code, 400, bad)
        options = self.client.get('/api/employees/filter-options', headers=self.admin).json()
        self.assertEqual(options, {'contractors': ['Acme, Sons', 'Other'], 'sites': ['North', 'South']})

        # Export = the list as filtered; text stays text.
        exported = self.client.get('/api/employees/export.xlsx?groups=worker&groups=none&status=active', headers=self.admin)
        self.assertEqual(exported.status_code, 200, exported.text)
        rows = list(load_workbook(io.BytesIO(exported.content)).active.iter_rows(values_only=True))
        self.assertEqual(rows[0][:4], ('Employee ID', 'Full name', 'Group', 'Contractor'))
        self.assertEqual([r[0] for r in rows[1:]], ['E1', 'E3'])
        self.assertEqual(rows[1], ('E1', 'Asha', 'Worker', 'Acme, Sons', 'North', 'North', 'Gate N', 'Gate N', 'Face registered', 'Active'))
        self.assertEqual((rows[2][1], rows[2][5], rows[2][8]), ('=1+1', 'North, South', 'On terminal, no face yet'))
        self.assertTrue(any(r['action'] == 'data.exported' and 'employee-list.xlsx: rows=2' in r['detail'] for r in self.client.get('/api/audit', headers=self.admin).json()))
        # Scope and permission: a South-only enrolment operator (no export right).
        _, south, _ = self.person('south@parason.com', 'enrolment_operator', sites=['South'])
        self.assertEqual(ids('', south, {}), ['E2', 'E3', 'E4'])
        self.assertEqual(ids('sites=North', south, {}), ['E3'])   # visible through South; never E1
        self.assertEqual(south.get('/api/employees/filter-options').json()['contractors'], ['Acme, Sons', 'Other'])
        self.assertEqual(ids('terminals=pending', south, {}), [])   # the North terminal is outside their scope
        self.assertEqual(south.get('/api/employees/export.xlsx').status_code, 403)
        _, hr, _ = self.person('hrs@parason.com', 'hr_admin', sites=['South'])
        rows = list(load_workbook(io.BytesIO(hr.get('/api/employees/export.xlsx').content)).active.iter_rows(values_only=True))
        self.assertEqual([r[0] for r in rows[1:]], ['E2', 'E3', 'E4'])
        self.assertFalse(rows[2][6])   # no terminal names from another site

    def test_employee_excel_template_preview_and_import(self):
        from io import BytesIO
        from openpyxl import load_workbook
        for site in ('North', 'South', 'Old'):
            self.client.post('/api/sites', headers=self.admin, json={'name': site})
        self.client.put('/api/sites/Old', headers=self.admin, json={'active': False})
        self.client.post('/api/employees', headers=self.admin, json={'id': 'E-1', 'name': 'Existing One', 'sites': ['North'], 'employee_group': 'staff', 'contractor_name': 'Acme'})
        template = self.client.get('/api/employees/import-template.xlsx', headers=self.admin)
        self.assertEqual(template.status_code, 200)
        self.assertIn('omnis-employee-import-template.xlsx', template.headers['content-disposition'])
        book = load_workbook(BytesIO(template.content))
        self.assertEqual(book.sheetnames, ['Employees', 'Lists', 'How to fill'])
        self.assertEqual(book['Lists'].sheet_state, 'hidden')
        sheet = book['Employees']
        self.assertEqual([c.value for c in sheet[1]][:4], ['Employee ID *', 'Full name *', 'Group *', 'Main site *'])
        sources = {str(v.sqref): v.formula1 for v in sheet.data_validations.dataValidation}
        self.assertIn('Lists!$C$2:$C$3', sources.values())  # Group drop-down
        self.assertEqual([c.value for c in book['Lists']['A'] if c.value][1:], ['North', 'South'])  # active sites only
        self.assertEqual([c.value for c in book['Lists']['B'] if c.value][1:], ['Acme', 'Acme, Sons', 'Other'])  # contractor master list
        self.assertEqual([c.value for c in book['Lists']['C']][1:3], ['Worker', 'Staff'])
        rows = [
            ['W-10', 'Ramesh Patil', 'Worker', 'North', 'South', None, None, None, 'Yes'],
            [1698, 'Numeric Id', 'staff', 'South', None, None, None, 'Acme', None],
            ['E-1', 'Existing One Renamed', 'Staff', 'North', None, None, None, 'Acme', 'Yes'],
            ['BAD ID', '', 'Manager', 'Mars', None, None, None, None, 'Maybe'],
            ['W-10', 'Duplicate', 'Worker', 'North', None, None, None, None, None],
            ['O-1', 'Old Site', 'Worker', 'Old', None, None, None, None, None],
        ]
        for r, values in enumerate(rows, 2):
            for c, value in enumerate(values, 1):
                sheet.cell(r, c, value)
        out = BytesIO(); book.save(out); data = out.getvalue()
        xlsx = {**H, 'Content-Type': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'}
        preview = self.client.post('/api/employees/import', headers={**self.admin, 'Content-Type': xlsx['Content-Type']}, content=data)
        self.assertEqual(preview.status_code, 200, preview.text)
        result = preview.json()
        self.assertEqual(result['totals'], {'rows': 6, 'created': 2, 'updated': 1, 'unchanged': 0, 'errors': 3})
        by_row = {o['row']: o for o in result['rows']}
        self.assertEqual((by_row[2]['action'], by_row[2]['sites'], by_row[2]['group']), ('create', ['North', 'South'], 'worker'))
        self.assertEqual((by_row[3]['employee_id'], by_row[3]['action']), ('1698', 'create'))
        self.assertEqual((by_row[4]['action'], by_row[4]['changes']), ('update', ['name']))
        self.assertEqual(len(by_row[5]['errors']), 5)
        self.assertIn('repeats row 2', by_row[6]['errors'][0])
        self.assertIn('inactive', by_row[7]['errors'][0])
        self.assertEqual(self.client.get('/api/employees/W-10', headers=self.admin).status_code, 404)  # preview saves nothing
        done = self.client.post('/api/employees/import?apply=true', headers={**self.admin, 'Content-Type': xlsx['Content-Type']}, content=data).json()
        self.assertTrue(done['applied'])
        w = self.client.get('/api/employees/W-10', headers=self.admin).json()
        self.assertEqual((w['sites'], w['employee_group'], w['active']), (['North', 'South'], 'worker', 1))
        self.assertEqual(self.client.get('/api/employees/1698', headers=self.admin).json()['contractor_name'], 'Acme')
        self.assertEqual(self.client.get('/api/employees/E-1', headers=self.admin).json()['name'], 'Existing One Renamed')
        again = self.client.post('/api/employees/import', headers={**self.admin, 'Content-Type': xlsx['Content-Type']}, content=data).json()
        self.assertEqual((again['totals']['unchanged'], again['totals']['created']), (3, 0))
        self.assertIn('employee.imported', [r['action'] for r in self.client.get('/api/audit', headers=self.admin).json()])
        # Pre-filled template round-trips existing employees.
        filled = load_workbook(BytesIO(self.client.get('/api/employees/import-template.xlsx?existing=true', headers=self.admin).content))['Employees']
        self.assertIn(['W-10', 'Ramesh Patil', 'Worker', 'North', 'South'], [[c.value for c in row][:5] for row in filled.iter_rows(min_row=2)])
        # Security review 2026-12-11: a name starting with '=' is exported as text, never as a live formula.
        self.assertEqual(self.client.put('/api/employees/W-10', headers=self.admin, json={
            **{k: w[k] for k in ('id', 'sites', 'site', 'employee_group', 'contractor_name')}, 'name': '=HYPERLINK("http://x","y")',
            'active': True, 'version': w['version']}).status_code, 200)
        raw = load_workbook(BytesIO(self.client.get('/api/employees/import-template.xlsx?existing=true', headers=self.admin).content))['Employees']
        cell = next(row[1] for row in raw.iter_rows(min_row=2) if row[0].value == 'W-10')
        self.assertEqual((cell.value, cell.data_type), ('=HYPERLINK("http://x","y")', 's'))
        # Decompression bomb: a small zip that inflates past the limit is refused before openpyxl reads it.
        import zipfile
        bomb = BytesIO()
        with zipfile.ZipFile(bomb, 'w', zipfile.ZIP_DEFLATED) as archive:
            archive.writestr('xl/sharedStrings.xml', b'0' * (40 * 1024 * 1024))
        self.assertLess(len(bomb.getvalue()), 1024 * 1024)
        refused = self.client.post('/api/employees/import', headers={**self.admin, 'Content-Type': xlsx['Content-Type']}, content=bomb.getvalue())
        self.assertEqual(refused.status_code, 400)
        self.assertIn('too large', refused.json()['error'])
        # Not an xlsx, and a site-limited HR Admin cannot import into other sites.
        self.assertEqual(self.client.post('/api/employees/import', headers=self.admin, content=b'name,site').status_code, 400)
        _, hr, _ = self.person('hr@parason.com', 'hr_admin', sites=['South'])
        hr_preview = hr.post('/api/employees/import', headers=xlsx, content=data).json()
        self.assertIn('You cannot use site', ' '.join(hr_preview['rows'][0]['errors']))
        _, viewer, _ = self.person('v@parason.com', 'viewer')
        self.assertEqual(viewer.get('/api/employees/import-template.xlsx').status_code, 403)
        self.assertEqual(viewer.post('/api/employees/import', headers=xlsx, content=data).status_code, 403)

    def test_sites_master_list_rename_and_deactivate(self):
        self.client.post('/api/sites', headers=self.admin, json={'name': 'Pune Plant'})
        self.assertEqual(self.client.post('/api/sites', headers=self.admin, json={'name': 'pune plant'}).status_code, 409)
        self.client.post('/api/employees', headers=self.admin, json={'id': 'P1', 'name': 'P', 'site': 'Pune Plant'})
        user, _ = self.make_user('pune@parason.com', 'viewer', sites=['Pune Plant'])
        renamed = self.client.put('/api/sites/Pune Plant', headers=self.admin, json={'name': 'Pune Plant 1'})
        self.assertEqual(renamed.status_code, 200, renamed.text)
        self.assertEqual(self.client.get('/api/employees/P1', headers=self.admin).json()['site'], 'Pune Plant 1')
        self.assertEqual([u for u in self.client.get('/api/users', headers=self.admin).json()['items'] if u['id'] == user['id']][0]['sites'], ['Pune Plant 1'])
        self.client.put('/api/sites/Pune Plant 1', headers=self.admin, json={'active': False})
        self.assertEqual(self.client.post('/api/employees', headers=self.admin, json={'id': 'P2', 'name': 'P', 'site': 'Pune Plant 1'}).status_code, 400)
        # Existing employees on an inactive site can still be edited without moving them.
        self.assertEqual(self.client.put('/api/employees/P1', headers=self.admin, json={'name': 'P x', 'site': 'Pune Plant 1', 'version': 1}).status_code, 200)

    # ------------------------------------------------------------------ email
    def test_email_sign_in_codes(self):
        """Second step by emailed code: only for allowed roles and users, one use, one sign-in attempt, rate limited."""
        import re
        sent = []

        class FakeSMTP:
            def __init__(self, host, port, timeout): pass
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def ehlo(self): pass
            def has_extn(self, name): return True
            def starttls(self, context): pass
            def login(self, user, password): pass
            def send_message(self, message):
                sent.append((message['To'], message['Subject'], message.get_body(('plain',)).get_content()))

        def emailed_code(to):
            text = [m for m in sent if m[0] == to and 'sign-in code' in m[1]][-1][2]
            return re.search(r'code: (\d{3}) (\d{3})', text).group(1, 2)

        def login(browser, email):
            response = browser.post('/api/auth/login', headers=H, json={'email': email, 'password': PASSWORD})
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()

        def database():
            from attendance.store import Store
            url = self.database_url()
            return Store(url.removeprefix('sqlite:///') if url.startswith('sqlite') else url)

        # Settings: only the non-admin roles can ever be ticked.
        self.assertEqual(self.client.get('/api/settings/sign-in', headers=self.admin).json()['email_code_roles'], [])
        for bad in (['owner'], ['terminal_manager'], 'viewer', [1]):
            self.assertEqual(self.client.put('/api/settings/sign-in', headers=self.admin, json={'email_code_roles': bad}).status_code, 400, bad)
        # Until a role is ticked nobody can be given email codes.
        refused = self.client.post('/api/users', headers=self.admin, json={'email': 'v@parason.com', 'name': 'V', 'role': 'viewer', 'all_sites': True, 'mfa_method': 'email'})
        self.assertEqual(refused.status_code, 400, refused.text)
        saved = self.client.put('/api/settings/sign-in', headers=self.admin, json={'email_code_roles': ['viewer']})
        self.assertEqual(saved.json()['email_code_roles'], ['viewer'])
        for role in ('owner', 'terminal_manager', 'hr_admin'):
            body = {'email': f'{role}@parason.com', 'name': 'X', 'role': role, 'all_sites': True, 'mfa_method': 'email'}
            self.assertEqual(self.client.post('/api/users', headers=self.admin, json=body).status_code, 400, role)
        self.assertEqual(self.client.post('/api/users', headers=self.admin, json={'email': 'v@parason.com', 'name': 'V', 'role': 'viewer', 'all_sites': True, 'mfa_method': 'sms'}).status_code, 400)

        user, browser = self.make_user('v@parason.com', 'viewer', mfa_method='email')
        self.assertEqual((user['mfa_method'], user['mfa_method_effective'], user['mfa_ready']), ('email', 'email', True))
        state = login(browser, 'v@parason.com')
        self.assertEqual((state['stage'], state['methods']), ('mfa', ['email']))   # no authenticator set-up step
        self.assertEqual(browser.get('/api/auth/me').status_code, 401)
        # Email not configured: clear error, and the unsent code does not count against the user.
        self.assertEqual(browser.post('/api/auth/mfa/email', headers=H).status_code, 503)
        self.assertEqual(browser.post('/api/auth/mfa/email').status_code, 403)   # CSRF header
        self.client.put('/api/settings/email', headers=self.admin, json={
            'smtp_host': 'email-smtp.us-east-1.amazonaws.com', 'smtp_port': 587, 'smtp_username': 'AKIAEXAMPLE',
            'smtp_password': 'smtp-secret-value', 'smtp_from_email': 'omnis@parason.com'})
        self.assertNotIn('email_code_roles', self.client.get('/api/settings/email', headers=self.admin).json())
        with patch('smtplib.SMTP', FakeSMTP):
            first = browser.post('/api/auth/mfa/email', headers=H)
            self.assertEqual(first.status_code, 200, first.text)
            again = browser.post('/api/auth/mfa/email', headers=H)
            self.assertEqual(again.status_code, 429)   # one per minute
            self.assertTrue(int(again.headers['retry-after']) >= 1)
        code = ''.join(emailed_code('v@parason.com'))
        self.assertNotIn(code, sent[-1][1])   # never in the subject line
        self.assertNotIn(code, first.text)
        db = database()
        with db.connect() as connection:
            stored = [dict(r) for r in connection.execute('SELECT * FROM user_email_codes')]
        self.assertEqual(len(stored), 1)
        self.assertNotIn(code, str(stored))   # only a hash is kept
        # The code belongs to the sign-in that asked for it: a second attempt with the password cannot use it.
        thief = self.new_client()
        login(thief, 'v@parason.com')
        self.assertEqual(thief.post('/api/auth/mfa', headers=H, json={'code': code}).status_code, 401)
        wrong = '000000' if code != '000000' else '111111'
        self.assertEqual(browser.post('/api/auth/mfa', headers=H, json={'code': wrong}).status_code, 401)
        with patch('smtplib.SMTP', FakeSMTP):
            done = browser.post('/api/auth/mfa', headers=H, json={'code': f'{code[:3]} {code[3:]}'})
            self.assertEqual(done.status_code, 200, done.text)
            for _ in range(40):   # the new-address notice is mailed in the background
                if any('security notice' in m[1] for m in sent):
                    break
                time.sleep(0.05)
        self.assertEqual(browser.get('/api/auth/me').json()['email'], 'v@parason.com')
        self.assertTrue(any(m[0] == 'v@parason.com' and 'security notice' in m[1] for m in sent))
        # Used once: the same code is dead, also for a fresh attempt.
        replay = self.new_client()
        login(replay, 'v@parason.com')
        self.assertEqual(replay.post('/api/auth/mfa', headers=H, json={'code': code}).status_code, 401)
        actions = [r['action'] for r in self.client.get('/api/audit', headers=self.admin).json()]
        self.assertIn('auth.email_code_sent', actions)
        self.assertIn('auth.email_code_used', actions)
        # Expired codes are refused; five an hour at most.
        with db.connect() as connection:
            connection.execute("UPDATE user_email_codes SET created_at='2020-01-01T00:00:00.000000+00:00'")
            connection.execute('UPDATE users SET mfa_failed=0')
        late = self.new_client()
        login(late, 'v@parason.com')
        with patch('smtplib.SMTP', FakeSMTP):
            self.assertEqual(late.post('/api/auth/mfa/email', headers=H).status_code, 200)
        with db.connect() as connection:
            connection.execute("UPDATE user_email_codes SET expires_at='2020-01-01T00:00:00.000000+00:00' WHERE used_at IS NULL")
        self.assertEqual(late.post('/api/auth/mfa', headers=H, json={'code': ''.join(emailed_code('v@parason.com'))}).status_code, 401)
        with db.connect() as connection:
            connection.execute('UPDATE users SET mfa_failed=0')
            moment = connection.execute('SELECT MAX(created_at) AS m FROM user_email_codes').fetchone()['m']
            from datetime import datetime, timedelta
            for n in range(1, 5):
                earlier = (datetime.fromisoformat(moment) - timedelta(minutes=2 * n)).isoformat(timespec='microseconds')
                connection.execute("INSERT INTO user_email_codes(id,user_id,session_id,code_hash,created_at,expires_at,used_at) VALUES(?,?,?,?,?,?,?)",
                                   (f'old{n}', user['id'], 'x', 'x', earlier, earlier, earlier))
            connection.execute('UPDATE user_email_codes SET created_at=? WHERE created_at=?',
                               ((datetime.fromisoformat(moment) - timedelta(minutes=1, seconds=5)).isoformat(timespec='microseconds'), moment))
        with patch('smtplib.SMTP', FakeSMTP):
            capped = late.post('/api/auth/mfa/email', headers=H)
        self.assertEqual(capped.status_code, 429, capped.text)
        self.assertIn('Too many codes', capped.json()['detail'])
        # Five wrong codes lock the code step exactly as with the app.
        with db.connect() as connection:
            connection.execute('DELETE FROM user_email_codes')
        guess = self.new_client()
        login(guess, 'v@parason.com')
        for _ in range(5):
            self.assertEqual(guess.post('/api/auth/mfa', headers=H, json={'code': '123456'}).status_code, 401)
        self.assertIn('locked', guess.post('/api/auth/login', headers=H, json={'email': 'v@parason.com', 'password': PASSWORD}).json()['detail'])
        self.assertEqual(self.client.post(f"/api/users/{user['id']}/unlock", headers=self.admin).status_code, 200)

        # "Either": the app is set up first, then both are offered and both work.
        both, both_browser = self.make_user('both@parason.com', 'viewer', mfa_method='both')
        self.assertEqual(login(both_browser, 'both@parason.com')['stage'], 'mfa_setup')
        self.assertEqual(both_browser.post('/api/auth/mfa/email', headers=H).status_code, 401)   # not before the app exists
        self.sign_in(both_browser, 'both@parason.com')
        chooser = self.new_client()
        self.assertEqual(login(chooser, 'both@parason.com')['methods'], ['app', 'email'])
        with patch('smtplib.SMTP', FakeSMTP):
            self.assertEqual(chooser.post('/api/auth/mfa/email', headers=H).status_code, 200)
            self.assertEqual(chooser.post('/api/auth/mfa', headers=H, json={'code': ''.join(emailed_code('both@parason.com'))}).status_code, 200)
        by_app = self.new_client()
        login(by_app, 'both@parason.com')
        self.assertEqual(by_app.post('/api/auth/mfa', headers=H, json={'code': self.code('both@parason.com', 1)}).status_code, 200)

        # An app-only user cannot ask for a code, and an emailed-style guess does not work.
        _, app_browser, _ = self.person('apponly@parason.com', 'viewer')
        app_only = self.new_client()
        self.assertEqual(login(app_only, 'apponly@parason.com')['methods'], ['app'])
        self.assertEqual(app_only.post('/api/auth/mfa/email', headers=H).status_code, 401)

        # Changing the method ends the person's sessions; a role that is never allowed falls back to the app.
        self.assertEqual(chooser.get('/api/auth/me').status_code, 200)
        changed = self.client.put(f"/api/users/{both['id']}", headers=self.admin, json={'mfa_method': 'app'})
        self.assertEqual(changed.json()['mfa_method'], 'app')
        self.assertEqual(chooser.get('/api/auth/me').status_code, 401)
        promoted = self.client.put(f"/api/users/{user['id']}", headers=self.admin, json={'role': 'terminal_manager'})
        self.assertEqual((promoted.json()['mfa_method'], promoted.json()['mfa_ready']), ('app', False))
        self.assertEqual(self.client.put(f"/api/users/{user['id']}", headers=self.admin, json={'mfa_method': 'email'}).status_code, 400)
        self.assertEqual(login(self.new_client(), 'v@parason.com')['stage'], 'mfa_setup')

        # Unticking the role sends its users back to the app at once, without touching their setting.
        third, third_browser = self.make_user('third@parason.com', 'viewer', mfa_method='email')
        waiting = self.new_client()
        self.assertEqual(login(waiting, 'third@parason.com')['methods'], ['email'])
        self.assertEqual(self.client.put('/api/settings/sign-in', headers=self.admin, json={'email_code_roles': []}).status_code, 200)
        with patch('smtplib.SMTP', FakeSMTP):
            self.assertEqual(waiting.post('/api/auth/mfa/email', headers=H).status_code, 401)
        self.assertEqual(login(self.new_client(), 'third@parason.com')['stage'], 'mfa_setup')
        listed = [u for u in self.client.get('/api/users', headers=self.admin).json()['items'] if u['email'] == 'third@parason.com'][0]
        self.assertEqual((listed['mfa_method'], listed['mfa_method_effective'], listed['mfa_ready']), ('email', 'app', False))
        if db.pool:
            db.pool.close()

    def test_email_settings_hide_password_and_send_invites_with_starttls(self):
        sent = []

        class FakeSMTP:
            def __init__(self, host, port, timeout):
                self.host, self.port = host, port
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def ehlo(self): pass
            def has_extn(self, name): return name == 'starttls'
            def starttls(self, context): sent.append(('starttls', context.verify_mode))
            def login(self, user, password): sent.append(('login', user, password))
            def send_message(self, message):
                html = message.get_body(('html',))
                images = [part for part in message.walk() if part.get_content_type() == 'image/png']
                sent.append(('message', message['To'], message['Subject'], message.get_body(('plain',)).get_content(),
                             html.get_content() if html else '', [i['Content-ID'] for i in images]))

        saved = self.client.put('/api/settings/email', headers=self.admin, json={
            'smtp_host': 'email-smtp.us-east-1.amazonaws.com', 'smtp_port': 587, 'smtp_username': 'AKIAEXAMPLE',
            'smtp_password': 'smtp-secret-value', 'smtp_from_email': 'omnis@parason.com', 'smtp_from_name': 'Omnis'})
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertNotIn('smtp-secret-value', saved.text)
        self.assertTrue(saved.json()['configured'])
        self.assertEqual(self.client.put('/api/settings/email', headers=self.admin, json={'smtp_port': 465}).status_code, 400)
        self.assertNotIn(b'smtp-secret-value', open(f'{self.temp.name}/test.db', 'rb').read() if self.database_url().startswith('sqlite') else b'')
        # Leaving the password blank keeps the stored one.
        self.client.put('/api/settings/email', headers=self.admin, json={'smtp_password': '', 'smtp_from_name': 'Omnis HR'})
        with patch('smtplib.SMTP', FakeSMTP):
            self.assertEqual(self.client.post('/api/settings/email/test', headers=self.admin, json={'to': 'me@parason.com'}).status_code, 200)
            invited = self.client.post('/api/users', headers=self.admin, json={'email': 'new@parason.com', 'name': 'New Person', 'role': 'viewer', 'all_sites': True})
        self.assertTrue(invited.json()['email_sent'])
        self.assertNotIn('setup_url', invited.json())
        import ssl
        self.assertIn(('starttls', ssl.CERT_REQUIRED), sent)
        self.assertIn(('login', 'AKIAEXAMPLE', 'smtp-secret-value'), sent)
        message = [m for m in sent if m[0] == 'message' and m[1] == 'new@parason.com'][0]
        self.assertIn('https://omnis.parason.io/setup?token=', message[3])
        self.assertIn('Set up my account', message[4])
        self.assertIn('cid:parason-logo', message[4])
        self.assertIn('Viewer', message[4])
        self.assertEqual(message[5], ['<parason-logo>'])  # logo embedded, not fetched from the web
        # Owner buttons post without a body: resend invitation, then a reset link once a password exists.
        new_id = invited.json()['user']['id']
        with patch('smtplib.SMTP', FakeSMTP):
            resent = self.client.post(f'/api/users/{new_id}/send-link', headers=self.admin)
        self.assertEqual(resent.status_code, 200, resent.text)
        self.assertEqual((resent.json()['purpose'], resent.json()['email_sent']), ('setup', True))
        again = [m for m in sent if m[0] == 'message' and m[1] == 'new@parason.com']
        self.assertEqual(len(again), 2)
        self.assertIn('Set up my account', again[1][4])
        # Without working email the Owner gets the link to pass on.
        self.client.put('/api/settings/email', headers=self.admin, json={'smtp_from_email': ''})
        fallback = self.client.post(f'/api/users/{new_id}/send-link', headers=self.admin).json()
        self.assertFalse(fallback['email_sent'])
        self.assertIn('/setup?token=', fallback['url'])
        # Forgot-password never reveals whether the address exists.
        for email in ('new@parason.com', 'ghost@parason.com'):
            self.assertEqual(self.new_client().post('/api/auth/forgot', headers=H, json={'email': email}).status_code, 200)


@unittest.skipUnless(available and bool(os.environ.get('TEST_POSTGRES_URL')), 'Set TEST_POSTGRES_URL')
class PostgresAccountTests(AccountTests):
    def database_url(self):
        if hasattr(self, '_url'):
            return self._url
        import secrets
        import psycopg
        from psycopg import sql
        from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
        self.schema = 'attendance_test_acct_' + secrets.token_hex(8)
        base = os.environ['TEST_POSTGRES_URL']
        with psycopg.connect(base, autocommit=True) as db:
            db.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(self.schema)))
        self.addCleanup(self._drop, base)
        parts = urlsplit(base)
        query = dict(parse_qsl(parts.query))
        query['options'] = '-csearch_path=' + self.schema
        self._url = urlunsplit(parts._replace(query=urlencode(query)))
        return self._url

    def _drop(self, base):
        import psycopg
        from psycopg import sql
        with psycopg.connect(base, autocommit=True) as db:
            db.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(self.schema)))


@unittest.skipUnless(available, 'FastAPI/httpx/segno/cryptography unavailable; install requirements-dev.txt')
class TokenDisabledTests(unittest.TestCase):
    def test_shared_admin_token_is_refused_unless_explicitly_enabled(self):
        from fastapi.testclient import TestClient
        from attendance.server import create_app
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {'ADMIN_TOKEN': 'a' * 64, 'DATABASE_URL': f'sqlite:///{temp}/t.db'}):
            os.environ.pop('OMNIS_TOKEN_API', None)
            with TestClient(create_app()) as client:
                self.assertEqual(client.get('/api/employees', headers={'Authorization': 'Bearer ' + 'a' * 64}).status_code, 401)
                self.assertEqual(client.get('/api/employees').status_code, 401)
                # The CLI break-glass path still works for creating the first Owner.
                from attendance.store import Store
                store = Store(f'{temp}/t.db')
                from attendance.accounts import Vault
                store.vault = Vault('a' * 64)
                token, created = store.bootstrap_owner('first@parason.com', 'First Owner')
                self.assertTrue(created)
                self.assertEqual(client.get('/api/auth/link', params={'token': token}).json()['purpose'], 'setup')
