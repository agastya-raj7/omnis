import json, socket, time
from lib import *
routes = json.load(open('/work/routes.json'))
b = Browser()
# 1. Every API route without a session
open_routes = []
for method, path in routes:
    if not path.startswith('/api'): continue
    url = path.replace('{device_id}', 'bb-term-north').replace('{employee_id}', 'N-1').replace('{user_id}', 'x').replace('{photo_id}', 'x')
    import re; url = re.sub(r'\{[^}]+\}', 'x', url)
    r = Browser().call(method, url, json_body={} if method != 'GET' else None)
    if r.status_code not in (401, 403, 429) :
        open_routes.append((method, path, r.status_code))
    if r.status_code == 429: time.sleep(2.2)
public_ok = {'/api/auth/login', '/api/auth/forgot', '/api/auth/link', '/api/auth/mfa', '/api/auth/logout', '/api/auth/mfa/setup', '/api/auth/mfa/qr.svg'}
unexpected = [x for x in open_routes if x[1] not in public_ok and not (x[1].startswith('/api/simulator') )]
check('every non-public API route refuses a visitor with no session', not unexpected, unexpected)
print('   public-by-design responses:', sorted({(p, s) for m, p, s in open_routes}))
time.sleep(3)
# 2. Sensitive paths / traversal
paths = ['/docs', '/redoc', '/openapi.json', '/.env', '/.git/config', '/backups/', '/admin', '/metrics', '/debug', '/server-status', '/healthz',
         '/matrix', '/matrix/', '/matrix/admin', '/api', '/api/', '/static/../.env', '/theme/..%2f..%2f.env', '/theme/%2e%2e/%2e%2e/etc/passwd',
         '/..%2f..%2fetc/passwd', '/app.js/../../.env', '/%2e%2e/%2e%2e/etc/passwd', '/api/..;/healthz', '//etc/passwd', '/api/%2e%2e/healthz',
         '/theme/../../attendance/server.py', '/index.html.bak', '/compose.yaml', '/requirements.txt', '/AGENTS.md', '/attendance/server.py']
leaks = []
for p in paths:
    r = b.http.request('GET', NGINX + p, headers=HOST)
    body = r.text[:4000]
    if r.status_code == 200 and ('<!doctype html' not in body.lower()[:200]) or any(k in body for k in ('root:x:', 'ADMIN_TOKEN', 'DATABASE_URL', 'openapi', 'def create_app')):
        leaks.append((p, r.status_code, body[:80]))
check('no sensitive file, docs page or traversal path is served', not leaks, leaks)
# 3. Raw-socket traversal (clients normalise paths; send them unnormalised)
def raw(request):
    s = socket.create_connection(('bb-nginx', 8081), timeout=10); s.sendall(request)
    data = b''
    try:
        while True:
            chunk = s.recv(65536)
            if not chunk: break
            data += chunk
    except socket.timeout: pass
    s.close(); return data
bad = []
for p in ['/../../../etc/passwd', '/theme/../../../etc/passwd', '/api/../healthz', '/matrix/push/../../healthz', '/matrix/push/..%2f..%2fapi/users', '/matrix/push/%2e%2e/%2e%2e/healthz']:
    out = raw(f'GET {p} HTTP/1.1\r\nHost: omnis.parason.io\r\nConnection: close\r\n\r\n'.encode())
    status = out.split(b'\r\n', 1)[0]
    if b'root:x:' in out or (b' 200 ' in status and b'"status"' in out): bad.append((p, status))
check('raw unnormalised traversal paths reach nothing', not bad, bad)
# 4. Security headers on success, 404, 401, 429 and nginx-made errors
need = ['strict-transport-security', 'x-frame-options', 'referrer-policy', 'x-content-type-options', 'content-security-policy']
missing = {}
for label, r in [('page', b.http.get(NGINX + '/', headers=HOST)), ('401', b.http.get(NGINX + '/api/employees', headers=HOST)),
                 ('404', b.http.get(NGINX + '/nope-xyz', headers=HOST)), ('app.js', b.http.get(NGINX + '/app.js', headers=HOST)),
                 ('nginx-404', b.http.get(NGINX + '/healthz', headers=HOST)), ('413', b.http.post(NGINX + '/api/auth/login', headers={**HOST, 'Content-Type': 'application/json'}, content=b'x' * 2_000_000))]:
    lack = [h for h in need if h not in r.headers]
    if lack: missing[label + f' ({r.status_code})'] = lack
    if 'server' in r.headers and any(c.isdigit() for c in r.headers['server']): missing[label + ' server-version'] = r.headers['server']
check('security headers on every kind of response', not missing, missing)
# 5. Method and host tricks
r = b.http.request('TRACE', NGINX + '/', headers=HOST); check('TRACE is refused', r.status_code in (400, 405, 404), r.status_code)
r = b.http.get(NGINX + '/', headers={'Host': 'evil.example'}); 
check('unknown Host header gets no absolute link to the attacker host', 'evil.example' not in r.text and 'evil.example' not in str(r.headers), r.status_code)
r = b.http.request('OPTIONS', NGINX + '/api/employees', headers={**HOST, 'Origin': 'https://evil.example', 'Access-Control-Request-Method': 'GET'})
check('no CORS grant to a foreign origin', 'access-control-allow-origin' not in r.headers, dict(r.headers))
# 6. CSRF: forged cross-site style requests
r = Browser().call('POST', '/api/auth/login', json_body={'email': 'owner@bb.test', 'password': PASSWORD}, csrf=False)
check('login without the anti-forgery header is refused', r.status_code in (400, 403), r.status_code)
r = b.http.post(NGINX + '/api/auth/login', headers={**HOST, 'X-Omnis-Request': '1', 'Content-Type': 'text/plain'}, content=json.dumps({'email': 'owner@bb.test', 'password': PASSWORD}))
check('login with a form-style content type is refused', r.status_code in (400, 403, 415), r.status_code)
# 7. Admin token as bearer (break-glass must be off)
tok = open('/work/admin.token').read().strip()
r = b.http.get(NGINX + '/api/users', headers={**HOST, 'Authorization': 'Bearer ' + tok})
check('the server admin token is not accepted over the web', r.status_code in (401, 403), r.status_code)
summary()
