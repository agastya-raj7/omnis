import io, json, re, time, zipfile
from lib import *
st = load(); routes = json.load(open('/work/routes.json'))
s = sign_in('owner2@bb.test', st, base=APP)
spare = sign_in('owner@bb.test', st, base=APP)
PAY = ["'", "''", "' OR '1'='1' --", "1; DROP TABLE users;--", "\" OR \"\"=\"", "%", "_", "\\", "' UNION SELECT NULL,NULL--", "$(id)", "`id`", "{{7*7}}", "${7*7}",
       "<script>alert(1)</script>", "../../etc/passwd", "\x00", "a\x00b", "😀" * 50, "A" * 5000, "-1", "0", "99999999999999999999", "1e309", "NaN", "null", "true", "[]", "{}",
       " ", "\n", "\r\nSet-Cookie: x=1", "%00", "%27", "＇", "İ", "2026-13-45", "9999-99-99T99:99:99", "::1", "0x41"]
OBJ = [None, True, 0, -1, 2**63, 1.5, [], {}, [[]], {'a': {'b': {'c': {}}}}, ["x"] * 1000, "A" * 200000]
QUERY = ['search', 'after', 'limit', 'group', 'site', 'employee_id', 'device_id', 'before', 'start', 'end', 'omnis_employee_id', 'action', 'hours', 'month',
         'employee_group', 'employee_site', 'group_by', 'contractor_name', 'source', 'unassigned', 'offset', 'as_of', 'existing', 'token', 'apply']
subs = {'device_id': 'bb-term-north', 'employee_id': 'N-1', 'user_id': st['users']['view-north@bb.test']['id'], 'name': 'North'}
bad, slow, sqlish, n = [], [], [], 0
SQLERR = re.compile(r'syntax error|psycopg|sqlite3?\.|SQLSTATE|relation "|column "|Traceback|File "/', re.I)
def note(method, path, what, r, dt):
    global n; n += 1
    if r.status_code >= 500: bad.append((method, path, what, r.status_code, r.text[:80]))
    if dt > 5: slow.append((method, path, what, round(dt, 1)))
    if SQLERR.search(r.text[:3000]): sqlish.append((method, path, what, r.text[:120]))
def go(method, url, path, what, **kw):
    t = time.time()
    try:
        r = s.call(method, url, **kw)
    except Exception as e:
        bad.append((method, path, what, 'EXC', repr(e)[:80])); return
    note(method, path, what, r, time.time() - t)
for method, path in routes:
    if not path.startswith('/api') or path in ('/api/auth/logout', '/api/profile/sessions/end-others') or 'simulator' in path or path in ('/api/profile/password', '/api/profile/recovery-codes'): continue
    if s.get('/api/auth/me').status_code != 200: bad.append((method, path, 'SESSION LOST before this route', 0, '')); break
    if method == 'DELETE':  # never delete fixtures: fuzz the identifier only
        for p in PAY[:14]:
            from urllib.parse import quote
            go(method, re.sub(r'\{\w+\}', quote(p, safe=''), path), path, f'id={p[:20]!r}')
        continue
    url = re.sub(r'\{(\w+)\}', lambda m: subs.get(m.group(1), 'x'), path)
    if '{' in path:
        from urllib.parse import quote
        for p in PAY[:16]: go(method, re.sub(r'\{\w+\}', quote(p, safe=''), path), path, f'pathparam={p[:20]!r}', json_body={} if method != 'GET' else None)
    if method == 'GET':
        for q in QUERY:
            for p in PAY: go('GET', url, path, f'{q}={p[:20]!r}', params={q: p})
    else:
        base = {'id': 'F-1', 'name': 'Fuzz', 'site': 'North', 'sites': ['North'], 'employee_group': 'worker', 'contractor_name': '', 'active': True, 'version': 1,
                'email': 'f@bb.test', 'role': 'viewer', 'password': PASSWORD, 'code': '123456', 'token': 'x', 'employee_id': 'N-1', 'device_id': 'bb-term-north',
                'target_device_id': 'bb-term-north', 'source_device_id': 'bb-term-south', 'kind': 'enroll_face', 'enabled': True, 'connection_mode': 'lan',
                'address': '192.168.5.1', 'username': 'admin', 'serial_no': '001B09000009', 'device_type': 8, 'model': 'M', 'firmware': 'F', 'cred_type': 4,
                'use_library': False, 'current_password': 'x', 'new_password': 'y', 'smtp_host': 'h', 'smtp_port': 587, 'public_url': 'https://x.test', 'all_sites': False}
        for shape in OBJ: go(method, url, path, f'body={type(shape).__name__}', json_body=shape if shape is not None else None, content=b'null' if shape is None else None)
        for raw in (b'{', b'{"a":', b'\xff\xfe', b'[' * 100000, b'{"a":1}' * 2, b'', b'{"__proto__":{"x":1},"constructor":1}', b'{"id":"\\ud800"}'):
            go(method, url, path, f'raw={raw[:12]!r}', content=raw, headers={'Content-Type': 'application/json'})
        for key in base:
            for p in PAY + OBJ[:9]:
                go(method, url, path, f'{key}={str(p)[:20]!r}', json_body={**base, key: p})
print(f'   {n} hostile requests sent')
json.dump(bad, open('/work/bad.json','w'))
kinds={}
for m,p,w,c,t in bad: kinds.setdefault((w.split('=')[0] if not w.startswith('raw') else w, c), []).append(p)
for k,v in kinds.items(): print('   ERR', k, len(v), sorted(set(v))[:4])
s = spare
check('no server error (5xx) from any hostile input', not bad, bad[:12] + [f'... {len(bad)} total'] if bad else '')
check('no database / stack-trace text leaks in any response', not sqlish, sqlish[:8])
check('no request took over 5 seconds', not slow, slow[:8])
# ---- stored XSS / export injection: plant hostile names, read them back everywhere
x = '<img src=x onerror=alert(1)>'; f = '=HYPERLINK("http://evil","x")'
s.post('/api/employees', {'id': 'X-1', 'name': x, 'site': 'North', 'sites': ['North'], 'employee_group': 'worker', 'contractor_name': f, 'active': True})
r = s.get('/api/employees', params={'search': 'X-1'})
check('API returns hostile names as JSON only (never HTML)', 'application/json' in r.headers.get('content-type', '') and r.headers.get('x-content-type-options') == 'nosniff', r.headers.get('content-type'))
page = httpx.get(NGINX + '/employees', headers=HOST).text
check('portal page HTML never embeds stored data', x not in page)
r = s.get('/api/punches.csv'); 
check('CSV export has an attachment disposition', 'attachment' in r.headers.get('content-disposition', ''), dict(r.headers))
r = s.get('/api/employees/import-template.xlsx', params={'existing': 'true'})
from openpyxl import load_workbook
cells = [c for row in load_workbook(io.BytesIO(r.content))['Employees'].iter_rows(min_row=2) for c in row if isinstance(c.value, str) and c.value.startswith('=')]
check('Excel export holds hostile "=" values as text, not formulas', all(c.data_type == 's' for c in cells) and cells, [(c.value, c.data_type) for c in cells])
# ---- hostile uploads to the Excel import
X = {'Content-Type': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'}
def z(members):
    b = io.BytesIO()
    with zipfile.ZipFile(b, 'w', zipfile.ZIP_DEFLATED) as a:
        for name, data in members: a.writestr(name, data)
    return b.getvalue()
xxe = b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x SYSTEM "file:///etc/passwd">]><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheets><sheet name="&x;" sheetId="1"/></sheets></workbook>'
lol = b'<?xml version="1.0"?><!DOCTYPE l [<!ENTITY a "' + b'A' * 1000 + b'"><!ENTITY b "' + b'&a;' * 1000 + b'"><!ENTITY c "' + b'&b;' * 1000 + b'">]><sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><si><t>&c;</t></si></sst>'
ct = b'<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/></Types>'
rels = b'<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>'
uploads = {'zip bomb 200MB': z([('xl/sharedStrings.xml', b'0' * 200_000_000)]), 'XXE workbook': z([('[Content_Types].xml', ct), ('_rels/.rels', rels), ('xl/workbook.xml', xxe)]),
           'entity bomb sharedStrings': z([('[Content_Types].xml', ct), ('_rels/.rels', rels), ('xl/workbook.xml', xxe.replace(b'&x;', b'S')), ('xl/sharedStrings.xml', lol)]),
           'path traversal names': z([('../../../../tmp/evil', b'x'), ('/etc/cron.d/evil', b'x')]), 'truncated zip': z([('a', b'x' * 1000)])[:60],
           '5000 tiny members': z([(f'm{i}', b'') for i in range(5000)]), 'not a zip': b'PK' + b'\x00' * 5000, 'empty': b'', 'oversize 7MB': b'PK' + b'\x00' * 7_000_000}
up = []
for label, data in uploads.items():
    t = time.time()
    try:
        r = s.call('POST', '/api/employees/import', content=data, headers=X); dt = time.time() - t
        body = r.text[:300]
        if r.status_code >= 500 or dt > 8 or 'root:x:' in body: up.append((label, r.status_code, round(dt, 1), body[:80]))
        print(f'   upload {label}: {r.status_code} in {dt:.1f}s')
    except Exception as e:
        up.append((label, 'EXC', repr(e)[:80]))
check('hostile Excel uploads are refused quickly and cleanly', not up, up)
check('the portal is still healthy after the fuzzing', s.get('/api/auth/me').status_code == 200)
summary()
