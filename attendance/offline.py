"""Outbound-only device discovery and explicit employee reconciliation.

PUSH events provide IDs/references, not names or a complete device user list.
No inbound device access or biometric download is used by this feature.
"""
import json
import secrets
from .errors import Conflict, NotFound
from .management import identifier, only


class OfflineStorage:
    def _pending_device_operation(self, db, device_id):
        row = db.execute("SELECT * FROM device_operations WHERE device_id=? AND state IN ('queued','sent','uncertain')",
                         (device_id,)).fetchone()
        if row:
            return row, False
        row = db.execute("SELECT * FROM device_settings_jobs WHERE device_id=? AND state IN ('queued','sent','uncertain')",
                         (device_id,)).fetchone()
        return row, bool(row)

    def configure_offline(self, device_id, payload):
        from .store import now
        only(payload, ('enabled',))
        enabled = payload.get('enabled')
        if type(enabled) is not bool:
            raise ValueError('enabled must be a boolean')
        with self.connect() as db:
            terminal = self._lock(db, device_id)
            device = db.execute('SELECT * FROM matrix_devices WHERE device_id=?', (device_id,)).fetchone()
            if not device:
                raise NotFound('Matrix terminal not found')
            if device['intake_paused_until'] and device['intake_paused_until'] > now():
                raise Conflict('Resume the offline test before changing device enrolment settings')
            pending, _ = self._pending_device_operation(db, device_id)
            if pending:
                raise Conflict('Resolve the unfinished terminal operation first')
            if not device['commands_enabled']:
                raise Conflict('Enable terminal commands before configuring local enrolment')
            job = secrets.token_hex(16)
            moment = now()
            fields = {'config-id': 4, 'enroll-on-device': int(enabled), 'enroll-using': 0,
                      'enroll-mode': 7 if device['device_type'] == 8 else 2}
            db.execute('INSERT INTO device_settings_jobs(id,device_id,kind,state,parameters,created_at,updated_at) '
                       'VALUES(?,?,?,?,?,?,?)', (job, device_id, 'offline_setup', 'queued', json.dumps(fields), moment, moment))
            db.execute('UPDATE matrix_devices SET offline_registration=? WHERE device_id=?', (int(enabled), device_id))
            self._audit(db, 'offline.configuration_requested', device_id, job)
        return {'id': job, 'state': 'queued', 'enabled': enabled}

    def connection_mode(self, device_id, mode):
        if mode not in ('lan', 'internet'):
            raise ValueError('connection_mode must be lan or internet')
        with self.connect() as db:
            self._lock(db, device_id)
            row = db.execute('SELECT device_id FROM matrix_devices WHERE device_id=?', (device_id,)).fetchone()
            if not row:
                raise NotFound('Matrix terminal not found')
            db.execute('UPDATE matrix_devices SET connection_mode=? WHERE device_id=?', (mode, device_id))
            self._audit(db, 'matrix.connection_mode', device_id, mode)
        return {'connection_mode': mode, 'https_required': mode == 'internet'}

    def settings_jobs(self, device_id=''):
        with self.connect() as db:
            from .accounts import scope_sql
            scope, scope_params = scope_sql('d.site')
            rows = db.execute("SELECT j.id,j.device_id,j.kind,j.state,j.result,j.created_at,j.updated_at FROM device_settings_jobs j "
                              "JOIN devices d ON d.id=j.device_id WHERE (?='' OR j.device_id=?)" + scope +
                              " ORDER BY j.created_at DESC,j.id DESC LIMIT 100",
                              (device_id, device_id, *scope_params)).fetchall()
        return [dict(row) for row in rows]

    def offline_registrations(self, status='pending', after='', limit=100, device_id=''):
        if status not in ('pending', 'imported', 'conflict', 'all') or not 1 <= limit <= 200:
            raise ValueError('Invalid offline registration filter')
        from .accounts import scope_sql
        scope, scope_params = scope_sql('d.site')
        with self.connect() as db:
            rows = db.execute('SELECT r.*,d.name AS device_name,d.site FROM offline_registrations r '
                "JOIN devices d ON r.device_id=d.id WHERE (?='all' OR r.status=?) AND r.id>? "
                "AND (?='' OR r.device_id=?)" + scope + " ORDER BY r.id LIMIT ?",
                (status, status, after, device_id, device_id, *scope_params, limit + 1)).fetchall()
        return {'items': [dict(row) for row in rows[:limit]],
                'next': rows[limit - 1]['id'] if len(rows) > limit else None}

    def _discover_offline_user(self, db, device_id, event_id, code, fields, moment):
        if code not in (101, 405):
            return False
        if db.execute('SELECT event_id FROM offline_registration_events WHERE device_id=? AND event_id=?',
                      (device_id, event_id)).fetchone():
            return False
        db.execute('INSERT INTO offline_registration_events VALUES(?,?)', (device_id, event_id))
        raw_reference = fields.get('field-1', '')
        if not str(raw_reference).isdigit() or not 1 <= int(raw_reference) <= 99999999:
            return False
        reference = int(raw_reference)
        user_id = fields.get('field-5', '')
        if not isinstance(user_id, str) or len(user_id) > 200:
            return False
        old = db.execute('SELECT * FROM offline_registrations WHERE device_id=? AND reference_id=?',
                         (device_id, reference)).fetchone()
        assigned = db.execute('SELECT * FROM employee_devices WHERE device_id=? AND reference_id=?',
                              (device_id, reference)).fetchone()
        different_reference = db.execute('SELECT reference_id FROM employee_devices WHERE device_id=? AND terminal_user_id=?',
                                         (device_id, user_id)).fetchone() if user_id else None
        other_discovery = db.execute('SELECT id,reference_id FROM offline_registrations WHERE device_id=? AND terminal_user_id=? '
                                     'AND reference_id<>?', (device_id, user_id, reference)).fetchone() if user_id else None
        conflict = bool((assigned and user_id and assigned['terminal_user_id'] != user_id)
                        or (different_reference and different_reference['reference_id'] != reference) or other_discovery
                        or (old and old['terminal_user_id'] and user_id and old['terminal_user_id'] != user_id))
        state = 'conflict' if conflict else 'imported' if assigned else 'pending'
        if other_discovery:
            db.execute("UPDATE offline_registrations SET status='conflict' WHERE id=?", (other_discovery['id'],))
        if old:
            state = 'conflict' if old['status'] == 'conflict' else state
            linked_employee = assigned['employee_id'] if assigned and not conflict else old['employee_id']
            db.execute('UPDATE offline_registrations SET terminal_user_id=?,status=?,employee_id=?,last_seen=?,event_count=event_count+1,'
                       'last_event_code=? WHERE id=?',
                       (old['terminal_user_id'] or user_id, state, linked_employee, moment, code, old['id']))
        else:
            db.execute('INSERT INTO offline_registrations VALUES(?,?,?,?,?,?,?,?,?,?)',
                       (secrets.token_hex(16), device_id, reference, user_id, state,
                        assigned['employee_id'] if assigned and not conflict else None, moment, moment, 1, code))
            self._audit(db, 'offline.user_discovered', device_id, 'reference=' + str(reference))
        return True

    def scan_offline_events(self, device_id):
        from .store import now
        with self.connect() as db:
            self._lock(db, device_id)
            device = db.execute('SELECT * FROM matrix_devices WHERE device_id=?', (device_id,)).fetchone()
            if not device or not device['offline_registration']:
                raise Conflict('Enable offline registration before scanning retained events')
            rows = db.execute('SELECT m.* FROM matrix_events m LEFT JOIN offline_registration_events r '
                'ON m.device_id=r.device_id AND m.event_id=r.event_id '
                'WHERE m.device_id=? AND m.event_code IN (101,405) AND r.event_id IS NULL '
                'ORDER BY m.delivery_id LIMIT 1000', (device_id,)).fetchall()
            discovered = sum(self._discover_offline_user(db, device_id, row['event_id'], row['event_code'],
                             json.loads(row['fields']), now()) for row in rows)
            self._audit(db, 'offline.events_scanned', device_id, str(discovered))
        return {'processed': len(rows), 'discovered_events': discovered, 'batch_full': len(rows) == 1000}

    def import_offline_user(self, discovery_id, payload):
        from .store import now, required
        only(payload, ('action', 'employee_id', 'name', 'site', 'terminal_user_id'))
        action = payload.get('action')
        if action not in ('create', 'link'):
            raise ValueError('Choose create or link explicitly')
        employee_id = identifier(payload.get('employee_id'), 'Employee ID')
        with self.connect() as db:
            row = db.execute('SELECT * FROM offline_registrations WHERE id=?', (discovery_id,)).fetchone()
            if not row:
                raise NotFound('Offline registration not found')
            self._lock(db, row['device_id'])
            row = db.execute('SELECT * FROM offline_registrations WHERE id=?', (discovery_id,)).fetchone()
            if row['status'] != 'pending':
                raise Conflict('Only a pending registration can be imported; inspect conflicts separately')
            user_id = identifier(row['terminal_user_id'] or payload.get('terminal_user_id'), 'Terminal user ID', 15)
            if payload.get('terminal_user_id') and payload['terminal_user_id'] != user_id:
                raise Conflict('Terminal user ID conflicts with the received event')
            existing = db.execute('SELECT * FROM employees WHERE id=?', (employee_id,)).fetchone()
            moment = now()
            if action == 'create':
                if existing:
                    raise Conflict('Employee ID already exists; choose Link existing employee explicitly')
                name = required(payload.get('name'), 'name')
                site = required(payload.get('site'), 'site')
                db.execute('INSERT INTO employees(id,name,site,active,version,created_at,updated_at) VALUES(?,?,?,?,?,?,?)', (employee_id, name, site, 1, 1, moment, moment))
                # Scoped lists read employee_sites; without this row site-limited staff could not see the person.
                db.execute('INSERT INTO employee_sites(employee_id,site) SELECT ?,? WHERE EXISTS (SELECT 1 FROM sites WHERE name=?)',
                           (employee_id, site, site))
                self._audit(db, 'employee.imported', row['device_id'], employee_id)
            elif not existing:
                raise NotFound('Employee not found')
            if db.execute('SELECT employee_id FROM employee_devices WHERE device_id=? AND '
                          '(employee_id=? OR terminal_user_id=? OR reference_id=?)',
                          (row['device_id'], employee_id, user_id, row['reference_id'])).fetchone():
                raise Conflict('This employee or terminal identity already has an assignment')
            db.execute('INSERT INTO employee_devices(device_id,employee_id,terminal_user_id,reference_id,sync_state) '
                       'VALUES(?,?,?,?,?)', (row['device_id'], employee_id, user_id, row['reference_id'], 'device_created'))
            db.execute("UPDATE offline_registrations SET status='imported',employee_id=?,terminal_user_id=? WHERE id=?",
                       (employee_id, user_id, discovery_id))
            self._audit(db, 'offline.user_imported', row['device_id'], employee_id)
        return {'employee_id': employee_id, 'status': 'imported', 'device_changed': False}

    def note_sequence_problem(self, device_id):
        with self.connect() as db:
            self._lock(db, device_id)
            row = db.execute('SELECT recovery_status FROM matrix_devices WHERE device_id=?', (device_id,)).fetchone()
            if row and row['recovery_status'] != 'sequence_review_required':
                db.execute("UPDATE matrix_devices SET recovery_status='sequence_review_required' WHERE device_id=?", (device_id,))
                self._audit(db, 'matrix.sequence_review_required', device_id, 'Conflicting or unseen backwards sequence rejected; not acknowledged')

    def offline_test(self, device_id, paused):
        from datetime import datetime, timedelta, timezone
        from .store import now
        if type(paused) is not bool:
            raise ValueError('paused must be a boolean')
        with self.connect() as db:
            self._lock(db, device_id)
            device = db.execute('SELECT * FROM matrix_devices WHERE device_id=?', (device_id,)).fetchone()
            if not device:
                raise NotFound('Matrix terminal not found')
            if paused:
                if self._pending_device_operation(db, device_id)[0]:
                    raise Conflict('Wait for unfinished device operations before starting an offline test')
                job = db.execute('SELECT state,parameters FROM device_settings_jobs WHERE device_id=? '
                                 'ORDER BY created_at DESC,id DESC LIMIT 1', (device_id,)).fetchone()
                if not device['offline_registration'] or not job or job['state'] != 'succeeded' or not json.loads(job['parameters'])['enroll-on-device']:
                    raise Conflict('First apply local enrolment and wait for the terminal to confirm success')
            until = (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat(timespec='microseconds') if paused else None
            db.execute('UPDATE matrix_devices SET intake_paused_until=? WHERE device_id=?', (until, device_id))
            self._audit(db, 'offline.test_paused' if paused else 'offline.test_resumed', device_id, until or now())
        return {'paused': paused, 'resume_at': until, 'automatic_timeout_seconds': 600 if paused else 0}
