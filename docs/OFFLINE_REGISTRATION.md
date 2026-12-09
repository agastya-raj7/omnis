# Offline registration and reconnect

The Offline users page at `/offline-registrations` supports discovery and explicit import of device-created IDs from Matrix PUSH enrolment (405) and allowed-punch (101) events. It does not require a connection from Omnis back to the terminal. Faces remain on the terminal; PUSH events do not supply full employee names. Import creates or links an Omnis employee and assignment without sending a user-sync command, changing face data or rewriting immutable punches.

## Setup

Select the terminal under Offline users. Enable commands on the Terminals page if needed, enable discovery/local enrolment, then apply and wait for the local enrolment job to show **succeeded**. The device must connect at least once to receive this setting. This is Matrix config 4 (`enroll-on-device=1`, alphanumeric user IDs, face mode for ARGO FACE). Success acknowledges the setting, not proof that this firmware supports creating a completely new user locally.

Use unique employee IDs across sites. On the terminal, check administrator controls for Add User/New User. If only enrolment of an existing user is supported, users must be provisioned while online before offline face capture; record the exact error/menu and do not reset the terminal or change server mode. The operator confirmed on 28 October 2026 that the current terminal offers **only enrol existing user**. Therefore fully offline creation of a brand-new user is not available through this touchscreen. Provision the user from Omnis while online, then enrol their face offline. Physical offline capture still requires an operator test.

## Test without unplugging the device

1. Create a test employee in Omnis, assign them to this terminal and sync the user while online. Wait for the user-sync operation to succeed. Open Offline users, select the terminal, and confirm the latest local enrolment setting succeeded and no command is unfinished.
2. Click **Start offline test (10 minutes)**. Omnis returns HTTP 503 without acknowledging events from that terminal. Automatic intake resumes after 10 minutes; **Resume intake now** ends the test earlier. The terminal stays powered. This simulates an unavailable server, not an unplugged network.
3. At the current terminal, choose the pre-synced test user, enrol their face, and note the terminal ID/reference. Make two or three successful punches. Do not clear logs.
4. Click **Resume intake now**, wait for reconnect, and refresh Offline users. The pre-synced test user should appear under Imported / known users. An unassigned device-created ID on a model that supports local creation appears under Needs review. If the device sent only a reference, enter its displayed user ID when importing.
5. Known users need no second import. For an unassigned device-created ID, review the ID. Choose Create a new employee and enter name/site, or explicitly Link an existing employee. Identity conflicts are held for review rather than silently merged.
6. Check Punch history using the terminal user ID. Enrolment events appear in discovery evidence, not as punches. Reconnect again: retries must not increase the punch count.
7. Separately test a real site Internet outage without cutting terminal power. An Ethernet cable may supply PoE, so do not unplug it unless independent power is available. Repeat with the site connection restored.

The retained-event scan can recover discovery entries from already accepted 101/405 events. It processes 1,000 events per request; repeat if instructed. It is idempotent. No complete terminal user-list or name download is provided by this PUSH workflow. A user becomes visible only after a relevant event is uploaded.

## Remote sites

For the requested private deployment over existing Sophos VPN, use the [Windows/macOS laptop gateway](../gateway/README.md). The laptop opens private HTTPS connections to Omnis and relays local ARGO PUSH requests. Public DNS/Internet exposure is not required for that path. The direct-Internet option below is an alternative, not a prerequisite for the VPN gateway.


Nginx exposes only `/matrix/push/` from the separate device listener over HTTPS. Configure the terminal's Third Party server as host `omnis.parason.com`, port `443`, directory `matrix/push`, encryption enabled, using its independent PUSH credentials. Each terminal needs its own credentials and registered serial/type. Select Internet connection policy only after verifying HTTPS works. This policy requires TLS, permits changing source IPs behind NAT, and still validates credentials and device identity. No inbound port forwarding to remote terminals is required.

Only the Nginx host is trusted to forward client/protocol headers. Containers see it as the pinned Docker bridge gateway `172.18.0.1` (`OMNIS_TRUSTED_PROXIES`), and uvicorn's own proxy-header handling is disabled. Never trust `*`. Other `/matrix/` paths remain blocked publicly. Since 2026-12-01 (not yet deployed), LAN policy accepts any source IP inside `OMNIS_LAN_NETWORKS` (default `192.168.0.0/21`) instead of one fixed address. Omnis follows DHCP changes automatically and audits them, and repeated failed logins are locked out. See [NETWORK_SECURITY.md](NETWORK_SECURITY.md), which supersedes the fixed-IP and proxy statements in this document. Public DNS and inbound TCP 443 routing to the Omnis server must work before testing from a remote site. Do not expose the terminal's own administration page to the Internet.

## Verification and limits

Migration 003 adds discovery, setting jobs, connection policy and bounded intake testing. Existing records are preserved. 72 full-suite tests passed without skips, including PostgreSQL and SQLite/API reconnect, TLS-required authentication with changing IPs, duplicate replay, explicit import/link, conflicting identities, retained scans and command acknowledgement correlation. Chromium desktop/mobile checks passed against an isolated PostgreSQL schema, including pause/resume and review/import. These controlled clients do not establish physical offline capture/recovery.

The physical ARGO FACE `matrix-argo-face-01` acknowledged config 4 successfully on 28 October 2026. Its incorrect clock was corrected from 30 October 2025 to the VM's synchronized time on 28 October 2026, preserving its GMT+05:30 timezone. Existing event timestamps were not rewritten. Previous settings were backed up privately under `backups/matrix`.

Sequence rollover, reset and ambiguous backwards/reused sequences remain unverified. Conflicts are rejected without acknowledgement and marked for review; Omnis does not guess a new event generation. Uncertain configuration acknowledgements require investigation before issuing another device operation. No reset, deletion, biometric transfer, payroll or door-control command is part of this feature.

Live connectivity result: the HTTPS target saved on the terminal, but no HTTPS requests reached Nginx during the attempt. The working LAN target `192.168.0.195:8090/matrix/push` and LAN policy were restored; polling and queued-event delivery resumed. Internet policy is implemented and protocol-tested but not enabled on this device. Public DNS lookup still returned NXDOMAIN on 28 October 2026. Remote-site readiness remains blocked on public DNS/443 routing and a successful physical HTTPS handshake. No TLS security was weakened.
