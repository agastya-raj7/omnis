import json, time, threading, statistics
from lib import *
st = load()
tok = open('/work/admin.token').read().strip()
r = httpx.get(NGINX + '/api/users', headers={**HOST, 'Authorization': 'Bearer ' + tok})
check('the server admin token is not accepted over the web', r.status_code in (401, 403), r.status_code)

# --- cookie flags as a browser would see them (through nginx = HTTPS in production)
b = Browser()
r = b.post('/api/auth/login', {'email': 'view-north@bb.test', 'password': PASSWORD})
flags = [c.lower() for c in r.headers.get_list('set-cookie')]
check('pending cookie is HttpOnly + Secure + SameSite=Strict', all('httponly' in c and 'secure' in c and 'samesite=strict' in c for c in flags if '=""' not in c and 'max-age=0' not in c), flags)
# pending (password-only) session must not reach data
r2 = b.get('/api/employees'); r3 = b.get('/api/auth/me')
check('a password-only (pre-2FA) session cannot read data', r2.status_code in (401, 403) and r3.status_code in (401, 403), (r2.status_code, r3.status_code))
pending = dict(b.jar)
# try the pending token under the full-session cookie name
names = list(pending)
r4 = b.call('GET', '/api/employees', raw_cookie='; '.join(f'omnis_session={v}' for v in pending.values()))
check('pre-2FA token is useless when presented as a full session cookie', r4.status_code in (401, 403), r4.status_code)
r = b.post('/api/auth/mfa', {'code': totp(st['users']['view-north@bb.test']['secret'])})
flags = [c.lower() for c in r.headers.get_list('set-cookie') if 'max-age=0' not in c.lower() and '=""' not in c]
check('session cookie is HttpOnly + Secure + SameSite=Strict', r.status_code == 200 and flags and all('httponly' in c and 'secure' in c and 'samesite=strict' in c for c in flags), (r.status_code, flags))
full = dict(b.jar)
check('2FA step issues a NEW token (no fixation)', not (set(full.values()) & set(pending.values())), 'token reused')
check('signed-in session works', b.get('/api/auth/me').status_code == 200)
# TOTP replay: same code again in a fresh login
b2 = Browser(); b2.post('/api/auth/login', {'email': 'view-north@bb.test', 'password': PASSWORD})
r = b2.post('/api/auth/mfa', {'code': totp(st['users']['view-north@bb.test']['secret'])})
check('a used authenticator code cannot be replayed', r.status_code == 401, r.status_code)
# tampering
sess = list(full.values())[0]
for label, forged in [('truncated', sess[:-2]), ('flipped', sess[:-1] + ('A' if sess[-1] != 'A' else 'B')), ('uppercased', sess.upper()), ('sql', "' OR '1'='1"), ('long', 'A' * 5000), ('null', sess + '%00')]:
    r = b.call('GET', '/api/auth/me', raw_cookie=f'omnis_session={forged}')
    check(f'forged session cookie ({label}) is refused', r.status_code in (400, 401, 403, 431), r.status_code)
# state-changing request with the cookie but no anti-forgery header (classic CSRF)
r = b.call('POST', '/api/auth/logout', json_body={}, csrf=False)
alive = b.call('GET', '/api/auth/me', raw_cookie=f'omnis_session={sess}').status_code
check('cross-site style POST with the cookie but no header is refused', r.status_code in (400, 403) and alive == 200, (r.status_code, alive))
# logout really kills the token server-side
b.jar = dict(full); b.post('/api/auth/logout')
r = b.call('GET', '/api/auth/me', raw_cookie=f'omnis_session={sess}')
check('a logged-out session token is dead on the server', r.status_code == 401, r.status_code)

# --- access change kills sessions; deactivated user is out immediately
owner = sign_in('owner@bb.test', st, base=APP)
victim = sign_in('view-south@bb.test', st, base=APP, offset=0)
uid = st['users']['view-south@bb.test']['id']
info = owner.get(f'/api/users').json()
row = next(u for u in (info['items'] if isinstance(info, dict) else info) if u['id'] == uid)
r = owner.put(f'/api/users/{uid}', {**{k: row[k] for k in ('name', 'role', 'all_sites', 'sites', 'contractor_name', 'can_export') if k in row}, 'active': False})
after = victim.get('/api/auth/me').status_code
check('deactivating a user ends their live session at once', r.status_code == 200 and after == 401, (r.status_code, r.text[:120], after))
owner.put(f'/api/users/{uid}', {**{k: row[k] for k in ('name', 'role', 'all_sites', 'sites', 'contractor_name', 'can_export') if k in row}, 'active': True})

# --- header spoofing must not move the client's address (lockout evasion)
spoof = Browser()
codes = []
for i in range(34):
    r = spoof.post('/api/auth/login', {'email': f'ghost{i}@bb.test', 'password': 'x' * 12},
                   headers={'X-Forwarded-For': f'198.51.100.{i + 1}', 'CF-Connecting-IP': f'198.51.100.{i + 1}', 'X-Real-IP': f'198.51.100.{i + 1}', 'Forwarded': f'for=198.51.100.{i + 1}'})
    codes.append(r.status_code)
check('spoofed address headers do not reset the sign-in limits', 429 in codes, codes)
print('   status sequence:', codes)
summary()
