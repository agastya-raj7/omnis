# Network security: terminal connection modes, lockout, proxy trust, going public

Status (2026-12-01): implemented and tested in the repository. **Not deployed.** See the deploy steps at the end.

## Terminal connection modes

Every Matrix PUSH request must carry the terminal's own Basic credentials (user = Omnis terminal ID, password = per-terminal token, stored hashed). Its `serial-no` (Ethernet MAC) and `device-type` must also match the registration. The connection mode adds a network rule:

| Mode (stored value) | Shown as | Network rule |
| --- | --- | --- |
| `lan` | Office network: any IP on the office network | The client IP must be inside `OMNIS_LAN_NETWORKS` (default `192.168.0.0/21` = 192.168.0.0–192.168.7.255). Any address in range works, so DHCP changes no longer lock a terminal out. Requests from outside these networks are always rejected, including other private ranges. |
| `internet` | Remote site over internet: HTTPS required, any IP | The request must have arrived over HTTPS, either directly (TLS) or via the trusted nginx proxy with `X-Forwarded-Proto: https`. Any source IP is accepted. |

`OMNIS_LAN_NETWORKS` is a comma-separated list of CIDRs, validated at startup by both the portal and the device listener. A service refuses to start if the list has an invalid value, set host bits, any network outside 10/8, 172.16/12, 192.168/16 or fc00::/7 (so `0.0.0.0/0` and public ranges are refused), more than 32 entries, or an overlap with `OMNIS_TRUSTED_PROXIES`.

Terminal settings:
- Office: server `192.168.0.195`, port `8090`, directory `matrix/push`, HTTPS off.
- Remote site: server `omnis.parason.com`, port `443`, directory `matrix/push`, HTTPS on, and connection policy “Remote site over internet” on the Users from terminals page.

## Address tracking

After each successful authentication, Omnis compares the client IP with the stored `address`, inside the existing per-terminal lock and transaction (`matrix_exchange`). If the IP changed, Omnis:
- sets `address` to the new IP and keeps `last_peer_ip`;
- records `previous_address` and `address_changed_at` (migration 006);
- writes audit entry `matrix.address_changed` with detail `old -> new (mode=...)`.

When nothing changed, no `matrix_devices` row or audit row is written. Only the existing `devices.last_seen` heartbeat is updated. `last_peer_ip` is now written only when it changes. In internet mode, `address` follows the site's public IP. The Terminals card shows “IP changed from X to Y <time> — updated automatically” for 7 days.

Migration 006 (`attendance/migrations/006_matrix_address_tracking.sql`):
- `ALTER TABLE matrix_devices ADD COLUMN previous_address TEXT`
- `ALTER TABLE matrix_devices ADD COLUMN address_changed_at TEXT`
- `CREATE INDEX audit_action_at ON audit(action, at)`, used by the rejected-attempts summary.

It is additive only. Existing rows get NULLs.

## Failed-authentication lockout (device API)

The device listener is a single uvicorn process, so counters live in memory (`attendance/netpolicy.py`, `AuthThrottle`). No Redis or other new infrastructure is used.

- Keys are the client IP, the claimed terminal ID and the claimed serial.
- Identity keys (terminal ID, serial) lock after **10** failures within **10 minutes**. A client IP locks after **30**: a higher limit so one misconfigured terminal behind a shared site NAT does not block the other terminals there.
- A lock lasts **15 minutes**. While it lasts, the response is **429** with `Retry-After`, checked **before** any credential comparison.
- All rejections return the same 401 body and headers, whether the cause was a wrong password, an unknown ID, the wrong network, missing HTTPS or a wrong serial or type. The 429 is also identical for every cause.
- A successful authentication clears that terminal's ID and serial counters.
- An identity lock does not apply to the IP that last authenticated successfully as that terminal. This prevents an Internet attacker who knows a terminal ID from locking out the office terminal (the cause of the earlier month-long outage). The per-IP lock always applies.
- A request without an `Authorization` header (a Basic-auth challenge) is not counted.
- Memory is capped at 4096 entries. Expired entries are purged first, then the oldest are evicted, so many distinct IPs cannot exhaust memory. The rejected-attempt audit state is bounded by the number of real terminals + 1.
- Logs record the source, a reason category and whether the terminal is known. Passwords, tokens and headers are never logged.
- Audit entry `matrix.auth_rejected` is written at most once per known terminal per 5 minutes, plus once per 5 minutes for all unknown IDs combined. Its detail is `source=IP reason=CATEGORY attempts=N`, with reasons `bad_credentials`, `wrong_network`, `not_https` and `identity_mismatch`. Attempts between rows are added to the next row's count, so the UI says “at least N”.

Admin API:
- `GET /api/matrix/devices` items now include `previous_address`, `address_changed_at` and `rejected_attempts` (`{count, last_at, last_source, last_reason, hours}` for the last 24 h, or null).
- `GET /api/matrix/auth-rejections?hours=24` returns per-terminal and `unknown_terminal` summaries.
- `GET /api/matrix/network-policy` returns the configured LAN networks.

## Admin portal lockout

The admin token is checked in `create_app`'s `admin` dependency. A request that presents a wrong token (any non-empty `Authorization` value) counts as a failure for its **client IP**. After **10** failures in **10 minutes**, that IP receives **429** + `Retry-After` for **15 minutes**, before the token is compared. The memory cap and purge are the same as for the device API. Requests without a token (signed-out portal) are not counted. A correct token from any other IP keeps working. Failed attempts are logged as source IP and path, never the token. nginx adds per-IP `limit_req` in front: `/api/` at 10 r/s with burst 40, and a stricter 30 r/min for `/api/` requests without a well-formed bearer token. nginx cannot key on the upstream 401, which is why the per-token lockout lives in Omnis.

## Proxy trust (important)

nginx on the host proxies `https://omnis.parason.com/matrix/push/` to `192.168.0.195:8090` and the portal to `127.0.0.1:8080`. Both are Docker-published ports. Docker routes host-originated connections into the containers from the bridge gateway, so **the containers see nginx as `172.18.0.1`**. The old uvicorn setting `--forwarded-allow-ips 127.0.0.1,192.168.0.195` therefore never trusted nginx. Behind nginx, every request looked like plain HTTP from 172.18.0.1, so internet-mode terminals were always rejected.

Fix:
1. `compose.yaml` pins the project network `default` (`omnis_default`) to subnet `172.18.0.0/16`, gateway `172.18.0.1`. These are the values Docker had assigned automatically, made explicit so they cannot change if the network is recreated.
2. uvicorn runs with `--no-proxy-headers`. Omnis handles forwarding itself in `ProxyHeaders` (outermost ASGI middleware, both apps), with trust limited to `OMNIS_TRUSTED_PROXIES` (compose default `172.18.0.1`).
3. Only a peer in `OMNIS_TRUSTED_PROXIES` may set the client IP (right-most `X-Forwarded-For` entry; nginx now sets it to `$remote_addr`) and the scheme (`X-Forwarded-Proto`). Any other peer, such as a terminal connecting directly to port 8090, keeps its real socket IP and `http`, and its `X-Forwarded-*` headers are deleted.
4. At startup the trusted list must be specific (≥ /24), private or loopback, and must not overlap `OMNIS_LAN_NETWORKS`. If a proxied request lacks `X-Forwarded-For`, it stays at 172.18.0.1, which is never a LAN address.

Why this is sound: LAN terminals reach `192.168.0.195:8090` through Docker's PREROUTING DNAT, which preserves their real `192.168.x.x` source, and they cannot appear as 172.18.0.1. Only processes on the host itself, such as nginx, connect from the bridge gateway. Assumption: Docker keeps its iptables NAT path for external connections (the default). If Docker were run with `"iptables": false`, or published the port on IPv6 through the userland proxy, external clients could also appear as the gateway. Do not change those daemon settings without revisiting this.

`MATRIX_PROXY_IPS` is no longer used. Remove it from `.env` if present. Do not set `FORWARDED_ALLOW_IPS`.

## nginx (`deploy/nginx/omnis.parason.com.conf`, repo template)

Changes from the previous template:
- `limit_req_zone` per IP: `omnis_device` (20 r/s, burst 100 delayed) for `/matrix/push/`; `omnis_api` (10 r/s, burst 40) and `omnis_api_untokened` (30 r/min) for `/api/`; `omnis_portal` (30 r/s, burst 60) for pages and assets. Also `limit_conn` 40 per IP. Limits return 429.
- `X-Forwarded-For $remote_addr` (replaced, not appended) and a fixed `X-Forwarded-Proto https` on all proxied locations.
- Security headers on the 443 server: HSTS (`max-age=31536000`, no includeSubDomains/preload), `X-Frame-Options DENY`, `Referrer-Policy no-referrer`, `Permissions-Policy` and `Cross-Origin-Opener-Policy`. The app keeps sending CSP, `nosniff` and `no-store`.
- The admin portal is **not** IP-restricted, because staff need access from the Internet. `/matrix/push/` is open. Other `/matrix/` paths return 404. ACME on port 80 is unchanged.

Syntax was checked with `nginx -t` in a throwaway `nginx:stable` container, using a temporary copy with dummy certificates.

## Remaining risk: single shared admin token

The portal is protected by **one shared administrator token**. There are no per-user accounts, no MFA, and no per-person audit of who did what. Once the portal is public, anyone with the token has full control. Mitigations until accounts exist:
- Keep the token long and random (`start.sh` generates 64 hex characters).
- Share it only with the people who need it, never in chat or email.
- **Rotate it** (edit `ADMIN_TOKEN` in `.env`, then `docker compose up -d app`) whenever someone leaves or it may have been shared. Everyone must then sign in again.

The lockout and rate limits slow guessing. They do not protect against a leaked token. Recommended follow-up: per-user accounts with MFA (or SSO), roles and per-user audit.

## Go-public checklist

1. **Public DNS:** create an A record `omnis.parason.com` → the office's public IP. The earlier remote HTTPS test failed because public DNS returned NXDOMAIN. Verify from outside: `dig +short omnis.parason.com @1.1.1.1`.
2. **Edge firewall/router:** forward only TCP **443** (and **80** for ACME HTTP-01 renewal and the redirect) to 192.168.0.195. Do **not** forward 22, 8080 or 8090. The forward must **preserve the client source IP** (DNAT only, no source NAT/masquerade on inbound traffic). If the edge rewrites sources to its own LAN address (e.g. 192.168.0.1), every Internet client would appear to be inside `192.168.0.0/21`. LAN-mode terminal checks would pass for remote attackers holding credentials, and all rate limits and lockouts would be shared. Verify in `/var/log/nginx/omnis.access.log` that outside requests show public IPs.
3. **Deploy the code and the nginx template** (below), then run `nginx -t` and reload.
4. **Host firewall:** review `bash deploy/firewall/apply.sh` (dry run), then run `sudo bash deploy/firewall/apply.sh --apply` from an office SSH session with the VM console open. See `deploy/firewall/README.md`.
5. **Remote terminal HTTPS:** on a terminal, set server `omnis.parason.com`, port 443, directory `matrix/push`, HTTPS on. Set its policy to “Remote site over internet” and confirm it comes Online. The firmware's TLS (certificate chain, SNI, TLS version) has **not yet been proven** against this server. The October attempt sent no HTTPS requests to nginx at all, consistent with the NXDOMAIN.
6. **Admin token:** rotate before going public if it has been shared widely. Tell staff about the 429 lockout after 10 wrong tokens.
7. Watch the Terminals page for “Rejected connection attempts” and the nginx error log for `limiting requests`.

## Deploy steps (not yet performed)

1. Take and validate a backup as usual (`scripts/backup.sh`).
2. Optional `.env` additions: `OMNIS_LAN_NETWORKS=192.168.0.0/21` and `OMNIS_TRUSTED_PROXIES=172.18.0.1`. These are the compose defaults. Remove `MATRIX_PROXY_IPS` if present. `MATRIX_BIND_IP=192.168.0.195` stays as is.
3. `docker compose config --quiet`, then `docker compose --profile matrix up -d --build`. Migration 006 applies automatically and transactionally. The network now carries an explicit IPAM config, so Compose (5.6.1 here) will probably want to **recreate `omnis_default`**. That stops and recreates the db, app and matrix containers. The `postgres_data` volume is untouched. If Compose refuses to change the network, run `docker compose --profile matrix down` (**never `-v`**) and then `up -d`. Schedule a short maintenance window. Terminals buffer punches and retry.
4. Check `docker network inspect omnis_default` (gateway 172.18.0.1) and that both terminals come back Online. Run `bash scripts/check.sh --full`.
5. nginx: merge `deploy/nginx/omnis.parason.com.conf` into `/etc/nginx/sites-available/omnis.parason.com` **by hand**, preserving any Certbot edits. Then `sudo nginx -t && sudo systemctl reload nginx`. Verify that the device listener now sees real client IPs: a request through `https://omnis.parason.com/matrix/push/login` with bad credentials should produce an audit/log line with the true source, not 172.18.0.1.
6. Firewall: as in the checklist.

Rollback: restore the previous `compose.yaml`, `Dockerfile` and `attendance/` code and redeploy. Migration 006's columns and index are harmless to older code, but older code refuses to start against a database whose schema is newer than itself (“Database schema is newer than this application”). A code rollback after 006 therefore needs the pre-deploy backup restored, or 006 removed by hand. Prefer rolling forward.
