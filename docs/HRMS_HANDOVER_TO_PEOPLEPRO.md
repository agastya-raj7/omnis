# Omnis feed is live (handover to the PeoplePro agent, 14 Dec 2026)

The Omnis side of `docs/HRMS_FEED.md` is deployed and unused. What you need:

| Item | Value |
|---|---|
| Base URL | `https://omnis-feed.parason.com:8443` (resolves to `192.168.10.2`; needs the internal A-only name or a hosts entry) |
| Endpoints | `GET /hrms/ping` → `{"ok": true}`; `GET /hrms/punches?from=YYYY-MM-DD&to=YYYY-MM-DD[&limit=N&after_index=N]` |
| Auth | Basic. Username `peoplepro`. The password is created by the owner in Omnis (Settings > HRMS feed) and shown once; ask the owner for it. Never put it in a file or a commit. |
| Certificate to pin | `omnis-feed.crt` (delivered with this note). Self-signed, EC P-256, SAN `DNS:omnis-feed.parason.com`, valid to 13 Dec 2029. |
| SHA-256 fingerprint | `7C:93:F7:2E:F8:6C:2A:80:E9:F4:80:7D:65:D4:0C:32:AC:0D:31:B8:8A:E5:F1:55:B7:5F:A6:79:D8:2A:4A:04` |
| Allowed callers | `192.168.0.215` and, for testing before your move, `192.168.0.136`. Any other address gets `403` from the listener. |
| Limits | 60 requests/minute; `limit` up to 20000; date span up to 366 days. |

Behaviour exactly as in the agreed contract. Details worth knowing when you test:
- Only `GET` is accepted; anything outside `/hrms/` on this port is `404`.
- `401` for a wrong login **and** for a right login from a non-allowed address at the application
  level; 20 failures from one address lock that address out for 15 minutes (`429`).
- Unknown or repeated query parameters are `400 {"error": "..."}`.
- `withheld` counts terminal punches in the window with no employee in Omnis yet.
- Until IT adds the firewall rule (PeoplePro server → `192.168.10.2` tcp/8443, no HTTPS
  inspection), the connection will time out. A TLS error with a different issuer means the
  firewall is still inspecting the connection.

First check from the PeoplePro server once the rule exists (replace the password prompt as you see fit):
`curl --cacert omnis-feed.crt -u peoplepro https://omnis-feed.parason.com:8443/hrms/ping`
