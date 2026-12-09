# Standalone user management and Matrix PUSH pilot

## Live pilot update — 27 October 2026

The user authorized connecting the terminal for an attendance/face pilot and deferred door/lock control. The device-only listener is now bound to **192.168.0.195:8090**; dashboard remains **127.0.0.1:8080**. Saved the prepared target and generated PUSH credentials through the terminal's visible Server Settings page, which reported Saved Successfully. The previous connection settings remain in the private backup below. No mode, clock, door or biometric-database reset was performed.

Physical login, HTTP Basic authentication, polling and committed delivery of buffered system events now work directly between the terminal and Omnis. Firmware V01R22.01 sends URL-encoded POST bodies rather than putting all parameters in the URL. Added bounded form parsing, duplicate-field rejection and retention of the exact accepted event body, while retaining query/XML support. The expanded 54-test suite passes without skips with new POST-form cases on both API backends. Device-only diagnostics log action/source/authentication scheme/status and validation metadata; they do not log credentials, parameter values or bodies.

Created employee/terminal user `OMNIS-PILOT` (display name Omnis Pilot, reference 99990001), after a read-only terminal search confirmed both identifiers were unused. The terminal acknowledged user configuration 10 with success; its user search confirms the expected ID/reference and active status. Commands are enabled for this pilot terminal.

The first PUSH face-enrolment command was dispatched and acknowledged **failure**; its operation history remains failed. It is not reported as a successful enrolment. Read-only inspection found both cameras connected, global FR enabled and Local server type selected. As an explicitly separate fallback, used the terminal's visible **Enrollment → Face → 1 Face** control for the same pilot user; its result was **Enrollment started**. The person was asked to complete capture and make a test punch. Completed face enrolment/recognition is still unconfirmed: no 405/465 enrolment or 101 attendance event was observed at the check, and the pilot user's template-count metadata remained zero. No biometric image/template was fetched or stored. Waiting for the user's physical screen result before a retry.

The paragraphs below describe deployment and workflow details; the earlier paused/loopback preparation state has been superseded by this live update.

Omnis now owns the employee directory, device assignments, command queue and attendance database. Its device listener communicates directly with terminals. COSEC CENTRA/VYOM and Matrix cloud services are not part of the application deployment.

The protocol implementation is a pilot. Automated tests are not proof of successful physical enrolment, firmware compatibility, or recovery across device resets/rollovers.

## Dashboard workflow

1. Open the existing private dashboard through the SSH tunnel and authenticate with the administrator token.
2. Add employees in **Employees**. Full names remain in the central directory. Search and keyset pagination are available; edits use version checks to prevent silent overwrites. Deactivate an employee instead of deleting their history.
3. Register a terminal in **Matrix terminals** using its Ethernet MAC, IP, model and firmware. Registration produces independent one-time PUSH credentials; the web administrator password is not used by the adapter. Commands start paused.
4. Assign an employee a terminal user ID (up to 15 characters) and numeric reference ID (1–99999999). IDs remain terminal-scoped. Assignments do not rewrite or merge historical punches.
5. After connection/door checks, enable commands for the terminal. Queue **Sync user / active status**. Supply a short ASCII display name when the full name exceeds the device's 15-character limit. This does not alter the central full name.
6. Wait for the device's successful configuration acknowledgement. Queue **Enrol face**, **Enrol fingerprint**, or **Enrol card**, as supported by the terminal. The person must be present at the reader.
7. Watch the operation result. Queued is waiting for device polling; sent is awaiting a result; succeeded/failed is the device's acknowledgement. An uncertain operation requires terminal inspection; it is not automatically resent. Only queued operations can be cancelled.
8. When a central employee changes, sync each assigned terminal again. An obsolete queued operation is rejected before dispatch. A change during a dispatched sync leaves the assignment stale even if the older operation succeeds.

ARGO FACE is a face/card family; it does not provide fingerprint enrolment through this protocol. Fingerprint commands are implemented for the ARGO device family and require an actual fingerprint-capable model/reader. Neither biometric path has yet been verified on physical hardware. Biometric images/templates returned in enrolment acknowledgements are discarded, not persisted or logged. Cross-terminal biometric distribution and photo-upload enrolment are not implemented.

## Physical terminal inventory and prepared connection

The inspected terminal is registered as `matrix-argo-face-01`, at `192.168.5.80`, Ethernet MAC `00:1b:09:11:5c:a5`, device type 8, model COSEC ARGO FACEE, firmware V01R22.01. Site is provisionally `Pilot`. The user selected Third Party mode themselves; it is now connected directly to Omnis with commands enabled for the attendance pilot.

The dashboard listens on VM loopback port 8080. The separate device-only service now listens on **192.168.0.195:8090**. The device service serves no dashboard or administrator API (both return 404).

The prepared pilot target is:

| Terminal setting | Prepared value |
| --- | --- |
| Server URL / address | 192.168.0.195 |
| Port | 8090 |
| Directory | matrix/push |
| User ID | matrix-argo-face-01 |
| Password | Generated independently; stored privately on VM |

The target above has been saved with the user's authorization for the attendance pilot; door/lock control is deferred. Existing device time remains unchanged and is approximately a year behind the VM date.

Private local files (not documentation or source-control artifacts):

- `backups/matrix/server-settings-before-omnis.json`: snapshot of current Third Party connection settings, including any existing server credentials; 0600. This permits targeted manual restoration of those fields, not a full firmware/configuration restore.
- `backups/matrix/omnis-push-credentials.json`: generated Omnis PUSH username/password; 0600.
- `backups/matrix/events-20261027T115753.backup`: vendor event download; ZIP CRC validated. See MATRIX_PILOT.md for details.

When the physical pilot is ready, deliberately set `MATRIX_BIND_IP=192.168.0.195` in the private `.env`, then start/update both services:

```sh
sudo docker compose --profile matrix up --build -d --wait app matrix
```

This exposes only the device protocol on the chosen VM LAN address. The dashboard stays on loopback. Device requests require the configured source IP, serial, type and independent HTTP Basic credentials. HTTPS/TLS is not configured by these instructions; the initial plain HTTP target is for the isolated LAN pilot only. Firmware authentication behavior still needs the actual handshake test. Do not weaken authentication to make a failed handshake pass.

Update **both app and matrix** when deploying code while the Matrix profile is active; a default-profile application rebuild alone does not update the optional device service.

## Protocol behavior and limits

The isolated device API is `/matrix/push/` followed by `login`, `poll`, `getcmd`, `updatecmd`, `getconfig`, `updateconfig`, or `setevent`. Login negotiates XML responses. User sync uses configuration 10; supported enrolment uses command 1. No reset, log-clear, delete-user, firmware-update, relay or door-control command is implemented.

One unfinished operation is allowed per terminal, persisted in PostgreSQL. Once dispatched it is never automatically reissued. A reconnect before its result marks it uncertain. The wire protocol does not provide an Omnis operation UUID; the implementation relies on the documented serial command flow and cannot claim arbitrary concurrent/stale command replay safety. Lost-response/reconnect behavior must be proven on this firmware. There is currently no operator resolution endpoint for an uncertain operation: inspect it before implementing reconciliation.

Events are retained separately from normalized attendance punches. Only allowed-user event 101 with a nonzero reference becomes a punch; system/denied/REX events remain device events. Original query payloads and accepted retries are retained. Punches are immutable; timestamps use the configured terminal timezone and normalize to UTC without correcting the terminal clock. The entry/exit bit supplies direction; a terminal user ID is kept as received (or the numeric reference if no alphanumeric ID was supplied).

An immutable registration generation plus sequence identifies events during this pilot. Identical replay is acknowledged after commit; conflicting sequence reuse and unseen backwards sequences return failure and roll back. **Automatic rollover, reset-epoch reconciliation and backlog recovery are incomplete.** Ambiguous events are not acknowledged as accepted. A rollover requires investigation; do not reset counters or purge device logs. This conservative behavior is not a production recovery implementation.

## Migrations, tests and backup

SQL migrations live in `attendance/migrations/`, with checksums recorded in `schema_migrations`. Migration 001 adopts the existing bootstrap tables without replacement; 002 adds employee/device/operation/event management. PostgreSQL startup migration uses a transaction and advisory lock; SQLite uses an immediate transaction. Applied migrations must never be edited. Add a new numbered migration for subsequent schema changes.

```sh
sudo bash scripts/check.sh --full
sudo bash scripts/backup.sh
sudo python3 scripts/restore_check.py
```

The restore checker creates a new uniquely named database, restores the latest logical backup, compares counts/full-row fingerprints for every public table and the three identity sequences, and removes only its test database. Run the comparison on a quiet pilot database; concurrent writes or an older archive produce a mismatch instead of a false success. It does not alter source data. Maintain private off-VM backups separately.

## Protocol references

- Matrix-authored [PUSH guide v1, July 2019, vendor-hosted PDF](https://matrixcomsec.com/wp-content/uploads/2023/08/COSEC_DEVICES_PUSH_API_GUIDE.pdf).
- Matrix-authored [PUSH guide v2, January 30, 2025, publicly readable mirror](https://www.scribd.com/document/909854743/Cosec-Devices-Push-API-Guide). Used for ARGO FACE, current user configuration and face enrolment fields. Obtain a matching vendor-issued copy and confirm applicable activation/licensing before production.

No proprietary manual has been copied into this repository. Local document reading and the terminal's vendor web interface informed the pilot; no undocumented web-control endpoint was substituted for a PUSH attendance protocol.
