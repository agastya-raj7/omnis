"""Named user accounts, roles, site scope, sessions and TOTP two-factor sign-in.

Every portal request runs as a Principal (contextvar CURRENT). Store queries read
the principal's site/contractor scope through scope_sql(); None means unrestricted
(internal callers, tests and the Owner).
"""
import base64
import contextvars
import hashlib
import hmac
import json
import re
import secrets
import struct
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from .errors import Conflict, NotFound


class RateLimited(Exception):
    """Asked again too soon; .wait is the number of seconds to wait."""

    def __init__(self, message, wait):
        super().__init__(message)
        self.wait = wait

ROLES = {
    'owner': 'Owner',
    'terminal_manager': 'Terminal Manager',
    'hr_admin': 'HR Admin',
    'enrolment_operator': 'Enrolment Operator',
    'viewer': 'Viewer',
}
ALL_PERMISSIONS = frozenset({
    'dashboard.view', 'employees.view', 'employees.edit', 'employees.delete', 'enrolment.run', 'faces.copy', 'offline.import',
    'terminals.view', 'terminals.manage', 'punches.view', 'reports.view', 'data.export',
    'users.manage', 'sites.manage', 'settings.manage', 'audit.view', 'system.manage'})
ROLE_PERMISSIONS = {
    'owner': ALL_PERMISSIONS,
    'terminal_manager': frozenset({'dashboard.view', 'terminals.view', 'terminals.manage', 'employees.view', 'punches.view'}),
    'hr_admin': frozenset({'dashboard.view', 'employees.view', 'employees.edit', 'enrolment.run', 'faces.copy',
                           'offline.import', 'terminals.view', 'punches.view', 'reports.view'}),
    'enrolment_operator': frozenset({'dashboard.view', 'employees.view', 'enrolment.run', 'faces.copy', 'terminals.view'}),
    'viewer': frozenset({'dashboard.view', 'terminals.view', 'punches.view', 'reports.view'}),
}
EXPORT_ROLES = ('hr_admin', 'viewer')  # data.export is a per-user switch for these roles; Owner always has it.
# Second sign-in step. Roles that manage users, settings or terminals (Owner, Terminal Manager) always
# use the authenticator app; the others may use an emailed code when an Owner allows the role in Settings.
EMAIL_CODE_ROLES = ('hr_admin', 'enrolment_operator', 'viewer')
MFA_METHODS = ('app', 'email', 'both')
EMAIL_CODE_SECONDS = 10 * 60
EMAIL_CODE_GAP_SECONDS = 60
EMAIL_CODES_PER_HOUR = 5

IDLE_SECONDS = 30 * 60
ABSOLUTE_SECONDS = 12 * 3600
PENDING_SECONDS = 10 * 60
MAX_FAILED_LOGINS = 5
LOCK_SECONDS = 15 * 60
KNOWN_IP_SECONDS = 30 * 24 * 3600  # an address counts as the user's own for 30 days after a full sign-in
SETUP_TOKEN_HOURS = 24
RESET_TOKEN_HOURS = 1
COMMON_PASSWORDS = {'password1234', 'password@123', 'parason@1234', 'parason12345', 'omnis1234567', 'qwerty123456',
                    'welcome@1234', 'admin@123456', '123456789012', 'india@123456', 'iloveyou1234'}


@dataclass(frozen=True)
class Principal:
    user_id: str
    email: str
    name: str
    role: str
    permissions: frozenset
    sites: frozenset | None = None   # None = every site
    contractor: str = ''
    session_id: str = ''
    via_token: bool = False
    extra: dict = field(default_factory=dict, compare=False, hash=False)

    def can(self, permission):
        return permission in self.permissions


CURRENT = contextvars.ContextVar('omnis_principal', default=None)


def actor():
    principal = CURRENT.get()
    return principal.email if principal else ''


def scope_sql(column, contractor_column=None):
    """SQL fragment (starting with ' AND ') limiting rows to the current principal's scope."""
    principal = CURRENT.get()
    if principal is None:
        return '', []
    sql, params = '', []
    if principal.sites is not None:
        if not principal.sites:
            return ' AND 1=0', []
        names = sorted(principal.sites)
        sql += f' AND {column} IN (' + ','.join('?' for _ in names) + ')'
        params += names
    if principal.contractor and contractor_column:
        sql += f' AND {contractor_column}=?'
        params.append(principal.contractor)
    return sql, params


def employee_scope_sql(id_column, contractor_column=None):
    """Like scope_sql, for employees: visible when ANY of their sites (employee_sites) is in scope."""
    principal = CURRENT.get()
    if principal is None:
        return '', []
    sql, params = '', []
    if principal.sites is not None:
        if not principal.sites:
            return ' AND 1=0', []
        names = sorted(principal.sites)
        sql += (f' AND EXISTS (SELECT 1 FROM employee_sites esc WHERE esc.employee_id={id_column} AND esc.site IN ('
                + ','.join('?' for _ in names) + '))')
        params += names
    if principal.contractor and contractor_column:
        sql += f' AND {contractor_column}=?'
        params.append(principal.contractor)
    return sql, params


def sites_allowed(sites):
    principal = CURRENT.get()
    return principal is None or principal.sites is None or any(site in principal.sites for site in sites)


def site_allowed(site):
    principal = CURRENT.get()
    return principal is None or principal.sites is None or site in principal.sites


def contractor_allowed(contractor):
    principal = CURRENT.get()
    return principal is None or not principal.contractor or contractor == principal.contractor


def now():
    return datetime.now(timezone.utc).isoformat(timespec='microseconds')


def later(seconds):
    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat(timespec='microseconds')


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


# ------------------------------------------------------------------ passwords
def hash_password(password):
    salt = secrets.token_bytes(16)
    n, r, p = 2 ** 14, 8, 1
    key = hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, dklen=32)
    return f'scrypt${n}${r}${p}${base64.b64encode(salt).decode()}${base64.b64encode(key).decode()}'


def verify_password(password, stored):
    try:
        scheme, n, r, p, salt, key = stored.split('$')
        if scheme != 'scrypt':
            return False
        actual = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(actual, base64.b64decode(key))
    except (ValueError, TypeError):
        return False


_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


def check_password_rules(password, email='', name=''):
    if not isinstance(password, str) or not 12 <= len(password) <= 128:
        raise ValueError('Password must be 12–128 characters long')
    lowered = password.lower()
    if lowered in COMMON_PASSWORDS or len(set(password)) < 5:
        raise ValueError('This password is too easy to guess; choose a longer, less common one')
    local = email.split('@')[0].lower() if email else ''
    if (local and len(local) >= 4 and local in lowered) or (name and name.lower().replace(' ', '') in lowered.replace(' ', '')):
        raise ValueError('Password must not contain your name or email')


# ------------------------------------------------------------------ secrets at rest
class Vault:
    """Encrypts stored secrets (TOTP seeds, SMTP password) with a key derived from ADMIN_TOKEN."""

    def __init__(self, server_secret):
        from cryptography.fernet import Fernet
        key = hashlib.sha256(b'omnis-settings-v1:' + server_secret.encode()).digest()
        self.fernet = Fernet(base64.urlsafe_b64encode(key))

    def seal(self, text):
        return self.fernet.encrypt(text.encode()).decode()

    def open(self, token):
        from cryptography.fernet import InvalidToken
        try:
            return self.fernet.decrypt(token.encode()).decode()
        except (InvalidToken, ValueError):
            raise RuntimeError('Stored secret cannot be decrypted; it was saved with a different ADMIN_TOKEN') from None


# ------------------------------------------------------------------ TOTP (RFC 6238, SHA-1, 30 s, 6 digits)
def new_totp_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip('=')


def totp_at(secret, step):
    key = base64.b32decode(secret + '=' * (-len(secret) % 8))
    mac = hmac.new(key, struct.pack('>Q', step), hashlib.sha1).digest()
    offset = mac[-1] & 0x0F
    return '%06d' % ((struct.unpack('>I', mac[offset:offset + 4])[0] & 0x7FFFFFFF) % 1000000)


def totp_match(secret, code, last_step, clock=time.time):
    """Return the matching time step (±1 window) newer than last_step, or None."""
    if not isinstance(code, str) or not re.fullmatch(r'[0-9]{6}', code):
        return None
    step = int(clock()) // 30
    for candidate in (step - 1, step, step + 1):
        if candidate > last_step and hmac.compare_digest(totp_at(secret, candidate), code):
            return candidate
    return None


def otpauth_uri(secret, email):
    from urllib.parse import quote
    return f'otpauth://totp/Omnis:{quote(email)}?secret={secret}&issuer=Omnis&algorithm=SHA1&digits=6&period=30'


def new_recovery_codes():
    alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
    return ['-'.join(''.join(secrets.choice(alphabet) for _ in range(5)) for _ in range(2)) for _ in range(10)]


def normalise_code(code):
    return re.sub(r'[^A-Z0-9]', '', (code or '').upper())


EMAIL = re.compile(r'[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,180}\.[A-Za-z]{2,24}')


def clean_email(value):
    if not isinstance(value, str) or not EMAIL.fullmatch(value.strip()):
        raise ValueError('Enter a valid email address')
    return value.strip().lower()


class Accounts:
    """Store mixin. Requires self.vault (set by the application)."""
    vault = None

    # -------------------------------------------------------------- sites master list
    def sites(self, include_inactive=True):
        with self.connect() as db:
            rows = db.execute('SELECT s.name,s.active,s.created_at,s.updated_at,'
                              '(SELECT COUNT(*) FROM employee_sites e WHERE e.site=s.name) AS employees,'
                              '(SELECT COUNT(*) FROM devices d WHERE d.site=s.name) AS terminals,'
                              '(SELECT COUNT(*) FROM user_sites u WHERE u.site=s.name) AS users '
                              'FROM sites s ORDER BY LOWER(s.name)').fetchall()
        return [dict(r) for r in rows if include_inactive or r['active']]

    @staticmethod
    def _site_name(value):
        if not isinstance(value, str) or not value.strip() or len(value.strip()) > 100:
            raise ValueError('Site name must be 1–100 characters')
        name = ' '.join(value.split())
        if not re.fullmatch(r"[\w .,&()'/-]+", name):
            raise ValueError('Site name may contain letters, numbers, spaces and . , & ( ) \' / -')
        return name

    def create_site(self, payload):
        from .management import only
        only(payload, ('name',))
        name = self._site_name(payload.get('name'))
        with self.connect() as db:
            if db.execute('SELECT 1 FROM sites WHERE LOWER(name)=LOWER(?)', (name,)).fetchone():
                raise Conflict(f'Site “{name}” already exists')
            moment = now()
            db.execute('INSERT INTO sites(name,active,created_at,updated_at) VALUES(?,?,?,?)', (name, 1, moment, moment))
            self._audit(db, 'site.created', '', name)
        return {'name': name, 'active': 1}

    def update_site(self, name, payload):
        from .management import only
        only(payload, ('name', 'active'))
        with self.connect() as db:
            if self.pool is None:
                db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM sites WHERE name=?', (name,)).fetchone()
            if not row:
                raise NotFound('Site not found')
            new = self._site_name(payload['name']) if 'name' in payload else name
            active = payload.get('active', bool(row['active']))
            if type(active) is not bool:
                raise ValueError('active must be true or false')
            if new != name:
                if db.execute('SELECT 1 FROM sites WHERE LOWER(name)=LOWER(?) AND name<>?', (new, name)).fetchone():
                    raise Conflict(f'Site “{new}” already exists')
                moment = now()
                db.execute('INSERT INTO sites(name,active,created_at,updated_at) VALUES(?,?,?,?)',
                           (new, int(active), row['created_at'], moment))
                db.execute('UPDATE user_sites SET site=? WHERE site=?', (new, name))
                db.execute('UPDATE employee_sites SET site=? WHERE site=?', (new, name))
                db.execute('UPDATE employees SET site=? WHERE site=?', (new, name))
                db.execute('UPDATE devices SET site=? WHERE site=?', (new, name))
                db.execute('DELETE FROM sites WHERE name=?', (name,))
                self._audit(db, 'site.renamed', '', f'{name} -> {new}')
            db.execute('UPDATE sites SET active=?,updated_at=? WHERE name=?', (int(active), now(), new))
            if bool(row['active']) != active:
                self._audit(db, 'site.activated' if active else 'site.deactivated', '', new)
        return {'name': new, 'active': int(active)}

    # -------------------------------------------------------------- contractors master list
    def contractors(self):
        with self.connect() as db:
            rows = db.execute('SELECT c.name,c.active,c.created_at,c.updated_at,'
                              '(SELECT COUNT(*) FROM employees e WHERE e.contractor_name=c.name) AS employees,'
                              '(SELECT COUNT(*) FROM users u WHERE u.contractor_name=c.name) AS users '
                              'FROM contractors c ORDER BY LOWER(c.name)').fetchall()
        return [dict(r) for r in rows]

    @staticmethod
    def _contractor_name(value):
        if not isinstance(value, str) or not value.strip() or len(value.strip()) > 200:
            raise ValueError('Contractor name must be 1–200 characters')
        name = ' '.join(value.split())
        if not re.fullmatch(r"[\w .,&()'/-]+", name):
            raise ValueError('Contractor name may contain letters, numbers, spaces and . , & ( ) \' / -')
        return name

    def create_contractor(self, payload):
        from .management import only
        only(payload, ('name',))
        name = self._contractor_name(payload.get('name'))
        with self.connect() as db:
            if db.execute('SELECT 1 FROM contractors WHERE LOWER(name)=LOWER(?)', (name,)).fetchone():
                raise Conflict(f'Contractor “{name}” already exists')
            moment = now()
            db.execute('INSERT INTO contractors(name,active,created_at,updated_at) VALUES(?,?,?,?)', (name, 1, moment, moment))
            self._audit(db, 'contractor.created', '', name)
        return {'name': name, 'active': 1}

    def update_contractor(self, name, payload):
        from .management import only
        only(payload, ('name', 'active'))
        with self.connect() as db:
            if self.pool is None:
                db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM contractors WHERE name=?', (name,)).fetchone()
            if not row:
                raise NotFound('Contractor not found')
            new = self._contractor_name(payload['name']) if 'name' in payload else name
            active = payload.get('active', bool(row['active']))
            if type(active) is not bool:
                raise ValueError('active must be true or false')
            if new != name:
                if db.execute('SELECT 1 FROM contractors WHERE LOWER(name)=LOWER(?) AND name<>?', (new, name)).fetchone():
                    raise Conflict(f'Contractor “{new}” already exists')
                db.execute('UPDATE contractors SET name=? WHERE name=?', (new, name))
                db.execute('UPDATE employees SET contractor_name=? WHERE contractor_name=?', (new, name))
                db.execute('UPDATE users SET contractor_name=? WHERE contractor_name=?', (new, name))
                self._audit(db, 'contractor.renamed', '', f'{name} -> {new}')
            db.execute('UPDATE contractors SET active=?,updated_at=? WHERE name=?', (int(active), now(), new))
            if bool(row['active']) != active:
                self._audit(db, 'contractor.activated' if active else 'contractor.deactivated', '', new)
        return {'name': new, 'active': int(active)}

    def require_contractor(self, contractor, current=None):
        """A contractor chosen for an employee or user must be in the master list; empty means none."""
        if contractor is None or contractor == '':
            return
        if not isinstance(contractor, str) or len(contractor) > 200:
            raise ValueError('contractor_name must be text of at most 200 characters')
        name = contractor.strip()
        if not name or name == current:
            return
        with self.connect() as db:
            row = db.execute('SELECT active FROM contractors WHERE name=?', (name,)).fetchone()
        if not row:
            raise ValueError(f'Contractor “{name}” is not in the contractor list. An Owner can add it under Administration → Contractors.')
        if not row['active']:
            raise ValueError(f'Contractor “{name}” is inactive')

    def require_site(self, site, current=None):
        """A site chosen for an employee/terminal must be active in the master list and in the user's scope."""
        if not isinstance(site, str):
            raise ValueError('Choose a site')
        with self.connect() as db:
            row = db.execute('SELECT active FROM sites WHERE name=?', (site.strip(),)).fetchone()
        if not row:
            raise ValueError(f'Site “{site}” is not in the site list. An Owner can add it under Settings → Sites.')
        if not row['active'] and site != current:
            raise ValueError(f'Site “{site}” is inactive')
        if not site_allowed(site.strip()):
            raise PermissionError('You can only use sites assigned to you')

    # -------------------------------------------------------------- scope guards
    def require_employee_scope(self, employee_id):
        with self.connect() as db:
            row = db.execute('SELECT site,contractor_name FROM employees WHERE id=?', (employee_id,)).fetchone()
            sites = [r['site'] for r in db.execute('SELECT site FROM employee_sites WHERE employee_id=?', (employee_id,))] if row else []
        if not row or not sites_allowed(sites or [row['site']]) or not contractor_allowed(row['contractor_name']):
            raise NotFound('Employee not found')

    def require_device_scope(self, device_id):
        with self.connect() as db:
            row = db.execute('SELECT site FROM devices WHERE id=?', (device_id,)).fetchone()
        if not row or not site_allowed(row['site']):
            raise NotFound('Terminal not found')

    def require_operation_scope(self, operation_id):
        with self.connect() as db:
            row = db.execute('SELECT device_id,employee_id FROM device_operations WHERE id=?', (operation_id,)).fetchone()
        if not row:
            raise NotFound('Operation not found')
        self.require_device_scope(row['device_id'])
        self.require_employee_scope(row['employee_id'])

    def require_registration_scope(self, registration_id):
        with self.connect() as db:
            row = db.execute('SELECT device_id FROM offline_registrations WHERE id=?', (registration_id,)).fetchone()
        if not row:
            raise NotFound('Registration not found')
        self.require_device_scope(row['device_id'])

    # -------------------------------------------------------------- users (administration)
    def _user_row(self, db, user_id):
        row = db.execute('SELECT * FROM users WHERE id=?', (user_id,)).fetchone()
        if not row:
            raise NotFound('User not found')
        return row

    def _public_user(self, db, row):
        sites = [r['site'] for r in db.execute('SELECT site FROM user_sites WHERE user_id=? ORDER BY site', (row['id'],))]
        pending = db.execute("SELECT expires_at FROM user_tokens WHERE user_id=? AND purpose='setup' AND used_at IS NULL "
                             'ORDER BY created_at DESC LIMIT 1', (row['id'],)).fetchone()
        sessions = db.execute("SELECT COUNT(*) AS n FROM user_sessions WHERE user_id=? AND stage='full' AND expires_at>?",
                              (row['id'], now())).fetchone()['n']
        method = self._mfa_method(db, row)
        return {'id': row['id'], 'email': row['email'], 'name': row['name'], 'role': row['role'],
                'role_label': ROLES[row['role']], 'all_sites': bool(row['all_sites']) or row['role'] == 'owner',
                'sites': sites, 'contractor_name': row['contractor_name'],
                'can_export': row['role'] == 'owner' or (row['role'] in EXPORT_ROLES and bool(row['can_export'])),
                'active': bool(row['active']), 'password_set': bool(row['password_hash']),
                'mfa_enabled': bool(row['totp_enabled']), 'mfa_method': row['mfa_method'],
                'mfa_method_effective': method, 'mfa_ready': bool(row['totp_enabled']) or method == 'email',
                'locked_until': max(row['locked_until'] or '', row['mfa_locked_until'] or '') or None,
                'last_login_at': row['last_login_at'], 'last_login_ip': row['last_login_ip'],
                'password_changed_at': row['password_changed_at'], 'created_at': row['created_at'],
                'setup_pending': bool(pending and pending['expires_at'] > now()) and not row['password_hash'],
                'active_sessions': sessions}

    # -------------------------------------------------------------- second-step method
    def _email_code_roles(self, db):
        row = db.execute("SELECT value FROM app_settings WHERE key='email_code_roles'").fetchone()
        chosen = set((row['value'] if row else '').split(','))
        return [role for role in EMAIL_CODE_ROLES if role in chosen]

    def _mfa_method(self, db, user):
        """The method in force: the Owner's choice, but only while the user's role is allowed email codes."""
        return user['mfa_method'] if user['role'] in self._email_code_roles(db) else 'app'

    def _mfa_choices(self, db, user):
        """What a user at the code step may use right now."""
        method = self._mfa_method(db, user)
        choices = []
        if method in ('app', 'both') and user['totp_enabled'] and user['totp_secret']:
            choices.append('app')
        if method in ('email', 'both'):
            choices.append('email')
        return choices

    def users(self):
        with self.connect() as db:
            rows = db.execute('SELECT * FROM users ORDER BY active DESC,LOWER(name)').fetchall()
            return [self._public_user(db, r) for r in rows]

    def _validate_user_fields(self, db, payload, existing=None):
        role = payload.get('role', existing['role'] if existing else None)
        if role not in ROLES:
            raise ValueError('Choose a role')
        name = payload.get('name', existing['name'] if existing else None)
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 120:
            raise ValueError('Name must be 1–120 characters')
        all_sites = payload.get('all_sites', bool(existing['all_sites']) if existing else False)
        if type(all_sites) is not bool:
            raise ValueError('all_sites must be true or false')
        sites = payload.get('sites')
        if sites is None:
            sites = [r['site'] for r in db.execute('SELECT site FROM user_sites WHERE user_id=?', (existing['id'],))] if existing else []
        if not isinstance(sites, list) or len(sites) > 200 or not all(isinstance(s, str) for s in sites):
            raise ValueError('sites must be a list of site names')
        sites = sorted(set(sites))
        for site in sites:
            if not db.execute('SELECT 1 FROM sites WHERE name=?', (site,)).fetchone():
                raise ValueError(f'Unknown site “{site}”')
        if role == 'owner':
            all_sites, sites = True, []
        if not all_sites and not sites:
            raise ValueError('Give the user at least one site, or all sites')
        if all_sites:
            sites = []
        contractor = payload.get('contractor_name', existing['contractor_name'] if existing else '')
        if not isinstance(contractor, str) or len(contractor) > 200:
            raise ValueError('contractor_name must be text of at most 200 characters')
        contractor = contractor.strip() if role == 'viewer' else ''
        if contractor and not (existing and contractor == existing['contractor_name']):
            known = db.execute('SELECT active FROM contractors WHERE name=?', (contractor,)).fetchone()
            if not known or not known['active']:
                raise ValueError(f'Contractor “{contractor}” is not an active entry in the contractor list')
        can_export = payload.get('can_export', bool(existing['can_export']) if existing else role == 'hr_admin')
        if type(can_export) is not bool:
            raise ValueError('can_export must be true or false')
        if role not in EXPORT_ROLES:
            can_export = role == 'owner'
        method = payload.get('mfa_method', existing['mfa_method'] if existing else 'app')
        if method not in MFA_METHODS:
            raise ValueError('mfa_method must be app, email or both')
        if method != 'app' and role not in self._email_code_roles(db):
            if 'mfa_method' in payload:
                raise ValueError('Email sign-in codes are not allowed for this role. An Owner can allow a role under Settings → Email.')
            method = 'app'
        return {'role': role, 'name': name.strip(), 'all_sites': all_sites, 'sites': sites,
                'contractor_name': contractor, 'can_export': can_export, 'mfa_method': method}

    def create_user(self, payload):
        from .management import only
        only(payload, ('email', 'name', 'role', 'all_sites', 'sites', 'contractor_name', 'can_export', 'mfa_method'))
        email = clean_email(payload.get('email'))
        with self.connect() as db:
            if db.execute('SELECT 1 FROM users WHERE email=?', (email,)).fetchone():
                raise Conflict('A user with this email already exists')
            fields = self._validate_user_fields(db, payload)
            user_id, moment = secrets.token_hex(12), now()
            db.execute('INSERT INTO users(id,email,name,role,all_sites,contractor_name,can_export,mfa_method,active,created_at,updated_at) '
                       'VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                       (user_id, email, fields['name'], fields['role'], int(fields['all_sites']), fields['contractor_name'],
                        int(fields['can_export']), fields['mfa_method'], 1, moment, moment))
            for site in fields['sites']:
                db.execute('INSERT INTO user_sites(user_id,site) VALUES(?,?)', (user_id, site))
            token = self._issue_token(db, user_id, 'setup')
            self._audit(db, 'user.created', '', f"{email} role={fields['role']}")
            return {'user': self._public_user(db, self._user_row(db, user_id)), 'setup_token': token}

    def _owner_count(self, db, excluding=''):
        return db.execute("SELECT COUNT(*) AS n FROM users WHERE role='owner' AND active=1 AND id<>?", (excluding,)).fetchone()['n']

    def update_user(self, user_id, payload):
        from .management import only
        only(payload, ('name', 'role', 'all_sites', 'sites', 'contractor_name', 'can_export', 'mfa_method', 'active'))
        me = CURRENT.get()
        with self.connect() as db:
            if self.pool is None:
                db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM users WHERE id=?' + (' FOR UPDATE' if self.pool else ''), (user_id,)).fetchone()
            if not row:
                raise NotFound('User not found')
            fields = self._validate_user_fields(db, payload, row)
            active = payload.get('active', bool(row['active']))
            if type(active) is not bool:
                raise ValueError('active must be true or false')
            if me and me.user_id == user_id and (fields['role'] != row['role'] or not active):
                raise Conflict('You cannot change your own role or deactivate yourself')
            if row['role'] == 'owner' and row['active'] and (fields['role'] != 'owner' or not active) and not self._owner_count(db, user_id):
                raise Conflict('Omnis must keep at least one active Owner')
            db.execute('UPDATE users SET name=?,role=?,all_sites=?,contractor_name=?,can_export=?,mfa_method=?,active=?,updated_at=? WHERE id=?',
                       (fields['name'], fields['role'], int(fields['all_sites']), fields['contractor_name'],
                        int(fields['can_export']), fields['mfa_method'], int(active), now(), user_id))
            db.execute('DELETE FROM user_sites WHERE user_id=?', (user_id,))
            for site in fields['sites']:
                db.execute('INSERT INTO user_sites(user_id,site) VALUES(?,?)', (user_id, site))
            changes = [k for k in ('name', 'role', 'contractor_name', 'mfa_method') if fields[k] != row[k]]
            if bool(row['all_sites']) != fields['all_sites']:
                changes.append('all_sites')
            if bool(row['can_export']) != fields['can_export']:
                changes.append('can_export')
            if bool(row['active']) != active:
                changes.append('active')
            if 'sites' in payload:
                changes.append('sites')
            # Any change to access ends the user's sessions so it takes effect immediately.
            if set(changes) - {'name'}:
                db.execute('DELETE FROM user_sessions WHERE user_id=?', (user_id,))
            self._audit(db, 'user.updated', '', f"{row['email']} changed={','.join(changes) or 'nothing'} role={fields['role']} active={active}")
            return self._public_user(db, self._user_row(db, user_id))

    def reset_user_mfa(self, user_id):
        with self.connect() as db:
            row = self._user_row(db, user_id)
            db.execute("UPDATE users SET totp_secret='',totp_enabled=0,totp_last_step=0,updated_at=? WHERE id=?", (now(), user_id))
            db.execute('DELETE FROM recovery_codes WHERE user_id=?', (user_id,))
            db.execute('DELETE FROM user_email_codes WHERE user_id=?', (user_id,))
            db.execute('DELETE FROM user_sessions WHERE user_id=?', (user_id,))
            self._audit(db, 'user.mfa_reset', '', row['email'])
            return self._public_user(db, self._user_row(db, user_id))

    def unlock_user(self, user_id):
        with self.connect() as db:
            row = self._user_row(db, user_id)
            db.execute('UPDATE users SET failed_logins=0,locked_until=NULL,mfa_failed=0,mfa_locked_until=NULL,updated_at=? WHERE id=?', (now(), user_id))
            db.execute('UPDATE user_login_ips SET failed=0,locked_until=NULL WHERE user_id=?', (user_id,))
            self._audit(db, 'user.unlocked', '', row['email'])
            return self._public_user(db, self._user_row(db, user_id))

    def revoke_user_sessions(self, user_id):
        with self.connect() as db:
            row = self._user_row(db, user_id)
            db.execute('DELETE FROM user_sessions WHERE user_id=?', (user_id,))
            self._audit(db, 'user.sessions_revoked', '', row['email'])
        return {'revoked': True}

    def issue_user_link(self, user_id, purpose):
        """New one-time setup (no password yet) or reset link for a user; returns (user, token)."""
        with self.connect() as db:
            row = self._user_row(db, user_id)
            if not row['active']:
                raise Conflict('Activate the user first')
            purpose = 'setup' if not row['password_hash'] else purpose
            token = self._issue_token(db, user_id, purpose)
            self._audit(db, f'user.{purpose}_link_issued', '', row['email'])
            return {**dict(row), 'mfa_method_effective': self._mfa_method(db, row)}, token, purpose

    def _issue_token(self, db, user_id, purpose):
        token = secrets.token_urlsafe(32)
        hours = SETUP_TOKEN_HOURS if purpose == 'setup' else RESET_TOKEN_HOURS
        db.execute('UPDATE user_tokens SET used_at=? WHERE user_id=? AND used_at IS NULL', (now(), user_id))
        db.execute('INSERT INTO user_tokens(id,user_id,purpose,created_at,expires_at) VALUES(?,?,?,?,?)',
                   (digest(token), user_id, purpose, now(), later(hours * 3600)))
        return token

    def bootstrap_owner(self, email, name):
        """CLI break-glass: create (or re-link) an Owner. Returns (setup or reset token, created)."""
        email = clean_email(email)
        with self.connect() as db:
            row = db.execute('SELECT * FROM users WHERE email=?', (email,)).fetchone()
            if row:
                db.execute("UPDATE users SET role='owner',mfa_method='app',all_sites=1,active=1,failed_logins=0,locked_until=NULL,mfa_failed=0,mfa_locked_until=NULL,updated_at=? WHERE id=?",
                           (now(), row['id']))
                token = self._issue_token(db, row['id'], 'setup' if not row['password_hash'] else 'reset')
                self._audit(db, 'user.owner_recovered_cli', '', email)
                return token, False
        created = self.create_user({'email': email, 'name': name, 'role': 'owner'})
        return created['setup_token'], True

    # -------------------------------------------------------------- one-time links
    def link_info(self, token):
        with self.connect() as db:
            row = db.execute('SELECT t.purpose,t.expires_at,t.used_at,u.email,u.name,u.active FROM user_tokens t '
                             'JOIN users u ON u.id=t.user_id WHERE t.id=?', (digest(token or ''),)).fetchone()
        if not row or row['used_at'] or row['expires_at'] <= now() or not row['active']:
            raise NotFound('This link is invalid or has expired. Ask an Owner to send a new one.')
        return {'purpose': row['purpose'], 'email': row['email'], 'name': row['name']}

    def use_link(self, token, password):
        with self.connect() as db:
            if self.pool is None:
                db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT t.*,u.email,u.name,u.active FROM user_tokens t JOIN users u ON u.id=t.user_id WHERE t.id=?'
                             + (' FOR UPDATE OF t' if self.pool else ''), (digest(token or ''),)).fetchone()
            if not row or row['used_at'] or row['expires_at'] <= now() or not row['active']:
                raise NotFound('This link is invalid or has expired. Ask an Owner to send a new one.')
            check_password_rules(password, row['email'], row['name'])
            moment = now()
            db.execute('UPDATE user_tokens SET used_at=? WHERE id=?', (moment, row['id']))
            db.execute('UPDATE users SET password_hash=?,password_changed_at=?,failed_logins=0,locked_until=NULL,mfa_failed=0,mfa_locked_until=NULL,updated_at=? WHERE id=?',
                       (hash_password(password), moment, moment, row['user_id']))
            db.execute('DELETE FROM user_sessions WHERE user_id=?', (row['user_id'],))
            self._audit(db, 'user.password_set' if row['purpose'] == 'setup' else 'user.password_reset', '', '', who=row['email'])
            return {'email': row['email'], 'name': row['name'], 'purpose': row['purpose']}

    def reset_request(self, email):
        """Self-service forgotten password. Returns (user, token) or (None, None); never reveals which."""
        try:
            email = clean_email(email)
        except ValueError:
            return None, None
        with self.connect() as db:
            row = db.execute('SELECT * FROM users WHERE email=? AND active=1', (email,)).fetchone()
            if not row or not row['password_hash']:
                return None, None
            recent = db.execute("SELECT COUNT(*) AS n FROM user_tokens WHERE user_id=? AND purpose='reset' AND created_at>?",
                                (row['id'], (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(timespec='microseconds'))).fetchone()['n']
            if recent >= 3:
                return None, None
            token = self._issue_token(db, row['id'], 'reset')
            self._audit(db, 'user.reset_requested', '', '', who=email)
            return dict(row), token

    # -------------------------------------------------------------- sign-in
    def _new_session(self, db, user_id, stage, ip, agent):
        token = secrets.token_urlsafe(32)
        moment = now()
        expires = later(PENDING_SECONDS if stage != 'full' else ABSOLUTE_SECONDS)
        db.execute('INSERT INTO user_sessions(id,user_id,stage,created_at,last_seen,expires_at,ip,user_agent) VALUES(?,?,?,?,?,?,?,?)',
                   (digest(token), user_id, stage, moment, moment, expires, ip[:64], (agent or '')[:200]))
        return token

    def sign_in(self, email, password, ip, agent):
        """Password step. Returns (token, stage) or raises PermissionError with a generic message."""
        generic = PermissionError('Email or password is incorrect')
        try:
            if not isinstance(email, str):
                raise ValueError('email')
            email = clean_email(email)
        except ValueError:
            verify_password(password if isinstance(password, str) else '', _DUMMY_HASH)
            raise generic from None
        if not isinstance(password, str) or len(password) > 128:
            raise generic
        error = None
        locked_message = PermissionError('Too many wrong attempts. This account is locked for 15 minutes, or until an Owner unlocks it.')
        with self.connect() as db:
            if self.pool is None:
                db.execute('BEGIN IMMEDIATE')
            # Row lock: concurrent attempts must not lose failure-count updates.
            row = db.execute('SELECT * FROM users WHERE email=?' + (' FOR UPDATE' if self.pool else ''), (email,)).fetchone()
            moment = now()
            # An address this user fully signed in from recently is counted on its own, so a stranger
            # who locks the account with wrong passwords does not lock the real user out.
            known = row and db.execute('SELECT * FROM user_login_ips WHERE user_id=? AND ip=? AND last_success>?',
                                       (row['id'], ip[:64], later(-KNOWN_IP_SECONDS))).fetchone()
            if not row or not row['password_hash']:
                verify_password(password, _DUMMY_HASH)
                error = generic
            elif row['mfa_locked_until'] and row['mfa_locked_until'] > moment:
                error = locked_message  # Someone with the password is guessing codes: nobody gets past this.
            elif (known['locked_until'] and known['locked_until'] > moment) if known else (row['locked_until'] and row['locked_until'] > moment):
                error = locked_message
            elif not verify_password(password, row['password_hash']):
                failures = (known['failed'] if known else row['failed_logins']) + 1
                locked = later(LOCK_SECONDS) if failures >= MAX_FAILED_LOGINS else None
                if known:
                    db.execute('UPDATE user_login_ips SET failed=?,locked_until=? WHERE user_id=? AND ip=?',
                               (0 if locked else failures, locked, row['id'], ip[:64]))
                else:
                    db.execute('UPDATE users SET failed_logins=?,locked_until=? WHERE id=?', (0 if locked else failures, locked, row['id']))
                self._audit(db, 'auth.password_failed', '', f'ip={ip}' + (' locked' if locked else ''), who=email)
                error = generic
            elif not row['active']:
                self._audit(db, 'auth.inactive_user', '', f'ip={ip}', who=email)
                error = PermissionError('This account is deactivated. Contact an Owner.')
            else:
                # The second-factor counter (mfa_failed) is deliberately NOT reset here.
                if known:
                    db.execute('UPDATE user_login_ips SET failed=0,locked_until=NULL WHERE user_id=? AND ip=?', (row['id'], ip[:64]))
                else:
                    db.execute('UPDATE users SET failed_logins=0,locked_until=NULL WHERE id=?', (row['id'],))
                # Email-only users never set up the app; everyone else must have it before the code step.
                stage = 'mfa' if row['totp_enabled'] or self._mfa_method(db, row) == 'email' else 'mfa_setup'
                token = self._new_session(db, row['id'], stage, ip, agent)
        # Raised only after the failure count is committed.
        if error:
            raise error
        return token, stage

    def session(self, token, touch=True):
        """Return (session row, user row) for a live session, else (None, None)."""
        if not token or len(token) > 100:
            return None, None
        with self.connect() as db:
            row = db.execute('SELECT * FROM user_sessions WHERE id=?', (digest(token),)).fetchone()
            if not row:
                return None, None
            moment = datetime.now(timezone.utc)
            last = datetime.fromisoformat(row['last_seen'])
            if row['expires_at'] <= moment.isoformat() or (row['stage'] == 'full' and (moment - last).total_seconds() > IDLE_SECONDS):
                db.execute('DELETE FROM user_sessions WHERE id=?', (row['id'],))
                return None, None
            user = db.execute('SELECT * FROM users WHERE id=? AND active=1', (row['user_id'],)).fetchone()
            if not user:
                db.execute('DELETE FROM user_sessions WHERE id=?', (row['id'],))
                return None, None
            if touch and (moment - last).total_seconds() > 30:
                db.execute('UPDATE user_sessions SET last_seen=? WHERE id=?', (moment.isoformat(timespec='microseconds'), row['id']))
            return dict(row), dict(user)

    def principal_for(self, user, session_id=''):
        with self.connect() as db:
            sites = [r['site'] for r in db.execute('SELECT site FROM user_sites WHERE user_id=?', (user['id'],))]
        role = user['role']
        permissions = set(ROLE_PERMISSIONS[role])
        if role == 'owner' or (role in EXPORT_ROLES and user['can_export']):
            permissions.add('data.export')
        unrestricted = role == 'owner' or bool(user['all_sites'])
        return Principal(user['id'], user['email'], user['name'], role, frozenset(permissions),
                         None if unrestricted else frozenset(sites),
                         user['contractor_name'] if role == 'viewer' else '', session_id)

    def _finish_mfa(self, db, session_id, user, ip):
        db.execute('DELETE FROM user_sessions WHERE id=?', (session_id,))
        token = self._new_session(db, user['id'], 'full', ip, '')
        moment = now()
        db.execute('UPDATE users SET last_login_at=?,last_login_ip=?,mfa_failed=0,mfa_locked_until=NULL WHERE id=?', (moment, ip[:64], user['id']))
        db.execute('DELETE FROM user_login_ips WHERE user_id=? AND last_success<=?', (user['id'], later(-KNOWN_IP_SECONDS)))
        db.execute('INSERT INTO user_login_ips(user_id,ip,last_success) VALUES(?,?,?) '
                   'ON CONFLICT(user_id,ip) DO UPDATE SET last_success=excluded.last_success,failed=0,locked_until=NULL',
                   (user['id'], ip[:64], moment))
        db.execute("DELETE FROM user_sessions WHERE user_id=? AND expires_at<=?", (user['id'], now()))
        self._audit(db, 'auth.signed_in', '', f'ip={ip}', who=user['email'])
        return token

    def mfa_choices(self, token):
        """Ways the pending sign-in may finish: ['app'], ['email'] or both."""
        session, user = self.session(token, touch=False)
        if not session or session['stage'] != 'mfa':
            return []
        with self.connect() as db:
            return self._mfa_choices(db, user)

    def issue_email_code(self, token, ip):
        """Create a one-time code for this pending sign-in. Returns (user, code); the caller emails it."""
        session, user = self.session(token, touch=False)
        if not session or session['stage'] != 'mfa':
            raise PermissionError('Your sign-in expired. Start again.')
        with self.connect() as db:
            if self.pool is None:
                db.execute('BEGIN IMMEDIATE')
            user = db.execute('SELECT * FROM users WHERE id=?' + (' FOR UPDATE' if self.pool else ''), (user['id'],)).fetchone()
            moment = now()
            if 'email' not in self._mfa_choices(db, user):
                raise PermissionError('Email codes are not turned on for this account.')
            if user['mfa_locked_until'] and user['mfa_locked_until'] > moment:
                raise PermissionError('Too many wrong attempts. This account is locked for 15 minutes, or until an Owner unlocks it.')
            recent = [r['created_at'] for r in db.execute('SELECT created_at FROM user_email_codes WHERE user_id=? AND created_at>? '
                                                          'ORDER BY created_at DESC', (user['id'], later(-3600)))]
            if recent and recent[0] > later(-EMAIL_CODE_GAP_SECONDS):
                wait = EMAIL_CODE_GAP_SECONDS - int((datetime.now(timezone.utc) - datetime.fromisoformat(recent[0])).total_seconds())
                raise RateLimited('A code was just sent. Wait a minute before asking for another.', max(wait, 1))
            if len(recent) >= EMAIL_CODES_PER_HOUR:
                raise RateLimited('Too many codes were requested. Try again later, or contact your Omnis administrator.', 900)
            code = f'{secrets.randbelow(10 ** 6):06d}'
            # A new code replaces any earlier one; day-old rows are only kept for the hourly count.
            db.execute('UPDATE user_email_codes SET used_at=? WHERE user_id=? AND used_at IS NULL', (moment, user['id']))
            db.execute('DELETE FROM user_email_codes WHERE created_at<?', (later(-86400),))
            db.execute('INSERT INTO user_email_codes(id,user_id,session_id,code_hash,created_at,expires_at) VALUES(?,?,?,?,?,?)',
                       (secrets.token_hex(12), user['id'], session['id'], digest(f"{session['id']}:{code}"), moment, later(EMAIL_CODE_SECONDS)))
            self._audit(db, 'auth.email_code_sent', '', f'ip={ip}', who=user['email'])
            return dict(user), code

    def discard_email_code(self, token):
        """The email could not be sent: drop the unsent code so the user can ask again at once."""
        session, user = self.session(token, touch=False)
        if session:
            with self.connect() as db:
                db.execute('DELETE FROM user_email_codes WHERE session_id=? AND used_at IS NULL', (session['id'],))
                self._audit(db, 'auth.email_code_not_sent', '', '', who=user['email'])

    def verify_mfa_detail(self, token, code, ip, clock=time.time):
        """Returns (session token, details) or None. details: via = app | email | recovery, new_address, user."""
        session, user = self.session(token, touch=False)
        if not session or session['stage'] != 'mfa':
            raise PermissionError('Your sign-in expired. Start again.')
        with self.connect() as db:
            if self.pool is None:
                db.execute('BEGIN IMMEDIATE')
            user = db.execute('SELECT * FROM users WHERE id=?' + (' FOR UPDATE' if self.pool else ''), (user['id'],)).fetchone()
            if user['mfa_locked_until'] and user['mfa_locked_until'] > now():
                db.execute('DELETE FROM user_sessions WHERE id=?', (session['id'],))
                return None
            code = code if isinstance(code, str) else ''
            normalized = normalise_code(code)
            choices = self._mfa_choices(db, user)
            via = None
            if len(normalized) == 6 and normalized.isdigit():
                if 'app' in choices:
                    step = totp_match(self.vault.open(user['totp_secret']), normalized, user['totp_last_step'], clock)
                    if step:
                        db.execute('UPDATE users SET totp_last_step=? WHERE id=?', (step, user['id']))
                        via = 'app'
                if not via and 'email' in choices:
                    # Only the code emailed for THIS sign-in attempt counts, once, within ten minutes.
                    hit = db.execute('SELECT id FROM user_email_codes WHERE user_id=? AND session_id=? AND code_hash=? '
                                     'AND used_at IS NULL AND expires_at>?',
                                     (user['id'], session['id'], digest(f"{session['id']}:{normalized}"), now())).fetchone()
                    if hit:
                        db.execute('UPDATE user_email_codes SET used_at=? WHERE user_id=? AND used_at IS NULL', (now(), user['id']))
                        self._audit(db, 'auth.email_code_used', '', f'ip={ip}', who=user['email'])
                        via = 'email'
            elif len(normalized) == 10:
                hit = db.execute('SELECT code_hash FROM recovery_codes WHERE user_id=? AND code_hash=? AND used_at IS NULL',
                                 (user['id'], digest(normalized))).fetchone()
                if hit:
                    db.execute('UPDATE recovery_codes SET used_at=? WHERE user_id=? AND code_hash=?', (now(), user['id'], hit['code_hash']))
                    self._audit(db, 'auth.recovery_code_used', '', '', who=user['email'])
                    via = 'recovery'
            if not via:
                return self._mfa_failed(db, session, user, ip)
            known = db.execute('SELECT 1 FROM user_login_ips WHERE user_id=? AND ip=? AND last_success>?',
                               (user['id'], ip[:64], later(-KNOWN_IP_SECONDS))).fetchone()
            return self._finish_mfa(db, session['id'], user, ip), {'via': via, 'new_address': not known, 'user': dict(user)}

    def verify_mfa(self, token, code, ip, clock=time.time):
        result = self.verify_mfa_detail(token, code, ip, clock)
        return result[0] if result else None

    def check_mfa_detail(self, token, code, ip, clock=time.time):
        result = self.verify_mfa_detail(token, code, ip, clock)
        if result is None:
            raise PermissionError('That code didn’t match. Type the newest 6-digit code, or a recovery code.')
        return result

    def check_mfa(self, token, code, ip, clock=time.time):
        return self.check_mfa_detail(token, code, ip, clock)[0]

    def _mfa_failed(self, db, session, user, ip):
        # Own counter and lock: signing in again with the password does not reset them.
        failures = user['mfa_failed'] + 1
        locked = later(LOCK_SECONDS) if failures >= MAX_FAILED_LOGINS else None
        db.execute('UPDATE users SET mfa_failed=?,mfa_locked_until=? WHERE id=?', (0 if locked else failures, locked, user['id']))
        if locked:
            db.execute("DELETE FROM user_sessions WHERE user_id=? AND stage='mfa'", (user['id'],))
            db.execute('UPDATE user_email_codes SET used_at=? WHERE user_id=? AND used_at IS NULL', (now(), user['id']))
        self._audit(db, 'auth.mfa_failed', '', f'ip={ip}' + (' locked' if locked else ''), who=user['email'])
        # Commit the failure count (raising would roll it back).
        return None

    def mfa_setup_secret(self, token):
        session, user = self.session(token, touch=False)
        if not session or session['stage'] != 'mfa_setup':
            raise PermissionError('Your sign-in expired. Start again.')
        with self.connect() as db:
            secret = self.vault.open(user['totp_secret']) if user['totp_secret'] else ''
            if not secret:
                secret = new_totp_secret()
                db.execute('UPDATE users SET totp_secret=? WHERE id=?', (self.vault.seal(secret), user['id']))
        return {'secret': secret, 'uri': otpauth_uri(secret, user['email']), 'email': user['email']}

    def mfa_setup_confirm(self, token, code, ip, clock=time.time):
        session, user = self.session(token, touch=False)
        if not session or session['stage'] != 'mfa_setup' or not user['totp_secret']:
            raise PermissionError('Your sign-in expired. Start again.')
        step = totp_match(self.vault.open(user['totp_secret']), (code or '').strip().replace(' ', ''), 0, clock)
        if not step:
            raise ValueError('That code didn’t match. Check the phone’s time is automatic and type the newest code.')
        codes = new_recovery_codes()
        with self.connect() as db:
            db.execute('UPDATE users SET totp_enabled=1,totp_last_step=? WHERE id=?', (step, user['id']))
            db.execute('DELETE FROM recovery_codes WHERE user_id=?', (user['id'],))
            for item in codes:
                db.execute('INSERT INTO recovery_codes(user_id,code_hash) VALUES(?,?)', (user['id'], digest(normalise_code(item))))
            self._audit(db, 'user.mfa_enabled', '', '', who=user['email'])
            return self._finish_mfa(db, session['id'], user, ip), codes

    def sign_out(self, token):
        with self.connect() as db:
            db.execute('DELETE FROM user_sessions WHERE id=?', (digest(token or ''),))

    # -------------------------------------------------------------- my profile
    def my_profile(self, principal):
        with self.connect() as db:
            user = self._public_user(db, self._user_row(db, principal.user_id))
            remaining = db.execute('SELECT COUNT(*) AS n FROM recovery_codes WHERE user_id=? AND used_at IS NULL',
                                   (principal.user_id,)).fetchone()['n']
            sessions = db.execute("SELECT id,created_at,last_seen,ip,user_agent FROM user_sessions WHERE user_id=? AND stage='full' "
                                  'AND expires_at>? ORDER BY last_seen DESC', (principal.user_id, now())).fetchall()
        user['recovery_codes_left'] = remaining
        user['sessions'] = [{'id': s['id'][:16], 'created_at': s['created_at'], 'last_seen': s['last_seen'], 'ip': s['ip'],
                             'user_agent': s['user_agent'], 'current': s['id'] == principal.session_id} for s in sessions]
        return user

    def change_password(self, principal, current, new):
        with self.connect() as db:
            user = self._user_row(db, principal.user_id)
            wrong = not isinstance(current, str) or not verify_password(current, user['password_hash'])
            if not wrong:
                check_password_rules(new, user['email'], user['name'])
                if verify_password(new, user['password_hash']):
                    raise ValueError('Choose a password different from the current one')
                db.execute('UPDATE users SET password_hash=?,password_changed_at=?,updated_at=? WHERE id=?',
                           (hash_password(new), now(), now(), principal.user_id))
                db.execute('DELETE FROM user_sessions WHERE user_id=? AND id<>?', (principal.user_id, principal.session_id))
                self._audit(db, 'user.password_changed', '', user['email'])
                return dict(user)
        self._secret_guess_failed(principal, 'password')
        raise PermissionError('Your current password is incorrect')

    def _secret_guess_failed(self, principal, what):
        """A signed-in session got its own password or authenticator code wrong. Five in a row end
        that session, so a stolen or borrowed session cannot be used to guess them without limit."""
        with self.connect() as db:
            if self.pool is None:
                db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM user_sessions WHERE id=?' + (' FOR UPDATE' if self.pool else ''), (principal.session_id,)).fetchone()
            if not row:
                return
            failures = row['guess_failures'] + 1
            if failures >= MAX_FAILED_LOGINS:
                db.execute('DELETE FROM user_sessions WHERE id=?', (row['id'],))
                self._audit(db, 'auth.session_ended', '', f'{MAX_FAILED_LOGINS} wrong {what} attempts inside a signed-in session', who=principal.email)
            else:
                db.execute('UPDATE user_sessions SET guess_failures=? WHERE id=?', (failures, row['id']))

    def regenerate_recovery_codes(self, principal, code, clock=time.time):
        with self.connect() as db:
            user = self._user_row(db, principal.user_id)
            if not user['totp_enabled'] or not user['totp_secret']:
                raise ValueError('Recovery codes belong to the authenticator app, which is not set up on this account')
            code = code if isinstance(code, str) else ''
            step = totp_match(self.vault.open(user['totp_secret']), code.strip(), user['totp_last_step'], clock)
        if not step:
            self._secret_guess_failed(principal, 'authenticator code')
            raise PermissionError('That authenticator code didn’t match')
        with self.connect() as db:
            codes = new_recovery_codes()
            db.execute('UPDATE users SET totp_last_step=? WHERE id=?', (step, principal.user_id))
            db.execute('DELETE FROM recovery_codes WHERE user_id=?', (principal.user_id,))
            for item in codes:
                db.execute('INSERT INTO recovery_codes(user_id,code_hash) VALUES(?,?)', (principal.user_id, digest(normalise_code(item))))
            self._audit(db, 'user.recovery_codes_regenerated', '', user['email'])
        return codes

    def end_my_other_sessions(self, principal):
        with self.connect() as db:
            db.execute('DELETE FROM user_sessions WHERE user_id=? AND id<>?', (principal.user_id, principal.session_id))
            self._audit(db, 'user.other_sessions_ended', '', principal.email)
        return {'ended': True}

    # -------------------------------------------------------------- settings (email)
    SMTP_DEFAULTS = {'smtp_host': 'email-smtp.us-east-1.amazonaws.com', 'smtp_port': '587', 'smtp_username': '',
                     'smtp_password': '', 'smtp_from_email': '', 'smtp_from_name': 'Omnis', 'public_url': 'https://omnis.parason.io'}

    def _settings(self):
        with self.connect() as db:
            rows = {r['key']: r['value'] for r in db.execute('SELECT key,value FROM app_settings')}
        return {**self.SMTP_DEFAULTS, **rows}

    def email_settings(self, reveal=False):
        values = {key: value for key, value in self._settings().items() if key in self.SMTP_DEFAULTS}
        password = values.pop('smtp_password')
        if reveal:
            values['smtp_password'] = self.vault.open(password) if password else ''
        else:
            values['smtp_password_set'] = bool(password)
        values['configured'] = bool(values['smtp_host'] and values['smtp_username'] and password and values['smtp_from_email'])
        return values

    def save_email_settings(self, payload):
        from .management import only
        only(payload, ('smtp_host', 'smtp_port', 'smtp_username', 'smtp_password', 'smtp_from_email', 'smtp_from_name', 'public_url'))
        updates = {}
        if 'smtp_host' in payload:
            host = payload['smtp_host']
            if not isinstance(host, str) or not re.fullmatch(r'[A-Za-z0-9.-]{1,253}', host.strip()):
                raise ValueError('SMTP server must be a host name such as email-smtp.us-east-1.amazonaws.com')
            updates['smtp_host'] = host.strip().lower()
        if 'smtp_port' in payload:
            port = payload['smtp_port']
            if port not in (25, 587, 2587):
                raise ValueError('Port must be 587, 2587 or 25 (STARTTLS)')
            updates['smtp_port'] = str(port)
        if 'smtp_username' in payload:
            user = payload['smtp_username']
            if not isinstance(user, str) or len(user) > 200 or any(c.isspace() for c in user.strip()):
                raise ValueError('SMTP username must be at most 200 characters without spaces')
            updates['smtp_username'] = user.strip()
        if 'smtp_password' in payload:
            secret = payload['smtp_password']
            if not isinstance(secret, str) or len(secret) > 500:
                raise ValueError('SMTP password must be at most 500 characters')
            if secret:
                updates['smtp_password'] = self.vault.seal(secret)
        if 'smtp_from_email' in payload:
            updates['smtp_from_email'] = clean_email(payload['smtp_from_email']) if payload['smtp_from_email'] else ''
        if 'smtp_from_name' in payload:
            name = payload['smtp_from_name']
            if not isinstance(name, str) or len(name) > 100 or re.search(r'[\r\n<>"]', name):
                raise ValueError('Sender name must be at most 100 characters')
            updates['smtp_from_name'] = name.strip()
        if 'public_url' in payload:
            url = payload['public_url']
            if not isinstance(url, str) or not re.fullmatch(r'https://[A-Za-z0-9.-]{1,253}(:[0-9]{1,5})?', url.strip().rstrip('/')):
                raise ValueError('Portal address must look like https://omnis.parason.io')
            updates['public_url'] = url.strip().rstrip('/')
        with self.connect() as db:
            for key, value in updates.items():
                if self.pool:
                    db.execute('INSERT INTO app_settings(key,value,updated_at) VALUES(?,?,?) '
                               'ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at', (key, value, now()))
                else:
                    db.execute('INSERT OR REPLACE INTO app_settings(key,value,updated_at) VALUES(?,?,?)', (key, value, now()))
            self._audit(db, 'settings.email_updated', '', ','.join(sorted(updates)) or 'nothing')
        return self.email_settings()

    def sign_in_settings(self):
        with self.connect() as db:
            chosen = self._email_code_roles(db)
            using = {r['role']: r['n'] for r in db.execute("SELECT role,COUNT(*) AS n FROM users WHERE active=1 AND mfa_method<>'app' GROUP BY role")}
        return {'email_code_roles': chosen,
                'eligible_roles': [{'id': role, 'label': ROLES[role], 'users': using.get(role, 0)} for role in EMAIL_CODE_ROLES],
                'email_configured': self.email_settings()['configured']}

    def save_sign_in_settings(self, payload):
        from .management import only
        only(payload, ('email_code_roles',))
        roles = payload.get('email_code_roles')
        if not isinstance(roles, list) or len(roles) > len(EMAIL_CODE_ROLES) or not all(isinstance(r, str) and r in EMAIL_CODE_ROLES for r in roles):
            raise ValueError('email_code_roles must be a list of: ' + ', '.join(EMAIL_CODE_ROLES))
        value = ','.join(role for role in EMAIL_CODE_ROLES if role in roles)
        with self.connect() as db:
            if self.pool:
                db.execute('INSERT INTO app_settings(key,value,updated_at) VALUES(?,?,?) '
                           'ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at', ('email_code_roles', value, now()))
            else:
                db.execute('INSERT OR REPLACE INTO app_settings(key,value,updated_at) VALUES(?,?,?)', ('email_code_roles', value, now()))
            # Pending code steps and unused codes of every user stop here; signed-in sessions carry on.
            db.execute("DELETE FROM user_sessions WHERE stage<>'full'")
            db.execute('UPDATE user_email_codes SET used_at=? WHERE used_at IS NULL', (now(),))
            self._audit(db, 'settings.sign_in_updated', '', f"email codes: {value or 'no roles'}")
        return self.sign_in_settings()

    def record_email_test(self, to):
        with self.connect() as db:
            self._audit(db, 'settings.email_test_sent', '', to)

    def audit_log(self, limit=200, before=None, action=''):
        if not 1 <= limit <= 500:
            raise ValueError('limit must be between 1 and 500')
        with self.connect() as db:
            clauses, params = [], []
            if before is not None:
                clauses.append('id<?'); params.append(int(before))
            if action:
                clauses.append('action LIKE ?'); params.append(action.replace('%', '').replace('_', '') + '%')
            where = (' WHERE ' + ' AND '.join(clauses)) if clauses else ''
            rows = db.execute('SELECT * FROM audit' + where + ' ORDER BY id DESC LIMIT ?', (*params, limit)).fetchall()
        return [dict(r) for r in rows]


def dumps(value):
    return json.dumps(value, separators=(',', ':'))
