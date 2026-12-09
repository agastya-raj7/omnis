# Users, roles, sites and sign-in

Decided 2026-12-02 with the user: 8–10 users initially, five fixed roles, site master list managed in
Settings, contractor-limited logins only when needed, authenticator app (TOTP) required for everyone,
Omnis passwords (no Microsoft 365 SSO yet), outgoing mail through Amazon SES SMTP (STARTTLS).

## Sign-in

1. Email + password (scrypt, min 12 chars, common/name-based passwords refused).
2. 6-digit authenticator code (RFC 6238, ±30 s, each code usable once) or a one-time recovery code.
   First sign-in shows a QR code, then 10 recovery codes (stored hashed).
3. Session: HttpOnly, SameSite=Strict, Secure (behind nginx) cookie; 30 min idle, 12 h absolute.
   Writes with the cookie also need the `X-Omnis-Request: 1` header (CSRF defence).

Lockouts: 5 wrong passwords/codes lock the account 15 min (Owner can unlock); 30 failures per IP in
10 min block that IP 15 min. Unknown emails get the same message as wrong passwords.

New users get a one-time setup link (24 h); resets use a 1 h link. If email is not configured or
sending fails, the Owner is shown the link to pass on privately.

## Roles (fixed)

| Permission | Owner | Terminal Manager | HR Admin | Enrolment Operator | Viewer |
|---|---|---|---|---|---|
| Overview | ✓ | ✓ | ✓ | ✓ | ✓ |
| See employees | ✓ | ✓ | ✓ | ✓ | |
| Add/edit employees | ✓ | | ✓ | | |
| Put people on terminals, capture faces | ✓ | | ✓ | ✓ | |
| Copy faces between terminals | ✓ | | ✓ | ✓ | |
| Link users created on terminals | ✓ | | ✓ | | |
| See terminals | ✓ | ✓ | ✓ | ✓ | ✓ |
| Add/configure terminals | ✓ | ✓ | | | |
| Punch history | ✓ | ✓ | ✓ | | ✓ |
| Reports | ✓ | | ✓ | | ✓ |
| CSV/Excel export | ✓ | | per user | | per user |
| Users, sites, email settings, audit log | ✓ | | | | |

Scope: Owner always sees all sites. Every other user has "all sites" or a list of sites; employees,
terminals, punches (by terminal site), reports and operations are filtered on the server. Viewers may
also be limited to one contractor. Records outside scope answer 404.

Safeguards: at least one active Owner; nobody can change their own role or deactivate themselves; any
access change ends that user's sessions immediately. Every change is in the audit log with the person's
email (`audit.actor`).

## Sites

`sites` master list (migration 008 seeded it from existing employee/terminal sites). Employee and
terminal site fields are drop-downs. Renaming a site updates employees, terminals and user access.
Inactive sites cannot be chosen for new records.

## Email (Settings → Email)

SMTP host/port (587/2587/25, STARTTLS always required, certificate verified), username, password,
sender, sender name, portal address for links. The SMTP password and TOTP seeds are encrypted
(Fernet) with a key derived from `ADMIN_TOKEN`: rotating `ADMIN_TOKEN` means re-entering the SMTP
password and every user re-enrolling their authenticator (Owner: Reset authenticator).

## Emergency access

The shared `ADMIN_TOKEN` no longer signs in to the portal. It works as an API bearer token only if
`OMNIS_TOKEN_API=1` is set (tests only; not in production). To create the first Owner, or recover when
every Owner is locked out, run on the VM:

    cd /home/it/omnis
    sudo docker compose exec app python -m attendance.cli create-owner --email someone@parason.com --name "Full Name"

It prints a one-time link (setup 24 h, or reset 1 h for an existing account) and is audited.

## nginx

`/api/` requests without a session cookie or bearer token (sign-in attempts, scanners) use the strict
30 req/min per-IP zone; signed-in browsers use the normal 10 req/s zone so an office behind one IP is
not throttled as one user.
