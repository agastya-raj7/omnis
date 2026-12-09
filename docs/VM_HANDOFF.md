# Omnis: continue on the Ubuntu VM

This folder is the application source and operational handoff. Nothing has been installed on the VM by the local agent. Local SSH was blocked by its sandbox; use your normal terminal to copy files, then start Codex on the VM.

## Copy from the Mac

Run in your normal Mac terminal:

```sh
rsync -av --exclude='.venv' --exclude='__pycache__' --exclude='.git' --exclude='.env' --exclude='data' --exclude='backups' /Users/sushil/omnis/ it@192.168.0.195:~/omnis/
ssh it@192.168.0.195
cd ~/omnis
```

Do not copy the Mac virtual environment to Linux. Keep the existing server .env on subsequent copies; never use rsync --delete against a deployment folder containing data or backups.

Start your installed Codex from ~/omnis and tell it:

> Read AGENTS.md and docs/VM_HANDOFF.md. Set up Omnis on this Ubuntu VM, run the full verification suite against PostgreSQL, fix issues, and test the dashboard. Keep payroll out of scope. The Matrix terminal will be supplied later. Preserve all existing data and report any incomplete checks.

## Prerequisites for server startup

- Ubuntu VM, recommended initial allocation 2 vCPU, 4 GB RAM and at least 60 GB SSD for this pilot; measure storage growth and actual burst/replay performance before rollout.
- Python 3, Docker Engine and Docker Compose v2, with permission for the invoking account to use Docker.
- Outbound access for container images and Python package downloads. SSH access from the workstation.
- Administrative access for initial package installation only. Container application runs as non-root.

Inspect existing Docker packages before installing anything. Follow the official Docker Ubuntu installation instructions if tooling is absent: https://docs.docker.com/engine/install/ubuntu/. Do not remove an existing Docker/containerd installation without understanding what it runs. A Docker-group account effectively has host administrative privileges; use the VM's established administration method.

## Start and verify

From ~/omnis:

```sh
bash scripts/start.sh
bash scripts/check.sh --full
```

The start script generates .env with independent random secrets only when it is absent, preserves database volumes, builds the application and waits for health checks. It does not install system packages, alter firewall rules or publish the database port. It validates an existing .env rather than silently replacing secrets.

The full check builds a disposable verification container with HTTP/test dependencies, runs SQLite tests, real PostgreSQL tests and API tests, then checks the running app's health endpoint. PostgreSQL test tables live in randomly named test schemas that are removed after testing. Test schema creation requires the database role's schema-creation permission (the initial Compose role has it). Production punch tables are not used by storage tests. API tests use a separate temporary SQLite database. Full checks fail if any test skips.

Requirements use bounded ranges. Record/freeze versions resolved by a passing build before production, then rebuild and rerun the full suite. No Docker/API/PostgreSQL/browser success is claimed from the earlier local core-only run.

## Open from the Mac

App binding is private to the VM. In your Mac terminal:

```sh
ssh -L 8080:127.0.0.1:8080 it@192.168.0.195
```

Open http://127.0.0.1:8080 in the Mac browser. Read ADMIN_TOKEN privately from ~/omnis/.env on the VM and enter it into the dashboard. Do not paste secrets into chat or store them in shared screenshots. If port 8080 is already occupied on the Mac, use `-L 8081:127.0.0.1:8080` and open port 8081 instead.

## Demonstrate collection

Add a simulator in the dashboard. Save its one-time device token. In a VM shell:

```sh
read -s DEVICE_TOKEN
export DEVICE_TOKEN
python3 scripts/simulate.py --device YOUR_SIMULATOR_ID --employees 1500 --punches 8 --batch pilot-001
python3 scripts/simulate.py --device YOUR_SIMULATOR_ID --employees 1500 --punches 8 --batch pilot-001
unset DEVICE_TOKEN
```

First run should accept 12,000 events; second should accept zero and count 12,000 duplicates. This sends synthetic employee IDs beginning TEST-. A new batch name creates additional unique events. The simulator's fixed default date makes retries deterministic. Use --start with an explicit offset for other dates. Idle simulators become offline after 300 seconds unless sent empty-event heartbeats. This does not indicate real Matrix protocol support.

Check mobile/desktop layout, invalid authentication, never-seen/online/offline status, filters, pagination, CSV download and logout. Record measured batch latency and CPU/RAM/disk behavior. SQLite timings are not a substitute for a PostgreSQL/HTTP load test.

## Backups and restore verification

```sh
bash scripts/backup.sh
```

This produces a private custom-format pg_dump archive in backups/, validates its table-of-contents and does not delete older backups. Maintain a separate off-VM copy; keep .env separately so access/configuration can be recovered. Archive validation alone is not a restore test.

For a restore test, choose a new uniquely named test database and use createdb/pg_restore within the db container. Never restore onto attendance and never drop the production database. Compare record counts and sample event identities in the restored database, then remove only the test database. Codex on the VM should document the exact test and outcome before rollout.

## Operations

```sh
docker compose ps
docker compose logs --tail=100 app
docker compose logs --tail=100 db
```

Logs have size/rotation limits; do not enable request-body or credential logging. Restarting app/db does not erase the named PostgreSQL volume. Do not run `docker compose down -v`. Back up before database upgrades. PostgreSQL 17 is intentionally retained; do not substitute another major version against an existing volume.

Current administrator authentication is a single shared token suitable for a private pilot; user accounts and roles need implementation before broader access. Do not expose the current HTTP listener publicly. Real device protocol support, TLS options, command polling, recovery and firmware coverage must be confirmed before changing terminal server settings.
