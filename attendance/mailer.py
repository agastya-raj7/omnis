"""Outgoing email (invites, password resets) over SMTP with mandatory STARTTLS."""
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, make_msgid


class MailError(RuntimeError):
    pass


def send(settings, to, subject, text, html=None):
    """settings: email_settings(reveal=True). Raises MailError with an operator-readable reason."""
    if not (settings.get('smtp_host') and settings.get('smtp_username') and settings.get('smtp_password') and settings.get('smtp_from_email')):
        raise MailError('Email is not set up yet. An Owner can configure it under Settings → Email.')
    message = EmailMessage()
    message['From'] = formataddr((settings.get('smtp_from_name') or 'Omnis', settings['smtp_from_email']))
    message['To'] = to
    message['Subject'] = subject
    message['Message-ID'] = make_msgid(domain=settings['smtp_from_email'].split('@')[-1])
    message.set_content(text)
    if html:
        message.add_alternative(html, subtype='html')
        try:
            # The logo travels inside the email (cid:), so it shows even before the portal is public
            # and is not blocked as a remote image.
            message.get_payload()[1].add_related(LOGO.read_bytes(), 'image', 'png', cid='<parason-logo>',
                                                 filename='parason-logo.png', disposition='inline')
        except OSError:
            pass
    context = ssl.create_default_context()
    try:
        with smtplib.SMTP(settings['smtp_host'], int(settings['smtp_port']), timeout=20) as smtp:
            smtp.ehlo()
            if not smtp.has_extn('starttls'):
                raise MailError('The SMTP server did not offer STARTTLS; refusing to send without encryption.')
            smtp.starttls(context=context)
            smtp.ehlo()
            smtp.login(settings['smtp_username'], settings['smtp_password'])
            smtp.send_message(message)
    except MailError:
        raise
    except smtplib.SMTPAuthenticationError:
        raise MailError('The SMTP server rejected the username or password.') from None
    except smtplib.SMTPSenderRefused:
        raise MailError('The sender address was refused. In Amazon SES the From address/domain must be verified.') from None
    except smtplib.SMTPRecipientsRefused:
        raise MailError('The recipient address was refused. In the SES sandbox, recipients must be verified too.') from None
    except ssl.SSLError as error:
        raise MailError(f'Secure connection (TLS) failed: {error.reason or error}') from None
    except (OSError, smtplib.SMTPException) as error:
        raise MailError(f'Could not send email: {error}') from None


# ------------------------------------------------------------------ branded templates
from html import escape
from pathlib import Path

LOGO = Path(__file__).resolve().parent.parent / 'static' / 'theme' / 'parason-logo.png'
INK, MUTED, GREEN, DARK, MINT, LINE, SOFT = '#182e31', '#4f6567', '#175b49', '#133431', '#bde3ad', '#d7e1de', '#f3f6f5'
FONT = "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;"


def _ist(moment=None):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    return (moment or datetime.now(ZoneInfo('UTC'))).astimezone(ZoneInfo('Asia/Kolkata')).strftime('%d %b %Y, %I:%M %p IST')


def _button(url, label):
    url, label = escape(url, quote=True), escape(label)
    return (f'<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:26px 0 8px"><tr>'
            f'<td align="center" bgcolor="{GREEN}" style="border-radius:10px">'
            f'<a href="{url}" target="_blank" style="display:inline-block;padding:14px 30px;{FONT}font-size:16px;font-weight:700;'
            f'color:#ffffff;text-decoration:none;border-radius:10px;background:{GREEN}">{label}</a></td></tr></table>')


def _facts(rows):
    cells = ''.join(f'<tr><td style="{FONT}padding:6px 14px 6px 0;font-size:13px;color:{MUTED};white-space:nowrap;vertical-align:top">{escape(k)}</td>'
                    f'<td style="{FONT}padding:6px 0;font-size:14px;color:{INK};font-weight:600">{escape(v)}</td></tr>' for k, v in rows if v)
    return (f'<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="margin:18px 0 4px;background:{SOFT};'
            f'border:1px solid {LINE};border-radius:10px"><tr><td style="padding:10px 16px"><table role="presentation" cellpadding="0" cellspacing="0" border="0">{cells}</table></td></tr></table>')


def _steps(items):
    rows = ''.join(f'<tr><td style="padding:7px 12px 7px 0;vertical-align:top"><div style="width:26px;height:26px;line-height:26px;border-radius:13px;'
                   f'background:{MINT};color:{DARK};text-align:center;{FONT}font-size:13px;font-weight:800">{n}</div></td>'
                   f'<td style="{FONT}padding:7px 0;font-size:14px;line-height:1.5;color:{INK}">{text}</td></tr>' for n, text in enumerate(items, 1))
    return f'<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:6px 0 4px">{rows}</table>'


def _page(preheader, title, body, note=''):
    """Table layout + inline styles so Gmail, Outlook and phone mail apps render it the same."""
    note_html = (f'<tr><td style="padding:0 36px 26px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">'
                 f'<tr><td style="{FONT}padding:12px 14px;font-size:12.5px;line-height:1.5;color:{MUTED};background:#fff8e6;border:1px solid #f1dfae;border-radius:8px">'
                 f'&#128274;&nbsp; {note}</td></tr></table></td></tr>') if note else ''
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light only"><meta name="supported-color-schemes" content="light only"><title>{escape(title)}</title></head>
<body style="margin:0;padding:0;background:#e9efec">
<div style="display:none;max-height:0;overflow:hidden;opacity:0">{escape(preheader)}&#8203;&nbsp;&#8203;&nbsp;&#8203;&nbsp;&#8203;&nbsp;</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#e9efec" style="background:#e9efec">
<tr><td align="center" style="padding:28px 12px">
  <table role="presentation" width="600" cellpadding="0" cellspacing="0" border="0" style="width:100%;max-width:600px;background:#ffffff;border-radius:16px;overflow:hidden;border:1px solid {LINE}">
    <tr><td align="center" style="padding:26px 24px 20px;background:#ffffff">
      <img src="cid:parason-logo" width="190" height="38" alt="PARASON" style="display:block;width:190px;height:auto;border:0;{FONT}font-size:22px;font-weight:800;color:#1d5ea8">
    </td></tr>
    <tr><td style="background:{DARK};padding:14px 36px">
      <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr>
        <td style="{FONT}font-size:20px;font-weight:800;color:#ffffff;letter-spacing:-0.3px">
          <span style="display:inline-block;width:26px;height:26px;line-height:26px;border-radius:7px;background:{MINT};color:{DARK};text-align:center;font-size:14px;margin-right:8px;vertical-align:middle">&#9673;</span><span style="vertical-align:middle">Omnis</span></td>
        <td align="right" style="{FONT}font-size:12.5px;color:{MINT};letter-spacing:0.4px">ATTENDANCE &amp; TERMINALS</td>
      </tr></table>
    </td></tr>
    <tr><td style="padding:32px 36px 8px">
      <h1 style="margin:0 0 14px;{FONT}font-size:24px;line-height:1.3;color:{INK};font-weight:800">{escape(title)}</h1>
      {body}
    </td></tr>
    {note_html}
    <tr><td style="background:{SOFT};border-top:1px solid {LINE};padding:18px 36px 22px">
      <p style="margin:0;{FONT}font-size:12px;line-height:1.6;color:{MUTED}">Sent by <strong style="color:{INK}">Omnis</strong>, the attendance system of Parason.<br>
      This is an automatic message &mdash; replies to this address are not read. For help, contact your Omnis administrator.</p>
    </td></tr>
  </table>
</td></tr></table></body></html>"""


def _p(text, size=15, color=INK, margin='0 0 12px'):
    return f'<p style="margin:{margin};{FONT}font-size:{size}px;line-height:1.6;color:{color}">{text}</p>'


def _fallback(url):
    safe = escape(url, quote=True)
    return _p(f'Button not working? Copy this link into your browser:<br><a href="{safe}" style="color:{GREEN};word-break:break-all">{escape(url)}</a>',
              size=12.5, color=MUTED, margin='14px 0 18px')


def invite(name, url, hours, email='', role='', sites='', invited_by='', email_code=False):
    first = escape(name.split()[0] if name.split() else name)
    if email_code:
        steps = ['Choose a password &mdash; at least 12 characters. A short sentence works well.',
                 'Each time you sign in, Omnis emails a 6-digit code to this address. Type it to finish signing in.']
        next_text = 'Next: choose a password. Each time you sign in, Omnis emails you a 6-digit code to type in.\n\n'
        never = 'Omnis will never ask for your password or sign-in code by email or phone.'
    else:
        steps = ['Choose a password &mdash; at least 12 characters. A short sentence works well.',
                 'Install <strong>Microsoft Authenticator</strong> or <strong>Google Authenticator</strong> on your phone and scan the QR code Omnis shows.',
                 'Save your 10 recovery codes. From then on you sign in with your password and the 6-digit code from your phone.']
        next_text = 'Next: choose a password, add Omnis to Microsoft or Google Authenticator by scanning the QR code, and save your recovery codes.\n\n'
        never = 'Omnis will never ask for your password or authenticator code by email or phone.'
    body = (_p(f'Hello {first},') +
            _p(f'An account has been created for you on <strong>Omnis</strong>, Parason&rsquo;s attendance and face-terminal system. '
               'Set it up in two minutes:') +
            _facts([('Sign-in email', email), ('Role', role), ('Sites', sites), ('Invited by', invited_by)]) +
            _button(url, 'Set up my account') +
            _p(f'This link works <strong>once</strong> and expires in <strong>{hours} hours</strong>.', size=13, color=MUTED) +
            _p('<strong>What happens next</strong>', margin='22px 0 4px') +
            _steps(steps) +
            _fallback(url))
    html = _page('Your Omnis account is ready — set your password', 'Welcome to Omnis', body,
                 never + ' If you were not expecting this invitation, ignore it &mdash; nothing happens until the link is used.')
    text = (f'Hello {name},\n\nAn Omnis account has been created for you.\n' + (f'Role: {role}\n' if role else '') + (f'Sites: {sites}\n' if sites else '') +
            f'\nSet up your account (link works once, valid {hours} hours):\n{url}\n\n'
            + next_text +
            'If you were not expecting this, ignore this email.\n\n— Omnis, Parason')
    return 'Welcome to Omnis — set up your account', text, html


def reset(name, url, hours):
    first = escape(name.split()[0] if name.split() else name)
    body = (_p(f'Hello {first},') +
            _p('We received a request to reset the password for your Omnis account. Choose a new one with the button below.') +
            _button(url, 'Choose a new password') +
            _p(f'This link works <strong>once</strong> and expires in <strong>{hours} hour{"s" if hours != 1 else ""}</strong>. '
               'Your authenticator app stays the same.', size=13, color=MUTED) + _fallback(url))
    html = _page('Reset your Omnis password', 'Reset your password', body,
                 'Didn&rsquo;t ask for this? Ignore this email &mdash; your password has not changed. If it keeps happening, tell your Omnis administrator.')
    text = (f'Hello {name},\n\nA password reset was requested for your Omnis account.\n\n'
            f'Choose a new password (link works once, valid {hours} hour):\n{url}\n\nYour authenticator app stays the same.\n\n'
            'If you did not ask for this, ignore this email; your password has not changed.\n\n— Omnis, Parason')
    return 'Reset your Omnis password', text, html


def sign_in_code(name, code, minutes, ip=''):
    """The one-time code for the second sign-in step. The code is kept out of the subject line."""
    first = escape(name.split()[0] if name.split() else name)
    shown = f'{code[:3]} {code[3:]}'
    body = (_p(f'Hello {first},') + _p('Type this code on the Omnis sign-in page to finish signing in:') +
            f'<p style="margin:18px 0;{FONT}font-size:34px;font-weight:800;letter-spacing:6px;color:{INK};text-align:center;'
            f'background:{SOFT};border:1px solid {LINE};border-radius:10px;padding:16px 8px">{escape(shown)}</p>' +
            _p(f'It works <strong>once</strong>, only for the sign-in that asked for it, and expires in <strong>{minutes} minutes</strong>.', size=13, color=MUTED) +
            _facts([('Requested', _ist()), ('From', ip)]))
    html = _page('Your Omnis sign-in code', 'Your sign-in code', body,
                 '<strong>Didn&rsquo;t try to sign in?</strong> Someone knows your password. Do not share this code with anyone; '
                 'change your password and tell your Omnis administrator.')
    text = (f'Hello {name},\n\nYour Omnis sign-in code: {shown}\n\nIt works once and expires in {minutes} minutes.\n'
            + (f'Requested from: {ip}\n' if ip else '') +
            '\nIf you did not try to sign in, someone knows your password: do not share this code, change your password '
            'and tell your Omnis administrator.\n\n— Omnis, Parason')
    return 'Your Omnis sign-in code', text, html


def notice(name, headline, detail, ip=''):
    first = escape(name.split()[0] if name.split() else name)
    body = (_p(f'Hello {first},') + _p(escape(detail)) +
            _facts([('When', _ist()), ('From', ip)]) +
            _p('If this was you, there&rsquo;s nothing else to do.', margin='18px 0 18px'))
    html = _page(headline, headline, body,
                 '<strong>Wasn&rsquo;t you?</strong> Contact your Omnis administrator immediately so they can lock the account and reset your sign-in.')
    text = f'Hello {name},\n\n{detail}\nWhen: {_ist()}\n' + (f'From: {ip}\n' if ip else '') + '\nIf this was not you, contact your Omnis administrator immediately.\n\n— Omnis, Parason'
    return f'Omnis security notice: {headline.lower()}', text, html


def test(sent_by, settings):
    body = (_p('Good news &mdash; Omnis can send email. Invitations, password-reset links and security notices will now arrive like this one.') +
            _facts([('SMTP server', f"{settings.get('smtp_host')}:{settings.get('smtp_port')} (STARTTLS)"),
                    ('Sender', settings.get('smtp_from_email')), ('Tested by', sent_by), ('Sent', _ist())]) +
            _p('Check that this message arrived in the inbox, not the spam folder, and that the Parason logo is visible.', size=13, color=MUTED, margin='16px 0 20px'))
    html = _page('Omnis email is working', 'Email is working ✓', body)
    text = f'Omnis can send email.\nServer: {settings.get("smtp_host")}:{settings.get("smtp_port")} (STARTTLS)\nTested by: {sent_by}\n\n— Omnis, Parason'
    return 'Omnis test email', text, html


def report(name, subject, headline, body_text):
    """Maintenance report for Owners (e.g. the monthly dependency audit)."""
    first = escape(name.split()[0] if name.split() else name)
    body = (_p(f'Hello {first},') + _p('Here is the scheduled maintenance report from the Omnis server.') +
            f'<pre style="margin:14px 0 18px;padding:14px;background:{SOFT};border:1px solid {LINE};border-radius:10px;'
            f'font-family:Consolas,Menlo,monospace;font-size:12px;line-height:1.5;color:{INK};white-space:pre-wrap;word-break:break-word">'
            f'{escape(body_text.strip() or "(empty)")}</pre>' +
            _p('Updates are never installed automatically: ask your Omnis administrator to test and apply them.', size=13, color=MUTED))
    html = _page(headline, headline, body)
    text = f'Hello {name},\n\n{headline}\n\n{body_text.strip()}\n\n— Omnis, Parason'
    return f'Omnis: {subject}', text, html
