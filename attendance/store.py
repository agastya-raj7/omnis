"""Durable pilot storage. All times are canonical UTC ISO timestamps."""
import hashlib
import re
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def timestamp(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("occurred_at must include a timezone offset")
    return parsed.astimezone(timezone.utc).isoformat(timespec="microseconds")


def required(value, name, limit=200):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"{name} must be a nonempty string of at most {limit} characters")
    return value.strip()


from .management import Management
from .matrix import MatrixStorage
from .faces import FaceLibrary
from .offline import OfflineStorage
from .reports import Reports
from .accounts import Accounts
from .imports import Imports
from .hrmsfeed import HrmsFeed


class Store(Management, MatrixStorage, FaceLibrary, OfflineStorage, Reports, Accounts, Imports, HrmsFeed):
    def __init__(self, path):
        self.path = str(path)
        self.pool = None
        if self.path.startswith('postgresql://'):
            from psycopg_pool import ConnectionPool
            from .postgres import row_factory
            self.pool = ConnectionPool(self.path, min_size=1, max_size=10,
                                       kwargs={'row_factory': row_factory}, open=True)
            self.pool.wait(timeout=30)
            from .migrate import apply
            from .postgres import Connection
            with self.pool.connection() as db:
                apply(Connection(db), postgres=True)
            return
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
        from .migrate import apply
        with self.connect() as db:
            apply(db)

    @contextmanager
    def connect(self):
        if self.pool is not None:
            from .postgres import Connection
            with self.pool.connection() as db:
                yield Connection(db)
            return
        db = sqlite3.connect(self.path, timeout=20)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        try:
            with db:
                yield db
        finally:
            db.close()

    def register(self, payload):
        fields = {k: required(payload.get(k), k) for k in ('id','name','site')}
        if not re.fullmatch(r'[A-Za-z0-9._-]{1,80}', fields['id']):
            raise ValueError('id must contain 1–80 letters, digits, dots, underscores or hyphens')
        # Real terminals must be added through the future verified Matrix adapter.
        if payload.get('source', 'simulator') != 'simulator':
            raise ValueError("Matrix adapter not implemented; only simulator devices can be registered")
        threshold = payload.get('offline_seconds', 300)
        if type(threshold) is not int or not 30 <= threshold <= 86400:
            raise ValueError("offline_seconds must be between 30 and 86400")
        token = secrets.token_urlsafe(32)
        with self.connect() as db:
            db.execute('INSERT INTO devices VALUES (?,?,?,?,?,?,?,?,?,?,?)', (
                fields['id'], fields['name'], fields['site'],
                required(payload.get('model', 'Simulator'), 'model'),
                required(payload.get('firmware', 'n/a'), 'firmware'), 'simulator',
                hashlib.sha256(token.encode()).hexdigest(), now(), None, None, threshold))
            db.execute('INSERT INTO audit(at,action,device_id,detail) VALUES(?,?,?,?)',
                       (now(), 'device.registered', fields['id'], 'source=simulator'))
        return {**fields, 'token': token, 'source': 'simulator'}

    def authenticate_device(self, device_id, token):
        with self.connect() as db:
            row = db.execute('SELECT token_hash FROM devices WHERE id=?', (device_id,)).fetchone()
        return bool(row and secrets.compare_digest(row[0], hashlib.sha256(token.encode()).hexdigest()))

    def ingest(self, device_id, payload, raw_body):
        events = payload.get('events')
        if not isinstance(events, list) or len(events) > 500:
            raise ValueError('events must be a list of at most 500 records; an empty list is a heartbeat')
        normalized = []
        for item in events:
            if not isinstance(item, dict):
                raise ValueError('each event must be an object')
            direction = item.get('direction', 'UNKNOWN')
            if direction not in ('IN', 'OUT', 'UNKNOWN'):
                raise ValueError('direction must be IN, OUT or UNKNOWN')
            normalized.append((required(item.get('event_id'), 'event_id'),
                required(item.get('employee_id'), 'employee_id'),
                timestamp(required(item.get('occurred_at'), 'occurred_at')), direction))
        accepted = duplicates = 0
        with self.connect() as db:
            if self.pool is None:
                db.execute('BEGIN IMMEDIATE')
            lock = ' FOR UPDATE' if self.pool is not None else ''
            device = db.execute('SELECT * FROM devices WHERE id=?' + lock, (device_id,)).fetchone()
            if not device or device['source'] != 'simulator':
                raise ValueError('not a simulator device')
            received = now()
            delivery_id = db.execute('INSERT INTO deliveries(device_id,received_at,raw_body) VALUES(?,?,?) RETURNING id',
                                     (device_id, received, raw_body)).fetchone()[0]
            # One lookup and one bulk insert per batch, rather than two DB round trips per punch.
            existing = {}
            if normalized:
                event_ids = list({event[0] for event in normalized})
                placeholders = ','.join('?' for _ in event_ids)
                rows = db.execute('SELECT event_id,employee_id,occurred_at,direction FROM punches '
                                  f'WHERE device_id=? AND event_id IN ({placeholders})',
                                  (device_id, *event_ids)).fetchall()
                existing = {row['event_id']: (row['employee_id'], row['occurred_at'], row['direction']) for row in rows}
            pending = []
            last = device['last_punch']
            for event_id, employee, occurred, direction in normalized:
                contents = (employee, occurred, direction)
                if event_id in existing:
                    if existing[event_id] != contents:
                        raise ValueError(f'event_id conflict: {event_id}; batch rolled back')
                    duplicates += 1
                    continue
                existing[event_id] = contents
                pending.append((device_id, event_id, employee, occurred, direction, received, delivery_id))
                last = max(last, occurred) if last else occurred
                accepted += 1
            if pending:
                db.executemany('INSERT INTO punches(device_id,event_id,employee_id,occurred_at,direction,received_at,delivery_id) '
                               'VALUES(?,?,?,?,?,?,?)', pending)
            db.execute('UPDATE deliveries SET accepted=?,duplicates=? WHERE id=?', (accepted, duplicates, delivery_id))
            db.execute('UPDATE devices SET last_seen=?,last_punch=? WHERE id=?', (received, last, device_id))
        # Returning success happens only after the transaction commits.
        return {'accepted': accepted, 'duplicates': duplicates, 'delivery_id': delivery_id}

    def devices(self):
        with self.connect() as db:
            from .accounts import scope_sql
            scope, scope_params = scope_sql('site')
            rows = db.execute('SELECT id,name,site,model,firmware,source,created_at,last_seen,last_punch,offline_seconds FROM devices '
                              'WHERE 1=1' + scope + ' ORDER BY site,name', tuple(scope_params)).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            age = (datetime.now(timezone.utc) - datetime.fromisoformat(row['last_seen'])).total_seconds() if row['last_seen'] else None
            item['status'] = 'never_seen' if age is None else ('offline' if age > row['offline_seconds'] else 'online')
            result.append(item)
        return result

    def _identity_sql(self):
        """Joins mapping a punch to its Omnis employee, exactly as reports do.

        Matrix punches resolve through the event's actual field-5 terminal user,
        or its field-1 reference when field-5 was not supplied; never by guessing.
        """
        if self.pool:
            reference = "(me.fields::json->>'field-1')"
            terminal_user = "(me.fields::json->>'field-5')"
        else:
            reference = "json_extract(me.fields, '$.\"field-1\"')"
            terminal_user = "json_extract(me.fields, '$.\"field-5\"')"
        return f''' LEFT JOIN matrix_events me ON d.source='matrix' AND me.device_id=p.device_id AND me.event_id=p.event_id
            LEFT JOIN employee_devices ed ON d.source='matrix' AND ed.device_id=p.device_id AND (
              (COALESCE({terminal_user},'')<>'' AND ed.terminal_user_id=p.employee_id)
              OR (COALESCE({terminal_user},'')='' AND CAST(ed.reference_id AS TEXT)={reference}))
            LEFT JOIN employees em ON em.id=ed.employee_id
            LEFT JOIN employees es ON d.source='simulator' AND es.id=p.employee_id'''

    @staticmethod
    def _ist_bounds(start='', end=''):
        """Inclusive Asia/Kolkata calendar dates converted to a UTC [lower, upper) range."""
        from datetime import date, time, timedelta
        from zoneinfo import ZoneInfo
        zone, utc = ZoneInfo('Asia/Kolkata'), ZoneInfo('UTC')
        try:
            first = date.fromisoformat(start) if start else None
            last = date.fromisoformat(end) if end else None
        except (TypeError, ValueError):
            raise ValueError('start and end must be dates in YYYY-MM-DD format') from None
        if first and last and last < first:
            raise ValueError('end must not be before start')
        lower = datetime.combine(first, time.min, zone).astimezone(utc).isoformat(timespec='microseconds') if first else None
        upper = datetime.combine(last + timedelta(days=1), time.min, zone).astimezone(utc).isoformat(timespec='microseconds') if last else None
        return lower, upper

    def punches(self, device_id='', employee_id='', limit=100, before=None, start='', end='', omnis_employee_id=''):
        clauses, params = [], []
        for field, value in [('device_id', device_id), ('employee_id', employee_id)]:
            if value:
                clauses.append(f'p.{field}=?')
                params.append(value)
        if before is not None:
            clauses.append('p.id < ?')
            params.append(before)
        lower, upper = self._ist_bounds(start, end)
        if lower:
            clauses.append('p.occurred_at>=?'); params.append(lower)
        if upper:
            clauses.append('p.occurred_at<?'); params.append(upper)
        with self.connect() as db:
            if omnis_employee_id:
                if not isinstance(omnis_employee_id, str) or len(omnis_employee_id) > 80:
                    raise ValueError('Invalid employee filter')
                # Narrow by raw identifiers first (indexed), then require the exact resolved mapping.
                candidates = {omnis_employee_id}
                for row in db.execute('SELECT terminal_user_id,reference_id FROM employee_devices WHERE employee_id=?',
                                      (omnis_employee_id,)).fetchall():
                    candidates.update((row['terminal_user_id'], str(row['reference_id'])))
                candidates = sorted(candidates)
                clauses.append('p.employee_id IN (' + ','.join('?' for _ in candidates) + ')')
                params.extend(candidates)
                clauses.append('COALESCE(em.id,es.id)=?')
                params.append(omnis_employee_id)
            from .accounts import scope_sql
            scope, scope_params = scope_sql('d.site', 'em.contractor_name')
            where = ' WHERE 1=1' + ''.join(' AND ' + c for c in clauses) + scope
            params.extend(scope_params)
            rows = db.execute('SELECT p.*,d.site,d.source,d.name AS device_name,'
                              'COALESCE(em.id,es.id) AS omnis_employee_id,COALESCE(em.name,es.name) AS employee_name '
                              'FROM punches p JOIN devices d ON p.device_id=d.id' + self._identity_sql()
                              + where + ' ORDER BY p.id DESC LIMIT ?', (*params, limit)).fetchall()
        return [dict(row) for row in rows]

    def today_overview(self):
        """Counts for the current Asia/Kolkata day across all terminals."""
        from zoneinfo import ZoneInfo
        today = datetime.now(ZoneInfo('Asia/Kolkata')).date().isoformat()
        lower, upper = self._ist_bounds(today, today)
        from .accounts import scope_sql
        scope, scope_params = scope_sql('d.site', 'em.contractor_name')
        with self.connect() as db:
            row = db.execute('SELECT COUNT(*) AS punches,'
                             'COUNT(DISTINCT COALESCE(em.id,es.id)) AS employees,'
                             "COUNT(DISTINCT CASE WHEN COALESCE(em.id,es.id) IS NULL THEN p.device_id || ':' || p.employee_id END) AS unknown_people,"
                             "SUM(CASE WHEN p.direction='IN' THEN 1 ELSE 0 END) AS in_count,"
                             "SUM(CASE WHEN p.direction='OUT' THEN 1 ELSE 0 END) AS out_count "
                             'FROM punches p JOIN devices d ON p.device_id=d.id' + self._identity_sql()
                             + ' WHERE p.occurred_at>=? AND p.occurred_at<?' + scope, (lower, upper, *scope_params)).fetchone()
        result = {key: int(row[key] or 0) for key in ('punches', 'employees', 'unknown_people', 'in_count', 'out_count')}
        return {'date': today, 'timezone': 'Asia/Kolkata', **result}

    def summary(self):
        with self.connect() as db:
            return { 'punches': db.execute('SELECT COUNT(*) FROM punches').fetchone()[0],
                     'deliveries': db.execute('SELECT COUNT(*) FROM deliveries').fetchone()[0],
                     'duplicates': db.execute('SELECT COALESCE(SUM(duplicates),0) FROM deliveries').fetchone()[0] }

    def audits(self):
        with self.connect() as db:
            return [dict(r) for r in db.execute('SELECT * FROM audit ORDER BY id DESC LIMIT 100')]
