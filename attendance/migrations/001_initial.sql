CREATE TABLE IF NOT EXISTS devices (
 id TEXT PRIMARY KEY, name TEXT NOT NULL, site TEXT NOT NULL,
 model TEXT NOT NULL, firmware TEXT NOT NULL,
 source TEXT NOT NULL CHECK(source IN ('simulator','matrix')),
 token_hash TEXT NOT NULL, created_at TEXT NOT NULL,
 last_seen TEXT, last_punch TEXT, offline_seconds INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS deliveries (
 id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 device_id TEXT NOT NULL REFERENCES devices(id), received_at TEXT NOT NULL,
 raw_body TEXT NOT NULL, accepted INTEGER NOT NULL DEFAULT 0, duplicates INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS punches (
 id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 device_id TEXT NOT NULL REFERENCES devices(id), event_id TEXT NOT NULL,
 employee_id TEXT NOT NULL, occurred_at TEXT NOT NULL,
 direction TEXT NOT NULL, received_at TEXT NOT NULL,
 delivery_id BIGINT NOT NULL REFERENCES deliveries(id), UNIQUE(device_id,event_id)
);
CREATE INDEX IF NOT EXISTS punch_time ON punches(occurred_at);
CREATE INDEX IF NOT EXISTS punch_employee_id ON punches(employee_id,id);
CREATE INDEX IF NOT EXISTS punch_device_id ON punches(device_id,id);
CREATE INDEX IF NOT EXISTS punch_device_time ON punches(device_id,occurred_at);
CREATE TABLE IF NOT EXISTS audit (
 id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 at TEXT NOT NULL, action TEXT NOT NULL, device_id TEXT NOT NULL, detail TEXT NOT NULL
);
