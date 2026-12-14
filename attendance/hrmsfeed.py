"""Read-only punch feed for the HRMS (PeoplePro). Contract and decisions: docs/HRMS_FEED.md.

The HRMS pulls `GET /hrms/punches?from=YYYY-MM-DD&to=YYYY-MM-DD` with Basic auth. Omnis serves each
punch with the employee it was first matched to (freeze-on-match) and the terminal it came from.
"""
import hashlib
import hmac
import ipaddress
import json
import re
import secrets
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .errors import NotFound

IST = ZoneInfo('Asia/Kolkata')
MAX_SPAN_DAYS = 366
MAX_LIMIT = 20000
USERNAME = 'peoplepro'


def _digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def parse_networks(value):
    """Comma/space separated IPv4 addresses or CIDRs the feed may be read from. At least one is required."""
    if not isinstance(value, str):
        raise ValueError('Enter the address of the HRMS server, for example 192.168.0.215')
    networks = []
    for entry in [e for e in re.split(r'[\s,]+', value.strip()) if e]:
        try:
            network = ipaddress.ip_network(entry, strict=False)
        except ValueError:
            raise ValueError(f'{entry!r} is not an IP address or network such as 192.168.0.215') from None
        if network.version != 4 or network.prefixlen < 24:
            raise ValueError('Allowed addresses must be IPv4 and no wider than a /24 network')
        networks.append(network)
    if not 1 <= len(networks) <= 8:
        raise ValueError('Enter between one and eight allowed addresses')
    return networks


def _ist(value):
    return datetime.fromisoformat(value).astimezone(IST).replace(microsecond=0).isoformat()


def _day(value, name):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        raise ValueError(f'{name} must be a date like 2026-12-14')
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError(f'{name} is not a real date') from None


class HrmsFeed:
    """Store mixin."""

    # ------------------------------------------------------------------ feed account (Owners)
    def feed_account(self):
        with self.connect() as db:
            row = db.execute('SELECT username,allowed_networks,enabled,created_at,rotated_at,last_used_at,last_used_ip '
                             'FROM hrms_feed_account WHERE id=1').fetchone()
            waiting = self._feed_waiting(db)
        return {'configured': bool(row), **(dict(row) if row else {}), 'enabled': bool(row and row['enabled']),
                'waiting_for_employee': waiting}

    def feed_account_issue(self, payload):
        """Create the feed login or replace its password. The password is returned once and never stored."""
        from .store import now
        if set(payload) - {'allowed_networks'}:
            raise ValueError('Unexpected field')
        networks = ', '.join(str(n) if n.prefixlen < 32 else str(n.network_address) for n in parse_networks(payload.get('allowed_networks')))
        password, moment = secrets.token_urlsafe(36), now()
        with self.connect() as db:
            old = db.execute('SELECT created_at FROM hrms_feed_account WHERE id=1').fetchone()
            db.execute('DELETE FROM hrms_feed_account WHERE id=1')
            db.execute('INSERT INTO hrms_feed_account(id,username,token_hash,allowed_networks,enabled,created_at,rotated_at) VALUES(1,?,?,?,1,?,?)',
                       (USERNAME, _digest(password), networks, old['created_at'] if old else moment, moment))
            self._audit(db, 'hrms_feed.password_replaced' if old else 'hrms_feed.created', '', f'allowed={networks}')
        return {'username': USERNAME, 'password': password, 'allowed_networks': networks}

    def feed_account_update(self, payload):
        if set(payload) - {'allowed_networks', 'enabled'} or not payload:
            raise ValueError('Unexpected field')
        with self.connect() as db:
            row = db.execute('SELECT * FROM hrms_feed_account WHERE id=1').fetchone()
            if not row:
                raise NotFound('The HRMS feed login has not been created yet')
            networks, enabled = row['allowed_networks'], row['enabled']
            if 'allowed_networks' in payload:
                networks = ', '.join(str(n) if n.prefixlen < 32 else str(n.network_address) for n in parse_networks(payload['allowed_networks']))
            if 'enabled' in payload:
                if type(payload['enabled']) is not bool:
                    raise ValueError('enabled must be true or false')
                enabled = int(payload['enabled'])
            db.execute('UPDATE hrms_feed_account SET allowed_networks=?,enabled=? WHERE id=1', (networks, enabled))
            self._audit(db, 'hrms_feed.updated', '', f'allowed={networks} enabled={bool(enabled)}')
        return self.feed_account()

    def feed_account_delete(self):
        with self.connect() as db:
            db.execute('DELETE FROM hrms_feed_account WHERE id=1')
            self._audit(db, 'hrms_feed.removed', '', '')
        return {'configured': False}

    def feed_authenticate(self, username, password, source):
        """True only for the enabled feed login, from an allowed address. Constant-time on the secret."""
        with self.connect() as db:
            row = db.execute('SELECT * FROM hrms_feed_account WHERE id=1').fetchone()
        supplied = _digest(password if isinstance(password, str) else '')
        good = hmac.compare_digest(supplied, row['token_hash'] if row else _digest('no-account'))
        if not row or not good or not hmac.compare_digest(username or '', row['username']) or not row['enabled']:
            return False
        try:
            address = ipaddress.ip_address(source)
        except ValueError:
            return False
        return any(address in network for network in parse_networks(row['allowed_networks']))

    # ------------------------------------------------------------------ matching
    @staticmethod
    def _window(first, last):
        """UTC ISO bounds [lower, upper) for inclusive IST dates."""
        lower = datetime.combine(first, datetime.min.time(), IST).astimezone(timezone.utc)
        upper = datetime.combine(last + timedelta(days=1), datetime.min.time(), IST).astimezone(timezone.utc)
        return lower.isoformat(timespec='microseconds'), upper.isoformat(timespec='microseconds')

    def _feed_freeze(self, db, lower, upper, moment):
        """Give every not-yet-matched terminal punch in the window its employee, if one can be resolved now.

        Same rule as the attendance report: the terminal user ID when the event carries one, otherwise
        the terminal's reference number, looked up in the person's assignment to THAT terminal.
        Once set, feed_employee_id is never changed (the UPDATE only touches NULL rows).
        """
        rows = db.execute("SELECT p.id,p.device_id,p.employee_id,me.fields FROM punches p JOIN devices d ON d.id=p.device_id "
                          "LEFT JOIN matrix_events me ON me.device_id=p.device_id AND me.event_id=p.event_id "
                          "WHERE d.source='matrix' AND p.feed_employee_id IS NULL AND p.occurred_at>=? AND p.occurred_at<? "
                          "ORDER BY p.id LIMIT 50000", (lower, upper)).fetchall()
        if not rows:
            return 0
        by_user, by_reference = {}, {}
        for a in db.execute('SELECT device_id,employee_id,terminal_user_id,reference_id FROM employee_devices').fetchall():
            by_user[(a['device_id'], a['terminal_user_id'])] = a['employee_id']
            by_reference[(a['device_id'], str(a['reference_id']))] = a['employee_id']
        matched = 0
        for row in rows:
            try:
                fields = json.loads(row['fields']) if row['fields'] else {}
            except ValueError:
                fields = {}
            terminal_user = fields.get('field-5') or ''
            employee = by_user.get((row['device_id'], row['employee_id'])) if terminal_user else \
                by_reference.get((row['device_id'], str(fields.get('field-1', ''))))
            if employee:
                db.execute('UPDATE punches SET feed_employee_id=?,feed_matched_at=? WHERE id=? AND feed_employee_id IS NULL',
                           (employee, moment, row['id']))
                matched += 1
        return matched

    def _feed_waiting(self, db, lower=None, upper=None):
        clause, values = '', ()
        if lower:
            clause, values = ' AND p.occurred_at>=? AND p.occurred_at<?', (lower, upper)
        return db.execute("SELECT COUNT(*) AS n FROM punches p JOIN devices d ON d.id=p.device_id "
                          "WHERE d.source='matrix' AND p.feed_employee_id IS NULL" + clause, values).fetchone()['n']

    # ------------------------------------------------------------------ the feed
    def feed_punches(self, first, last, limit=None, after_index=None, source=''):
        from .store import now
        first, last = _day(first, 'from'), _day(last, 'to')
        if last < first:
            raise ValueError('to must not be before from')
        if (last - first).days + 1 > MAX_SPAN_DAYS:
            raise ValueError(f'The date range may cover at most {MAX_SPAN_DAYS} days')
        if limit is not None and not 1 <= limit <= MAX_LIMIT:
            raise ValueError(f'limit must be between 1 and {MAX_LIMIT}')
        if after_index is not None and after_index < 0:
            raise ValueError('after_index must not be negative')
        lower, upper = self._window(first, last)
        moment = now()
        with self.connect() as db:
            self._feed_freeze(db, lower, upper, moment)
            query = ("SELECT p.id,p.feed_employee_id,p.occurred_at,p.received_at,p.device_id,d.name FROM punches p "
                     "JOIN devices d ON d.id=p.device_id WHERE d.source='matrix' AND p.feed_employee_id IS NOT NULL "
                     "AND p.occurred_at>=? AND p.occurred_at<? AND p.id>? ORDER BY p.id")
            values = [lower, upper, after_index or 0]
            if limit is not None:
                query += ' LIMIT ?'
                values.append(limit + 1)
            rows = db.execute(query, tuple(values)).fetchall()
            more = limit is not None and len(rows) > limit
            rows = rows[:limit] if more else rows
            withheld = self._feed_waiting(db, lower, upper)
            db.execute('UPDATE hrms_feed_account SET last_used_at=?,last_used_ip=? WHERE id=1', (moment, source[:64]))
            self._audit(db, 'hrms_feed.read', '', f'from={first} to={last} rows={len(rows)} withheld={withheld} source={source}', who='hrms-feed')
        return {'punches': [{'index': r['id'], 'emp_id': r['feed_employee_id'], 'punch_time': _ist(r['occurred_at']),
                             'terminal_id': r['device_id'], 'terminal_name': re.sub(r'[\x00-\x1f\x7f]', ' ', r['name'] or ''),
                             'received_at': _ist(r['received_at'])} for r in rows],
                'next_index': rows[-1]['id'] if more else None,
                'generated_at': _ist(moment), 'withheld': withheld}
