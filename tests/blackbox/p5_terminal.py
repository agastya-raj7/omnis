import base64, json, time, subprocess
from lib import *
st = load()
owner = sign_in('owner@bb.test', st, base=APP)
for d in st['devices']:
    r = owner.put(f'/api/matrix/devices/{d}/connection', {'connection_mode': 'internet'}); assert r.status_code == 200, r.text
N, S = st['devices']['bb-term-north'], st['devices']['bb-term-south']
def auth(user, token): return {**HOST, 'Authorization': 'Basic ' + base64.b64encode(f'{user}:{token}'.encode()).decode()}
AN, AS = auth('bb-term-north', N['token']), auth('bb-term-south', S['token'])
IDN, IDS = {'device-type': '8', 'serial-no': N['serial']}, {'device-type': '8', 'serial-no': S['serial']}
c = httpx.Client(timeout=60)
P = NGINX + '/matrix/push/'
r = c.get(P + 'login', params=IDN, headers=AN)
check('test terminal can log in through the proxy (baseline)', r.status_code == 200 and 'status=1' in r.text, (r.status_code, r.text[:100]))
# --- identity confusion
r1 = c.get(P + 'poll', params=IDS, headers=AN)               # North creds, South serial
r2 = c.get(P + 'poll', params=IDN, headers=auth('bb-term-south', N['token']))  # South name, North token
r3 = c.get(P + 'getcmd', params=IDS, headers=AN)
check('one terminal cannot act as another (serial / name / token mix-ups)', all(x.status_code == 401 for x in (r1, r2, r3)), [x.status_code for x in (r1, r2, r3)])
# --- direct to the listener port, pretending to be the HTTPS proxy
d = httpx.get(MATRIX + '/matrix/push/login', params=IDN, headers={**AN, 'X-Forwarded-Proto': 'https', 'X-Forwarded-For': '203.0.113.9', 'X-Real-IP': '203.0.113.9'})
check('bypassing the proxy with forged HTTPS headers is refused', d.status_code == 401, (d.status_code, d.text[:80]))
d = httpx.get(MATRIX + '/api/employees', headers=HOST); d2 = httpx.get(MATRIX + '/', headers=HOST); d3 = httpx.get(MATRIX + '/api/auth/me', headers=HOST)
check('the terminal listener serves no portal page or API', all(x.status_code == 404 for x in (d, d2, d3)), [x.status_code for x in (d, d2, d3)])
# --- punch forgery limits: a punch for a user ID that is not on this terminal must not become attendance
def event(seq, user, ident=IDN, headers=AN, **over):
    f = {**ident, 'seq-no': str(seq), 'evt_id': '101', 'date-yyyy': '2026', 'date-mm': '12', 'date-dd': '11', 'time-hh': '10', 'time-mm': '0', 'time-ss': str(seq % 60),
         'field-1': '123', 'field-3': '1', 'field-5': user}
    f.update(over); return c.get(P + 'setevent', params=f, headers=headers)
r = event(1, 'S-1')
punches = owner.get('/api/punches', params={'omnis_employee_id': 'S-1'}).json()
rows = punches['items'] if isinstance(punches, dict) else punches
check('a punch sent by North for a South employee ID is not credited to that employee', not rows, rows[:2])
# --- fuzz every action with hostile fields (valid credentials)
PAY = ["'", "' OR 1=1--", "\x00", "%00", "A" * 20000, "-1", "99999999999", "1e99", "", " ", "\r\n", "<x>", "😀", "../..", "0x10", "NaN", "１２３"]
FIELDS = ['device-type', 'serial-no', 'seq-no', 'evt_id', 'date-dd', 'date-mm', 'date-yyyy', 'time-hh', 'time-mm', 'time-ss', 'field-1', 'field-2', 'field-3', 'field-4', 'field-5',
          'status', 'cmd-id', 'config-id', 'user-id', 'face-no', 'cred-type', 'format', 'evil', 'data-1']
bad, n, seq = [], 0, 100
for action in ('login', 'poll', 'getcmd', 'updatecmd', 'getconfig', 'updateconfig', 'setevent', 'nonexistent'):
    for f in FIELDS:
        for p in PAY:
            seq += 1
            base = {**IDN, 'seq-no': str(seq), 'evt_id': '101', 'date-yyyy': '2026', 'date-mm': '12', 'date-dd': '11', 'time-hh': '9', 'time-mm': '1', 'time-ss': '1', 'field-1': '5', 'field-5': 'N-1'} if action == 'setevent' else {**IDN, 'cmd-id': '1', 'status': '1'} if action.startswith('update') else dict(IDN)
            if f in ('device-type', 'serial-no') and (action != 'poll' or PAY.index(p) > 8): continue  # identity fuzz counts as failed sign-ins: stay under the lockout
            base[f] = p
            for how in ('query', 'form'):
                try:
                    r = c.get(P + action, params=base, headers=AN) if how == 'query' else c.post(P + action, data=base, headers=AN)
                    n += 1
                    if r.status_code >= 500 and r.status_code != 503: bad.append((action, f, repr(p)[:16], how, r.status_code))
                    if r.status_code == 429: bad.append((action, f, 'LOCKED OUT', how, 429)); raise SystemExit('attacker address locked out mid-fuzz')
                except Exception as e:
                    bad.append((action, f, repr(p)[:16], how, repr(e)[:50]))
print(f'   {n} hostile terminal requests sent')
kinds = {}
for a, f, p, h, code in bad: kinds.setdefault((p, code), set()).add(a)
check('no server error from hostile terminal fields', not bad, [(k, sorted(v)) for k, v in kinds.items()][:10])
# --- XML attacks on updatecmd
def mem():
    return owner.get('/api/auth/me').status_code
ent = '<!DOCTYPE r [<!ENTITY a "' + 'A' * 40000 + '">]><update-cmd><x>' + 'p' * 800000 + '&a;' * 4000 + '</x></update-cmd>'
xml = {'UTF-16 entity bomb': ent.encode('utf-16-le'), 'UTF-8 entity bomb': ent.encode(), '2M empty elements (8MB)': b'<update-cmd>' + b'<a/>' * 1_990_000 + b'</update-cmd>',
       '100k deep nesting': b'<a>' * 100000 + b'</a>' * 100000, 'external entity': b'<!DOCTYPE r [<!ENTITY x SYSTEM "file:///etc/passwd">]><update-cmd><user-id>&x;</user-id></update-cmd>',
       'utf-16 declared': '<?xml version="1.0" encoding="utf-16"?><update-cmd/>'.encode('utf-16'), 'over 8MB': b'<update-cmd>' + b'A' * 9_000_000 + b'</update-cmd>',
       'unterminated': b'<update-cmd><data-1>' + b'A' * 4_000_000, 'NUL inside': b'<update-cmd><user-id>a\x00b</user-id></update-cmd>'}
xbad = []
for label, body in xml.items():
    t = time.time()
    try:
        r = c.post(P + 'updatecmd', params=IDN, headers={**AN, 'Content-Type': 'application/xml'}, content=body); dt = time.time() - t
        print(f'   xml {label}: {r.status_code} in {dt:.2f}s')
        if r.status_code >= 500 or dt > 5 or 'root:x:' in r.text: xbad.append((label, r.status_code, round(dt, 2)))
    except Exception as e:
        xbad.append((label, repr(e)[:60]))
check('hostile XML bodies are refused quickly', not xbad, xbad)
# 10 big bodies in parallel: the listener must stay responsive and inside its memory cap
import threading
def blast(): 
    try: httpx.post(P + 'updatecmd', params=IDN, headers={**AN, 'Content-Type': 'application/xml'}, content=xml['2M empty elements (8MB)'], timeout=60)
    except Exception: pass
ts = [threading.Thread(target=blast) for _ in range(10)]; [t.start() for t in ts]
time.sleep(1.5); t0 = time.time(); r = c.get(P + 'poll', params=IDS, headers=AS); lag = time.time() - t0
[t.join() for t in ts]
check('another terminal still gets answered promptly during a flood of huge bodies', r.status_code == 200 and lag < 3, (r.status_code, round(lag, 2)))
# --- outsider lockout cannot hit the real terminal
x = httpx.Client(timeout=30); codes = []
for i in range(40):
    codes.append(x.get(P + 'login', params=IDN, headers=auth('bb-term-north', 'wrong-token-%d' % i)).status_code)
check('an outsider guessing a terminal password gets locked out themselves', 429 in codes and 200 not in codes, codes[-8:])
summary()
