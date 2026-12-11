"""Black-box harness helpers. Cookies are handled by hand because the client speaks plain HTTP to the test nginx."""
import json, sys, time, httpx
sys.path.insert(0, '/src')
NGINX, APP, MATRIX = 'http://bb-nginx:8081', 'http://bb-app:8080', 'http://bb-matrix:8090'
HOST = {'Host': 'omnis.parason.io'}
STATE = '/work/state.json'
PASSWORD = 'Correct-Horse-Battery-42'

def totp(secret, offset=0):
    from attendance.accounts import totp_at
    return totp_at(secret, int(time.time()) // 30 + offset)

class Browser:
    def __init__(self, base=NGINX, timeout=30):
        self.base, self.jar, self.http = base, {}, httpx.Client(timeout=timeout)
    def call(self, method, path, json_body=None, headers=None, csrf=True, content=None, params=None, raw_cookie=None):
        h = dict(HOST)
        if csrf: h['X-Omnis-Request'] = '1'
        cookie = raw_cookie if raw_cookie is not None else '; '.join(f'{k}={v}' for k, v in self.jar.items())
        if cookie: h['Cookie'] = cookie
        h.update(headers or {})
        kw = {'json': json_body} if json_body is not None else {'content': content} if content is not None else {}
        r = self.http.request(method, self.base + path, headers=h, params=params, **kw)
        for line in r.headers.get_list('set-cookie'):
            name, _, rest = line.partition('=')
            value = rest.split(';', 1)[0]
            if value in ('', '""') or 'max-age=0' in line.lower(): self.jar.pop(name, None)
            else: self.jar[name] = value
        return r
    def get(self, path, **kw): return self.call('GET', path, **kw)
    def post(self, path, body=None, **kw): return self.call('POST', path, json_body={} if body is None else body, **kw)
    def put(self, path, body=None, **kw): return self.call('PUT', path, json_body={} if body is None else body, **kw)
    def delete(self, path, **kw): return self.call('DELETE', path, **kw)

def load():
    return json.load(open(STATE))

def sign_in(email, state=None, base=NGINX, offset=0):
    state = state or load()
    b = Browser(base)
    r = b.post('/api/auth/login', {'email': email, 'password': PASSWORD})
    assert r.status_code == 200, (email, r.status_code, r.text[:200])
    for off in (offset, offset + 1, offset - 1):
        r = b.post('/api/auth/mfa', {'code': totp(state['users'][email]['secret'], off)})
        if r.status_code == 200: return b
    raise AssertionError((email, r.status_code, r.text[:200]))

FINDINGS = []
def check(name, ok, detail=''):
    print(('PASS  ' if ok else 'FAIL  ') + name + ('' if ok else '  <<< ' + str(detail)[:300]))
    if not ok: FINDINGS.append((name, str(detail)[:300]))
    return ok
def summary():
    print(f'\n== {len(FINDINGS)} finding(s) ==')
    for name, detail in FINDINGS: print(' -', name, '|', detail)
