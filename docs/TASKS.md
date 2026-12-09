# Omnis server task list (192.168.10.2, omnis.parason.io)

Updated 2026-12-05. Domain is final: omnis.parason.io (parason.com DNS move dropped).

## Done
- [x] Cloudflare tunnel connected; redirect rule "io to com" excludes omnis.parason.io
- [x] Zone TLS: SSL Full (strict), min TLS 1.2, Always Use HTTPS
- [x] WAF: India only, block /matrix, bots/scanner paths, odd methods; /api rate limit
- [x] App sees real client IP through the tunnel (verified)
- [x] Server moved to 192.168.10.2 (DMZ); MATRIX_BIND_IP updated; matrix listener up on 192.168.10.2:8090
- [x] DB backup before change: backups/omnis-20261205T062712-2057742.dump
- [x] Office DNS (192.168.0.11): omnis.parason.io CNAME -> omnis.parason.io.cdn.cloudflare.net
- [x] Checked: no internet traffic reaching nginx since the IP change
- [x] Old Sophos forward to 192.168.0.195 removed (owner); no inbound forward reaches 192.168.10.2

## Now: terminals on public networks
- [x] nginx site omnis.parason.io on 127.0.0.1:8081 (same rules as .com), /matrix/push/ -> 127.0.0.1:8090 listener; tested
- [x] Matrix listener bound to 127.0.0.1:8090 (not reachable from the network)
- [x] Tunnel service switched to http://127.0.0.1:8081 (IT); verified live: headers, /healthz 404, push -> listener with real IP
- [x] WAF: only the 7 push actions (GET/POST) open; browser checks skipped for them; rate limit covers /matrix/push/

- [x] HTTPS detection verified through the tunnel (X-Forwarded-Proto: https trusted)
- [ ] Terminal firmware TLS: zone min TLS is 1.2 (zone-wide); prove the terminal handshakes with Cloudflare
- [x] All terminal sites are in India: India-only rule stays
- [ ] Switch all 4 terminals to policy "Remote site over internet" in Omnis before connecting (they are registered as Office network)
- [ ] Per terminal: server omnis.parason.io, port 443, directory matrix/push, HTTPS on, policy "Remote site over internet"
- [x] Office-LAN terminal path: nginx on 192.168.10.2:8090, LAN only, /matrix/push/ only; tested (UFW 8090 LAN rule stays)

## Security hardening
- [ ] Cloudflare Access (email OTP @parason.com) in front of portal, bypass for /matrix/push/ (needs account token permission)
- [ ] Restrict UFW 80/443 to office LAN or close (tunnel replaces them)
- [ ] Retire/update nginx site omnis.parason.com (old IP, .com cert)
- [ ] Rotate ADMIN_TOKEN if shared widely
- [ ] Revoke the Cloudflare API token and remove the `cloudflare` file after setup (expires 2026-12-12)

## Monitoring (Wazuh)
- [x] Sophos Omnis_to_Wazuh rule + manager UFW allow 192.168.10.2 -> 1514/1515
- [x] Manager 192.168.0.137; agent enrolled as Omnis (ID 007)
- [x] Agent 4.14.10 connected; collecting omnis nginx logs and container logs
- [x] Alert rules live 2026-12-05 (omnis_rules.xml 100700-100741, tested); see CLOUDFLARE.md
- [ ] Alert recipients + turn on manager email (currently off); vulnerability detection on

## Data protection
- [x] Restore test passed 2026-12-05 (23 tables, identical row counts; test DB dropped)
- [x] Daily dump 22:30 IST (omnis-db-backup.timer), 14-day retention; Veeam VM backup 23:00 IST
- [ ] Confirm Veeam has a backup copy job to another site/storage
- [x] Wazuh alerts: backup FAILED (100731) and no backup in 26 h (100732)
- [ ] Freeze exact dependency versions before production

## Docs
- [ ] Replace omnis.parason.com / 192.168.0.195 in NETWORK_SECURITY.md, VM_HANDOFF.md, terminal settings

## Matrix pilot (with terminal)
- [ ] With COSEC disconnected: duplicate replay, lost ack, network outage, reboot, clock offset, event recovery
