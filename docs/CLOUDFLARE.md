# Cloudflare tunnel and edge security (omnis.parason.io)

Applied 2026-12-05. Zone `parason.io` (Free plan), tunnel `9265f4dc-3dc2-4614-93a2-4460e48f5eff`.

## Path

Browser -> Cloudflare edge -> tunnel (`cloudflared.service`, token in `/etc/cloudflared/token`) -> `http://127.0.0.1:8080` (portal).
Ingress is managed remotely in the Cloudflare dashboard (tunnel config version 1): `omnis.parason.io -> http://127.0.0.1:8080`, catch-all 404.
The tunnel bypasses nginx, so nginx rate limits and headers do not apply to tunnel traffic. Cloudflare rules (below) and the app's own lockouts do.
The app sees the real client IP through the tunnel (verified: `Admin auth rejected source=<public IP>`), because cloudflared reaches the container through the trusted gateway 172.18.0.1 and Cloudflare appends the client IP to the end of X-Forwarded-For.

## Root cause of the original failure

Zone redirect rule "io to com" had expression `true`, so it sent every parason.io host, omnis included, to https://www.parason.com before the request reached the tunnel.
Changed to `(http.host ne "omnis.parason.io")`. Rollback: set the expression back to `true`.

## Zone settings (apply to all of parason.io)

SSL Full (strict) (was Flexible), minimum TLS 1.2 (was 1.0), Always Use HTTPS on (was off).
The other proxied hosts (parason.io, www, _domainconnect) all redirect at the edge, so these settings do not affect them.

## WAF custom rules (http_request_firewall_custom, all action block, all scoped to omnis.parason.io)

1. Block outside India: `ip.src.country ne "IN"`. Staff abroad must use VPN/SSH tunnel or the rule must be relaxed.
2. Block `/matrix*` except the 7 terminal push actions (`/matrix/push/` login, poll, getcmd, updatecmd, getconfig, updateconfig, setevent) with GET/POST. Changed 2026-12-05: terminals are on public networks (owner decision).
2b. Skip (not block): those 7 push paths skip Browser Integrity Check and Security Level, because terminals are not browsers. Other custom rules (India, bots/scanners, methods) still apply.
3. Block bots and scanner paths: `cf.client.bot`, `*.php`, `/.env`, `/.git`, `wp-`, `phpmyadmin`, `cgi-bin`, `..`.
4. Block HTTP methods other than GET/HEAD/POST/PUT/PATCH/DELETE/OPTIONS.

Rate limit (http_ratelimit): `/api/` and `/matrix/push/` per IP+colo, 100 requests / 10 s, block 10 s (Free-plan limits).

## Server IP change: 192.168.0.195 -> 192.168.10.2/30 (gateway 192.168.10.1)

`.env` `MATRIX_BIND_IP` changed to 192.168.10.2 (previous .env backed up under backups/). The matrix listener is up on 192.168.10.2:8090.
DB backup taken before the change: backups/omnis-20261205T062712-2057742.dump.
Still references the old IP: nginx site `omnis.parason.com` (server_name and the /matrix/push upstream), docs/NETWORK_SECURITY.md terminal settings.
LAN-mode terminals must arrive with their real source IP inside OMNIS_LAN_NETWORKS (default 192.168.0.0/21). The firewall at 192.168.10.1 must route without source NAT.

## Terminals over the internet (2026-12-05)

Terminals push to https://omnis.parason.io/matrix/push/ through the tunnel. Until a tunnel path route to 192.168.10.2:8090 is added (owner: pending), this traffic reaches the portal app on 8080, which also mounts the Matrix protocol (separate in-memory throttle from the 8090 listener).
Verified through the tunnel: bad credentials -> 401 with the real public source IP logged; unknown action, PUT, other /matrix paths -> 403 at Cloudflare; Cloudflare sends X-Forwarded-Proto: https and the app trusts it from 172.18.0.1, so internet-mode terminals count as HTTPS.
Terminal settings: server omnis.parason.io, port 443, directory matrix/push, HTTPS on; policy "Remote site over internet". All sites are in India (owner confirmed), so the India-only rule stays.
Not yet proven: terminal firmware TLS 1.2+ handshake with Cloudflare.
Checked: no inbound internet forward reaches 192.168.10.2 (the office public IP 443 is the Sophos itself, cert CN fwl.parason.com).

## nginx behind the tunnel (2026-12-05, decision: go with nginx)

New site /etc/nginx/sites-available/omnis.parason.io (enabled), listening only on 127.0.0.1:8081, plain HTTP (TLS ends at Cloudflare).
Same rules as the omnis.parason.com 443 server: rate limits (portal, /api, untokened /api, device), conn limit 40, security headers (HSTS, X-Frame-Options, Referrer-Policy, Permissions-Policy, COOP), /healthz hidden (404), other /matrix paths and dotfiles 404, 6 MB Excel import cap, 8 MB device cap, 1 MB elsewhere.
Visitor IP: set_real_ip_from 127.0.0.1 + real_ip_header CF-Connecting-IP (only the local cloudflared can set it; Cloudflare overwrites the header at the edge).
Routing: /matrix/push/ -> 127.0.0.1:8090 (terminal listener), everything else -> 127.0.0.1:8080 (portal).
MATRIX_BIND_IP changed to 127.0.0.1: the listener is no longer reachable from the network; all terminals come through Cloudflare -> nginx. Both containers see nginx as 172.18.0.1 (trusted), so they honour X-Forwarded-For/Proto from nginx.
Verified on the server (simulated tunnel requests): / 200 with all headers; /healthz 404; /matrix/x 404; /.git 404; push login bad creds -> 401 logged with the visitor IP by the listener; admin bad token -> 401 logged with the visitor IP by the app; a forged X-Forwarded-For from the visitor is ignored.
nginx backup before the change: /root/nginx-backups/nginx-20261205T071854.tgz. .env backups under backups/.

DONE 2026-12-05 (IT, verified live): Zero Trust -> Networks -> Tunnels -> omnis -> Public hostname omnis.parason.io -> Service http://127.0.0.1:8081 (currently http://127.0.0.1:8080). Rollback: set it back to http://127.0.0.1:8080.

## Office-LAN terminal path (2026-12-05, owner chose option 1)

nginx site /etc/nginx/sites-available/omnis.parason.lan-terminals (file name sorts after omnis.parason.com, which defines the shared log format and limit zones).
Listens on 192.168.10.2:8090, allow 192.168.0.0/21 only, serves only /matrix/push/ -> 127.0.0.1:8090 with X-Forwarded-For $remote_addr and X-Forwarded-Proto http. Everything else 404. UFW 8090 allow from 192.168.0.0/21 stays (needed).
Verified from 192.168.0.46: push login bad creds -> 401 logged with source 192.168.0.46 (Sophos routes office LAN -> DMZ without source NAT); forged X-Forwarded-For ignored; /, /healthz, /api -> 404; live site unaffected.
Office terminal setting: server 192.168.10.2, port 8090, directory matrix/push, HTTPS off, policy "Office network".

## Registered terminals (from the Omnis database, 2026-12-05)

matrix-argo-face-01 "OFBA -2" COSEC ARGO FACEE V01R22.01; -02 "OFBA - 1" FACEE V01R22.01; -03 "LC - 1" FACE200T V01R26.02; -04 "LC- 2" FACE200T V01R26.02.
All four are registered as connection_mode=lan, but the owner moved them to remote sites. Before connecting each one: set its policy to "Remote site over internet" in Omnis (Users from terminals page), then configure the terminal for omnis.parason.io:443, HTTPS on. Prove firmware TLS on one FACE200T (newer firmware) and one FACEE (older) first.

## Wazuh agent (2026-12-05)

Agent 4.14.10, name Omnis, ID 007, manager 192.168.0.137 (TCP 1514 events, 1515 enrollment). Connected.
Firewall path: Sophos rule Omnis_to_Wazuh (Web_DMZ -> LAN, 192.168.10.2 -> 192.168.0.137, TCP 1514/1515) plus UFW on the manager allowing 192.168.10.2 to 1514/1515 (its existing agent rules only covered 192.168.0.0/21).
Extra log collection in /var/ossec/etc/ossec.conf (backup ossec.conf.bak-20261205T081942): /var/log/nginx/omnis.access.log, omnis.error.log (syslog format) and /var/lib/docker/containers/*/*-json.log (json; app, matrix listener, db). The wildcard picks up recreated containers.
CIS SCA policy is skipped: the bundled policy is for Ubuntu 22.04, server runs 26.04.
Next: Omnis alert rules on the manager (admin auth rejected, Matrix auth rejected, 429 lockouts, new Owner, file integrity), alert recipients, vulnerability detection.

## Database backups (2026-12-05)

Veeam backs up the whole VM daily at 23:00 IST, without application-aware processing (crash-consistent image).
So a root-owned systemd timer, omnis-db-backup.timer (OnCalendar 22:30 Asia/Kolkata = 17:00 UTC, Persistent), runs /usr/local/sbin/omnis-db-backup:
pg_dump (custom format) via docker exec omnis-db-1 -> backups/omnis-<UTC>-auto.dump, checks it with pg_restore --list, keeps 14 days of *-auto.dump (manual dumps never pruned).
It logs "omnis-backup OK ..." or "omnis-backup FAILED rc=N" (user.err) to the journal, which the Wazuh agent reads.
Each Veeam image therefore holds a consistent dump at most 30 minutes old. To recover: restore the VM from Veeam, or restore a dump with pg_restore.
Restore test 2026-12-05: newest auto dump restored into a separate database omnis_restore_test: 23 tables, 461 rows, row counts identical to live in every table. Test database dropped; live data untouched.

## Wazuh alert rules (2026-12-05)

Manager 192.168.0.137 (v4.14.11): `/var/ossec/etc/decoders/omnis_decoders.xml`, `/var/ossec/etc/rules/omnis_rules.xml`, rule IDs 100700-100749.

| Rule | Level | Fires on |
|---|---|---|
| 100701 / 100702 | 5 / 10 | failed portal sign-in (401 on /api/auth/login or /mfa); 5 in 5 min from one IP |
| 100703 | 3 | sign-in step passed |
| 100704 / 100705 | 5 / 10 | terminal push login rejected (401 on /matrix/push/); 10 in 5 min from one IP |
| 100706 / 100707 | 6 / 10 | 429 rate limited; 30 in 60 s from one IP |
| 100708 / 100709 | 7 / 12 | 5xx; 10 in 2 min |
| 100710 | 8 | user created/changed/unlocked/MFA reset (POST/PUT /api/users) |
| 100711 | 8 | settings changed |
| 100712 | 7 | terminal registry change |
| 100713 | 7 | employee import or delete |
| 100721 / 100722 | 5 / 10 | "Admin auth rejected" in app log; 10 in 5 min |
| 100723 | 10 | "Matrix auth lockout" |
| 100724 | 7 | registered terminal used a wrong password |
| 100725 / 100726 / 100727 / 100728 | 6 / 8 / 7 / 7 | email failed / relay upstream unavailable / app ERROR / Python traceback |
| 100730 / 100731 | 3 / 12 | nightly backup OK / FAILED |
| 100732 | 12 | no `*-auto.dump` newer than 26 h (agent command check, hourly) |
| 100740 | 10 | change to .env, compose.yaml, Dockerfile, nginx sites, backup script/timer |
| 100741 | 7 | application code changed |

Agent (this VM) `/var/ossec/etc/ossec.conf` additions (backup `ossec.conf.bak-20261205T112*`): realtime FIM on the files above
(no report_changes on .env - secrets) and the hourly `omnis-backup-check` command.

Verified live: failed sign-in -> 100701; touch of backup script -> 100740. Container rules verified with logtest using
the Docker log location. Email notification is OFF on the manager (alerts are in the dashboard only) until recipients are agreed.
Note: POST/PUT to /api/* without header `X-Omnis-Request: 1` gets 403 from the app (CSRF guard) - expected.

## Zone tightening (2026-12-05)

- Deleted DNS: `nexus.parason.io` A 103.243.113.175 (exposed office IP), `46772969.parason.io` CNAME google.com, `_domainconnect` CNAME (GoDaddy).
  Backup of all records before the change: Mac scratchpad `dns-backup-20261205T134734.json`.
- CAA on parason.io (issue + issuewild): letsencrypt.org, pki.goog, ssl.com. Universal SSL (Google, backup Let's Encrypt) unaffected.
- Leaked credentials detection ON, custom detection for the Omnis JSON login (`email` / `password`).
  Managed transform `add_waf_credential_check_status_header` ON: origin receives `Exposed-Credential-Check` when a known-breached
  credential is used. Also `remove_x-powered-by_header` ON.
- Not done (token has no account permissions): Cloudflare Access for the portal, Cloudflare notifications (tunnel health, DDoS, SSL).
- Open: email auth for parason.io (SPF include target missing, no DMARC/DKIM), DNSSEC (needs DS at GoDaddy).
- 2026-12-05 email lockdown (domain sends/receives no mail): Google MX x5 removed, null MX `0 .`, SPF `v=spf1 -all`,
  DMARC `p=reject; sp=reject; adkim=s; aspf=s`, `*._domainkey` `v=DKIM1; p=`. google-site-verification TXT kept.
  Backup: Mac scratchpad `dns-backup-20261205T135424-pre-email.json`.
- DNSSEC enabled in Cloudflare (status pending until DS is at the registrar):
  `parason.io. 3600 IN DS 2371 13 2 254E7481A5B3C96DF52FC86940A14B07BADF29CE157CABD9A08570E396ABB091`

## Kill switch (2026-12-07)

Cloudflare → parason.io → Security → WAF → Custom rules → **"KILL SWITCH - parason.io: block ALL traffic"**
(rule b02ab13d5fe94b019b556a0f6f21c516, expression `true`, action Block, first in order). **Normally OFF.**

- Pull: toggle the rule ON. Within ~30 s every request to every parason.io hostname gets a Cloudflare 403,
  portal and terminals included. Terminals keep punches in memory and resend after it is lifted.
- Lift: toggle OFF. Check the portal loads and terminal polls return in nginx `omnis.access.log`.
- Does NOT cover the office-LAN terminal path (192.168.10.2:8090); for that stop nginx or the matrix container on the VM.
- To fit the Free plan's 5 custom rules, "bots and scanner paths" and "unexpected HTTP methods" were merged into one rule
  (same Block action, expression = old A or old B). Verified: FOO/PROPFIND 403, /x.php 403, portal 200, push 401 without creds.
- Not test-fired (would take production offline). Test it in a quiet window with someone watching.
- Backup of the rules before this change: Mac scratchpad `waf-custom-before-killswitch.json`.
