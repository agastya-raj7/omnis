"""Employee directory, terminal assignments and durable device operations."""
import hashlib
import ipaddress
import json
import re
import secrets
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from .errors import Conflict, NotFound


def identifier(value, label, maximum=80):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9._-]{1,' + str(maximum) + '}', value):
        raise ValueError(f'{label} must contain 1–{maximum} letters, digits, dots, underscores or hyphens')
    return value


def only(payload, fields):
    if not isinstance(payload, dict) or set(payload) - set(fields):
        raise ValueError('Unknown or unsupported fields')


_DIRECT_BUSY, _DIRECT_BUSY_LOCK = set(), __import__('threading').Lock()

class Management:
    def _lock(self, db, device_id):
        if self.pool is None:
            db.execute('BEGIN IMMEDIATE')
        suffix = ' FOR UPDATE' if self.pool else ''
        row = db.execute('SELECT * FROM devices WHERE id=?' + suffix, (device_id,)).fetchone()
        if not row:
            raise NotFound('Terminal not found')
        return row

    def _audit(self, db, action, device_id, detail, who=None):
        from .store import now
        from .accounts import actor
        db.execute('INSERT INTO audit(at,action,device_id,detail,actor) VALUES(?,?,?,?,?)',
                   (now(), action, device_id or '', detail, actor() if who is None else who))

    def audit_export(self, kind, detail):
        """Every data export leaves an audit row: who took what, with which filters."""
        with self.connect() as db:
            self._audit(db, 'data.exported', '', f'{kind}: {detail}'[:300])

    EMPLOYEE_FILTERS = {'groups': ('worker', 'staff', 'none'), 'contractors': None, 'sites': None,
                        'terminals': ('none', 'face', 'pending'), 'status': ('active', 'inactive')}

    @staticmethod
    def terminal_state(item):
        """none = on no terminal, face = face captured on at least one, pending = on a terminal without a face yet."""
        if not item['terminals']:
            return 'none'
        return 'face' if any('face' in t['enrolled'] for t in item['terminals']) else 'pending'

    def employees(self, search='', after='', limit=100, group='', site='', filters=None):
        """filters: column filters as in a spreadsheet, each a list of accepted values (empty = all):
        groups, contractors ('' = no contractor), sites, terminals, status."""
        if not 1 <= limit <= 200 or len(search) > 200 or len(after) > 80 or len(site) > 200:
            raise ValueError('Invalid directory query')
        if group not in ('', 'worker', 'staff', 'none'):
            raise ValueError('Group filter must be worker, staff or none')
        filters = dict(filters or {})
        for key, values in filters.items():
            allowed = self.EMPLOYEE_FILTERS.get(key, ())
            if (key not in self.EMPLOYEE_FILTERS or not isinstance(values, list) or len(values) > 200
                    or not all(isinstance(v, str) and len(v) <= 200 and (allowed is None or v in allowed) for v in values)):
                raise ValueError('Invalid column filter')
        # Literal substring matching, including literal percent and underscore characters.
        pattern = '%' + search.lower().replace('!', '!!').replace('%', '!%').replace('_', '!_') + '%'
        from .accounts import employee_scope_sql
        scope, scope_params = employee_scope_sql('employees.id', 'contractor_name')
        scope_params = list(scope_params)
        if group:
            scope += ' AND employee_group=?'; scope_params.append('' if group == 'none' else group)
        if site:
            scope += ' AND EXISTS (SELECT 1 FROM employee_sites esf WHERE esf.employee_id=employees.id AND esf.site=?)'
            scope_params.append(site)

        def marks(values):
            return ','.join('?' for _ in values)
        if filters.get('groups'):
            values = ['' if v == 'none' else v for v in filters['groups']]
            scope += f' AND employee_group IN ({marks(values)})'; scope_params += values
        if filters.get('contractors'):
            scope += f" AND contractor_name IN ({marks(filters['contractors'])})"; scope_params += filters['contractors']
        if filters.get('sites'):
            scope += (' AND EXISTS (SELECT 1 FROM employee_sites esc WHERE esc.employee_id=employees.id '
                      f"AND esc.site IN ({marks(filters['sites'])}))")
            scope_params += filters['sites']
        if len(set(filters.get('status') or [])) == 1:
            scope += ' AND active=?'; scope_params.append(1 if filters['status'][0] == 'active' else 0)
        wanted = set(filters.get('terminals') or [])
        if wanted == set(self.EMPLOYEE_FILTERS['terminals']):
            wanted = set()
        query = ("SELECT * FROM employees WHERE id>? AND "
                 "(LOWER(id) LIKE ? ESCAPE '!' OR LOWER(name) LIKE ? ESCAPE '!' OR LOWER(contractor_name) LIKE ? ESCAPE '!')"
                 + scope + " ORDER BY id LIMIT ?")
        with self.connect() as db:
            if not wanted:
                rows = db.execute(query, (after, pattern, pattern, pattern, *scope_params, limit + 1)).fetchall()
                items, more = [dict(r) for r in rows[:limit]], len(rows) > limit
                self._attach_terminals(db, items)
            else:
                # The terminal/face state comes from the operation history, so it is worked out per
                # batch here rather than in SQL; batches continue until the page is full.
                items, more, cursor = [], False, after
                while not more:
                    batch = [dict(r) for r in db.execute(query, (cursor, pattern, pattern, pattern, *scope_params, 500)).fetchall()]
                    if not batch:
                        break
                    self._attach_terminals(db, batch)
                    for item in batch:
                        if self.terminal_state(item) in wanted:
                            if len(items) == limit:
                                more = True
                                break
                            items.append(item)
                    cursor = batch[-1]['id']
                    if len(batch) < 500:
                        break
            self._attach_sites(db, items)
        return {'items': items, 'next': items[-1]['id'] if more else None}

    def employee_filter_options(self):
        """Values offered in the Employees column filters, limited to what the signed-in user may see."""
        from .accounts import employee_scope_sql
        scope, scope_params = employee_scope_sql('employees.id', 'contractor_name')
        with self.connect() as db:
            contractors = [r['contractor_name'] for r in db.execute(
                "SELECT DISTINCT contractor_name FROM employees WHERE contractor_name<>''" + scope + ' ORDER BY contractor_name', tuple(scope_params))]
            sites = [r['site'] for r in db.execute(
                'SELECT DISTINCT es.site FROM employee_sites es JOIN employees ON employees.id=es.employee_id WHERE 1=1'
                + scope + ' ORDER BY es.site', tuple(scope_params))]
        return {'contractors': contractors, 'sites': sites}

    EMPLOYEE_GROUPS = {'worker': 'Worker', 'staff': 'Staff'}

    def _attach_sites(self, db, items):
        for item in items:
            item['sites'] = []
        if not items:
            return
        by_id = {item['id']: item for item in items}
        marks = ','.join('?' for _ in by_id)
        for row in db.execute(f'SELECT employee_id,site FROM employee_sites WHERE employee_id IN ({marks}) ORDER BY site', tuple(by_id)).fetchall():
            by_id[row['employee_id']]['sites'].append(row['site'])
        for item in items:
            # Main site first, then the rest alphabetically.
            if item['site'] in item['sites']:
                item['sites'].remove(item['site']); item['sites'].insert(0, item['site'])
            elif not item['sites']:
                item['sites'] = [item['site']]

    def _attach_terminals(self, db, items):
        """Add each employee's terminal assignments and confirmed enrolments (one query each per page)."""
        for item in items:
            item['terminals'] = []
        if not items:
            return
        by_id = {item['id']: item for item in items}
        marks = ','.join('?' for _ in by_id)
        from .accounts import scope_sql
        scope, scope_params = scope_sql('d.site')
        rows = db.execute('SELECT ed.employee_id,ed.device_id,ed.sync_state,d.name AS device_name FROM employee_devices ed '
                          f'JOIN devices d ON d.id=ed.device_id WHERE ed.employee_id IN ({marks}){scope} ORDER BY d.name,ed.device_id',
                          (*by_id, *scope_params)).fetchall()
        enrolled = {}
        for row in db.execute("SELECT employee_id,device_id,kind FROM device_operations WHERE state='succeeded' "
                              f"AND kind NOT IN ('user_sync','face_read') AND employee_id IN ({marks}) ORDER BY updated_at,id",
                              tuple(by_id)).fetchall():
            found = enrolled.setdefault((row['employee_id'], row['device_id']), [])
            if row['kind'] == 'face_delete':
                if 'face' in found:
                    found.remove('face')
                continue
            credential = 'face' if row['kind'] == 'face_write' else row['kind'].removeprefix('enroll_')
            if credential not in found:
                found.append(credential)
        for row in rows:
            by_id[row['employee_id']]['terminals'].append({
                'device_id': row['device_id'], 'device_name': row['device_name'], 'sync_state': row['sync_state'],
                'enrolled': sorted(enrolled.get((row['employee_id'], row['device_id']), []))})

    def assignment_suggestion(self, device_id, employee_id):
        """Propose unused terminal identifiers for an employee; the operator may override them."""
        identifier(employee_id, 'Employee ID')
        with self.connect() as db:
            if not db.execute('SELECT device_id FROM matrix_devices WHERE device_id=?', (device_id,)).fetchone():
                raise NotFound('Matrix terminal not found')
            employee = db.execute('SELECT id,name FROM employees WHERE id=?', (employee_id,)).fetchone()
            if not employee:
                raise NotFound('Employee not found')
            current = db.execute('SELECT terminal_user_id,reference_id,sync_state FROM employee_devices '
                                 'WHERE device_id=? AND employee_id=?', (device_id, employee_id)).fetchone()
            users, references = set(), set()
            for row in db.execute('SELECT terminal_user_id,reference_id FROM employee_devices WHERE device_id=?', (device_id,)).fetchall():
                users.add(row['terminal_user_id']); references.add(row['reference_id'])
            for row in db.execute('SELECT terminal_user_id,reference_id FROM retired_terminal_ids WHERE device_id=?', (device_id,)).fetchall():
                users.add(row['terminal_user_id']); references.add(row['reference_id'])
            # Users created on the terminal itself also occupy identifiers.
            for row in db.execute("SELECT terminal_user_id,reference_id FROM offline_registrations WHERE device_id=? AND "
                                  "(employee_id IS NULL OR employee_id<>?)", (device_id, employee_id)).fetchall():
                if row['terminal_user_id']:
                    users.add(row['terminal_user_id'])
                references.add(row['reference_id'])
        display = ' '.join(employee['name'].encode('ascii', 'ignore').decode().split())
        if len(display) > 15:
            parts = display.split(' ')
            short = (parts[0] + ' ' + parts[-1][:1]).strip() if len(parts) > 1 else ''
            display = short if 0 < len(short) <= 15 else display[:15].strip()
        result = {'terminal_name': display or employee_id[:15]}
        if current:
            return {**result, 'assigned': True, 'terminal_user_id': current['terminal_user_id'],
                    'reference_id': current['reference_id'], 'sync_state': current['sync_state']}
        digits = re.findall(r'[0-9]+', employee_id)
        reference = int(digits[-1]) if digits and 1 <= int(digits[-1]) <= 99999999 else None
        if reference is None or reference in references:
            reference = max(references, default=0) + 1
            if reference > 99999999:
                reference = next(value for value in range(1, 100000000) if value not in references)
        if len(employee_id) <= 15 and employee_id not in users:
            user = employee_id
        else:
            user = next(value for value in (str(reference), f'U{reference}') if value not in users and len(value) <= 15)
        return {**result, 'assigned': False, 'terminal_user_id': user, 'reference_id': reference}

    def employee(self, employee_id):
        with self.connect() as db:
            row = db.execute('SELECT * FROM employees WHERE id=?', (employee_id,)).fetchone()
            item = dict(row) if row else None
            if item:
                self._attach_sites(db, [item])
        from .accounts import sites_allowed, contractor_allowed
        if not item or not sites_allowed(item['sites']) or not contractor_allowed(item['contractor_name']):
            raise NotFound('Employee not found')
        return item

    def save_employee(self, payload, employee_id=None):
        from .store import required, now
        only(payload, ('id', 'name', 'site', 'sites', 'employee_group', 'active', 'version', 'contractor_name'))
        key = identifier(employee_id or payload.get('id'), 'Employee ID')
        if employee_id and payload.get('id', employee_id) != employee_id:
            raise ValueError('Employee ID cannot be changed')
        name = required(payload.get('name'), 'name')
        sites = payload.get('sites')
        if sites is None:
            sites = [payload.get('site')]
        if not isinstance(sites, list) or not 1 <= len(sites) <= 50:
            raise ValueError('Choose at least one site')
        sites = list(dict.fromkeys(required(item, 'site') for item in sites))
        site = payload['site'].strip() if isinstance(payload.get('site'), str) and payload['site'].strip() in sites else sites[0]
        group = payload.get('employee_group', None)
        if group is not None and group not in ('', *self.EMPLOYEE_GROUPS):
            raise ValueError('Group must be Worker or Staff')
        contractor = payload.get('contractor_name', None)
        if contractor is not None and (not isinstance(contractor, str) or len(contractor) > 200):
            raise ValueError('contractor_name must be text of at most 200 characters')
        if isinstance(contractor, str):
            contractor = contractor.strip()
        active = payload.get('active', True)
        if type(active) is not bool:
            raise ValueError('active must be a boolean')
        moment = now()
        with self.connect() as db:
            if employee_id:
                version = payload.get('version')
                if type(version) is not int or version < 1:
                    raise ValueError('Current employee version is required')
                previous = db.execute('SELECT name,active FROM employees WHERE id=? AND version=?', (key,version)).fetchone()
                row = db.execute('UPDATE employees SET name=?,site=?,active=?,contractor_name=COALESCE(?,contractor_name),'
                    'employee_group=COALESCE(?,employee_group),version=version+1,updated_at=?,device_version=device_version+CASE WHEN name<>? OR active<>? THEN 1 ELSE 0 END '
                    'WHERE id=? AND version=? RETURNING id',
                    (name, site, int(active), contractor, group, moment, name, int(active), key, version)).fetchone()
                if not row:
                    raise Conflict('Employee changed or no longer exists; reload before saving')
                if previous['name'] != name or previous['active'] != int(active):
                    db.execute("UPDATE employee_devices SET sync_state='stale' WHERE employee_id=?", (key,))
            else:
                db.execute('INSERT INTO employees(id,name,site,active,version,created_at,updated_at,contractor_name,employee_group) VALUES(?,?,?,?,?,?,?,?,?)',
                    (key, name, site, int(active), 1, moment, moment, contractor or '', group or ''))
            before = [r['site'] for r in db.execute('SELECT site FROM employee_sites WHERE employee_id=?', (key,))]
            if sorted(before) != sorted(sites):
                db.execute('DELETE FROM employee_sites WHERE employee_id=?', (key,))
                for item in sites:
                    if not db.execute('SELECT 1 FROM sites WHERE name=?', (item,)).fetchone():
                        db.execute('INSERT INTO sites(name,active,created_at,updated_at) VALUES(?,?,?,?)', (item, 1, moment, moment))
                    db.execute('INSERT INTO employee_sites(employee_id,site) VALUES(?,?)', (key, item))
            self._audit(db, 'employee.updated' if employee_id else 'employee.created', '', key
                        + f" sites={','.join(sites)}" + (f' group={group}' if group else ''))
        return self.employee(key)

    # ------------------------------------------------------------------ delete (Owner)
    def employee_delete_check(self, employee_id):
        employee = self.employee(employee_id)  # 404 outside scope
        with self.connect() as db:
            terminals = [dict(r) for r in db.execute(
                'SELECT ed.device_id,d.name AS device_name,ed.terminal_user_id,ed.reference_id,ed.sync_state FROM employee_devices ed '
                'JOIN devices d ON d.id=ed.device_id WHERE ed.employee_id=? ORDER BY d.name', (employee_id,)).fetchall()]
            operations = db.execute('SELECT COUNT(*) AS n FROM device_operations WHERE employee_id=?', (employee_id,)).fetchone()['n']
            pending = db.execute("SELECT COUNT(*) AS n FROM device_operations WHERE employee_id=? AND state IN ('queued','sent','uncertain')",
                                 (employee_id,)).fetchone()['n']
            copying = db.execute("SELECT COUNT(*) AS n FROM face_copies WHERE employee_id=? AND state IN ('reading','writing')",
                                 (employee_id,)).fetchone()['n']
            linked = db.execute('SELECT COUNT(*) AS n FROM offline_registrations WHERE employee_id=?', (employee_id,)).fetchone()['n']
        punches = len(self.punches(omnis_employee_id=employee_id, limit=5000))
        blocked = None
        if pending:
            blocked = 'A terminal request for this person is still running or unconfirmed. Wait for it, or cancel it on Face enrolment, then delete.'
        elif copying:
            blocked = 'A face copy for this person is running. Wait for it to finish, then delete.'
        return {'employee': employee, 'terminals': terminals, 'operations': operations, 'punches': punches,
                'punches_capped': punches >= 5000, 'offline_links': linked, 'blocked': blocked}

    def delete_employee(self, employee_id, confirm):
        from .store import now
        from .accounts import actor
        check = self.employee_delete_check(employee_id)
        if confirm != employee_id:
            raise ValueError('Type the employee ID exactly to confirm deletion')
        if check['blocked']:
            raise Conflict(check['blocked'])
        with self.connect() as db:
            if self.pool is None:
                db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM employees WHERE id=?' + (' FOR UPDATE' if self.pool else ''), (employee_id,)).fetchone()
            if not row:
                raise NotFound('Employee not found')
            if db.execute("SELECT 1 FROM device_operations WHERE employee_id=? AND state IN ('queued','sent','uncertain')", (employee_id,)).fetchone():
                raise Conflict('A terminal request for this person started meanwhile; try again when it finishes')
            moment = now()
            for t in db.execute('SELECT device_id,terminal_user_id,reference_id FROM employee_devices WHERE employee_id=?', (employee_id,)).fetchall():
                db.execute('INSERT INTO retired_terminal_ids(device_id,terminal_user_id,reference_id,employee_id,employee_name,retired_at,retired_by) '
                           'VALUES(?,?,?,?,?,?,?) ON CONFLICT DO NOTHING',
                           (t['device_id'], t['terminal_user_id'], t['reference_id'], employee_id, row['name'], moment, actor()))
            db.execute("UPDATE offline_registrations SET employee_id=NULL,status='pending' WHERE employee_id=?", (employee_id,))
            db.execute('DELETE FROM face_copies WHERE employee_id=?', (employee_id,))
            db.execute('DELETE FROM face_library WHERE employee_id=?', (employee_id,))
            db.execute('DELETE FROM device_operations WHERE employee_id=?', (employee_id,))
            db.execute('DELETE FROM employee_devices WHERE employee_id=?', (employee_id,))
            db.execute('DELETE FROM employee_sites WHERE employee_id=?', (employee_id,))
            db.execute('DELETE FROM employees WHERE id=?', (employee_id,))
            on = ', '.join(f"{t['device_name']} (user {t['terminal_user_id']})" for t in check['terminals']) or 'none'
            self._audit(db, 'employee.deleted', '', f"{employee_id} {row['name']} site={row['site']}; terminals: {on}; "
                        f"punches now unlinked: {check['punches']}; request history removed: {check['operations']}")
        return {'deleted': employee_id, 'name': row['name'], 'terminals': check['terminals'], 'punches_unlinked': check['punches']}

    def register_matrix(self, payload):
        from .store import required, now
        only(payload, ('id', 'name', 'site', 'model', 'firmware', 'serial_no', 'device_type', 'address', 'timezone'))
        key = identifier(payload.get('id'), 'Terminal ID')
        serial = required(payload.get('serial_no'), 'serial_no', 12).upper()
        if not re.fullmatch('[0-9A-F]{12}', serial):
            raise ValueError('Serial must be the 12 hexadecimal digits of the Ethernet MAC address')
        kind = payload.get('device_type', 8)
        if type(kind) is not int or kind not in (7, 8):
            raise ValueError('This pilot supports device type 7 (ARGO) or 8 (ARGO FACE)')
        address = str(ipaddress.ip_address(payload.get('address', '')))
        if not ipaddress.ip_address(address).is_private or ipaddress.ip_address(address).is_loopback:
            raise ValueError('Terminal address must be a private LAN address')
        zone = payload.get('timezone', 'Asia/Kolkata')
        try:
            ZoneInfo(zone)
        except (ZoneInfoNotFoundError, TypeError, ValueError):
            raise ValueError('Unknown terminal timezone') from None
        fields = {name: required(payload.get(name), name) for name in ('name', 'site', 'model', 'firmware')}
        token = secrets.token_urlsafe(32)
        with self.connect() as db:
            db.execute('INSERT INTO devices VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                (key, fields['name'], fields['site'], fields['model'], fields['firmware'], 'matrix',
                 hashlib.sha256(token.encode()).hexdigest(), now(), None, None, 90))
            db.execute('INSERT INTO matrix_devices(device_id,serial_no,device_type,address,timezone,generation) '
                       'VALUES(?,?,?,?,?,?)', (key, serial, kind, address, zone, secrets.token_hex(8)))
            self._audit(db, 'matrix.registered', key, 'commands disabled; recovery unverified')
        return {'id': key, 'source': 'matrix', 'token': token, 'username': key, 'commands_enabled': False}

    def matrix_devices(self):
        with self.connect() as db:
            from .accounts import scope_sql
            scope, scope_params = scope_sql('d.site')
            rows = db.execute('SELECT m.*,d.name,d.site,d.model,d.firmware,d.last_seen,a.address AS device_api_address FROM matrix_devices m '
                              'JOIN devices d ON d.id=m.device_id LEFT JOIN matrix_device_api a ON a.device_id=m.device_id '
                              'WHERE 1=1' + scope + ' ORDER BY d.site,d.name',
                              tuple(scope_params)).fetchall()
            rejected = self._rejection_summary(db, 24)
        # Identity and network internals (the MAC is one of a terminal's sign-in factors) go only to
        # people who manage terminals; everyone else gets the fields blanked.
        from .accounts import CURRENT
        who = CURRENT.get()
        full = who is None or 'terminals.manage' in who.permissions
        hidden = {} if full else {'serial_no': '', 'previous_address': None, 'address_changed_at': None, 'last_peer_ip': None,
                                  'generation': '', 'last_sequence': None, 'device_api_address': None}
        return [{**dict(row), **hidden, 'face_supported': row['device_type'] == 8,
                 'finger_supported': row['device_type'] == 7,
                 'rejected_attempts': rejected.get(row['device_id']) if full else None,
                 'hardware_verification': 'pilot_unverified'} for row in rows]

    @staticmethod
    def _rejection_detail(detail):
        values = dict(part.split('=', 1) for part in detail.split() if '=' in part)
        attempts = values.get('attempts', '1')
        return {'source': values.get('source', ''), 'reason': values.get('reason', ''),
                'attempts': int(attempts) if attempts.isdigit() else 1}

    def _rejection_summary(self, db, hours):
        from datetime import datetime, timedelta, timezone
        since = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(timespec='microseconds')
        # Rows are throttled per terminal (and for unknown IDs), so this read stays small.
        rows = db.execute("SELECT at,device_id,detail FROM audit WHERE action='matrix.auth_rejected' AND at>=? "
                          'ORDER BY at DESC,id DESC LIMIT 2000', (since,)).fetchall()
        summary = {}
        for row in rows:
            detail = self._rejection_detail(row['detail'])
            item = summary.setdefault(row['device_id'], {'count': 0, 'last_at': row['at'], 'last_source': detail['source'],
                                                         'last_reason': detail['reason'], 'hours': hours})
            item['count'] += detail['attempts']
        return summary

    def matrix_auth_rejections(self, hours=24):
        with self.connect() as db:
            summary = self._rejection_summary(db, hours)
            from .accounts import scope_sql
            scope, scope_params = scope_sql('d.site')
            visible = {r['id'] for r in db.execute('SELECT d.id FROM devices d WHERE 1=1' + scope, tuple(scope_params))}
        unknown = summary.pop('', None)
        from .accounts import CURRENT
        who = CURRENT.get()
        unrestricted = who is None or who.sites is None
        # Site-limited people see only their own terminals; attempts on unknown IDs only without a site limit.
        return {'hours': hours, 'terminals': {k: v for k, v in summary.items() if k in visible},
                'unknown_terminal': unknown if unrestricted else None}

    def enable_commands(self, device_id, enabled):
        if type(enabled) is not bool:
            raise ValueError('enabled must be a boolean')
        with self.connect() as db:
            self._lock(db, device_id)
            if not db.execute('SELECT device_id FROM matrix_devices WHERE device_id=?', (device_id,)).fetchone():
                raise NotFound('Matrix terminal not found')
            db.execute('UPDATE matrix_devices SET commands_enabled=? WHERE device_id=?', (int(enabled), device_id))
            self._audit(db, 'matrix.commands_enabled' if enabled else 'matrix.commands_paused', device_id, '')
        return {'commands_enabled': enabled}

    def update_matrix(self, device_id, payload):
        """Edit operator-maintained terminal details. Only the fields sent are changed; each change is audited.

        serial_no is the Ethernet MAC the terminal authenticates with. Changing it means a different physical
        terminal will use this Omnis ID, so its event numbering starts a new generation (old punches are kept).
        """
        from .store import required
        only(payload, ('name', 'site', 'model', 'firmware', 'serial_no', 'factory_serial', 'timezone'))
        if not payload:
            raise ValueError('Nothing to change')
        changes = {}
        for name in ('name', 'site', 'model', 'firmware'):
            if name in payload:
                value = required(payload[name], name)
                if not isinstance(value, str) or not value.strip() or len(value) > 200:
                    raise ValueError(f'{name.capitalize()} must be 1–200 characters')
                changes[name] = value.strip()
        if 'serial_no' in payload:
            serial = payload['serial_no'] if isinstance(payload['serial_no'], str) else ''
            serial = re.sub('[:\\-. ]', '', serial).upper()
            if not re.fullmatch('[0-9A-F]{12}', serial):
                raise ValueError('MAC address must be 12 hexadecimal digits, for example 00:1B:09:18:9A:AE')
            changes['serial_no'] = serial
        if 'factory_serial' in payload:
            value = payload['factory_serial']
            if not isinstance(value, str):
                raise ValueError('factory_serial must be text')
            value = value.strip()
            if value and not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9 ./_-]{0,63}', value):
                raise ValueError('Factory serial must be up to 64 letters, digits, spaces, dots, slashes, underscores or hyphens')
            changes['factory_serial'] = value
        if 'timezone' in payload:
            try:
                ZoneInfo(payload['timezone'])
            except (ZoneInfoNotFoundError, TypeError, ValueError):
                raise ValueError('Unknown terminal timezone') from None
            changes['timezone'] = payload['timezone']
        with self.connect() as db:
            device = self._lock(db, device_id)
            row = db.execute('SELECT * FROM matrix_devices WHERE device_id=?', (device_id,)).fetchone()
            if not row:
                raise NotFound('Matrix terminal not found')
            current = {**{k: device[k] for k in ('name', 'site', 'model', 'firmware')},
                       **{k: row[k] for k in ('serial_no', 'factory_serial', 'timezone')}}
            changed = {k: v for k, v in changes.items() if current[k] != v}
            if 'serial_no' in changed and db.execute('SELECT device_id FROM matrix_devices WHERE serial_no=? AND device_id<>?',
                                                     (changed['serial_no'], device_id)).fetchone():
                raise Conflict('Another terminal is already registered with this MAC address')
            for name in ('name', 'site', 'model', 'firmware'):
                if name in changed:
                    db.execute(f'UPDATE devices SET {name}=? WHERE id=?', (changed[name], device_id))
            for name in ('factory_serial', 'timezone'):
                if name in changed:
                    db.execute(f'UPDATE matrix_devices SET {name}=? WHERE device_id=?', (changed[name], device_id))
            if 'serial_no' in changed:
                db.execute('UPDATE matrix_devices SET serial_no=?,generation=?,last_sequence=NULL WHERE device_id=?',
                           (changed['serial_no'], secrets.token_hex(8), device_id))
            for name, value in changed.items():
                self._audit(db, f'matrix.{name}_changed', device_id, f'{current[name]} -> {value}')
        return {'device_id': device_id, 'changed': sorted(changed), **{k: changed.get(k, current[k]) for k in current}}

    def set_factory_serial(self, device_id, factory_serial):
        """Record the serial printed on the terminal label; typed by an operator, never sent to the device."""
        if not isinstance(factory_serial, str):
            raise ValueError('factory_serial must be text')
        value = factory_serial.strip()
        if value and not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9 ./_-]{0,63}', value):
            raise ValueError('Factory serial must be up to 64 letters, digits, spaces, dots, slashes, underscores or hyphens')
        with self.connect() as db:
            self._lock(db, device_id)
            if not db.execute('SELECT device_id FROM matrix_devices WHERE device_id=?', (device_id,)).fetchone():
                raise NotFound('Matrix terminal not found')
            db.execute('UPDATE matrix_devices SET factory_serial=? WHERE device_id=?', (value, device_id))
            self._audit(db, 'matrix.factory_serial_set' if value else 'matrix.factory_serial_cleared', device_id, value)
        return {'factory_serial': value}

    def assign_employee(self, device_id, payload):
        only(payload, ('employee_id', 'terminal_user_id', 'reference_id'))
        employee = identifier(payload.get('employee_id'), 'Employee ID')
        terminal_user = identifier(payload.get('terminal_user_id'), 'Terminal user ID', 15)
        reference = payload.get('reference_id')
        if type(reference) is not int or not 1 <= reference <= 99999999:
            raise ValueError('reference_id must be 1–99999999')
        with self.connect() as db:
            self._lock(db, device_id)
            if not db.execute('SELECT device_id FROM matrix_devices WHERE device_id=?', (device_id,)).fetchone():
                raise NotFound('Matrix terminal not found')
            if not db.execute('SELECT id FROM employees WHERE id=?', (employee,)).fetchone():
                raise NotFound('Employee not found')
            retired = db.execute('SELECT employee_id,employee_name FROM retired_terminal_ids WHERE device_id=? AND (terminal_user_id=? OR reference_id=?)',
                                 (device_id, terminal_user, reference)).fetchone()
            if retired:
                # The deleted person's user (and possibly face) is still on the terminal: never hand the ID to someone else.
                raise Conflict(f"Terminal user ID {terminal_user} / reference {reference} belonged to deleted employee "
                               f"{retired['employee_name']} ({retired['employee_id']}) and is retired on this terminal. Choose another.")
            db.execute('INSERT INTO employee_devices(device_id,employee_id,terminal_user_id,reference_id) VALUES(?,?,?,?)',
                       (device_id, employee, terminal_user, reference))
            self._audit(db, 'employee.assigned', device_id, employee)
        return {'employee_id': employee, 'terminal_user_id': terminal_user, 'reference_id': reference}

    def assignments(self, employee_id=''):
        with self.connect() as db:
            from .accounts import scope_sql
            scope, scope_params = scope_sql('d.site')
            from .accounts import employee_scope_sql
            emp_scope, emp_params = employee_scope_sql('em.id', 'em.contractor_name')
            rows = db.execute('SELECT e.*,d.name AS device_name FROM employee_devices e '
                'JOIN devices d ON e.device_id=d.id JOIN employees em ON em.id=e.employee_id WHERE (?=\'\' OR employee_id=?) '
                + scope + emp_scope + ' ORDER BY device_id,employee_id LIMIT 2000',
                (employee_id, employee_id, *scope_params, *emp_params)).fetchall()
        return [dict(row) for row in rows]

    def queue_operation(self, payload):
        from .store import now
        only(payload, ('device_id', 'employee_id', 'kind', 'terminal_name'))
        device_id = identifier(payload.get('device_id'), 'Terminal ID')
        employee_id = identifier(payload.get('employee_id'), 'Employee ID')
        kind = payload.get('kind')
        if kind not in ('user_sync', 'enroll_face', 'enroll_finger', 'enroll_card'):
            raise ValueError('Unsupported device operation')
        with self.connect() as db:
            self._lock(db, device_id)
            device = db.execute('SELECT * FROM matrix_devices WHERE device_id=?', (device_id,)).fetchone()
            if not device:
                raise NotFound('Matrix terminal not found')
            if device['intake_paused_until'] and device['intake_paused_until'] > now():
                raise Conflict('Resume the offline test before queueing device operations')
            employee = db.execute('SELECT * FROM employees WHERE id=?', (employee_id,)).fetchone()
            assigned = db.execute('SELECT * FROM employee_devices WHERE device_id=? AND employee_id=?',
                                  (device_id, employee_id)).fetchone()
            if not employee or not assigned:
                raise ValueError('Assign this employee to the terminal first')
            if kind != 'user_sync' and not employee['active']:
                raise ValueError('Inactive employees cannot enroll credentials')
            if not device['commands_enabled']:
                raise Conflict('Device commands are paused; enable them after checking the pilot setup')
            if kind == 'enroll_face' and device['device_type'] != 8:
                raise ValueError('Face enrollment requires an ARGO FACE terminal')
            if kind == 'enroll_finger' and device['device_type'] == 8:
                raise ValueError('ARGO FACE does not provide fingerprint enrollment; use a fingerprint-capable terminal')
            if kind != 'user_sync' and assigned['sync_state'] != 'succeeded':
                raise Conflict('Wait for successful user synchronization before enrollment')
            if self._pending_device_operation(db, device_id)[0]:
                raise Conflict('This terminal has an unfinished operation; resolve it first')
            params = {'user-id': assigned['terminal_user_id']}
            if kind == 'user_sync':
                # The device name limit is stricter than the central employee directory.
                display_name = payload.get('terminal_name') or employee['name']
                if not isinstance(display_name, str) or not display_name.strip() or len(display_name) > 15 or not display_name.isascii():
                    raise ValueError('Supply a terminal display name in ASCII, at most 15 characters; the central full name is preserved')
                params.update({'config-id': 10, 'ref-user-id': assigned['reference_id'],
                    'name': display_name.strip(), 'user-active': employee['active']})
                if device['device_type'] == 8:
                    # V01R22.01 reports 1 as enabled in Search User. The v2 guide's
                    # user-config table reverses these labels; 0 caused event 175.
                    params['enable-fr'] = int(employee['active'])
            else:
                params.update({'cmd-id': 1, 'cred-type': {'enroll_face': 6, 'enroll_finger': 3, 'enroll_card': 1}[kind],
                               'format': 1})
                if kind == 'enroll_finger':
                    params['finger-no'] = 1
                elif kind == 'enroll_face':
                    params['face-no'] = 1
                elif kind == 'enroll_card':
                    params['card-no'] = 1
            operation = secrets.token_hex(16)
            moment = now()
            db.execute('INSERT INTO device_operations(id,device_id,employee_id,kind,state,parameters,employee_version,created_at,updated_at) '
                'VALUES(?,?,?,?,?,?,?,?,?)', (operation, device_id, employee_id, kind, 'queued', json.dumps(params), employee['device_version'], moment, moment))
            if kind == 'user_sync':
                db.execute("UPDATE employee_devices SET sync_state='queued' WHERE device_id=? AND employee_id=?",
                           (device_id, employee_id))
            self._audit(db, 'operation.queued', device_id, operation + ':' + kind)
        return {'id': operation, 'state': 'queued', 'kind': kind}

    def operations(self, employee_id='', device_id=''):
        if employee_id:
            identifier(employee_id, 'Employee ID')
        if device_id:
            identifier(device_id, 'Terminal ID')
        from .accounts import scope_sql
        scope, scope_params = scope_sql('d.site')
        from .accounts import employee_scope_sql
        emp_scope, emp_params = employee_scope_sql('e.id', 'e.contractor_name')
        with self.connect() as db:
            rows = db.execute('SELECT o.id,o.device_id,o.employee_id,o.kind,o.state,o.result,o.created_at,o.updated_at,'
                              'e.name AS employee_name,d.name AS device_name FROM device_operations o '
                              'LEFT JOIN employees e ON e.id=o.employee_id LEFT JOIN devices d ON d.id=o.device_id '
                              "WHERE (?='' OR o.employee_id=?) AND (?='' OR o.device_id=?) " + scope + emp_scope +
                              ' ORDER BY o.created_at DESC,o.id DESC LIMIT 100',
                              (employee_id, employee_id, device_id, device_id, *scope_params, *emp_params)).fetchall()
        return [dict(row) for row in rows]

    # PUSH face credential types tried historically; 4 (Face, with format=1) is the documented one.
    FACE_CRED_TYPES = (4, 5, 6, 7)

    def copy_face(self, payload):
        """Copy a person's face photo from one terminal to another, through the encrypted face library.

        Read:  Device API (type=6 JPEG) when Omnis can reach the source, else PUSH cmd 3 cred-type 4 format=1.
        Write: Device API (type=6 set; terminal builds the template) when reachable, else PUSH cmd 4 cred-type 4.
        use_library=true skips the read and writes the photos already stored for the person.
        """
        from .store import now
        only(payload, ('employee_id', 'source_device_id', 'target_device_id', 'cred_type', 'use_library'))
        employee_id = identifier(payload.get('employee_id'), 'Employee ID')
        target_id = identifier(payload.get('target_device_id'), 'Target terminal ID')
        use_library = payload.get('use_library', False)
        if not isinstance(use_library, bool):
            raise ValueError('use_library must be true or false')
        source_id = identifier(payload.get('source_device_id'), 'Source terminal ID') if not use_library or payload.get('source_device_id') else target_id
        cred_type = payload.get('cred_type', 4)
        if type(cred_type) is not int or cred_type not in self.FACE_CRED_TYPES:
            raise ValueError('cred_type must be one of 4, 5, 6 or 7')
        if source_id == target_id and not use_library:
            raise ValueError('Choose two different terminals')
        with self.connect() as db:
            first, second = sorted((source_id, target_id))
            self._lock(db, first)  # SQLite: BEGIN IMMEDIATE already serialises writers.
            if not db.execute('SELECT id FROM devices WHERE id=?' + (' FOR UPDATE' if self.pool else ''), (second,)).fetchone():
                raise NotFound('Terminal not found')
            employee = db.execute('SELECT * FROM employees WHERE id=?', (employee_id,)).fetchone()
            if not employee:
                raise NotFound('Employee not found')
            if not employee['active']:
                raise ValueError('Inactive employees cannot receive a face on another terminal')
            ends, routes = {}, {}
            roles = (('target', target_id),) if use_library else (('source', source_id), ('target', target_id))
            for role, device_id in roles:
                device = db.execute('SELECT * FROM matrix_devices WHERE device_id=?', (device_id,)).fetchone()
                if not device:
                    raise NotFound(f'{role.title()} Matrix terminal not found')
                if device['device_type'] != 8:
                    raise ValueError('Face copy needs ARGO FACE terminals on both sides')
                routes[role] = 'direct' if db.execute('SELECT 1 FROM matrix_device_api WHERE device_id=?', (device_id,)).fetchone() else 'push'
                assigned = db.execute('SELECT * FROM employee_devices WHERE device_id=? AND employee_id=?',
                                      (device_id, employee_id)).fetchone()
                if not assigned or assigned['sync_state'] != 'succeeded':
                    raise Conflict(f'Add the employee to the {role} terminal first (user must be on the terminal)')
                if routes[role] == 'push':
                    if not device['commands_enabled']:
                        raise Conflict(f'Commands are paused on the {role} terminal')
                    if device['intake_paused_until'] and device['intake_paused_until'] > now():
                        raise Conflict(f'Resume the offline test on the {role} terminal first')
                    if self._pending_device_operation(db, device_id)[0]:
                        raise Conflict(f'The {role} terminal has an unfinished operation; wait for it first')
                ends[role] = assigned
            busy = db.execute("SELECT 1 FROM face_copies WHERE employee_id=? AND state IN ('reading','writing')",
                              (employee_id,)).fetchone()
            if busy:
                raise Conflict('A face copy for this employee is already running')
            if use_library and not db.execute('SELECT 1 FROM face_library WHERE employee_id=?', (employee_id,)).fetchone():
                raise Conflict('No face photo is stored in Omnis for this person yet')
            copy_id, operation, moment = secrets.token_hex(16), '', now()
            read_route = 'library' if use_library else routes['source']
            if read_route == 'push':
                operation = secrets.token_hex(16)
                params = {'cmd-id': 3, 'user-id': ends['source']['terminal_user_id'], 'cred-type': cred_type, 'face-no': 0, 'format': 1}
                db.execute('INSERT INTO device_operations(id,device_id,employee_id,kind,state,parameters,employee_version,created_at,updated_at) '
                           'VALUES(?,?,?,?,?,?,?,?,?)', (operation, source_id, employee_id, 'face_read', 'queued', json.dumps(params),
                                                         employee['device_version'], moment, moment))
            db.execute('INSERT INTO face_copies(id,employee_id,source_device,target_device,state,read_operation,created_at,updated_at,read_route,write_route) '
                       'VALUES(?,?,?,?,?,?,?,?,?,?)', (copy_id, employee_id, source_id, target_id, 'reading', operation, moment, moment,
                                                       read_route, routes['target']))
            self._audit(db, 'face_copy.started', source_id,
                        f'{copy_id}:{employee_id}->{target_id} read={read_route} write={routes["target"]}')
            if use_library:
                photo_id = self._library_pick(db, employee_id, target_id)
                db.execute('UPDATE face_copies SET photo_id=? WHERE id=?', (photo_id, copy_id))
                self._face_copy_dispatch_write(db, dict(db.execute('SELECT * FROM face_copies WHERE id=?', (copy_id,)).fetchone()), moment)
        state = 'writing' if use_library else 'reading'
        return {'id': copy_id, 'state': state, 'read_operation': operation or None, 'read_route': read_route, 'write_route': routes['target']}

    def remove_face(self, payload):
        """Remove all of a person's faces from one terminal: Device API when reachable, else PUSH cmd 2 cred-type 4."""
        from .store import now
        only(payload, ('employee_id', 'device_id'))
        employee_id = identifier(payload.get('employee_id'), 'Employee ID')
        device_id = identifier(payload.get('device_id'), 'Terminal ID')
        with self.connect() as db:
            self._lock(db, device_id)
            device = db.execute('SELECT * FROM matrix_devices WHERE device_id=?', (device_id,)).fetchone()
            if not device:
                raise NotFound('Matrix terminal not found')
            if device['device_type'] != 8:
                raise ValueError('Only ARGO FACE terminals hold faces')
            employee = db.execute('SELECT * FROM employees WHERE id=?', (employee_id,)).fetchone()
            if not employee:
                raise NotFound('Employee not found')
            assigned = db.execute('SELECT * FROM employee_devices WHERE device_id=? AND employee_id=?', (device_id, employee_id)).fetchone()
            if not assigned or assigned['sync_state'] != 'succeeded':
                raise Conflict('This person is not on that terminal')
            if db.execute("SELECT 1 FROM face_copies WHERE employee_id=? AND state IN ('reading','writing')", (employee_id,)).fetchone():
                raise Conflict('A face copy for this person is running; wait for it to finish')
            direct = bool(db.execute('SELECT 1 FROM matrix_device_api WHERE device_id=?', (device_id,)).fetchone())
            if not direct:
                if not device['commands_enabled']:
                    raise Conflict('Turn on “Allow Omnis to send changes” for this terminal first')
                if self._pending_device_operation(db, device_id)[0]:
                    raise Conflict('The terminal has an unfinished operation; wait for it first')
                operation, moment = secrets.token_hex(16), now()
                params = {'cmd-id': 2, 'user-id': assigned['terminal_user_id'], 'cred-type': 4}
                db.execute('INSERT INTO device_operations(id,device_id,employee_id,kind,state,parameters,employee_version,created_at,updated_at) '
                           'VALUES(?,?,?,?,?,?,?,?,?)', (operation, device_id, employee_id, 'face_delete', 'queued', json.dumps(params),
                                                         employee['device_version'], moment, moment))
                self._audit(db, 'face.remove_queued', device_id, f'{employee_id} ({operation})')
                return {'state': 'queued', 'route': 'push', 'operation': operation}
            api, user, version = self._device_api(db, device_id), assigned['terminal_user_id'], employee['device_version']
        import time as _time
        # One direct removal per terminal at a time, so repeated clicks (or a slow terminal) cannot tie up
        # the request workers.
        with _DIRECT_BUSY_LOCK:
            if device_id in _DIRECT_BUSY:
                raise Conflict('A face removal is already running on this terminal; wait for it to finish')
            _DIRECT_BUSY.add(device_id)
        try:
            code, remaining = api.delete_faces(user), None
            if code == 0:
                for _ in range(10):
                    _time.sleep(2)
                    remaining = api.template_count(user)
                    if remaining == 0:
                        break
        finally:
            with _DIRECT_BUSY_LOCK:
                _DIRECT_BUSY.discard(device_id)
        ok = code == 0 and remaining == 0
        moment = now()
        result = {'device_status': int(ok), 'route': 'device_api'}
        if not ok:
            result['reason'] = f'response {code}' if code != 0 else f'{remaining} face(s) still present'
        with self.connect() as db:
            db.execute('INSERT INTO device_operations(id,device_id,employee_id,kind,state,parameters,employee_version,result,created_at,updated_at) '
                       'VALUES(?,?,?,?,?,?,?,?,?,?)', (secrets.token_hex(16), device_id, employee_id, 'face_delete',
                                                      'succeeded' if ok else 'failed', json.dumps({'route': 'device_api'}), version,
                                                      json.dumps(result), moment, moment))
            self._audit(db, 'face.removed' if ok else 'face.remove_failed', device_id, f"{employee_id}: {result.get('reason', 'all faces removed')}")
        if not ok:
            raise Conflict('The terminal did not confirm the removal: ' + result['reason'])
        return {'state': 'succeeded', 'route': 'direct'}

    def face_copies(self, employee_id):
        identifier(employee_id, 'Employee ID')
        with self.connect() as db:
            rows = db.execute('SELECT c.*,s.name AS source_name,t.name AS target_name FROM face_copies c '
                              'JOIN devices s ON s.id=c.source_device JOIN devices t ON t.id=c.target_device '
                              'WHERE c.employee_id=? ORDER BY c.created_at DESC LIMIT 50', (employee_id,)).fetchall()
        return [dict(row) for row in rows]

    def cancel_operation(self, operation_id):
        from .store import now
        with self.connect() as db:
            # Resolve device before locking its operation queue.
            row = db.execute('SELECT device_id FROM device_operations WHERE id=?', (operation_id,)).fetchone()
            if not row:
                raise NotFound('Operation not found')
            self._lock(db, row['device_id'])
            row = db.execute('SELECT * FROM device_operations WHERE id=?', (operation_id,)).fetchone()
            if row['state'] != 'queued':
                raise Conflict('Only an operation not yet sent to the terminal can be cancelled')
            db.execute("UPDATE device_operations SET state='cancelled',updated_at=? WHERE id=?", (now(), operation_id))
            if row['kind'] == 'user_sync':
                db.execute("UPDATE employee_devices SET sync_state='not_sent' WHERE device_id=? AND employee_id=?",
                           (row['device_id'], row['employee_id']))
            if row['kind'] in ('face_read', 'face_write'):
                db.execute("UPDATE face_copies SET state='failed',result='Cancelled by the administrator',updated_at=? "
                           "WHERE read_operation=? OR write_operation=?", (now(), operation_id, operation_id))
            self._audit(db, 'operation.cancelled', row['device_id'], operation_id)
        return {'state': 'cancelled'}

    RESOLVE_AFTER_SECONDS = 300

    def resolve_operation(self, operation_id, outcome):
        """An operator settles a request the terminal never answered (uncertain, or sent and silent)."""
        from datetime import datetime, timezone
        from .store import now
        if outcome not in ('failed', 'succeeded'):
            raise ValueError('Choose whether it worked or not')
        with self.connect() as db:
            row = db.execute('SELECT device_id FROM device_operations WHERE id=?', (operation_id,)).fetchone()
            if not row:
                raise NotFound('Operation not found')
            self._lock(db, row['device_id'])
            row = db.execute('SELECT * FROM device_operations WHERE id=?', (operation_id,)).fetchone()
            if row['state'] == 'sent':
                age = (datetime.now(timezone.utc) - datetime.fromisoformat(row['updated_at'])).total_seconds()
                if age < self.RESOLVE_AFTER_SECONDS:
                    raise Conflict('The terminal may still be working on this. Wait five minutes before clearing it')
            elif row['state'] != 'uncertain':
                raise Conflict('Only a request with no answer from the terminal can be cleared')
            if outcome == 'succeeded' and row['kind'] not in ('user_sync', 'enroll_face', 'enroll_finger', 'enroll_card'):
                raise Conflict('This kind of request can only be cleared as not done')
            moment = now()
            note = ('Marked as done by an administrator; the terminal did not confirm it' if outcome == 'succeeded'
                    else 'Cleared by an administrator; the terminal did not confirm it')
            db.execute('UPDATE device_operations SET state=?,result=?,updated_at=? WHERE id=?', (outcome, note, moment, operation_id))
            if row['kind'] == 'user_sync':
                current = db.execute('SELECT device_version AS version FROM employees WHERE id=?', (row['employee_id'],)).fetchone()
                sync_state = outcome if current and current['version'] == row['employee_version'] else 'stale'
                db.execute('UPDATE employee_devices SET sync_state=? WHERE device_id=? AND employee_id=?',
                           (sync_state, row['device_id'], row['employee_id']))
            if row['kind'] in ('face_read', 'face_write'):
                db.execute("UPDATE face_copies SET state='failed',result='Cleared by the administrator',updated_at=? "
                           "WHERE (read_operation=? OR write_operation=?) AND state NOT IN ('succeeded','failed')",
                           (moment, operation_id, operation_id))
            self._audit(db, 'operation.resolved', row['device_id'], f"{operation_id} {row['kind']} was={row['state']} as={outcome}")
        return {'state': outcome}
