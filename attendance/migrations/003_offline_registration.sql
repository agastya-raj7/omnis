ALTER TABLE matrix_devices ADD COLUMN offline_registration INTEGER NOT NULL DEFAULT 0 CHECK(offline_registration IN (0,1));
ALTER TABLE matrix_devices ADD COLUMN connection_mode TEXT NOT NULL DEFAULT 'lan' CHECK(connection_mode IN ('lan','internet'));
ALTER TABLE matrix_devices ADD COLUMN last_peer_ip TEXT;
ALTER TABLE matrix_devices ADD COLUMN intake_paused_until TEXT;
CREATE TABLE device_settings_jobs (
 id TEXT PRIMARY KEY, device_id TEXT NOT NULL REFERENCES matrix_devices(device_id),
 kind TEXT NOT NULL CHECK(kind='offline_setup'),
 state TEXT NOT NULL CHECK(state IN ('queued','sent','succeeded','failed','cancelled','uncertain')),
 parameters TEXT NOT NULL, result TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX one_settings_job_per_device ON device_settings_jobs(device_id)
 WHERE state IN ('queued','sent','uncertain');
CREATE TABLE offline_registrations (
 id TEXT PRIMARY KEY, device_id TEXT NOT NULL REFERENCES matrix_devices(device_id),
 reference_id INTEGER NOT NULL, terminal_user_id TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('pending','imported','conflict')),
 employee_id TEXT REFERENCES employees(id), first_seen TEXT NOT NULL, last_seen TEXT NOT NULL,
 event_count INTEGER NOT NULL, last_event_code INTEGER NOT NULL,
 UNIQUE(device_id,reference_id)
);
CREATE INDEX offline_registration_status ON offline_registrations(status,last_seen);
CREATE TABLE offline_registration_events (
 device_id TEXT NOT NULL, event_id TEXT NOT NULL,
 PRIMARY KEY(device_id,event_id),
 FOREIGN KEY(device_id,event_id) REFERENCES matrix_events(device_id,event_id)
);
CREATE INDEX matrix_event_discovery_scan ON matrix_events(device_id,event_code,delivery_id);
