"""Break-glass administration from the VM shell (never from the browser).

    sudo docker compose exec app python -m attendance.cli create-owner --email you@parason.com --name "Your Name"

Creates an Owner, or restores Owner access to an existing account, and prints a one-time
link to set the password. Use it for the very first Owner or if every Owner is locked out.
"""
import argparse
import os
import sys


def main(argv=None):
    parser = argparse.ArgumentParser(prog='python -m attendance.cli')
    sub = parser.add_subparsers(dest='command', required=True)
    owner = sub.add_parser('create-owner', help='create or recover an Owner account')
    owner.add_argument('--email', required=True)
    owner.add_argument('--name', default='')
    notify = sub.add_parser('notify-owners', help='email a maintenance report (read from stdin) to every active Owner')
    notify.add_argument('--subject', required=True)
    notify.add_argument('--headline', default='')
    args = parser.parse_args(argv)
    url = os.environ.get('DATABASE_URL', '')
    token = os.environ.get('ADMIN_TOKEN', '')
    if not url or len(token) < 32:
        sys.exit('DATABASE_URL and ADMIN_TOKEN must be set (run inside the app container).')
    from .accounts import CURRENT, ALL_PERMISSIONS, Principal, Vault
    from .store import Store
    store = Store(url.removeprefix('sqlite:///'))
    store.vault = Vault(token)
    CURRENT.set(Principal('cli', 'cli@server', 'Server console', 'owner', ALL_PERMISSIONS))
    if args.command == 'notify-owners':
        from . import mailer
        report = sys.stdin.read()[:200000]
        settings = store.email_settings(reveal=True)
        with store.connect() as db:
            owners = db.execute("SELECT email,name FROM users WHERE role='owner' AND active=1 ORDER BY email").fetchall()
        sent = 0
        for row in owners:
            subject, text, html = mailer.report(row['name'], args.subject, args.headline or args.subject, report)
            try:
                mailer.send(settings, row['email'], subject, text, html)
                sent += 1
            except mailer.MailError as error:
                print(f"Could not email {row['email']}: {error}", file=sys.stderr)
        with store.connect() as db:
            store._audit(db, 'maintenance.report_sent', '', f'{args.subject}: emailed {sent} of {len(owners)} owner(s)')
        print(f'Report emailed to {sent} of {len(owners)} owner(s).')
        if store.pool:
            store.pool.close()
        return
    name = args.name.strip() or args.email.split('@')[0]
    link_token, created = store.bootstrap_owner(args.email, name)
    base = store.email_settings()['public_url'].rstrip('/')
    purpose = 'setup' if created else 'reset'
    with store.connect() as db:
        row = db.execute('SELECT purpose FROM user_tokens WHERE id=?',
                         (__import__('hashlib').sha256(link_token.encode()).hexdigest(),)).fetchone()
        purpose = row['purpose']
    print(('Created Owner ' if created else 'Restored Owner access for ') + args.email)
    print(f"One-time link (valid {24 if purpose == 'setup' else 1} h): {base}/{'setup' if purpose == 'setup' else 'reset'}?token={link_token}")
    if store.pool:
        store.pool.close()


if __name__ == '__main__':
    main()
