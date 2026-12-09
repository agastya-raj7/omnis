# VM verification — 27 October 2026

## Standalone management expansion (same day)

Following the user's request for independent employee and biometric enrolment management, implemented and deployed employee registration/edit/search/pagination, terminal user assignments, user sync and face/fingerprint/card enrolment command workflows, and a separate Matrix PUSH protocol pilot. Omnis does not require COSEC CENTRA/VYOM in its deployment. Biometric capture remains at the terminal; returned images/templates are discarded.

The latest full run passed **54 tests, zero skips**, in 12.559 seconds: 24 storage tests on SQLite, the same 24 on PostgreSQL, and three HTTP API tests on each backend. These cover actual PostgreSQL-backed management/PUSH API exchanges, XML, source/authentication checks, duplicate/conflicting events, operation lifecycle and reconnect uncertainty, device model restrictions, stale employee updates, terminal display names, and rejection/discard of biometric data. See [management-full-check.log](verification/management-full-check.log). These exchanges use controlled protocol clients, not the physical terminal.

Playwright/Chromium management testing passed against a temporary application on loopback 18080 and an isolated PostgreSQL schema: employee create/edit/search, Matrix registration, assignment, command pause/enable, queue/cancel, fingerprint rejection for ARGO FACE, logout clearing one-time PUSH credentials, desktop/mobile widths, and no uncaught JavaScript errors. The temporary container and its schema were removed. See [browser results](verification/management-browser.json), [desktop screenshot](verification/management-desktop.png) and [mobile screenshot](verification/management-mobile.png). JavaScript syntax and Python compilation checks also passed. The final short-display-name field was added after these screenshots; that behavior is covered by backend tests.

Before altering the deployed schema, created `backups/omnis-20261027T120519-25418.dump`. Added transactional, checksummed migrations 001 and 002. Immediately after migration, all four pre-existing tables matched their pre-migration row counts and ordered full-row fingerprints exactly. [Pre-migration fingerprints](verification/pre-management-fingerprints.json) are retained. Subsequently added one real terminal inventory entry and its audit record; no original punch or delivery was changed.

The updated logical backup `backups/omnis-20261027T122643-37042.dump` was restored into a separate uniquely named database. All ten application/migration tables matched counts and full-row fingerprints, and punch/delivery/audit identity sequences matched. Removed only the newly created restore-test database. See [management-restore.json](verification/management-restore.json). A repeatable checker is now in `scripts/restore_check.py`. Live retained state: three device entries (two existing simulators plus the physical Matrix inventory entry), 12,000 synthetic punches, 50 deliveries, three audit entries, two applied migrations, and no real employees, assignments, operations or Matrix events yet.

Application and device containers are healthy. Dashboard is `127.0.0.1:8080`; the optional `matrix` profile's device-only listener is `127.0.0.1:8090`. Confirmed dashboard and administrator API return 404 on the device listener. The database remains unpublished. Exact Python dependency versions are unchanged from the version snapshots below. Final application source hashes are recorded in [management-source-sha256.txt](verification/management-source-sha256.txt).

Read-only terminal inspection confirmed ARGO FACEE V01R22.01 and its Ethernet MAC. The terminal was registered in Omnis with commands paused. Current connection settings and generated PUSH credentials are stored in private, ignored files under `backups/matrix/`; they were not printed. The terminal server target, clock, credentials, users and biometrics have not been changed. Whether it controls a door/lock and availability of someone for face capture/test punches are pending user information. Physical authentication, enrolment, event collection, network/reboot recovery, sequence rollover and uncertain-operation reconciliation remain incomplete. See [STANDALONE.md](STANDALONE.md) for the prepared connection and limitations.

The sections below record the earlier simulator-only baseline verification.

Omnis passed the simulator pilot checks on this VM. Matrix terminal compatibility is still unverified; the adapter is not implemented. This is not a production release approval.

## Environment and installation

- Ubuntu 26.04.1 LTS, x86_64, kernel 7.0.0-38-generic, VMware.
- 8 virtual CPUs, Intel Xeon Gold 5218R; 15 GiB RAM, 4 GiB swap.
- Root disk: 75 GiB total; approximately 63 GiB free before setup and 61 GiB after tooling, images, browser downloads and pilot data.
- Host Python 3.14.4; application container Python 3.12.16.
- Docker Engine 29.9.2; Compose 5.6.1; Buildx 0.38.1; containerd package 2.4.2.
- PostgreSQL 17.11 (Debian 17.11-1.pgdg13+2).

No previous Docker installation was found. Installed Docker using its [official Ubuntu apt repository instructions](https://docs.docker.com/engine/install/ubuntu/), using available passwordless sudo. Installed Python venv and browser runtime libraries for verification. No full OS upgrade was performed. Docker commands use `sudo`; no account was added to the Docker group.

Read AGENTS.md, README.md and VM_HANDOFF.md and inspected resources and listeners before installation. This copied source directory has no `.git` repository.

`sudo bash scripts/start.sh` completed successfully. Newly generated `.env` is private (0600) and owned by `it`. Credentials were not printed. The `omnis_postgres_data` named volume is retained. App and database containers are healthy. Only `127.0.0.1:8080` is published for Omnis; PostgreSQL has no host-published port. SSH and existing local listeners were left in place.

## Dependencies and automated checks

Exact resolved packages are recorded in [runtime-versions.txt](verification/runtime-versions.txt) and [test-versions.txt](verification/test-versions.txt). Main versions: FastAPI 0.162.0, Uvicorn 0.54.0, psycopg/binary 3.3.6, psycopg-pool 3.3.3, Starlette 1.10.0, Pydantic 2.14.1, httpx 0.28.1.

`sudo bash scripts/check.sh --full` passed: **27 tests, zero skips**, 11.267 seconds. This comprises 13 SQLite storage tests, the same 13 tests on real PostgreSQL, and one HTTP API test. PostgreSQL cases cover the 12,000-event scenario, conflict rollback, parallel retries, duplicate protection, raw delivery retention, timezone handling, filtering and pagination. Random test schemas were removed; a subsequent database check found zero remaining `attendance_test_%` schemas. Health returned `status=ok` and `matrix_adapter=not_implemented`. Full output is in [full-check.log](verification/full-check.log).

Application Python compilation also passed in the container with bytecode directed to `/tmp`, preserving the runtime's read-only application filesystem. Host compilation of application/scripts passed. Browser execution provided JavaScript validation; no standalone Node installation was used.

The suite emitted a Starlette deprecation warning for its httpx-based TestClient. It did not skip or fail tests. Review the test-client dependency before a future upgrade. Requirements remain bounded ranges: the version snapshots record this verified installation, but builds must use exact pinned dependencies and be reverified before a production release.

## Browser and live PostgreSQL/HTTP pilot

Used Playwright 1.64.1 with Chromium 156.0.8078.4 against the running application, at desktop 1440×1000 and mobile 390×844 viewport sizes. Verified:

- Empty device and punch states; invalid and valid administrator authentication.
- Simulator registration through the dashboard, one-time token display, never-seen status, heartbeat/online status and a real offline timeout on a second simulator configured for 30 seconds.
- 1,500 synthetic employees × eight punches, delivered through HTTP in 24 batches of 500 to PostgreSQL.
- Identical replay: zero additional punches, 12,000 duplicates, and retained retry deliveries.
- Pagination from 100 to 200 unique displayed events without overlap; exact device and employee filters (eight rows for TEST-00001).
- Filtered eight-row CSV and the 5,000-row CSV cap.
- Logout clears the visible secret and punch/device rows; no localStorage/sessionStorage credentials.
- Desktop/mobile rendering with no page-level horizontal overflow; wide tables scroll inside their containers. No uncaught JavaScript errors.

Screenshots contain synthetic data and no tokens: [empty desktop](verification/desktop-empty.png), [populated desktop](verification/desktop-populated.png), [populated mobile](verification/mobile-populated.png). Machine-readable results: [browser-results.json](verification/browser-results.json).

The initial 12,000 events took 2.522 seconds; replay took 6.425 seconds. Across all 48 HTTP batches, measured client-side median was 255.59 ms, p95 278.68 ms, maximum 281.68 ms. Timings include browser request-client overhead. Docker sampled peaks during the browser run: application CPU 37.95%, RAM 59.62 MiB; database CPU 98.58%, RAM 44.82 MiB. Docker CPU percentage is on its per-core scale. See [load-resources.json](verification/load-resources.json).

Database size grew from 8,361,651 to 16,856,755 bytes during this small pilot, including raw accepted and retry deliveries. These sequential localhost measurements establish neither long-term storage requirements nor multi-site burst/recovery capacity. Larger sustained and concurrent tests remain necessary before production.

The live pilot deliberately retains two simulator registrations, 12,000 TEST- punches, 50 deliveries (including two heartbeats), and two registration audit records. No real attendance records were created or removed. One-time simulator tokens used by the browser test were not persisted; create a new simulator for further manual ingestion.

## Logical backup and restore

`sudo bash scripts/backup.sh` created `backups/omnis-20261027T111710-8213.dump`, 303,158 bytes, and validated its archive contents. The backup directory and archive are owned by `it`, with private permissions.

Restored with `pg_restore --exit-on-error` into the newly created, separate database `omnis_restore_test_20261027111724`. Compared ordered full-row MD5 fingerprints and row counts for every application table: devices=2, deliveries=50, punches=12,000, audit=2. All matched the source. The punch identity sequence also matched. Fingerprints are consistency checks, not cryptographic backup authentication. Removed only this newly created test database after comparison. The source database and named volume were preserved. See [restore-results.json](verification/restore-results.json).

This backup remains on the VM. Automated/off-VM backups and retention policy are still outstanding.

## Next: physical Matrix terminal

Machine access is now needed for the protocol pilot. Obtain model, firmware, IP/reachable network, administrator access through a private channel, applicable vendor DAPI/PUSH documentation and activation/licence details. Confirm whether it operates a door. Back up settings/logs and start with read-only inspection. Do not point the terminal at the simulator endpoint. Prove standalone event collection with COSEC disconnected, then test replay, lost acknowledgement, outage, reboot, clock offset and recovery according to the documented protocol. Schema changes require versioned migrations first.

No Matrix compatibility, central enrolment, payroll integration or production readiness is claimed by these simulator results.


## Offline enrolment/reconnect update — 28 October 2026

Deployed migration 003, offline discovery/review/import, config-4 setting jobs, HTTPS Internet authentication policy, Nginx device route and a bounded per-terminal intake test. Full suite: 72 tests, no skips, PostgreSQL and SQLite/API (`/tmp/omnis-offline-complete-check.log`). Chromium verified desktop/mobile setup ACK, pause/resume, replay deduplication, employee import and logout using an isolated PostgreSQL schema; live trusted-HTTPS portal check also passed. Screenshots: `verification/offline-users-desktop.png`, `verification/offline-users-mobile.png`.

Actual versions: Python 3.12.16; FastAPI 0.162.0; Uvicorn 0.54.0; psycopg 3.3.6; psycopg-pool 3.3.3; PostgreSQL 17.11 (Debian 17.11-1.pgdg13+2). These are pilot verification results, not a full production capacity assessment.

Physical terminal acknowledged config 4 (local enrolment enabled) at 07:23:01 UTC. Operator confirms touchscreen supports only enrolment of existing users: create/sync the employee while online, then enrol their face offline. New-user creation while fully offline is not supported through this menu. No physical new face capture was initiated by the agent. Terminal clock corrected to synchronized VM time with GMT+05:30 preserved; old accepted timestamps unchanged.

The terminal saved HTTPS settings but no HTTPS request arrived during the test; restored the working LAN target/policy and verified polling plus buffered-event upload resumed. Public DNS still NXDOMAIN. Remote Internet use remains unverified pending DNS/443 routing and a successful hardware HTTPS handshake. Do not describe the deployment as Internet-ready. No reset, log purge, TLS weakening, credential rotation or door command was performed.

A brief real intake pause produced three HTTP 503 polls, followed by successful 200 polls after resume. Intake is active. Backup `omnis-20261028T072814-512970.dump` was restored into a separate disposable database; every public-table row digest and identity sequence matched and the test database was removed. An earlier comparison during reconnect detected concurrent writes; rerunning with bounded intake pause succeeded. Evidence: `verification/management-restore.json`. Pre-deploy backup: `omnis-20261028T072200-506376.dump`. All real data preserved.

See [offline registration/testing](OFFLINE_REGISTRATION.md) for operator steps and unresolved hardware limits.


## Windows/Sophos laptop gateway pilot — 28 October 2026

User confirmed the HR laptop opens the Omnis portal through existing Sophos VPN. Physical ARGO-to-laptop cabling is not decided. Added `gateway/relay.py` and a Windows pilot distribution with install/check/start scripts, constrained firewall helper, editable non-secret config and operator guide. No Sophos credentials, Windows routing/bridging, public DNS or public Omnis exposure are required. Upstream connects only to configured RFC1918 private IP on 443 while validating the certificate hostname; terminal credentials pass through without local storage. Only allowed Matrix PUSH actions and one source terminal IP are accepted; no local ACK or automatic command retry.

Full verification: 84 tests passed without skips (PostgreSQL, SQLite and gateway/API tests), 15.360 seconds. Cases cover lost response after central commit plus duplicate replay, disconnected upstream, header/source spoofing, private-IP/TLS hostname separation, body/query bounds, rejected redirects and partial replies. A real verified-TLS health check to 192.168.0.195 with certificate name omnis.parason.com succeeded from the verification container. This is not a Windows/Sophos hardware test.

Package: `/static/downloads/omnis-windows-gateway.zip`, 13 explicitly selected source/config/documentation files, no credentials or live configuration. Python 3.12+ required; this is not a signed standalone EXE or installed Windows service. Gateway direct dependencies pinned to FastAPI 0.162.0 and Uvicorn 0.54.0. Windows install/firewall, Sophos local-LAN policy, physical ARGO handshake, outage buffering and sleep/wake remain to be tested on the actual laptop. Current real terminal remains on its working LAN target/policy; no gateway cutover or new face capture performed. No deployed schema change in this update.


## Combined Windows/macOS distribution — 28 October 2026

Published one deterministic archive at `/static/downloads/omnis-gateway.zip`; legacy Windows download route returns the same archive. Distribution contains 20 files selected explicitly: shared relay/config template/requirements, Windows launchers and firewall helpers, macOS Install/Check/Start.command plus shell launcher, platform guides and SHA256SUMS.txt. No real configuration, credentials or environment files are included. Mac shell launchers have executable permission metadata; Windows launchers use CRLF. Build with `python3 -m gateway.build_package`.

Full suite passed **88 tests, no skips**, in 16.439 seconds (`verification/combined-gateway-check.log`). New checks verify deterministic contents, manifest hashes, executable permissions, config preservation, failed install/check propagation and paths containing spaces. macOS launcher contract tests ran under Linux bash with a controlled Python stand-in; they are not native macOS validation. API tests check both download URLs and reject package access on the separate device listener. Existing PostgreSQL/SQLite protocol and lost-ACK relay tests still pass.

The relay core is unchanged. Python 3.12+ and a platform-compatible approved VPN client are prerequisites. Platform guides cover macOS Python certificate setup and firewall permissions without disabling security controls. Native macOS/Windows installation, firewall prompts, sleep/wake and physical ARGO through VPN remain pending. No terminal/network/VPN change or database migration was performed. App deployment only publishes the combined artifact/link; real Matrix listener remains running.


## APIPA terminal-link support — 28 October 2026

Updated the combined Windows/macOS gateway to accept usable IPv4 link-local addresses (169.254.1.0–169.254.254.255) on the laptop/terminal link. Both local endpoints must use link-local addressing together; mixed APIPA/private endpoint pairs and reserved ranges are rejected. The upstream Omnis address remains RFC1918-only and TLS certificate validation is unchanged. Local source-IP filtering remains enforced.

90 full tests passed without skips in 15.814 seconds, including new APIPA request forwarding/peer isolation and config boundary tests; existing PostgreSQL/SQLite lost-ACK and duplicate recovery tests pass. Evidence: `verification/apipa-gateway-check.log`. Rebuilt combined package contains updated platform guides explaining actual-IP configuration, /16 link-local mask, unchanged upstream VPN behavior and address-change handling. No IP allocation, DHCP service, terminal discovery or automatic rebind was introduced. No real terminal/network setting changed. Native Windows/macOS APIPA behavior and terminal automatic APIPA assignment remain unverified.


## Heritage UI redesign — 28 October 2026

Deployed parchment/walnut/brass theme based on the user's image references, with local Cormorant Garamond and Manrope fonts and original generated observatory artwork. Overview uses real summary/device/punch APIs. Existing page routes, profile editing, enrolment, offline review and punch filters remain intact. No schema/device/credential change; only app service rebuilt.

90 full tests pass without skips (15.874s). Isolated PostgreSQL browser workflows passed for employee editing/version conflicts, simulated enrolment, offline import/pause/resume and logout. Axe-core 4.10.3 found zero reported violations across 15 views after fixing decorative accessible-name pollution and mobile scroll-region keyboard access. Four viewport widths (1440/768/390/320), 1024×600 short-screen navigation, skip link, reduced motion and clearing overview rows on logout passed. Automated audit is not full WCAG certification. Live trusted-HTTPS read-only checks confirmed local fonts/artwork, summary counts, desktop/mobile navigation, no external assets/JS errors and no persistent token storage. See `verification/heritage` and [design/assets/prompt notes](HERITAGE_UI.md).


## Contractor profiles and reports — 18 November 2026

See [contractor/report implementation and verification](CONTRACTOR_REPORTS.md). Full suite: 98 tests, zero skips, 17.256 seconds. Migration 004 deployed; all original record counts preserved. Controlled browser workflows and live authenticated read-only report reconciliation passed. Post-update logical backup restored into a disposable database, matching every public table (13 total) and identity sequences. Both app and Matrix listener healthy; no physical device mutation.
