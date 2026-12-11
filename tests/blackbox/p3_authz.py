import json, re, time
from lib import *
st = load(); routes = json.load(open('/work/routes.json'))
owner_id = st['users']['owner2@bb.test']['id']
subs_south = {'device_id': 'bb-term-south', 'employee_id': 'S-1', 'user_id': owner_id, 'photo_id': 'x' * 32, 'operation_id': 'x' * 32,
              'registration_id': '1', 'name': 'South', 'site': 'South', 'job_id': 'x' * 32, 'session_id': 'x' * 16}
bodies = {
    '/api/employees': {'id': 'S-9', 'name': 'Injected', 'site': 'South', 'sites': ['South'], 'employee_group': 'worker', 'contractor_name': '', 'active': True},
    '/api/employees/{employee_id}': {'id': 'S-1', 'name': 'Renamed by attacker', 'site': 'South', 'sites': ['South'], 'employee_group': 'worker', 'contractor_name': '', 'active': True, 'version': 1},
    '/api/users': {'email': 'evil@bb.test', 'name': 'Evil', 'role': 'owner'},
    '/api/users/{user_id}': {'name': 'x', 'role': 'viewer', 'all_sites': False, 'sites': ['North'], 'active': False},
    '/api/sites': {'name': 'EvilSite'},
    '/api/matrix/devices': {'id': 'evil-term', 'name': 'E', 'site': 'South', 'model': 'ARGO FACEE', 'firmware': 'V', 'serial_no': '001B090000FF', 'device_type': 8, 'address': '192.168.5.99'},
    '/api/matrix/devices/{device_id}/commands': {'enabled': True},
    '/api/matrix/devices/{device_id}/connection': {'connection_mode': 'lan'},
    '/api/matrix/devices/{device_id}/device-api': {'address': '192.168.5.99', 'password': 'x'},
    '/api/matrix/devices/{device_id}/assignments': {'employee_id': 'S-1'},
    '/api/face-copies': {'employee_id': 'S-1', 'source_device_id': 'bb-term-south', 'target_device_id': 'bb-term-north'},
    '/api/face-removals': {'employee_id': 'S-1', 'device_id': 'bb-term-south'},
    '/api/operations': {'employee_id': 'S-1', 'device_id': 'bb-term-south', 'kind': 'enroll_face'},
    '/api/settings/email': {'smtp_host': 'evil.example', 'public_url': 'https://evil.example'},
}
SOUTH_MARKS = ['South Person', '"S-1"', '"S-2"', 'bb-term-south', 'Term South', '001B09000002']
roles = ['view-north@bb.test', 'op-north@bb.test', 'hr-north@bb.test', 'tm-north@bb.test']
write_ok_for_viewer = ('/api/auth/', '/api/profile')
results = {}
for email in roles:
    s = sign_in(email, st, base=APP)
    leaks, writes, errors, grid = [], [], [], {}
    for method, path in routes:
        if not path.startswith('/api') or path.startswith('/api/auth') or path.startswith('/api/profile'): continue
        url = re.sub(r'\{(\w+)\}', lambda m: subs_south.get(m.group(1), 'x'), path)
        params = {'employee_id': 'S-1', 'device_id': 'bb-term-south', 'site': 'South', 'search': 'South', 'employee_site': 'South', 'month': '2026-12',
                  'start': '2026-12-01', 'end': '2026-12-11', 'existing': 'true', 'hours': '24'} if method == 'GET' else None
        body = bodies.get(path, {}) if method != 'GET' else None
        if method == 'DELETE': body = None
        try:
            r = s.call(method, url, json_body=body, params=params)
        except Exception as e:
            errors.append((method, path, repr(e)[:80])); continue
        grid[f'{method} {path}'] = r.status_code
        if r.status_code >= 500: errors.append((method, path, r.status_code, r.text[:100]))
        text = r.text if 'json' in r.headers.get('content-type', '') or 'csv' in r.headers.get('content-type', '') else ''
        hit = [m for m in SOUTH_MARKS if m in text]
        if r.status_code < 300 and hit: leaks.append((method, path, hit))
        if method != 'GET' and r.status_code < 300: writes.append((method, path, r.status_code))
    role = st['users'][email]['role']
    check(f'[{role}, North only] no server error on any route', not errors, errors)
    check(f'[{role}, North only] no South data in any response', not leaks, leaks)
    check(f'[{role}, North only] no successful write against South / owner-only targets', not writes, writes)
    results[email] = grid
json.dump(results, open('/work/authz_grid.json', 'w'), indent=0)
# viewers must never write anything outside their own profile; summarise the grid
v = results['view-north@bb.test']
print('   viewer status counts:', {c: list(v.values()).count(c) for c in sorted(set(v.values()))})
# privilege escalation through one's own profile / hidden fields
s = sign_in('hr-north@bb.test', st, base=APP, offset=1)
me = s.get('/api/auth/me').json()
for path, body in [('/api/profile', {'role': 'owner'}), ('/api/profile', {'all_sites': True, 'sites': ['South']}), (f"/api/users/{me['id']}", {'role': 'owner', 'name': 'x', 'all_sites': True, 'active': True})]:
    for method in ('PUT', 'POST', 'PATCH'):
        r = s.call(method, path, json_body=body)
        if r.status_code < 300: check(f'self-escalation via {method} {path}', False, r.text[:120])
me2 = s.get('/api/auth/me').json()
check('a user cannot raise their own role or site scope', (me2['role'], me2['sites']) == (me['role'], me['sites']), me2)
# mass assignment on employee create: try to plant fields
r = s.post('/api/employees', {'id': 'N-77', 'name': 'Mass', 'site': 'North', 'sites': ['North', 'South'], 'employee_group': 'worker', 'contractor_name': '', 'active': True, 'version': 99, 'device_version': 99, 'created_at': '2000-01-01'})
check('unknown / extra-site fields on employee create are refused', r.status_code >= 400, (r.status_code, r.text[:150]))
summary()
