"""Face library and COSEC Device API access.

Face photos (JPEG) captured from terminals are stored encrypted (Fernet, key derived from
ADMIN_TOKEN) in face_library. Terminals reachable by Omnis on their own network address get a
"Device API" record (address + admin login, password sealed); everything else goes over PUSH.

Proven on hardware 2026-12-10 (see AGENTS.md): Device API credential type=6 set (JPEG) makes the
terminal build its own template; PUSH cmd 3 cred-type 4 + format=1 returns base64 face images.
Biometric bytes are never logged or returned by the API.
"""
import base64
import hashlib
import ipaddress
import json
import logging
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.request

from .errors import Conflict, NotFound

log = logging.getLogger('uvicorn.error')
MAX_PHOTO = 200 * 1024          # Device API limit for type=6 (jpg only)
MAX_FACES = 9


def is_jpeg(data):
    return isinstance(data, (bytes, bytearray)) and len(data) > 200 and data[:3] == b'\xff\xd8\xff'


def decode_photo(value):
    """Face image from a PUSH data-N value (base64 per the guide; tolerate url-safe, missing padding, hex)."""
    if isinstance(value, (bytes, bytearray)):
        return bytes(value) if is_jpeg(value) else None
    text = re.sub(r'\s', '', str(value))
    candidates = []
    if re.fullmatch(r'[0-9A-Fa-f]+', text) and len(text) % 2 == 0:
        candidates.append(lambda: bytes.fromhex(text))
    padded = text + '=' * (-len(text) % 4)
    candidates += [lambda: base64.b64decode(padded), lambda: base64.urlsafe_b64decode(padded)]
    for decode in candidates:
        try:
            data = decode()
        except (ValueError, TypeError):
            continue
        if is_jpeg(data):
            return data
    return None


def describe(value):
    """Non-biometric shape of a value for diagnostics: length, alphabet, decoded file signature."""
    text = re.sub(r'\s', '', str(value))
    alphabet = 'hex' if re.fullmatch(r'[0-9A-Fa-f]*', text) else 'base64' if re.fullmatch(r'[A-Za-z0-9+/=]*', text) else \
        'base64url' if re.fullmatch(r'[A-Za-z0-9_=-]*', text) else 'other'
    try:
        head = base64.b64decode(text[:8] + '=' * (-len(text[:8]) % 4))[:3].hex()
    except (ValueError, TypeError):
        head = '?'
    return f'len={len(text)} alphabet={alphabet} b64head={head}'


class FaceVault:
    def __init__(self, server_secret):
        from cryptography.fernet import Fernet
        key = hashlib.sha256(b'omnis-faces-v1:' + server_secret.encode()).digest()
        self.fernet = Fernet(base64.urlsafe_b64encode(key))

    def seal(self, data):
        return self.fernet.encrypt(bytes(data)).decode()

    def open(self, token):
        return self.fernet.decrypt(token.encode())


def check_address(address):
    """A terminal's own office address: IPv4 inside OMNIS_LAN_NETWORKS (the terminal networks).

    Any private address used to be accepted, which let a Terminal Manager aim face photos at the
    Docker bridge, the server itself or any other internal host (security review 2026-12-11).
    """
    from .netpolicy import in_networks, parse_lan_networks
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        raise ValueError('Device API address must be an IP address such as 192.168.4.177') from None
    if ip.version != 4 or not in_networks(str(ip), parse_lan_networks(os.environ.get('OMNIS_LAN_NETWORKS'))):
        raise ValueError('Device API address must be a terminal address on the office network')
    return str(ip)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # a terminal never redirects; refuse to be sent elsewhere
        return None


MAX_RESPONSE = 512 * 1024       # a face photo is <= 200 KB; never read an unbounded reply


class DeviceAPI:
    """Minimal COSEC Device API client (HTTP Digest, no proxy)."""

    def __init__(self, address, username, password, timeout=30):
        self.base = f'http://{check_address(address)}'
        manager = urllib.request.HTTPPasswordMgrWithDefaultRealm()
        manager.add_password(None, self.base, username, password)
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect(),
                                                  urllib.request.HTTPDigestAuthHandler(manager))
        self.timeout = timeout
        self.primed = False

    def _call(self, path, data=None):
        request = urllib.request.Request(self.base + path, data=data, method='POST' if data is not None else 'GET')
        if data is not None:
            request.add_header('Content-Type', 'application/octet-stream')
        if data is not None and not self.primed:
            # Complete one authenticated GET first, so a face photo is only ever sent to a host that
            # has proved it knows the terminal's login (Digest), never in an unauthenticated first try.
            self._call('/device.cgi/date-time?action=get')
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                body = response.read(MAX_RESPONSE + 1)
                if len(body) > MAX_RESPONSE:
                    raise ValueError('The terminal sent an unexpectedly large reply')
                self.primed = True
                return response.headers, body
        except urllib.error.HTTPError as error:
            if error.code == 401:
                raise PermissionError('The terminal refused the Device API login') from None
            if 300 <= error.code < 400:
                raise ValueError('The terminal address answered with a redirect; it is not a terminal') from None
            return error.headers, error.read(MAX_RESPONSE)

    @staticmethod
    def _user(user_id):
        if not re.fullmatch(r'[A-Za-z0-9_.-]{1,15}', user_id or ''):
            raise ValueError('Invalid terminal user ID')
        return user_id

    @staticmethod
    def response_code(body):
        match = re.search(rb'Response-Code=(\d+)', body[:200])
        return int(match.group(1)) if match else None

    def photos(self, user_id):
        user, found = self._user(user_id), []
        for index in range(1, MAX_FACES + 1):
            headers, body = self._call(f'/device.cgi/credential?action=get&user-id={user}&type=6&face-index={index}')
            if headers.get('Content-Disposition') and is_jpeg(body):
                found.append(body)
        return found

    def template_count(self, user_id):
        user, count = self._user(user_id), 0
        for index in range(1, MAX_FACES + 1):
            headers, body = self._call(f'/device.cgi/credential?action=get&user-id={user}&type=5&face-index={index}')
            if headers.get('Content-Disposition'):
                count += 1
        return count

    def delete_faces(self, user_id):
        """Remove ALL of the user's faces (templates + photos). Completes asynchronously on the terminal."""
        headers, body = self._call(f'/device.cgi/credential?action=delete&user-id={self._user(user_id)}&type=5')
        return self.response_code(body)

    def add_photo(self, user_id, jpeg):
        if not is_jpeg(jpeg) or len(jpeg) > MAX_PHOTO:
            raise ValueError('Only JPEG face photos up to 200 KB can be written')
        headers, body = self._call(f'/device.cgi/credential?action=set&user-id={self._user(user_id)}&type=6', jpeg)
        return self.response_code(body)


class FaceLibrary:
    """Store mixin: encrypted face library, Device API records, direct (Device API) copy steps."""

    @property
    def face_vault(self):
        vault = getattr(self, '_face_vault', None)
        if vault is None:
            vault = self._face_vault = FaceVault(os.environ['ADMIN_TOKEN'])
        return vault

    # ---------------------------------------------------------------- Device API records
    def device_api_get(self, device_id):
        with self.connect() as db:
            if not db.execute('SELECT 1 FROM matrix_devices WHERE device_id=?', (device_id,)).fetchone():
                raise NotFound('Matrix terminal not found')
            row = db.execute('SELECT address,username,updated_at FROM matrix_device_api WHERE device_id=?', (device_id,)).fetchone()
        return {'configured': bool(row), **(dict(row) if row else {})}

    def device_api_set(self, device_id, payload):
        from .store import now
        if set(payload) - {'address', 'username', 'password'}:
            raise ValueError('Unexpected field')
        address = check_address(str(payload.get('address', '')).strip())
        username = str(payload.get('username') or 'admin').strip()
        password = payload.get('password')
        if not re.fullmatch(r'[A-Za-z0-9_.@-]{1,32}', username):
            raise ValueError('Invalid Device API user name')
        if not isinstance(password, str) or not 1 <= len(password) <= 64:
            raise ValueError('Enter the terminal web admin password')
        with self.connect() as db:
            if not db.execute('SELECT 1 FROM matrix_devices WHERE device_id=?', (device_id,)).fetchone():
                raise NotFound('Matrix terminal not found')
            db.execute('DELETE FROM matrix_device_api WHERE device_id=?', (device_id,))
            db.execute('INSERT INTO matrix_device_api(device_id,address,username,sealed_password,updated_at) VALUES(?,?,?,?,?)',
                       (device_id, address, username, self.face_vault.seal(password.encode()), now()))
            self._audit(db, 'device_api.set', device_id, f'address={address} user={username}')
        return {'configured': True, 'address': address, 'username': username}

    def device_api_delete(self, device_id):
        with self.connect() as db:
            db.execute('DELETE FROM matrix_device_api WHERE device_id=?', (device_id,))
            self._audit(db, 'device_api.removed', device_id, '')
        return {'configured': False}

    def _device_api(self, db, device_id):
        row = db.execute('SELECT * FROM matrix_device_api WHERE device_id=?', (device_id,)).fetchone()
        if not row:
            return None
        return DeviceAPI(row['address'], row['username'], self.face_vault.open(row['sealed_password']).decode())

    # ---------------------------------------------------------------- library
    def _library_add(self, db, employee_id, source_device, photos, moment):
        """Store photos (deduplicated by SHA-256); return their library ids in the given order."""
        ids = []
        for photo in photos:
            digest = hashlib.sha256(photo).hexdigest()
            row = db.execute('SELECT id FROM face_library WHERE employee_id=? AND sha256=?', (employee_id, digest)).fetchone()
            if row:
                ids.append(row['id'])
                continue
            photo_id = secrets.token_hex(16)
            db.execute('INSERT INTO face_library(id,employee_id,source_device,sha256,size,sealed,captured_at) VALUES(?,?,?,?,?,?,?)',
                       (photo_id, employee_id, source_device, digest, len(photo), self.face_vault.seal(photo), moment))
            ids.append(photo_id)
        return ids

    def _library_pick(self, db, employee_id, target_device):
        """Newest stored photo not captured on the target itself (falls back to the newest)."""
        row = db.execute('SELECT id FROM face_library WHERE employee_id=? AND source_device<>? ORDER BY captured_at DESC,id LIMIT 1',
                         (employee_id, target_device)).fetchone() or \
            db.execute('SELECT id FROM face_library WHERE employee_id=? ORDER BY captured_at DESC,id LIMIT 1', (employee_id,)).fetchone()
        return row['id'] if row else None

    def _library_photo(self, db, photo_id):
        row = db.execute('SELECT sealed FROM face_library WHERE id=?', (photo_id or '',)).fetchone()
        return self.face_vault.open(row['sealed']) if row else None

    def face_library(self, employee_id):
        with self.connect() as db:
            rows = db.execute('SELECT l.id,l.source_device,d.name AS source_name,l.size,l.captured_at FROM face_library l '
                              'LEFT JOIN devices d ON d.id=l.source_device WHERE l.employee_id=? ORDER BY l.captured_at DESC',
                              (employee_id,)).fetchall()
        return [dict(row) for row in rows]

    def face_library_delete_photo(self, employee_id, photo_id):
        with self.connect() as db:
            row = db.execute('SELECT id FROM face_library WHERE id=? AND employee_id=?', (photo_id, employee_id)).fetchone()
            if not row:
                raise NotFound('Stored face photo not found')
            db.execute('DELETE FROM face_library WHERE id=?', (photo_id,))
            self._audit(db, 'face_library.deleted', None, f'{employee_id}: photo {photo_id[:8]}')
        return {'deleted': 1}

    def face_library_delete(self, employee_id):
        with self.connect() as db:
            count = db.execute('SELECT COUNT(*) AS n FROM face_library WHERE employee_id=?', (employee_id,)).fetchone()['n']
            db.execute('DELETE FROM face_library WHERE employee_id=?', (employee_id,))
            self._audit(db, 'face_library.deleted', None, f'{employee_id}: {count} photo(s)')
        return {'deleted': count}

    # ---------------------------------------------------------------- copy routing
    def _face_copy_dispatch_write(self, db, copy, moment):
        """Photos for the copy are in the library: queue the target write (PUSH) or hand to the direct worker."""
        if copy['write_route'] == 'direct':
            db.execute("UPDATE face_copies SET state='writing',updated_at=? WHERE id=?", (moment, copy['id']))
            return
        target = db.execute('SELECT md.commands_enabled,ed.terminal_user_id,ed.sync_state FROM matrix_devices md '
                            'JOIN employee_devices ed ON ed.device_id=md.device_id AND ed.employee_id=? WHERE md.device_id=?',
                            (copy['employee_id'], copy['target_device'])).fetchone()
        if (not target or not target['commands_enabled'] or target['sync_state'] != 'succeeded'
                or self._pending_device_operation(db, copy['target_device'])[0]):
            self._face_copy_finish_row(db, copy['id'], 'failed', 'Target terminal is busy, paused or no longer has this user', moment)
            return
        version = db.execute('SELECT device_version AS v FROM employees WHERE id=?', (copy['employee_id'],)).fetchone()['v']
        write = {'cmd-id': 4, 'user-id': target['terminal_user_id'], 'cred-type': 4, 'format': 1, 'library': copy['id']}
        write_id = secrets.token_hex(16)
        db.execute('INSERT INTO device_operations(id,device_id,employee_id,kind,state,parameters,employee_version,created_at,updated_at) '
                   'VALUES(?,?,?,?,?,?,?,?,?)', (write_id, copy['target_device'], copy['employee_id'], 'face_write', 'queued',
                                                 json.dumps(write), version, moment, moment))
        db.execute("UPDATE face_copies SET state='writing',write_operation=?,updated_at=? WHERE id=?", (write_id, moment, copy['id']))

    def _face_copy_finish_row(self, db, copy_id, state, result, moment):
        row = db.execute('SELECT target_device FROM face_copies WHERE id=?', (copy_id,)).fetchone()
        db.execute('UPDATE face_copies SET state=?,result=?,updated_at=? WHERE id=?', (state, result, moment, copy_id))
        self._audit(db, 'face_copy.' + state, row['target_device'] if row else None, f'{copy_id}: {result}')

    def push_face_payload(self, db, params):
        """Fill a queued PUSH face_write with the copy's one photo (decrypted only at dispatch)."""
        copy = db.execute('SELECT photo_id FROM face_copies WHERE id=?', (params.get('library'),)).fetchone()
        photo = self._library_photo(db, copy['photo_id']) if copy else None
        if not photo:
            return None
        out = {k: v for k, v in params.items() if k != 'library'}
        out['face-no'] = 1
        out['data-1'] = base64.b64encode(photo).decode()
        return out

    def run_direct_face_steps(self):
        """One pass of the Device API worker (called from a background thread in the portal process)."""
        from .store import now
        with self.connect() as db:
            rows = [dict(r) for r in db.execute(
                "SELECT c.*,s.terminal_user_id AS source_user,t.terminal_user_id AS target_user FROM face_copies c "
                "LEFT JOIN employee_devices s ON s.employee_id=c.employee_id AND s.device_id=c.source_device "
                "LEFT JOIN employee_devices t ON t.employee_id=c.employee_id AND t.device_id=c.target_device "
                "WHERE (c.state='reading' AND c.read_route='direct') OR (c.state='writing' AND c.write_route='direct') "
                "ORDER BY c.created_at LIMIT 5").fetchall()]
        for copy in rows:
            try:
                if copy['state'] == 'reading':
                    self._direct_read(copy)
                else:
                    self._direct_write(copy)
            except Exception as error:  # report a clean reason; never include biometric data
                reason = str(error) if isinstance(error, (ValueError, PermissionError, Conflict)) else \
                    'The terminal could not be reached over the office network' if isinstance(error, (urllib.error.URLError, OSError)) \
                    else 'Unexpected error while talking to the terminal'
                log.warning('Face copy %s direct step failed: %s', copy['id'], type(error).__name__)
                with self.connect() as db:
                    self._face_copy_finish_row(db, copy['id'], 'failed', reason, now())

    def _direct_read(self, copy):
        from .store import now
        with self.connect() as db:
            api = self._device_api(db, copy['source_device'])
        if not api:
            raise ValueError('The source terminal has no Device API access set up')
        photos = api.photos(copy['source_user'])
        with self.connect() as db:
            current = db.execute('SELECT * FROM face_copies WHERE id=?', (copy['id'],)).fetchone()
            if not current or current['state'] != 'reading':
                return
            moment = now()
            if not photos:
                self._face_copy_finish_row(db, copy['id'], 'failed', 'The source terminal has no face photo for this person', moment)
                return
            ids = self._library_add(db, copy['employee_id'], copy['source_device'], photos, moment)
            db.execute('UPDATE face_copies SET photo_id=? WHERE id=?', (ids[0], copy['id']))
            self._audit(db, 'face_copy.read', copy['source_device'], f"{copy['id']}: {len(photos)} photo(s) stored")
            self._face_copy_dispatch_write(db, {**dict(current), 'photo_id': ids[0]}, moment)

    def _direct_write(self, copy):
        from .store import now
        with self.connect() as db:
            api = self._device_api(db, copy['target_device'])
            photo = self._library_photo(db, copy['photo_id'])
        if not api:
            raise ValueError('The target terminal has no Device API access set up')
        if not photo:
            raise ValueError('No stored face photo for this person')
        before = api.template_count(copy['target_user'])
        codes = [api.add_photo(copy['target_user'], photo)]
        time.sleep(3)
        after = api.template_count(copy['target_user'])
        moment = now()
        with self.connect() as db:
            if codes != [0] or after <= before:
                self._face_copy_finish_row(db, copy['id'], 'failed',
                                           f'The target terminal did not accept the photo (response {codes[0]})', moment)
                return
            version = db.execute('SELECT device_version AS v FROM employees WHERE id=?', (copy['employee_id'],)).fetchone()['v']
            # Record row so the profile shows the face as registered on the target (no PUSH command involved).
            db.execute('INSERT INTO device_operations(id,device_id,employee_id,kind,state,parameters,employee_version,result,created_at,updated_at) '
                       'VALUES(?,?,?,?,?,?,?,?,?,?)', (secrets.token_hex(16), copy['target_device'], copy['employee_id'], 'face_write',
                                                      'succeeded', json.dumps({'route': 'device_api', 'copy': copy['id']}), version,
                                                      json.dumps({'device_status': 1, 'credential_count': after}), moment, moment))
            self._face_copy_finish_row(db, copy['id'], 'succeeded', 'Face copied (terminal built its template from the photo)', moment)


def start_direct_worker(store, interval=3.0):
    stop = threading.Event()

    def loop():
        while not stop.wait(interval):
            try:
                store.run_direct_face_steps()
            except Exception as error:
                log.warning('Face Device API worker pass failed: %s', type(error).__name__)

    thread = threading.Thread(target=loop, name='face-device-api', daemon=True)
    thread.start()
    return stop
