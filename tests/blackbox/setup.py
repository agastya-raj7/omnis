import json, re, sys, time
from lib import *
link = sys.argv[1]
state = {'users': {}, 'sites': ['North', 'South'], 'devices': {}}
def enrol(email, token):
    b = Browser(APP)
    assert b.post('/api/auth/link', {'token': token, 'password': PASSWORD}).status_code == 200
    r = b.post('/api/auth/login', {'email': email, 'password': PASSWORD}); assert r.status_code == 200, r.text
    secret = b.get('/api/auth/mfa/setup').json()['secret']
    r = b.post('/api/auth/mfa/setup', {'code': totp(secret)}); assert r.status_code == 200, r.text
    state['users'][email] = {'secret': secret, 'recovery': r.json()['recovery_codes']}
    return b
owner = enrol('owner@bb.test', link)
for s in state['sites']:
    assert owner.post('/api/sites', {'name': s}).status_code in (200, 201)
people = [('owner2@bb.test', 'owner', {}), ('tm-north@bb.test', 'terminal_manager', {'sites': ['North']}), ('hr-north@bb.test', 'hr_admin', {'sites': ['North']}),
          ('hr-all@bb.test', 'hr_admin', {'all_sites': True, 'can_export': True}), ('op-north@bb.test', 'enrolment_operator', {'sites': ['North']}),
          ('view-north@bb.test', 'viewer', {'sites': ['North']}), ('view-south@bb.test', 'viewer', {'sites': ['South']})]
for email, role, extra in people:
    r = owner.post('/api/users', {'email': email, 'name': email.split('@')[0], 'role': role, **extra}); assert r.status_code == 201, r.text
    url = r.json().get('setup_url') or r.json().get('url'); state['users'].setdefault(email, {})['id'] = r.json()['user']['id']
    uid = r.json()['user']['id']
    enrol(email, url.split('token=')[1]); state['users'][email]['id'] = uid; state['users'][email]['role'] = role
for i, site in enumerate(state['sites'], 1):
    did = f'bb-term-{site.lower()}'
    r = owner.post('/api/matrix/devices', {'id': did, 'name': f'Term {site}', 'site': site, 'model': 'ARGO FACEE', 'firmware': 'V01R22',
                                           'serial_no': f'001B0900000{i}', 'device_type': 8, 'address': f'192.168.5.{80 + i}'})
    assert r.status_code == 201, r.text
    state['devices'][did] = {'token': r.json()['token'], 'serial': f'001B0900000{i}', 'site': site}
    for n in range(1, 4):
        eid = f'{site[0]}-{n}'
        r = owner.post('/api/employees', {'id': eid, 'name': f'{site} Person {n}', 'site': site, 'sites': [site], 'employee_group': 'worker', 'contractor_name': '', 'active': True})
        assert r.status_code in (200, 201), r.text
state['employees'] = [f'{s[0]}-{n}' for s in state['sites'] for n in range(1, 4)]
json.dump(state, open(STATE, 'w'), indent=1)
print('setup ok:', len(state['users']), 'users,', len(state['devices']), 'terminals,', len(state['employees']), 'employees')
