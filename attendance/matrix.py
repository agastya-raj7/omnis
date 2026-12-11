"""Matrix PUSH protocol, isolated from the simulator and administrator API.

Wire contract: Matrix Devices PUSH guide v1 (2019), v2 (2025).
Pilot limits: no destructive commands, no automatic sequence epoch guessing,
downloaded face photos go only to the encrypted face library (faces.py); no automatic reissue after dispatch.
"""
import base64
import binascii
from datetime import datetime, timezone
import hashlib
import json
import re
import secrets
import threading
import time
import xml.etree.ElementTree as ET
from urllib.parse import parse_qsl
from zoneinfo import ZoneInfo
from .errors import Conflict
from .faces import decode_photo, describe

IDENTITY = {'device-type', 'serial-no'}
EVENT_KEYS = IDENTITY | {'seq-no', 'evt_id', 'date-dd', 'date-mm', 'date-yyyy', 'time-hh', 'time-mm', 'time-ss'} | {f'field-{i}' for i in range(1, 6)}
ACK_KEYS = IDENTITY | {'status', 'cmd-id', 'config-id', 'user-id', 'face-no', 'finger-no', 'palm-no', 'card-1', 'card-2',
                       'cred-type', 'format'}
FACE_OPERATIONS = ('face_read', 'face_write')
MAX_XML_ELEMENTS, MAX_XML_DEPTH = 100, 4


def parse_device_xml(raw):
    """Parse a terminal's updatecmd XML defensively; return the root element.

    Only plain UTF-8 without any DTD/entity/processing markup is accepted. The byte test for "<!"
    alone was bypassable with UTF-16 (expat auto-detects it), which allowed entity expansion.
    Element count and depth are enforced WHILE parsing, so an oversized tree is never built.
    """
    try:
        text = raw.decode('utf-8', 'strict')
    except UnicodeDecodeError:
        raise ValueError('Unexpected device body') from None
    text = text.lstrip('\ufeff \t\r\n')
    declaration = re.match(r'<\?xml[^>]{0,100}\?>', text)
    if declaration:
        encoding = re.search(r'encoding\s*=\s*["\']([^"\']*)["\']', declaration.group(0))
        if encoding and encoding.group(1).lower() not in ('utf-8', 'utf8'):
            raise ValueError('Unexpected device body')
        text = text[declaration.end():]
    if '\x00' in text or '<!' in text or '<?' in text:
        raise ValueError('Unexpected device body')
    parser, count, depth, root = ET.XMLPullParser(events=('start', 'end')), 0, 0, None
    data = text.encode('utf-8')
    try:
        for offset in range(0, len(data), 65536):
            parser.feed(data[offset:offset + 65536])
            for event, element in parser.read_events():
                if event == 'start':
                    count, depth = count + 1, depth + 1
                    root = element if root is None else root
                    if count > MAX_XML_ELEMENTS or depth > MAX_XML_DEPTH:
                        raise ValueError('Invalid device XML')
                else:
                    depth -= 1
        parser.close()
    except ET.ParseError:
        raise ValueError('Malformed device XML') from None
    if root is None or depth != 0 or root.tag not in ('update-cmd', 'api'):
        raise ValueError('Invalid device XML')
    return root


COMMAND_IDS = {'face_read': 3, 'face_write': 4, 'face_delete': 2}

# Face copy relay: template data read from one terminal waits here, in this process's memory
# only, until the target terminal fetches it. It is never written to the database, disk or logs.
RELAY_SECONDS = 900
_relay, _relay_lock = {}, threading.Lock()


def relay_put(copy_id, data):
    with _relay_lock:
        moment = time.monotonic()
        for key in [k for k, v in _relay.items() if v[0] <= moment]:
            del _relay[key]
        _relay[copy_id] = (moment + RELAY_SECONDS, dict(data))


def relay_get(copy_id):
    with _relay_lock:
        entry = _relay.get(copy_id)
        if entry and entry[0] <= time.monotonic():
            del _relay[copy_id]
            entry = None
        return dict(entry[1]) if entry else None


def relay_drop(copy_id):
    with _relay_lock:
        _relay.pop(copy_id, None)


def split_biometric(fields):
    """Move template-like values (data* tags, or any value over 1 KiB) out of loggable fields."""
    secret = {}
    for key in list(fields):
        if key.startswith('data') or key == 'compressed-palm-1' or len(fields[key]) > 1024:
            secret[key] = fields.pop(key)
    return secret


def integer(data, name, low=0, high=99999999):
    value = data.get(name, '')
    if not isinstance(value, str) or not re.fullmatch(r'[0-9]{1,10}', value) or not low <= int(value) <= high:
        raise ValueError(f'Invalid {name}')
    return int(value)


def xml(fields):
    from fastapi.responses import Response
    root = ET.Element('api')
    for key, value in fields.items():
        ET.SubElement(root, key).text = str(value)
    return Response(ET.tostring(root, encoding='utf-8', xml_declaration=True), media_type='application/xml')


class MatrixStorage:
    def matrix_authenticate(self, source, username, password, secure=False, networks=None,
                            serial=None, kind=None):
        """Return (device_row, None) or (None, reason). Reasons never reach the terminal.

        LAN mode: source must be inside the trusted LAN networks (any address, so a
        DHCP change does not lock the terminal out). Internet mode: HTTPS, any source.
        Both: device ID + token, and when supplied, serial-no and device-type must match.
        """
        from .netpolicy import in_networks, parse_lan_networks
        networks = parse_lan_networks() if networks is None else networks
        with self.connect() as db:
            row = db.execute('SELECT m.*,d.token_hash FROM matrix_devices m JOIN devices d ON d.id=m.device_id '
                             'WHERE device_id=?', (username,)).fetchone()
        digest = hashlib.sha256(password.encode()).hexdigest()
        if not secrets.compare_digest(row['token_hash'] if row else '0' * 64, digest) or not row:
            return None, 'bad_credentials'
        if row['connection_mode'] == 'lan' and not in_networks(source, networks):
            return None, 'wrong_network'
        if row['connection_mode'] == 'internet' and not secure:
            return None, 'not_https'
        if row['connection_mode'] not in ('lan', 'internet'):
            return None, 'wrong_network'
        if serial is not None and (serial.upper() != row['serial_no'] or row['device_type'] != kind):
            return None, 'identity_mismatch'
        return dict(row), None

    def matrix_peer_auth(self, source, username, password, secure=False, networks=None):
        return self.matrix_authenticate(source, username, password, secure, networks)[0]

    def matrix_auth(self, serial, kind, source, username, password, secure=False, networks=None):
        return self.matrix_authenticate(source, username, password, secure, networks, serial, kind)[0]

    def matrix_is_device(self, device_id):
        with self.connect() as db:
            return bool(db.execute('SELECT 1 FROM matrix_devices WHERE device_id=?', (device_id,)).fetchone())

    def matrix_auth_rejected(self, device_id, source, reason, attempts):
        """Throttled by the caller: at most one row per device (or unknown) per audit interval."""
        with self.connect() as db:
            self._audit(db, 'matrix.auth_rejected', device_id,
                        f'source={source} reason={reason} attempts={int(attempts)}')

    def _face_copy_finish(self, db, operation_id, state, result, moment):
        row = db.execute('SELECT id,target_device FROM face_copies WHERE read_operation=? OR write_operation=?',
                         (operation_id, operation_id)).fetchone()
        if row:
            relay_drop(row['id'])
            db.execute('UPDATE face_copies SET state=?,result=?,updated_at=? WHERE id=?', (state, result, moment, row['id']))
            self._audit(db, 'face_copy.' + state, row['target_device'], f"{row['id']}: {result}")

    def _face_read_done(self, db, operation, params, fields, secret, success, moment):
        copy = db.execute('SELECT * FROM face_copies WHERE read_operation=?', (operation['id'],)).fetchone()
        if not copy:
            return
        photos = []
        for key in sorted(secret, key=lambda k: (not k.startswith('data'), int(re.sub(r'\D', '', k) or 0), k)):
            photo = decode_photo(secret[key])
            if photo:
                photos.append(photo)
        if success and not photos:
            import logging
            logging.getLogger('uvicorn.error').warning('Face read %s: no JPEG found; parts=%s', operation['id'][:8],
                '; '.join(f'{k}: {describe(v)}' for k, v in secret.items()) or 'none')
        if not success or not photos:
            why = ('the source terminal refused the request' if not success else 'the source terminal sent no face data')
            self._face_copy_finish(db, operation['id'], 'failed', f"Read failed: {why} (cred-type {params['cred-type']})", moment)
            return
        ids = self._library_add(db, copy['employee_id'], copy['source_device'], photos, moment)
        db.execute('UPDATE face_copies SET photo_id=? WHERE id=?', (ids[0], copy['id']))
        self._audit(db, 'face_copy.read', copy['source_device'], f"{copy['id']}: {len(photos)} photo(s) stored")
        self._face_copy_dispatch_write(db, {**dict(copy), 'photo_id': ids[0]}, moment)

    def matrix_exchange(self, device_id, action, fields, raw='', peer_ip=None, secret=None):
        from .store import now
        with self.connect() as db:
            terminal = self._lock(db, device_id)
            device = db.execute('SELECT * FROM matrix_devices WHERE device_id=?', (device_id,)).fetchone()
            moment = now()
            db.execute('UPDATE devices SET last_seen=? WHERE id=?', (moment, device_id))
            operation, setting_operation = self._pending_device_operation(db, device_id)
            operation_table = 'device_settings_jobs' if setting_operation else 'device_operations'
            if peer_ip is not None and peer_ip != device['address']:
                # Authenticated request from a new address (DHCP/NAT change): follow it and keep an audit trail.
                db.execute('UPDATE matrix_devices SET address=?,previous_address=?,address_changed_at=?,last_peer_ip=? '
                           'WHERE device_id=?', (peer_ip, device['address'], moment, peer_ip, device_id))
                self._audit(db, 'matrix.address_changed', device_id,
                            f"{device['address']} -> {peer_ip} (mode={device['connection_mode']})")
            elif peer_ip is not None and peer_ip != device['last_peer_ip']:
                db.execute('UPDATE matrix_devices SET last_peer_ip=? WHERE device_id=?', (peer_ip, device_id))
            available = bool(operation and operation['state'] == 'queued' and device['commands_enabled'])
            is_config = bool(operation and operation['kind'] in ('user_sync', 'offline_setup'))
            flags = {'cmd-avlbl': int(available and not is_config), 'cnfg-avlbl': int(available and is_config), 'status': 1}
            if action in ('login', 'poll'):
                if action == 'login' and operation and operation['state'] == 'sent':
                    # A device reconnect during an operation does not prove it executed or failed.
                    db.execute(f"UPDATE {operation_table} SET state='uncertain',updated_at=? WHERE id=?", (moment, operation['id']))
                    self._audit(db, 'operation.uncertain', device_id, operation['id'])
                    if operation['kind'] in FACE_OPERATIONS:
                        self._face_copy_finish(db, operation['id'], 'failed', 'Terminal restarted during the copy; check it, then copy again', moment)
                return flags
            if action in ('getcmd', 'getconfig'):
                if not available or (action == 'getconfig') != is_config:
                    return {'status': 0}
                current = None if setting_operation else db.execute('SELECT device_version AS version FROM employees WHERE id=?', (operation['employee_id'],)).fetchone()
                if not setting_operation and current['version'] != operation['employee_version']:
                    db.execute("UPDATE device_operations SET state='failed',result=?,updated_at=? WHERE id=?",
                               ('Employee changed before dispatch; queue a fresh operation.', moment, operation['id']))
                    if is_config:
                        db.execute("UPDATE employee_devices SET sync_state='stale' WHERE device_id=? AND employee_id=?",
                                   (device_id, operation['employee_id']))
                    self._audit(db, 'operation.stale_before_dispatch', device_id, operation['id'])
                    return {'status': 0}
                params = json.loads(operation['parameters'])
                if operation['kind'] == 'face_write' and 'library' in params:
                    filled = self.push_face_payload(db, params)
                    if not filled:
                        db.execute("UPDATE device_operations SET state='failed',result=?,updated_at=? WHERE id=?",
                                   ('No stored face photo for this person.', moment, operation['id']))
                        self._face_copy_finish(db, operation['id'], 'failed', 'No stored face photo for this person', moment)
                        return {'status': 0}
                    params = filled
                elif operation['kind'] == 'face_write':
                    copy = db.execute('SELECT id FROM face_copies WHERE write_operation=?', (operation['id'],)).fetchone()
                    if copy:
                        data = relay_get(copy['id'])
                    else:
                        # Stored-face write (no live copy): the face data travels in the queued parameters
                        # and is stripped from the database as soon as it is handed to the terminal.
                        data = {k: v for k, v in params.items() if k.startswith('data')}
                        if data:
                            db.execute('UPDATE device_operations SET parameters=? WHERE id=?',
                                       (json.dumps({k: v for k, v in params.items() if not k.startswith('data')}), operation['id']))
                    if not data:
                        db.execute("UPDATE device_operations SET state='failed',result=?,updated_at=? WHERE id=?",
                                   ('Face data expired or the device service restarted; copy again.', moment, operation['id']))
                        self._face_copy_finish(db, operation['id'], 'failed', 'Face data expired before the target fetched it; copy again', moment)
                        return {'status': 0}
                    params.update(data)
                db.execute(f"UPDATE {operation_table} SET state='sent',updated_at=? WHERE id=?", (moment, operation['id']))
                self._audit(db, 'operation.sent', device_id, operation['id'])
                return params
            if action in ('updatecmd', 'updateconfig'):
                key = 'config-id' if action == 'updateconfig' else 'cmd-id'
                received_id = integer(fields, key, 1, 22)
                if received_id not in ((4, 10) if action == 'updateconfig' else (1, 2, 3, 4)):
                    raise ValueError('Unsupported acknowledgement')
                expected_id = ((4 if setting_operation else 10) if action == 'updateconfig'
                               else COMMAND_IDS.get(operation['kind'], 1) if operation else 1)
                if not operation or operation['state'] not in ('sent', 'uncertain') or (action == 'updateconfig') != is_config or received_id != expected_id:
                    # Lost ACK responses may be retried. Never apply an ACK to a queued operation.
                    prior_table = 'device_settings_jobs' if action == 'updateconfig' and received_id == 4 else 'device_operations'
                    prior = db.execute(f"SELECT * FROM {prior_table} WHERE device_id=? AND state IN ('succeeded','failed') ORDER BY created_at DESC,id DESC LIMIT 1",
                                       (device_id,)).fetchone()
                    if prior and prior['state'] in ('succeeded', 'failed') and (prior['kind'] in ('user_sync', 'offline_setup')) == (action == 'updateconfig'):
                        previous_status = 1 if prior['state'] == 'succeeded' else 0
                        if integer(fields, 'status', 0, 1) == previous_status:
                            return {'status': 1, 'cmd-avlbl': 0, 'cnfg-avlbl': 0}
                    raise Conflict('No matching dispatched operation')
                params = json.loads(operation['parameters'])
                if 'user-id' in fields and fields['user-id'] != params.get('user-id'):
                    raise Conflict('Acknowledgement user does not match the operation')
                success = integer(fields, 'status', 0, 1)
                state = 'succeeded' if success else 'failed'
                # Only non-biometric result metadata is retained. Image/template values are discarded.
                result = {'device_status': success}
                count_key = {'enroll_face': 'face-no', 'enroll_finger': 'finger-no', 'face_read': 'face-no',
                             'face_write': 'face-no'}.get(operation['kind'])
                if count_key and count_key in fields:
                    result['credential_count'] = integer(fields, count_key, 0, 30)
                db.execute(f'UPDATE {operation_table} SET state=?,result=?,updated_at=? WHERE id=?',
                           (state, json.dumps(result), moment, operation['id']))
                if is_config and not setting_operation:
                    current = db.execute('SELECT device_version AS version FROM employees WHERE id=?', (operation['employee_id'],)).fetchone()
                    sync_state = state if current['version'] == operation['employee_version'] else 'stale'
                    db.execute('UPDATE employee_devices SET sync_state=? WHERE device_id=? AND employee_id=?',
                               (sync_state, device_id, operation['employee_id']))
                self._audit(db, 'operation.' + state, device_id, operation['id'])
                if operation['kind'] == 'face_read':
                    self._face_read_done(db, operation, params, fields, secret or {}, success, moment)
                elif operation['kind'] == 'face_write':
                    self._face_copy_finish(db, operation['id'], state,
                                           'Face copied' if success else 'The target terminal refused the face data', moment)
                return {'status': 1, 'cmd-avlbl': 0, 'cnfg-avlbl': 0}
            if action == 'setevent':
                self._matrix_event(db, terminal, device, fields, raw, moment)
                return {'status': 1}
            raise ValueError('Unsupported Matrix API')

    def _matrix_event(self, db, terminal, device, fields, raw, moment):
        sequence = integer(fields, 'seq-no', 1, 500000)
        code = integer(fields, 'evt_id', 1, 9999)
        zone = ZoneInfo(device['timezone'])
        parts = [integer(fields, key, low, high) for key, low, high in
                 [('date-yyyy', 2000, 2037), ('date-mm', 1, 12), ('date-dd', 1, 31),
                  ('time-hh', 0, 23), ('time-mm', 0, 59), ('time-ss', 0, 59)]]
        local = datetime(*parts, tzinfo=zone)
        if local.utcoffset() != local.replace(fold=1).utcoffset():
            raise ValueError('Ambiguous terminal timestamp; review timezone/clock')
        from .store import timestamp
        occurred = timestamp(local.isoformat())
        key = device['generation'] + ':' + str(sequence)
        details = json.dumps({name: fields.get(name, '') for name in sorted(EVENT_KEYS - IDENTITY)}, sort_keys=True)
        old = db.execute('SELECT fields FROM matrix_events WHERE device_id=? AND event_id=?', (device['device_id'], key)).fetchone()
        if old and old['fields'] != details:
            raise Conflict('Matrix sequence reused with different contents; recovery review required')
        if not old and device['last_sequence'] is not None and sequence <= device['last_sequence']:
            raise Conflict('Unseen out-of-order or rollover event; recovery review required')
        delivery = db.execute('INSERT INTO deliveries(device_id,received_at,raw_body,accepted,duplicates) VALUES(?,?,?,?,?) RETURNING id',
                             (device['device_id'], moment, raw, 0, int(bool(old)))).fetchone()[0]
        if old:
            return
        db.execute('INSERT INTO matrix_events VALUES(?,?,?,?,?,?,?)',
                   (device['device_id'], key, sequence, code, occurred, details, delivery))
        if code == 101:
            reference = integer(fields, 'field-1', 0, 99999999)
            if reference:  # REX reference zero is not an employee attendance punch.
                user = fields.get('field-5') or str(reference)
                if not isinstance(user, str) or not user.strip() or len(user) > 200:
                    raise ValueError('Invalid Matrix user identifier')
                direction = 'OUT' if integer(fields, 'field-3', 0, 65535) & 1 else 'IN'
                db.execute('INSERT INTO punches(device_id,event_id,employee_id,occurred_at,direction,received_at,delivery_id) '
                           'VALUES(?,?,?,?,?,?,?)', (device['device_id'], key, user, occurred, direction, moment, delivery))
                db.execute('UPDATE deliveries SET accepted=1 WHERE id=?', (delivery,))
                last = max(terminal['last_punch'], occurred) if terminal['last_punch'] else occurred
                db.execute('UPDATE devices SET last_punch=? WHERE id=?', (last, device['device_id']))
        db.execute('UPDATE matrix_devices SET last_sequence=?,recovery_status=? WHERE device_id=?',
                   (sequence, 'rollover_review_required' if code == 452 else device['recovery_status'], device['device_id']))
        if device['offline_registration']:
            self._discover_offline_user(db, device['device_id'], key, code, fields, moment)


def mount_protocol(app, store, lan_networks=None, throttle=None):
    import logging
    from fastapi import HTTPException
    from fastapi.responses import Response
    from starlette.concurrency import run_in_threadpool
    from .netpolicy import AuthThrottle, parse_lan_networks

    from fastapi import Request
    lan_networks = parse_lan_networks() if lan_networks is None else lan_networks
    throttle = AuthThrottle() if throttle is None else throttle
    app.state.matrix_throttle = throttle
    log = logging.getLogger('uvicorn.error')

    def locked(seconds):
        # Identical for every lockout cause; never reveals which credential part failed.
        return HTTPException(429, 'Too many failed attempts; try again later', headers={'Retry-After': str(seconds)})

    def reject(source, username, reason, serial=''):
        """Count a failed authentication (no secrets logged) and write a throttled audit row."""
        throttle.failure(throttle.keys(source, username, serial))
        known = store().matrix_is_device(username)
        log.info('Matrix auth rejected source=%s reason=%s known_terminal=%s', source, reason, known)
        attempts = throttle.audit_due(username if known else '')
        if attempts:
            store().matrix_auth_rejected(username if known else '', source, reason, attempts)

    @app.api_route('/matrix/push/{action}', methods=['GET', 'POST'])
    async def matrix_push(action: str, request: Request):
        if action not in ('login', 'poll', 'getcmd', 'updatecmd', 'getconfig', 'updateconfig', 'setevent'):
            raise HTTPException(404, 'Unknown device API')
        unauthorized = HTTPException(401, 'Device authentication required', headers={'WWW-Authenticate': 'Basic realm="Omnis Matrix"'})
        source = request.client.host
        authorization = request.headers.get('authorization', '')
        if not authorization:
            # A credential-less challenge request guesses nothing, so it is not counted as a failure.
            raise unauthorized
        wait = throttle.retry_after(throttle.keys(source))
        if wait:
            raise locked(wait)
        if not authorization.startswith('Basic ') or len(authorization) > 1024:
            await run_in_threadpool(throttle.failure, throttle.keys(source))
            raise unauthorized
        try:
            username, password = base64.b64decode(authorization[6:], validate=True).decode().split(':', 1)
        except (ValueError, UnicodeError, binascii.Error):
            await run_in_threadpool(throttle.failure, throttle.keys(source))
            raise unauthorized from None
        # Only the per-source-IP lock (checked above) is enforced. Terminal tokens are 256-bit random,
        # so a lock keyed on the claimed terminal ID or serial stops no guessing attack; it only let
        # anyone on the Internet lock a real terminal out by naming its ID (security review 2026-12-11).
        # Failures are still counted per identity for the audit trail.
        secure = request.url.scheme == 'https'
        peer, reason = await run_in_threadpool(store().matrix_authenticate, source, username, password, secure, lan_networks)
        if not peer:
            await run_in_threadpool(reject, source, username, reason)
            raise unauthorized
        if peer['intake_paused_until'] and datetime.fromisoformat(peer['intake_paused_until']) > datetime.now(timezone.utc):
            return Response('Offline test in progress; events have not been acknowledged.', status_code=503,
                            headers={'Retry-After': '30'}, media_type='text/plain')
        fields = {}
        if len(request.scope.get('query_string', b'')) > 16384:
            raise HTTPException(413, 'Device query too large')
        for name, value in request.query_params.multi_items():
            if name in fields:
                raise ValueError('Duplicate device field')
            fields[name] = value
        # Check source and credentials before reading potentially large biometric XML.
        def authenticate(values):
            serial = values.get('serial-no', '')
            kind = integer(values, 'device-type', 0, 8)
            device, reason = store().matrix_authenticate(source, username, password, secure, lan_networks, serial, kind)
            if not device:
                reject(source, username, reason, serial)
                raise unauthorized
            throttle.success(username, serial, source)
            return device
        device = await run_in_threadpool(authenticate, fields) if IDENTITY <= fields.keys() else None
        raw, secret = bytearray(), {}
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > 8 * 1024 * 1024:
                raise HTTPException(413, 'Device body too large')
        if raw:
            if bytes(raw).lstrip().startswith(b'<'):
                # Only updatecmd carries biometric XML; its data is never persisted.
                if action != 'updatecmd':
                    raise ValueError('Unexpected device body')
                # Off the event loop: a large body must not stall every other terminal.
                root = await run_in_threadpool(parse_device_xml, bytes(raw))
                for element in root:
                    if element.tag == 'data' or element.tag.startswith('data-') or element.tag == 'compressed-palm-1':
                        # Biometric parts: only the face library (encrypted) keeps face photos; never logged.
                        # ARGO FACE nests face images inside <data> (e.g. <data><data-1>..</data-1></data>).
                        for child in list(element):
                            secret[f'{element.tag}/{child.tag}'] = child.text or ''
                        if (element.text or '').strip() or not len(element):
                            secret[element.tag] = element.text or ''
                        continue
                    if element.tag in fields and fields[element.tag] != (element.text or ''):
                        raise ValueError('Conflicting device field')
                    fields[element.tag] = element.text or ''
            else:
                # V01R22.01 sends login/poll/event fields as URL-encoded POST data.
                if len(raw) > 16384:
                    raise HTTPException(413, 'Device form too large')
                for name, value in parse_qsl(bytes(raw).decode('utf-8'), keep_blank_values=True,
                                              strict_parsing=True, max_num_fields=40):
                    if name in fields:
                        raise ValueError('Duplicate device field')
                    fields[name] = value
            if not IDENTITY <= fields.keys():
                raise ValueError('Missing device identity')
            device = await run_in_threadpool(authenticate, fields)
        if device is None:
            raise unauthorized
        allowed = EVENT_KEYS if action == 'setevent' else ACK_KEYS if action in ('updatecmd', 'updateconfig') else IDENTITY
        if action == 'updatecmd':
            secret.update(split_biometric(fields))
            extra = sorted(fields.keys() - allowed)
            if extra:
                # Newer firmware may add reply fields; log their names (never values) and ignore them.
                log.info('Matrix updatecmd ignored fields=%s data_parts=%s',
                         [k for k in extra if re.fullmatch(r'[A-Za-z0-9_-]{1,40}', k)][:20], len(secret))
                for key in extra:
                    del fields[key]
            elif secret:
                log.info('Matrix updatecmd data_parts=%s', len(secret))
        if fields.keys() - allowed:
            raise ValueError('Unexpected device fields')
        # Database work must not block FastAPI's async event loop.
        raw_event = request.scope.get('query_string', b'').decode('utf-8') if action == 'setevent' else ''
        if action == 'setevent' and raw:
            raw_event = json.dumps({'query_string': raw_event, 'body': bytes(raw).decode('utf-8')})
        try:
            result = await run_in_threadpool(store().matrix_exchange, device['device_id'], action, fields, raw_event, source,
                                             secret if action == 'updatecmd' else None)
        except ValueError as exc:
            if action == 'setevent' and isinstance(exc, Conflict):
                await run_in_threadpool(store().note_sequence_problem, device['device_id'])
            return xml({'status': 0})
        if action == 'login':
            return Response('poll-interval=5 poll-duration=15 poll-count=5 status=1 format=1', media_type='text/plain')
        return xml(result)
