# Omnis Attendance Monitor

Standalone direct-device attendance collection, employee management and terminal enrolment. No payroll or shift calculations.

## Current status

The Ubuntu VM pilot was verified on 27 October 2026: the expanded full suite now passes 54 tests without skips, including PostgreSQL APIs and Matrix protocol-client tests. Browser management flows, 12,000-event simulator ingestion/replay and all-table backup restore passed. See [VM verification](docs/VM_VERIFICATION.md) for evidence and remaining limitations. Physical Matrix enrolment and recovery verification are next.

Implemented: employee directory with versioned edits, terminal user assignments, device registry, authenticated dashboard/API, simulator ingestion, a separate documented Matrix PUSH pilot, durable user-sync/enrolment operations, heartbeat status, raw accepted deliveries, immutable punches, transactional acknowledgements, duplicate protection, indexed queries, keyset pagination, CSV export, versioned schema migrations and backup/restore checks. Device secrets are hashed and never returned by listing endpoints. Dashboard credentials remain in tab memory. See [standalone workflow and Matrix pilot limits](docs/STANDALONE.md).

**Still incomplete:** physical Matrix handshake/enrolment verification, rollover/backlog/reset recovery, uncertain-command reconciliation, cross-terminal biometric transfer, photo-upload enrolment, outbound alerts, administrator roles, automated/off-VM backups and production retention policy. The face/fingerprint command paths are implemented and protocol-tested; actual hardware operation is not yet proven. ARGO FACE is not a fingerprint terminal. No biometric templates/images are persisted by Omnis. Rejected/invalid requests are not retained as raw deliveries; valid committed deliveries, including retries, are retained. Payroll remains deferred.

## Offline registration

Use **Offline users** to configure local enrolment, test a temporary outage, review device-created IDs and import/link employees after reconnect. See [offline setup and testing](docs/OFFLINE_REGISTRATION.md), including remote HTTPS prerequisites and firmware limitations.

## Windows and macOS gateway over VPN

A pilot laptop relay can forward ARGO PUSH through the existing Sophos VPN to private Omnis. It does not enable routing/bridging or acknowledge locally. See [gateway setup and test steps](gateway/README.md). One ZIP includes both platforms’ launchers. Native Windows/macOS and physical VPN verification remain pending. Build the distribution with `python3 -m gateway.build_package`.

## Stack and capacity

- Python 3.12+, FastAPI/Uvicorn; synchronous database work runs in FastAPI's worker thread pool.
- PostgreSQL 17 for VM deployment, pooled psycopg connections (maximum 10 per application process).
- Plain JavaScript/CSS dashboard, without a frontend build tool or external assets.
- SQLite only for dependency-free core tests and optional local development.
- Docker Compose for repeatable deployment; database port is not published. App binds to VM loopback through Docker.

Planning example: 1,500 employees × 8 punches/day = 12,000 events/day, approximately 4.38 million/year. This is a sizing example, not a measured throughput guarantee. Burst/replay load, actual raw payload size, retention and terminal count matter more than employee count alone. Start the VM with 2 vCPU, 4 GB RAM and at least 60 GB SSD; measure capacity on PostgreSQL before production. Raw retries consume space too. Retention/archive and backup policies must be agreed before rollout; no data is automatically deleted.

## Ubuntu VM pilot

For copying this folder and continuing with Codex on the VM, see [VM handoff](docs/VM_HANDOFF.md) and [project instructions](AGENTS.md).

Quick start after Docker/Compose are installed:

```sh
bash scripts/start.sh
bash scripts/check.sh --full
```

The scripts generate private configuration, preserve existing credentials/data, wait for health and require the full HTTP/PostgreSQL verification suite to pass without skips. The manual configuration below is an alternative.


Docker Engine and the Compose plugin must be installed. From the checkout:

```sh
cp .env.example .env
python3 -c 'import secrets; print(secrets.token_hex(32))'
python3 -c 'import secrets; print(secrets.token_hex(32))'
```

Put the two independent values in `.env` as ADMIN_TOKEN and POSTGRES_PASSWORD. Use hex for the database password to avoid URL encoding issues. Restrict `.env` permissions (`chmod 600 .env`). Do not commit it.

```sh
docker compose up --build -d
docker compose logs --tail=50 app
curl http://127.0.0.1:8080/healthz
```

Access privately through SSH forwarding from your workstation:

```sh
ssh -L 8080:127.0.0.1:8080 USER@VM_HOST
```

Open http://127.0.0.1:8080 and enter ADMIN_TOKEN. Add a simulator in the dashboard and save its one-time device token. Keep the app private until TLS/reverse proxy, backup/restore, operational alerts and authentication review are complete. The terminal-facing listener will be configured after Matrix protocol verification; do not point a production terminal at the simulator endpoint.

## Simulated collection

With Python on your workstation (the SSH tunnel can be used):

```sh
read -s DEVICE_TOKEN
export DEVICE_TOKEN
python3 scripts/simulate.py --device YOUR_SIMULATOR_ID --employees 1500 --punches 8 --batch load-001
```

Run the exact command again: the second run should report 0 accepted and 12,000 duplicates. A new `--batch` produces distinct event IDs. All test employee IDs begin TEST-. The default simulation date is fixed for repeatable retries; use `--start` with an explicit timezone to change it.

An empty `events` list is a simulator heartbeat. No background simulator is started automatically. A terminal becomes offline after its configured threshold (default 300 seconds); quiet terminals must send heartbeats if they are to remain online.

## Local development

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
```

Set ADMIN_TOKEN (minimum 32 random characters) and DATABASE_URL in your shell. Use `sqlite:///data/local.sqlite3` for local development or `postgresql://...` for PostgreSQL. Then:

```sh
.venv/bin/uvicorn attendance.server:create_app --factory --host 127.0.0.1 --port 8080 --no-access-log
```

Compose reads `.env`; this direct command does not. Requirements currently specify bounded version ranges. Freeze tested dependency versions after the first VM installation; container builds require package access.

## Checks

```sh
python3 -m unittest discover -s tests -v
node --check static/app.js
python3 -m compileall -q attendance scripts
```

Core storage tests require no packages. HTTP tests explicitly skip when FastAPI/httpx are unavailable. PostgreSQL tests run only with TEST_POSTGRES_URL and installed psycopg dependencies; they create and remove a randomly named test schema. Never infer PostgreSQL verification from SQLite test results.

## Data integrity

- A normalized event is unique by `(device_id, event_id)`; employee IDs remain terminal-scoped and are not silently merged across sites.
- The same event ID and contents can be retried safely. Conflicting contents reject the entire batch; valid earlier events in that batch also roll back.
- All timestamps require an explicit offset and normalize to UTC; the dashboard renders Asia/Kolkata. Original timestamps are preserved in the raw delivery body.
- Successful responses occur after the delivery and its punches commit. A lost response is safe to retry.
- PostgreSQL locks the affected terminal row during ingestion, serializing same-terminal deliveries while allowing other terminals to progress.
- Late arrivals never move the latest event timestamp backwards. Last communication and latest punch timestamp are distinct. Neither is an authoritative Matrix recovery cursor.
- Batch ingestion uses one existing-event lookup and one bulk insert per delivery, with conflict checks also covering duplicates within the same batch.
- Up to 500 events/1 MiB per request. CSV exports are capped at 5,000 records; API clients can use `before` for larger exports. Query filters are exact device/employee IDs.

## Next: physical device

Obtain model, firmware, administrator access, applicable Matrix DAPI/PUSH guide and activation details. Back up the terminal settings/logs. Implement the documented handshake, authentication, event-ID semantics, acknowledgements and recovery cursor in a separate adapter. Prove punches arrive with COSEC disconnected, then test lost acknowledgement, network outage, reboot, clock offset and backlog replay. Do not reset terminal counters or delete device logs as part of this pilot.
