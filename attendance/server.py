"""ASGI application. Start with uvicorn attendance.server:create_app --factory."""
import csv
import io
import json
import logging
import threading
import os
import secrets
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from .store import Store

STATIC = Path(__file__).resolve().parent.parent / 'static'


def create_app(device_only=False):
    token = os.environ.get('ADMIN_TOKEN', '')
    if len(token) < 32:
        raise RuntimeError('ADMIN_TOKEN must be a random secret of at least 32 characters')
    url = os.environ.get('DATABASE_URL', '')
    if not url:
        raise RuntimeError('Set DATABASE_URL; use postgresql://... on the VM or sqlite:///data/local.sqlite3 for local tests')
    if not url.startswith(('postgresql://', 'sqlite:///')):
        raise RuntimeError('Unsupported DATABASE_URL')
    database = url.removeprefix('sqlite:///')
    from .netpolicy import load_policy
    # Fail fast on unsafe/invalid network policy (see docs/NETWORK_SECURITY.md).
    lan_networks, trusted_proxies = load_policy(os.environ)
    holder = {}

    @asynccontextmanager
    async def lifespan(app):
        holder['store'] = Store(database)
        from .accounts import Vault
        holder['store'].vault = Vault(token)
        stop_worker = None
        if not device_only and os.environ.get('OMNIS_FACE_WORKER', '1') == '1':
            from .faces import start_direct_worker
            stop_worker = start_direct_worker(holder['store'])
        yield
        if stop_worker:
            stop_worker.set()
        if holder['store'].pool:
            holder['store'].pool.close()

    app = FastAPI(title='Omnis Attendance Monitor', version='0.2.0', lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)

    if device_only:
        known = {'login', 'poll', 'getcmd', 'updatecmd', 'getconfig', 'updateconfig', 'setevent'}

        @app.middleware('http')
        async def protocol_diagnostics(request, call_next):
            response = await call_next(request)
            if request.url.path != '/healthz':
                candidate = request.url.path.rsplit('/', 1)[-1].lower()
                action = candidate if candidate in known else 'unrecognized'
                scheme = request.headers.get('authorization', '').split(' ', 1)[0]
                scheme = scheme if scheme in ('Basic', 'Digest') else 'none_or_other'
                # Never log URL/query values, authorization values or request bodies.
                logging.getLogger('uvicorn.error').info('Matrix source=%s action=%s prefix_ok=%s auth=%s status=%s',
                    request.client.host, action, request.url.path.lower().startswith('/matrix/push/'), scheme, response.status_code)
                if response.status_code == 400:
                    import re
                    keys = [name if re.fullmatch('[A-Za-z0-9_-]{1,40}', name) else 'unrecognized'
                            for name in request.query_params.keys()]
                    logging.getLogger('uvicorn.error').info('Matrix rejected request method=%s parameter_names=%s body_bytes=%s',
                        request.method, keys, request.headers.get('content-length', 'unspecified'))
            return response

    def store():
        return holder['store']

    from .matrix import mount_protocol
    from .errors import Conflict, NotFound
    mount_protocol(app, store, lan_networks)

    @app.exception_handler(Conflict)
    async def conflict(request, exc):
        return JSONResponse({'error': str(exc)}, status_code=409)

    @app.exception_handler(PermissionError)
    async def forbidden(request, exc):
        return JSONResponse({'error': str(exc) or 'Not allowed'}, status_code=403)

    @app.exception_handler(NotFound)
    async def not_found(request, exc):
        return JSONResponse({'error': str(exc)}, status_code=404)

    def bearer(request):
        value = request.headers.get('authorization', '')
        return value[7:] if value.startswith('Bearer ') else ''

    from .netpolicy import AuthThrottle
    # Per-client-IP lockout for wrong administrator tokens (single process, bounded memory).
    admin_throttle = AuthThrottle(ip_max_failures=10, window=600, cooldown=900, max_entries=4096)
    app.state.admin_throttle = admin_throttle

    from starlette.concurrency import run_in_threadpool
    from .accounts import ALL_PERMISSIONS, CURRENT, Principal
    # Break-glass only: the shared ADMIN_TOKEN works as an API bearer token solely when OMNIS_TOKEN_API=1.
    token_api = os.environ.get('OMNIS_TOKEN_API', '') == '1'
    session_cookie, pending_cookie = 'omnis_session', 'omnis_pending'
    login_throttle = AuthThrottle(max_failures=10, ip_max_failures=30, window=600, cooldown=900, max_entries=4096)
    app.state.holder = holder  # tests reach the store through this
    app.state.login_throttle = login_throttle

    def client_ip(request):
        return request.client.host if request.client else ''

    def token_principal(request):
        source = client_ip(request)
        if not request.headers.get('authorization', '').strip() or request.headers['authorization'].strip() == 'Bearer':
            # No credential presented: nothing guessed, not counted.
            raise HTTPException(401, 'Sign in required')
        wait = admin_throttle.retry_after(admin_throttle.keys(source))
        if wait:
            # Checked before comparing the token.
            raise HTTPException(429, 'Too many failed sign-in attempts; try again later', headers={'Retry-After': str(wait)})
        if not token_api or not secrets.compare_digest(bearer(request).encode(), token.encode()):
            admin_throttle.failure(admin_throttle.keys(source))
            logging.getLogger('uvicorn.error').warning('Admin auth rejected source=%s path=%s', source, request.url.path)
            raise HTTPException(401, 'Sign in with your Omnis account')
        return Principal('admin-token', 'admin-token', 'Administrator token', 'owner', ALL_PERMISSIONS, via_token=True)

    async def principal(request: Request):
        if request.headers.get('authorization'):
            return token_principal(request)
        cookie = request.cookies.get(session_cookie, '')
        if not cookie:
            raise HTTPException(401, 'Sign in required')
        session, user = await run_in_threadpool(store().session, cookie)
        if not session or session['stage'] != 'full':
            raise HTTPException(401, 'Your session has ended. Please sign in again.')
        return await run_in_threadpool(store().principal_for, user, session['id'])

    def need(*permissions, any_of=False):
        async def dependency(request: Request):
            who = await principal(request)
            allowed = any(who.can(p) for p in permissions) if any_of else all(who.can(p) for p in permissions)
            if not allowed:
                raise HTTPException(403, 'Your role does not allow this. Ask an Owner if you need access.')
            CURRENT.set(who)
            request.state.principal = who
            return who
        dependency.permissions = permissions
        return dependency

    async def signed_in(request: Request):
        who = await principal(request)
        CURRENT.set(who)
        request.state.principal = who
        return who

    @app.middleware('http')
    async def request_guard(request, call_next):
        # Cookie-authenticated writes must carry a custom header: browsers cannot add it cross-site
        # without a CORS preflight, which Omnis never grants (CSRF defence on top of SameSite=Strict).
        # A NUL byte is never valid in an identifier, name or filter, and PostgreSQL rejects it in text.
        raw_target = request.scope.get('raw_path', b'') + b'?' + request.scope.get('query_string', b'')
        if b'%00' in raw_target or b'\x00' in raw_target:
            return JSONResponse({'error': 'Invalid characters in the request'}, status_code=400)
        cookie_based = bool(request.cookies.get(session_cookie) or request.cookies.get(pending_cookie)
                            or request.url.path.startswith('/api/auth/'))
        if (request.url.path.startswith('/api/') and request.method not in ('GET', 'HEAD', 'OPTIONS') and cookie_based
                and not request.headers.get('authorization') and request.headers.get('x-omnis-request') != '1'):
            return JSONResponse({'error': 'Missing request header'}, status_code=403)
        return await call_next(request)

    @app.middleware('http')
    async def headers(request, call_next):
        response = await call_next(request)
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Content-Security-Policy'] = ("default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; "
                                                       "frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'")
        return response

    @app.exception_handler(ValueError)
    async def invalid(request, exc):
        if device_only:
            safe_reasons = {'Unexpected device fields', 'Unexpected device body', 'Duplicate device field',
                            'Conflicting device field', 'Missing device identity', 'Malformed device XML', 'Invalid device XML',
                            'Invalid device-type'}
            reason = str(exc) if str(exc) in safe_reasons else type(exc).__name__
            logging.getLogger('uvicorn.error').info('Matrix request validation=%s', reason)
        return JSONResponse({'error': str(exc)}, status_code=400)

    @app.exception_handler(sqlite3.IntegrityError)
    async def sqlite_conflict(request, exc):
        return JSONResponse({'error': 'Record already exists'}, status_code=409)

    if url.startswith('postgresql://'):
        from psycopg.errors import DataError, UniqueViolation
        app.add_exception_handler(UniqueViolation, sqlite_conflict)

        async def bad_value(request, exc):
            # Safety net: a value PostgreSQL cannot store (bad encoding, out of range) is the caller's
            # error, not a server fault. No database text is returned.
            return JSONResponse({'error': 'Invalid value in the request'}, status_code=400)
        app.add_exception_handler(DataError, bad_value)

        from psycopg import OperationalError
        from psycopg_pool import PoolTimeout

        async def database_down(request, exc):
            # The database cannot be reached: say so plainly (the HRMS feed must never see a 200 on failure).
            logging.getLogger('uvicorn.error').error('Database unavailable: %s', type(exc).__name__)
            return JSONResponse({'error': 'Database unavailable'}, status_code=503, headers={'Retry-After': '30'})
        app.add_exception_handler(OperationalError, database_down)
        app.add_exception_handler(PoolTimeout, database_down)

    async def payload(request: Request):
        if request.headers.get('content-type', '').split(';')[0] != 'application/json':
            raise HTTPException(415, 'Use application/json')
        chunks = []
        total = 0
        async for chunk in request.stream():
            total += len(chunk)
            if total > 1024 * 1024:
                raise HTTPException(413, 'Maximum request size is 1 MiB')
            chunks.append(chunk)
        raw = b''.join(chunks).decode('utf-8')
        if '\x00' in raw or '\\u0000' in raw:
            raise ValueError('Invalid characters in the request')
        try:
            data = json.loads(raw)
        except RecursionError:  # e.g. 100,000 nested brackets
            raise ValueError('Request is nested too deeply') from None
        if not isinstance(data, dict):
            raise ValueError('Request must be an object')
        return data, raw

    @app.get('/healthz')
    def health(db=Depends(store)):
        # A DB query verifies storage is reachable, not just the web process.
        with db.connect() as connection:
            connection.execute('SELECT 1').fetchone()
        return {'status': 'ok', 'matrix_adapter': 'push_pilot', 'matrix_hardware_verified': False}

    if device_only:
        return _with_proxy_trust(app, trusted_proxies)

    # ================================================================ accounts & sign-in
    from .accounts import ROLES, ROLE_PERMISSIONS, SETUP_TOKEN_HOURS, RESET_TOKEN_HOURS
    from . import mailer

    def set_cookie(response, request, name, value, max_age=None):
        response.set_cookie(name, value, max_age=max_age, httponly=True, samesite='strict', path='/',
                            secure=request.url.scheme == 'https')

    def login_guard(request, email=''):
        wait = login_throttle.retry_after(login_throttle.keys(client_ip(request)))
        if wait:
            raise HTTPException(429, 'Too many sign-in attempts from this network. Try again in 15 minutes.',
                                headers={'Retry-After': str(wait)})

    def me_payload(who):
        return {'id': who.user_id, 'email': who.email, 'name': who.name, 'role': who.role, 'role_label': ROLES[who.role],
                'permissions': sorted(who.permissions), 'sites': None if who.sites is None else sorted(who.sites),
                'contractor_name': who.contractor, 'via_token': who.via_token}

    def link_url(db, token, purpose):
        base = db.email_settings()['public_url'].rstrip('/')
        return f"{base}/{'setup' if purpose == 'setup' else 'reset'}?token={token}"

    def mail_link(db, user, token, purpose):
        """Email a setup/reset link. Returns (sent, error_text)."""
        url = link_url(db, token, purpose)
        if purpose == 'setup':
            from .accounts import ROLES as role_names
            role = role_names.get(user.get('role'), '')
            sites = 'All sites' if user.get('all_sites') or user.get('role') == 'owner' else ', '.join(user.get('sites') or [])
            who = CURRENT.get()
            inviter = who.name if who and not who.via_token and who.user_id != 'cli' else ''
            subject, text, html = mailer.invite(user['name'], url, SETUP_TOKEN_HOURS, user['email'], role, sites, inviter,
                                                email_code=user.get('mfa_method_effective') == 'email')
        else:
            subject, text, html = mailer.reset(user['name'], url, RESET_TOKEN_HOURS)
        try:
            mailer.send(db.email_settings(reveal=True), user['email'], subject, text, html)
            return True, ''
        except (mailer.MailError, RuntimeError) as error:
            logging.getLogger('uvicorn.error').warning('Email to user failed: %s', error)
            return False, str(error)

    def notify(db, user, headline, detail, ip=''):
        try:
            if db.email_settings()['configured']:
                subject, text, html = mailer.notice(user['name'], headline, detail, ip)
                mailer.send(db.email_settings(reveal=True), user['email'], subject, text, html)
        except (mailer.MailError, RuntimeError) as error:
            logging.getLogger('uvicorn.error').warning('Security notice email failed: %s', error)

    @app.post('/api/auth/login')
    def auth_login(request: Request, body=Depends(payload), db=Depends(store)):
        login_guard(request)
        data = body[0]
        try:
            pending, stage = db.sign_in(data.get('email'), data.get('password'), client_ip(request), request.headers.get('user-agent', ''))
        except PermissionError as error:
            login_throttle.failure(login_throttle.keys(client_ip(request)))
            raise HTTPException(401, str(error)) from None
        response = JSONResponse({'stage': stage, 'methods': db.mfa_choices(pending) if stage == 'mfa' else []})
        set_cookie(response, request, pending_cookie, pending, max_age=600)
        response.delete_cookie(session_cookie, path='/')
        return response

    def finish(request, token, extra=None):
        response = JSONResponse({'stage': 'done', **(extra or {})})
        set_cookie(response, request, session_cookie, token)
        response.delete_cookie(pending_cookie, path='/')
        return response

    @app.post('/api/auth/mfa')
    def auth_mfa(request: Request, body=Depends(payload), db=Depends(store)):
        login_guard(request)
        try:
            token, detail = db.check_mfa_detail(request.cookies.get(pending_cookie, ''), body[0].get('code'), client_ip(request))
        except PermissionError as error:
            login_throttle.failure(login_throttle.keys(client_ip(request)))
            raise HTTPException(401, str(error)) from None
        if detail['via'] == 'email' and detail['new_address']:
            threading.Thread(target=notify, name='sign-in-notice', daemon=True, args=(
                db, detail['user'], 'New sign-in with an email code',
                'Your Omnis account was just signed in to with an emailed code, from an address it has not been used from in the last 30 days.',
                client_ip(request))).start()
        return finish(request, token)

    @app.post('/api/auth/mfa/email')
    def auth_mfa_email(request: Request, db=Depends(store)):
        """Email a one-time code for the pending sign-in (only for users an Owner has allowed it for)."""
        from .accounts import EMAIL_CODE_SECONDS, RateLimited
        login_guard(request)
        pending = request.cookies.get(pending_cookie, '')
        try:
            user, code = db.issue_email_code(pending, client_ip(request))
        except PermissionError as error:
            login_throttle.failure(login_throttle.keys(client_ip(request)))
            raise HTTPException(401, str(error)) from None
        except RateLimited as error:
            raise HTTPException(429, str(error), headers={'Retry-After': str(error.wait)}) from None
        minutes = EMAIL_CODE_SECONDS // 60
        try:
            subject, text, html = mailer.sign_in_code(user['name'], code, minutes, client_ip(request))
            mailer.send(db.email_settings(reveal=True), user['email'], subject, text, html)
        except (mailer.MailError, RuntimeError) as error:
            logging.getLogger('uvicorn.error').warning('Sign-in code email failed: %s', error)
            db.discard_email_code(pending)
            raise HTTPException(503, 'The code could not be emailed. Try again shortly, or contact your Omnis administrator.') from None
        return {'sent': True, 'minutes': minutes, 'wait': 60}

    @app.get('/api/auth/mfa/setup')
    def auth_mfa_setup(request: Request, db=Depends(store)):
        try:
            info = db.mfa_setup_secret(request.cookies.get(pending_cookie, ''))
        except PermissionError as error:
            raise HTTPException(401, str(error)) from None
        return {'secret': info['secret'], 'email': info['email'], 'issuer': 'Omnis'}

    @app.get('/api/auth/mfa/qr.svg')
    def auth_mfa_qr(request: Request, db=Depends(store)):
        import segno
        try:
            info = db.mfa_setup_secret(request.cookies.get(pending_cookie, ''))
        except PermissionError as error:
            raise HTTPException(401, str(error)) from None
        out = io.BytesIO()
        segno.make(info['uri'], error='m').save(out, kind='svg', scale=6, border=2, xmldecl=False, dark='#111', light='#fff')
        return Response(out.getvalue(), media_type='image/svg+xml')

    @app.post('/api/auth/mfa/setup')
    def auth_mfa_confirm(request: Request, body=Depends(payload), db=Depends(store)):
        login_guard(request)
        try:
            token, codes = db.mfa_setup_confirm(request.cookies.get(pending_cookie, ''), body[0].get('code'), client_ip(request))
        except PermissionError as error:
            raise HTTPException(401, str(error)) from None
        return finish(request, token, {'recovery_codes': codes})

    @app.post('/api/auth/logout')
    def auth_logout(request: Request, db=Depends(store)):
        db.sign_out(request.cookies.get(session_cookie, ''))
        db.sign_out(request.cookies.get(pending_cookie, ''))
        response = JSONResponse({'signed_out': True})
        response.delete_cookie(session_cookie, path='/')
        response.delete_cookie(pending_cookie, path='/')
        return response

    @app.get('/api/auth/me')
    def auth_me(who=Depends(signed_in)):
        return me_payload(who)

    @app.get('/api/auth/link')
    def auth_link(token: str, request: Request, db=Depends(store)):
        login_guard(request)
        try:
            return db.link_info(token)
        except NotFound:
            login_throttle.failure(login_throttle.keys(client_ip(request)))
            raise

    @app.post('/api/auth/link')
    def auth_use_link(request: Request, body=Depends(payload), db=Depends(store)):
        login_guard(request)
        try:
            result = db.use_link(body[0].get('token'), body[0].get('password'))
        except NotFound:
            login_throttle.failure(login_throttle.keys(client_ip(request)))
            raise
        if result['purpose'] == 'reset':
            notify(db, result, 'Your password was reset', 'The password for your Omnis account was just reset using an emailed link.', client_ip(request))
        return result

    @app.post('/api/auth/forgot')
    def auth_forgot(request: Request, body=Depends(payload), db=Depends(store)):
        login_guard(request)
        # Every request counts towards the per-network limit, so this cannot be used to spam mailboxes.
        login_throttle.failure(login_throttle.keys(client_ip(request)))
        user, token = db.reset_request(body[0].get('email'))
        if user:
            # Sent in the background so the response time does not reveal whether the account exists.
            threading.Thread(target=mail_link, args=(db, user, token, 'reset'), name='reset-mail', daemon=True).start()
        return {'message': 'If that email belongs to an active Omnis account, a reset link is on its way.'}

    # ---------------------------------------------------------------- my profile
    @app.get('/api/profile')
    def profile(who=Depends(signed_in), db=Depends(store)):
        if who.via_token:
            raise HTTPException(400, 'The administrator token has no profile')
        return db.my_profile(who)

    @app.post('/api/profile/password')
    def profile_password(request: Request, body=Depends(payload), who=Depends(signed_in), db=Depends(store)):
        if who.via_token:
            raise HTTPException(400, 'The administrator token has no profile')
        user = db.change_password(who, body[0].get('current_password'), body[0].get('new_password'))
        notify(db, user, 'Your password was changed', 'The password for your Omnis account was just changed from My profile. Your other devices were signed out.', client_ip(request))
        return {'changed': True}

    @app.post('/api/profile/recovery-codes')
    def profile_recovery(body=Depends(payload), who=Depends(signed_in), db=Depends(store)):
        if who.via_token:
            raise HTTPException(400, 'The administrator token has no profile')
        return {'recovery_codes': db.regenerate_recovery_codes(who, body[0].get('code'))}

    @app.post('/api/profile/sessions/end-others')
    def profile_end_sessions(who=Depends(signed_in), db=Depends(store)):
        return db.end_my_other_sessions(who)

    # ---------------------------------------------------------------- users (Owner)
    @app.get('/api/users', dependencies=[Depends(need('users.manage'))])
    def users(db=Depends(store)):
        return {'items': db.users(), 'email_code_roles': db.sign_in_settings()['email_code_roles'], 'roles': [{'id': k, 'label': v, 'permissions': sorted(ROLE_PERMISSIONS[k])} for k, v in ROLES.items()]}

    @app.post('/api/users', dependencies=[Depends(need('users.manage'))], status_code=201)
    def create_user(body=Depends(payload), db=Depends(store)):
        created = db.create_user(body[0])
        sent, error = mail_link(db, created['user'], created['setup_token'], 'setup')
        result = {'user': created['user'], 'email_sent': sent}
        if not sent:
            result.update(email_error=error, setup_url=link_url(db, created['setup_token'], 'setup'))
        return result

    @app.put('/api/users/{user_id}', dependencies=[Depends(need('users.manage'))])
    def update_user(user_id: str, body=Depends(payload), db=Depends(store)):
        return db.update_user(user_id, body[0])

    @app.post('/api/users/{user_id}/send-link', dependencies=[Depends(need('users.manage'))])
    def user_link(user_id: str, db=Depends(store)):
        # Setup link while the user has no password yet, otherwise a password-reset link.
        user, token, purpose = db.issue_user_link(user_id, 'reset')
        user = next((u for u in db.users() if u['id'] == user_id), user)  # role/sites for the invitation
        sent, error = mail_link(db, user, token, purpose)
        result = {'purpose': purpose, 'email_sent': sent}
        if not sent:
            result.update(email_error=error, url=link_url(db, token, purpose))
        return result

    @app.post('/api/users/{user_id}/reset-mfa', dependencies=[Depends(need('users.manage'))])
    def user_reset_mfa(user_id: str, db=Depends(store)):
        return db.reset_user_mfa(user_id)

    @app.post('/api/users/{user_id}/unlock', dependencies=[Depends(need('users.manage'))])
    def user_unlock(user_id: str, db=Depends(store)):
        return db.unlock_user(user_id)

    @app.post('/api/users/{user_id}/end-sessions', dependencies=[Depends(need('users.manage'))])
    def user_end_sessions(user_id: str, db=Depends(store)):
        return db.revoke_user_sessions(user_id)

    # ---------------------------------------------------------------- sites master list
    @app.get('/api/sites')
    def sites(who=Depends(signed_in), db=Depends(store)):
        items = db.sites()
        if who.sites is not None:
            items = [s for s in items if s['name'] in who.sites]
        if not who.can('sites.manage'):
            items = [{'name': s['name'], 'active': s['active']} for s in items]
        return items

    @app.post('/api/sites', dependencies=[Depends(need('sites.manage'))], status_code=201)
    def create_site(body=Depends(payload), db=Depends(store)):
        return db.create_site(body[0])

    @app.put('/api/sites/{name}', dependencies=[Depends(need('sites.manage'))])
    def update_site(name: str, body=Depends(payload), db=Depends(store)):
        return db.update_site(name, body[0])

    # ---------------------------------------------------------------- contractors master list
    @app.get('/api/contractors')
    def contractors(who=Depends(signed_in), db=Depends(store)):
        items = db.contractors()
        if who.contractor:
            items = [c for c in items if c['name'] == who.contractor]
        if not who.can('sites.manage'):
            items = [{'name': c['name'], 'active': c['active']} for c in items]
        return items

    @app.post('/api/contractors', dependencies=[Depends(need('sites.manage'))], status_code=201)
    def create_contractor(body=Depends(payload), db=Depends(store)):
        return db.create_contractor(body[0])

    @app.put('/api/contractors/{name}', dependencies=[Depends(need('sites.manage'))])
    def update_contractor(name: str, body=Depends(payload), db=Depends(store)):
        return db.update_contractor(name, body[0])

    # ---------------------------------------------------------------- email settings
    @app.get('/api/settings/email', dependencies=[Depends(need('settings.manage'))])
    def email_settings(db=Depends(store)):
        return db.email_settings()

    @app.put('/api/settings/email', dependencies=[Depends(need('settings.manage'))])
    def save_email_settings(body=Depends(payload), db=Depends(store)):
        return db.save_email_settings(body[0])

    @app.get('/api/settings/sign-in', dependencies=[Depends(need('settings.manage'))])
    def sign_in_settings(db=Depends(store)):
        return db.sign_in_settings()

    @app.put('/api/settings/sign-in', dependencies=[Depends(need('settings.manage'))])
    def save_sign_in_settings(body=Depends(payload), db=Depends(store)):
        return db.save_sign_in_settings(body[0])

    @app.post('/api/settings/email/test', dependencies=[Depends(need('settings.manage'))])
    def test_email(body=Depends(payload), db=Depends(store)):
        from .accounts import clean_email
        from .management import only
        only(body[0], ('to',))
        to = clean_email(body[0].get('to'))
        try:
            settings = db.email_settings(reveal=True)
            subject, text, html = mailer.test(CURRENT.get().email if CURRENT.get() else '', settings)
            mailer.send(settings, to, subject, text, html)
        except (mailer.MailError, RuntimeError) as error:
            raise HTTPException(502, str(error)) from None
        db.record_email_test(to)
        return {'sent': True, 'to': to}

    # ---------------------------------------------------------------- HRMS punch feed (docs/HRMS_FEED.md)
    @app.get('/api/hrms-feed', dependencies=[Depends(need('settings.manage'))])
    def hrms_feed_status(db=Depends(store)):
        return db.feed_account()

    @app.post('/api/hrms-feed/password', dependencies=[Depends(need('settings.manage'))])
    def hrms_feed_issue(body=Depends(payload), db=Depends(store)):
        # Creates the login or replaces its password. The password is in this response only.
        return db.feed_account_issue(body[0])

    @app.put('/api/hrms-feed', dependencies=[Depends(need('settings.manage'))])
    def hrms_feed_update(body=Depends(payload), db=Depends(store)):
        return db.feed_account_update(body[0])

    @app.delete('/api/hrms-feed', dependencies=[Depends(need('settings.manage'))])
    def hrms_feed_delete(db=Depends(store)):
        return db.feed_account_delete()

    feed_throttle = AuthThrottle(max_failures=10, ip_max_failures=20, window=600, cooldown=900, max_entries=1024)
    app.state.feed_throttle = feed_throttle

    def feed_login(request: Request, db=Depends(store)):
        """Basic auth with the one feed login, from an allowed address. Never a portal session or the admin token."""
        import base64, binascii
        source = client_ip(request)
        challenge = HTTPException(401, 'Feed login required', headers={'WWW-Authenticate': 'Basic realm="Omnis HRMS feed"'})
        header = request.headers.get('authorization', '')
        if not header:
            raise challenge
        wait = feed_throttle.retry_after(feed_throttle.keys(source))
        if wait:
            raise HTTPException(429, 'Too many failed attempts; try again later', headers={'Retry-After': str(wait)})
        try:
            if not header.startswith('Basic ') or len(header) > 512:
                raise ValueError('scheme')
            username, password = base64.b64decode(header[6:], validate=True).decode().split(':', 1)
        except (ValueError, UnicodeError, binascii.Error):
            username = password = ''
        if not username or not db.feed_authenticate(username, password, source):
            feed_throttle.failure(feed_throttle.keys(source))
            logging.getLogger('uvicorn.error').info('HRMS feed login rejected source=%s', source)
            raise challenge
        return source

    @app.get('/hrms/ping')
    def hrms_ping(source=Depends(feed_login)):
        return {'ok': True}

    @app.get('/hrms/punches')
    def hrms_punches(request: Request, source=Depends(feed_login), db=Depends(store)):
        allowed = {'from', 'to', 'limit', 'after_index'}
        query = request.query_params
        if set(query.keys()) - allowed or len(query.multi_items()) != len(set(query.keys())):
            raise ValueError('Unknown or repeated parameter; use from, to, limit, after_index')
        def number(name):
            value = query.get(name)
            if value is None:
                return None
            if not value.isascii() or not value.isdigit() or len(value) > 12:
                raise ValueError(f'{name} must be a whole number')
            return int(value)
        if 'from' not in query or 'to' not in query:
            raise ValueError('from and to are required (dates like 2026-12-14)')
        return db.feed_punches(query['from'], query['to'], number('limit'), number('after_index'), source)

    @app.get('/api/matrix/push-servers', dependencies=[Depends(need('terminals.manage'))])
    def push_servers():
        # Kept out of the public app.js: only signed-in terminal managers see internal addresses.
        return {'lan': {'address': os.environ.get('OMNIS_PUSH_LAN_ADDRESS', '192.168.0.195'), 'port': '8090', 'directory': 'matrix/push'},
                'remote': {'address': os.environ.get('OMNIS_PUSH_PUBLIC_HOST', 'omnis.parason.io'), 'port': '443', 'directory': 'matrix/push'}}

    @app.get('/api/matrix/network-policy', dependencies=[Depends(need('terminals.view'))])
    def network_policy():
        return {'lan_networks': [str(n) for n in lan_networks]}

    @app.get('/api/matrix/auth-rejections', dependencies=[Depends(need('terminals.view'))])
    def auth_rejections(hours: int = 24, db=Depends(store)):
        if not 1 <= hours <= 720:
            raise HTTPException(400, 'hours must be between 1 and 720')
        return db.matrix_auth_rejections(hours)

    @app.get('/api/employees', dependencies=[Depends(need('employees.view'))])
    def employees(search: str = '', after: str = '', limit: int = 100, group: str = '', site: str = '',
                  groups: list[str] = Query(default=[]), contractors: list[str] = Query(default=[]),
                  sites: list[str] = Query(default=[]), terminals: list[str] = Query(default=[]),
                  status: list[str] = Query(default=[]), db=Depends(store)):
        filters = {'groups': groups, 'contractors': contractors, 'sites': sites, 'terminals': terminals, 'status': status}
        return db.employees(search, after, limit, group, site, filters)

    @app.get('/api/employees/filter-options', dependencies=[Depends(need('employees.view'))])
    def employee_filter_options(db=Depends(store)):
        return db.employee_filter_options()

    @app.get('/api/employees/export.xlsx', dependencies=[Depends(need('employees.view', 'data.export'))])
    def employee_export(search: str = '', groups: list[str] = Query(default=[]), contractors: list[str] = Query(default=[]),
                        sites: list[str] = Query(default=[]), terminals: list[str] = Query(default=[]),
                        status: list[str] = Query(default=[]), db=Depends(store)):
        filters = {'groups': groups, 'contractors': contractors, 'sites': sites, 'terminals': terminals, 'status': status}
        data, rows = db.employee_export(search, filters)
        used = ' '.join(f'{key}={len(values)}' for key, values in filters.items() if values)
        db.audit_export('employee-list.xlsx', f"rows={rows} search={'yes' if search else 'no'} filters: {used or 'none'}")
        return Response(data, media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                        headers={'Content-Disposition': 'attachment; filename="omnis-employee-list.xlsx"'})

    def chosen_sites(data):
        sites = data.get('sites')
        if sites is None:
            sites = [data.get('site')]
        if not isinstance(sites, list) or not sites:
            raise ValueError('Choose at least one site')
        return sites

    @app.post('/api/employees', dependencies=[Depends(need('employees.edit'))], status_code=201)
    def create_employee(body=Depends(payload), db=Depends(store)):
        for site in chosen_sites(body[0]):
            db.require_site(site)
        db.require_contractor(body[0].get('contractor_name'))
        return db.save_employee(body[0])

    @app.get('/api/employees/import-template.xlsx', dependencies=[Depends(need('employees.edit'))])
    def employee_template(existing: bool = False, db=Depends(store)):
        name = 'omnis-employees.xlsx' if existing else 'omnis-employee-import-template.xlsx'
        if existing:
            db.audit_export('employees.xlsx', 'prefilled import template')
        return Response(db.employee_template(existing), media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                        headers={'Content-Disposition': f'attachment; filename="{name}"'})

    @app.post('/api/employees/import', dependencies=[Depends(need('employees.edit'))])
    async def import_employees(request: Request, apply: bool = False, db=Depends(store)):
        from .imports import MAX_BYTES
        data = bytearray()
        async for chunk in request.stream():
            data.extend(chunk)
            if len(data) > MAX_BYTES:
                raise HTTPException(413, 'The file is larger than 5 MB')
        # Runs in a worker thread; the signed-in user's scope travels with the request context.
        return await run_in_threadpool(db.import_employees, bytes(data), apply)

    @app.get('/api/employees/{employee_id}', dependencies=[Depends(need('employees.view'))])
    def employee_detail(employee_id: str, db=Depends(store)):
        return db.employee(employee_id)

    @app.put('/api/employees/{employee_id}', dependencies=[Depends(need('employees.edit'))])
    def update_employee(employee_id: str, body=Depends(payload), db=Depends(store)):
        existing = db.employee(employee_id)  # 404 outside the user's scope
        data = dict(body[0])
        requested = chosen_sites(data)
        for site in requested:
            db.require_site(site, current=site if site in existing['sites'] else None)
        db.require_contractor(data.get('contractor_name'), current=existing['contractor_name'])
        who = CURRENT.get()
        # A site-limited editor cannot see (or remove) the employee's other sites; keep them.
        hidden = [site for site in existing['sites'] if who and who.sites is not None and site not in who.sites]
        data['sites'] = list(dict.fromkeys([*requested, *hidden]))
        if 'site' not in data or data['site'] not in data['sites']:
            data['site'] = existing['site'] if existing['site'] in data['sites'] else data['sites'][0]
        return db.save_employee(data, employee_id)

    @app.get('/api/employees/{employee_id}/delete-check', dependencies=[Depends(need('employees.delete'))])
    def employee_delete_check(employee_id: str, db=Depends(store)):
        return db.employee_delete_check(employee_id)

    @app.post('/api/employees/{employee_id}/delete', dependencies=[Depends(need('employees.delete'))])
    def delete_employee(employee_id: str, body=Depends(payload), db=Depends(store)):
        from .management import only
        only(body[0], ('confirm',))
        return db.delete_employee(employee_id, body[0].get('confirm'))

    @app.get('/api/assignments', dependencies=[Depends(need('employees.view', 'terminals.view', any_of=True))])
    def assignments(employee_id: str = '', db=Depends(store)):
        return db.assignments(employee_id)

    @app.post('/api/matrix/devices', dependencies=[Depends(need('terminals.manage'))], status_code=201)
    def register_matrix(body=Depends(payload), db=Depends(store)):
        db.require_site(body[0].get('site'))
        return db.register_matrix(body[0])

    @app.get('/api/matrix/devices', dependencies=[Depends(need('terminals.view', 'enrolment.run', any_of=True))])
    def matrix_devices(db=Depends(store)):
        return db.matrix_devices()

    @app.put('/api/matrix/devices/{device_id}/commands', dependencies=[Depends(need('terminals.manage'))])
    def enable_commands(device_id: str, body=Depends(payload), db=Depends(store)):
        from .management import only
        only(body[0], ('enabled',))
        db.require_device_scope(device_id)
        return db.enable_commands(device_id, body[0].get('enabled'))

    @app.put('/api/matrix/devices/{device_id}', dependencies=[Depends(need('terminals.manage'))])
    def update_matrix(device_id: str, body=Depends(payload), db=Depends(store)):
        db.require_device_scope(device_id)
        if isinstance(body[0], dict) and 'site' in body[0]:
            current_site = next((d['site'] for d in db.matrix_devices() if d['device_id'] == device_id), None)
            db.require_site(body[0]['site'], current=current_site)
        return db.update_matrix(device_id, body[0])

    @app.put('/api/matrix/devices/{device_id}/factory-serial', dependencies=[Depends(need('terminals.manage'))])
    def factory_serial(device_id: str, body=Depends(payload), db=Depends(store)):
        from .management import only
        only(body[0], ('factory_serial',))
        db.require_device_scope(device_id)
        return db.set_factory_serial(device_id, body[0].get('factory_serial'))

    @app.get('/api/matrix/devices/{device_id}/assignment-suggestion', dependencies=[Depends(need('enrolment.run'))])
    def assignment_suggestion(device_id: str, employee_id: str, db=Depends(store)):
        db.require_device_scope(device_id); db.require_employee_scope(employee_id)
        return db.assignment_suggestion(device_id, employee_id)

    @app.post('/api/matrix/devices/{device_id}/assignments', dependencies=[Depends(need('enrolment.run'))], status_code=201)
    def assign(device_id: str, body=Depends(payload), db=Depends(store)):
        db.require_device_scope(device_id); db.require_employee_scope(str(body[0].get('employee_id', '')))
        return db.assign_employee(device_id, body[0])

    @app.post('/api/operations', dependencies=[Depends(need('enrolment.run'))], status_code=201)
    def operation(body=Depends(payload), db=Depends(store)):
        db.require_device_scope(str(body[0].get('device_id', ''))); db.require_employee_scope(str(body[0].get('employee_id', '')))
        return db.queue_operation(body[0])

    @app.post('/api/face-copies', dependencies=[Depends(need('faces.copy'))], status_code=201)
    def copy_face(body=Depends(payload), db=Depends(store)):
        for key in ('source_device_id', 'target_device_id'):
            if key == 'target_device_id' or body[0].get(key):
                db.require_device_scope(str(body[0].get(key, '')))
        db.require_employee_scope(str(body[0].get('employee_id', '')))
        return db.copy_face(body[0])

    @app.get('/api/face-copies', dependencies=[Depends(need('employees.view'))])
    def face_copies(employee_id: str, db=Depends(store)):
        db.require_employee_scope(employee_id)
        return db.face_copies(employee_id)

    @app.post('/api/face-removals', dependencies=[Depends(need('faces.copy'))])
    def remove_face(body=Depends(payload), db=Depends(store)):
        db.require_device_scope(str(body[0].get('device_id', ''))); db.require_employee_scope(str(body[0].get('employee_id', '')))
        return db.remove_face(body[0])

    @app.get('/api/face-library', dependencies=[Depends(need('faces.copy'))])
    def face_library(employee_id: str, db=Depends(store)):
        db.require_employee_scope(employee_id)
        return db.face_library(employee_id)

    @app.delete('/api/face-library/{photo_id}', dependencies=[Depends(need('faces.copy'))])
    def face_library_delete_photo(photo_id: str, employee_id: str, db=Depends(store)):
        db.require_employee_scope(employee_id)
        return db.face_library_delete_photo(employee_id, photo_id)

    @app.delete('/api/face-library', dependencies=[Depends(need('faces.copy'))])
    def face_library_delete(employee_id: str, db=Depends(store)):
        db.require_employee_scope(employee_id)
        return db.face_library_delete(employee_id)

    @app.get('/api/matrix/devices/{device_id}/device-api', dependencies=[Depends(need('terminals.manage'))])
    def device_api_get(device_id: str, db=Depends(store)):
        db.require_device_scope(device_id)
        return db.device_api_get(device_id)

    @app.put('/api/matrix/devices/{device_id}/device-api', dependencies=[Depends(need('terminals.manage'))])
    def device_api_set(device_id: str, body=Depends(payload), db=Depends(store)):
        db.require_device_scope(device_id)
        return db.device_api_set(device_id, body[0])

    @app.delete('/api/matrix/devices/{device_id}/device-api', dependencies=[Depends(need('terminals.manage'))])
    def device_api_delete(device_id: str, db=Depends(store)):
        db.require_device_scope(device_id)
        return db.device_api_delete(device_id)

    @app.get('/api/operations', dependencies=[Depends(need('employees.view', 'terminals.view', any_of=True))])
    def operations(employee_id: str = '', device_id: str = '', db=Depends(store)):
        return db.operations(employee_id, device_id)

    @app.post('/api/operations/{operation_id}/cancel', dependencies=[Depends(need('enrolment.run'))])
    def cancel_operation(operation_id: str, db=Depends(store)):
        db.require_operation_scope(operation_id)
        return db.cancel_operation(operation_id)

    @app.post('/api/operations/{operation_id}/resolve', dependencies=[Depends(need('enrolment.run'))])
    def resolve_operation(operation_id: str, body=Depends(payload), db=Depends(store)):
        from .management import only
        only(body[0], ('outcome',))
        db.require_operation_scope(operation_id)
        return db.resolve_operation(operation_id, body[0].get('outcome'))

    @app.put('/api/matrix/devices/{device_id}/offline-registration', dependencies=[Depends(need('terminals.manage'))])
    def configure_offline(device_id: str, body=Depends(payload), db=Depends(store)):
        db.require_device_scope(device_id)
        return db.configure_offline(device_id, body[0])

    @app.put('/api/matrix/devices/{device_id}/connection', dependencies=[Depends(need('terminals.manage'))])
    def connection_mode(device_id: str, body=Depends(payload), db=Depends(store)):
        from .management import only
        only(body[0], ('connection_mode',))
        db.require_device_scope(device_id)
        return db.connection_mode(device_id, body[0].get('connection_mode'))

    @app.get('/api/device-settings-jobs', dependencies=[Depends(need('terminals.view'))])
    def settings_jobs(device_id: str = '', db=Depends(store)):
        return db.settings_jobs(device_id)

    @app.post('/api/matrix/devices/{device_id}/scan-offline-users', dependencies=[Depends(need('terminals.manage', 'offline.import', any_of=True))])
    def scan_offline_users(device_id: str, db=Depends(store)):
        db.require_device_scope(device_id)
        return db.scan_offline_events(device_id)

    @app.put('/api/matrix/devices/{device_id}/offline-test', dependencies=[Depends(need('terminals.manage'))])
    def offline_test(device_id: str, body=Depends(payload), db=Depends(store)):
        from .management import only
        only(body[0], ('paused',))
        db.require_device_scope(device_id)
        return db.offline_test(device_id, body[0].get('paused'))

    @app.get('/api/offline-registrations', dependencies=[Depends(need('offline.import'))])
    def offline_registrations(status: str = 'pending', after: str = '', limit: int = 100, device_id: str = '', db=Depends(store)):
        return db.offline_registrations(status, after, limit, device_id)

    @app.post('/api/offline-registrations/{registration_id}/import', dependencies=[Depends(need('offline.import'))])
    def import_offline_user(registration_id: str, body=Depends(payload), db=Depends(store)):
        db.require_registration_scope(registration_id)
        if body[0].get('action') == 'link':
            db.require_employee_scope(str(body[0].get('employee_id', '')))
        elif 'site' in body[0]:
            db.require_site(body[0].get('site'))
        return db.import_offline_user(registration_id, body[0])

    @app.get('/')
    def index():
        return FileResponse(STATIC / 'index.html')

    for page_path in ('/employees', '/employees/new', '/employees/{employee_id}/edit',
                      '/terminals', '/enrolment', '/punches', '/offline-registrations', '/reports',
                      '/settings', '/settings/users', '/settings/sites', '/settings/contractors', '/settings/email', '/settings/hrms', '/settings/audit',
                      '/profile', '/setup', '/reset', '/forgot'):
        app.add_api_route(page_path, index, methods=['GET'], include_in_schema=False)

    @app.get('/app.js')
    def javascript():
        return FileResponse(STATIC / 'app.js', media_type='text/javascript')

    @app.get('/style.css')
    def css():
        return FileResponse(STATIC / 'style.css', media_type='text/css')

    @app.get('/favicon.svg')
    def favicon_svg():
        return FileResponse(STATIC / 'favicon.svg', media_type='image/svg+xml',
                            headers={'Cache-Control': 'public, max-age=86400'})

    @app.get('/favicon.ico')
    def favicon_ico():
        return FileResponse(STATIC / 'favicon.ico', media_type='image/x-icon',
                            headers={'Cache-Control': 'public, max-age=86400'})

    @app.get('/theme/{name}')
    def theme_asset(name: str):
        assets = {'observatory.png': 'image/png', 'parason-logo.png': 'image/png', 'cormorant-garamond.woff2': 'font/woff2',
                  'manrope.woff2': 'font/woff2', 'cormorant-OFL.txt': 'text/plain',
                  'manrope-OFL.txt': 'text/plain'}
        if name not in assets:
            raise HTTPException(404, 'Asset not found')
        return FileResponse(STATIC / 'theme' / name, media_type=assets[name],
                            headers={'Cache-Control': 'public, max-age=86400'})

    @app.get('/static/downloads/omnis-windows-gateway.zip', dependencies=[Depends(need('terminals.manage'))])
    @app.get('/static/downloads/omnis-gateway.zip', dependencies=[Depends(need('terminals.manage'))])
    def laptop_gateway():
        # Fixed, secret-free distribution only; never expose arbitrary local paths.
        return FileResponse(STATIC / 'downloads' / 'omnis-gateway.zip',
                            media_type='application/zip', filename='omnis-gateway.zip')

    @app.get('/api/devices', dependencies=[Depends(need('terminals.view'))])
    def devices(db=Depends(store)):
        return db.devices()

    @app.post('/api/devices', dependencies=[Depends(need('system.manage'))], status_code=201)
    def register(body=Depends(payload), db=Depends(store)):
        return db.register(body[0])

    @app.get('/api/summary', dependencies=[Depends(need('audit.view'))])
    def summary(db=Depends(store)):
        return db.summary()

    @app.get('/api/overview/today', dependencies=[Depends(need('dashboard.view'))])
    def overview_today(db=Depends(store)):
        return db.today_overview()

    @app.get('/api/audit', dependencies=[Depends(need('audit.view'))])
    def audit(limit: int = 200, before: int | None = None, action: str = '', db=Depends(store)):
        return db.audit_log(limit, before, action)

    def query_rows(device_id='', employee_id='', limit=100, before=None, db=None, start='', end='', omnis_employee_id=''):
        if not 1 <= limit <= 5000:
            raise HTTPException(400, 'limit must be between 1 and 5000')
        return db.punches(device_id, employee_id, limit, before, start, end, omnis_employee_id)

    @app.get('/api/reports/filter-options', dependencies=[Depends(need('reports.view'))])
    def attendance_filter_options(db=Depends(store)):
        return db.attendance_filter_options()

    @app.get('/api/reports/punch-import.xlsx', dependencies=[Depends(need('data.export'))])
    def punch_import(month: str, employee_group: str = '', employee_site: str = '', db=Depends(store)):
        workbook, rows, unmapped = db.payroll_punch_workbook(month, employee_group, employee_site)
        db.audit_export('punch-import.xlsx', f'month={month} group={employee_group} site={employee_site} rows={rows}')
        import re as _re
        suffix = ''.join(f'-{_re.sub("[^A-Za-z0-9]+", "-", part).strip("-").lower()}' for part in (employee_group, employee_site) if part)
        return Response(workbook, media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                        headers={'Content-Disposition': f'attachment; filename="punch-import-{month}{suffix}.xlsx"',
                                 'X-Punch-Rows': str(rows), 'X-Unmapped-Punches': str(unmapped)})

    @app.get('/api/reports/attendance', dependencies=[Depends(need('reports.view'))])
    @app.get('/api/reports/attendance.csv', dependencies=[Depends(need('reports.view', 'data.export'))])
    def attendance_report(request: Request, group_by: str = 'employee', start: str = '', end: str = '',
            employee_id: str = '', contractor_name: str = '', site: str = '', source: str = 'matrix',
            unassigned: bool = False, limit: int = 100, offset: int = 0, as_of: str = '',
            employee_group: str = '', employee_site: str = '', db=Depends(store)):
        result = db.attendance_report(group_by, start, end, employee_id, contractor_name, site,
                                      source, unassigned, limit, offset, as_of, employee_group, employee_site)
        if not request.url.path.endswith('.csv'):
            return result
        output = io.StringIO()
        # New columns are appended so existing consumers keep their column positions.
        fields = ['employee_id','employee_name','contractor_name','site','day','punches','in_count',
                  'out_count','unknown_count','identities','employees','person_days','terminals',
                  'unmapped_punches','first_punch','last_punch','unmapped_device_id','terminal_user_id','employee_group']
        db.audit_export('attendance.csv', f"group_by={group_by} start={start} end={end} site={site} rows={len(result['items'])}")
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()
        for row in result['items']:
            writer.writerow({k: "'" + v if isinstance(v,str) and v.startswith(('=','+','-','@','\t','\r','\n')) else v for k,v in row.items()})
        return Response(output.getvalue(), media_type='text/csv', headers={
            'Content-Disposition':'attachment; filename="omnis-attendance-report.csv"',
            'X-Next-Offset':str(result['next_offset']) if result['next_offset'] is not None else '',
            'X-Report-As-Of':result['as_of'], 'X-Report-Timezone':'Asia/Kolkata', 'X-Metadata-Basis':'current_employee_profile'})

    @app.get('/api/reports/attendance/day-punches', dependencies=[Depends(need('reports.view'))])
    def attendance_day_punches(day: str = '', site: str = '', employee_id: str = '', device_id: str = '',
            terminal_user_id: str = '', source: str = 'matrix', as_of: str = '', db=Depends(store)):
        return db.attendance_day_punches(day, site, employee_id, device_id, terminal_user_id, source, as_of)

    @app.get('/api/punches', dependencies=[Depends(need('punches.view'))])
    def punches(device_id: str = '', employee_id: str = '', limit: int = 100,
                before: int | None = None, start: str = '', end: str = '', omnis_employee_id: str = '',
                db=Depends(store)):
        return query_rows(device_id, employee_id, limit, before, db, start, end, omnis_employee_id)

    @app.get('/api/punches.csv', dependencies=[Depends(need('punches.view', 'data.export'))])
    def export(device_id: str = '', employee_id: str = '', limit: int = 5000,
               before: int | None = None, start: str = '', end: str = '', omnis_employee_id: str = '',
               db=Depends(store)):
        rows = query_rows(device_id, employee_id, limit, before, db, start, end, omnis_employee_id)
        db.audit_export('punches.csv', f'device={device_id} employee={employee_id or omnis_employee_id} start={start} end={end} rows={len(rows)}')
        output = io.StringIO()
        # New columns are appended so existing consumers keep their column positions.
        fields = ['id','device_id','site','source','event_id','employee_id','occurred_at','direction','received_at',
                  'omnis_employee_id','employee_name','device_name']
        writer = csv.DictWriter(output, fieldnames=fields, extrasaction='ignore')
        writer.writeheader()
        for row in rows:
            writer.writerow({k: "'" + v if isinstance(v, str) and v.startswith(('=', '+', '-', '@', '\t', '\r', '\n')) else v for k, v in row.items()})
        return Response(output.getvalue(), media_type='text/csv', headers={'Content-Disposition': 'attachment; filename="punches.csv"'})

    def device_auth(device_id: str, request: Request, db=Depends(store)):
        if not db.authenticate_device(device_id, bearer(request)):
            raise HTTPException(401, 'Device token required')

    @app.post('/api/simulator/{device_id}/events', dependencies=[Depends(device_auth)])
    def ingest(device_id: str, body=Depends(payload), db=Depends(store)):
        return db.ingest(device_id, body[0], body[1])

    return _with_proxy_trust(app, trusted_proxies)


def _with_proxy_trust(app, trusted_proxies):
    from .netpolicy import ProxyHeaders
    # Outermost layer: only OMNIS_TRUSTED_PROXIES peers may set client IP/scheme via X-Forwarded-*.
    app.add_middleware(ProxyHeaders, trusted=trusted_proxies)
    return app


def create_device_app():
    """Separate LAN listener: device protocol and health only, no dashboard/admin API."""
    return create_app(device_only=True)
