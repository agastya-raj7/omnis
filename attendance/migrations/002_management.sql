CREATE TABLE employees (
 id TEXT PRIMARY KEY, name TEXT NOT NULL, site TEXT NOT NULL,
 active INTEGER NOT NULL CHECK(active IN (0,1)),
 version INTEGER NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE matrix_devices (
 device_id TEXT PRIMARY KEY REFERENCES devices(id),
 serial_no TEXT NOT NULL UNIQUE, device_type INTEGER NOT NULL,
 address TEXT NOT NULL, timezone TEXT NOT NULL,
 commands_enabled INTEGER NOT NULL DEFAULT 0 CHECK(commands_enabled IN (0,1)),
 generation TEXT NOT NULL, last_sequence INTEGER,
 recovery_status TEXT NOT NULL DEFAULT 'pilot_unverified'
);
CREATE TABLE employee_devices (
 device_id TEXT NOT NULL REFERENCES matrix_devices(device_id),
 employee_id TEXT NOT NULL REFERENCES employees(id),
 terminal_user_id TEXT NOT NULL, reference_id INTEGER NOT NULL,
 sync_state TEXT NOT NULL DEFAULT 'not_sent',
 PRIMARY KEY(device_id,employee_id),
 UNIQUE(device_id,terminal_user_id), UNIQUE(device_id,reference_id)
);
CREATE TABLE device_operations (
 id TEXT PRIMARY KEY, device_id TEXT NOT NULL REFERENCES matrix_devices(device_id),
 employee_id TEXT NOT NULL REFERENCES employees(id),
 kind TEXT NOT NULL CHECK(kind IN ('user_sync','enroll_face','enroll_finger','enroll_card')),
 state TEXT NOT NULL CHECK(state IN ('queued','sent','succeeded','failed','cancelled','uncertain')),
 parameters TEXT NOT NULL, employee_version INTEGER NOT NULL, result TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX one_pending_operation_per_device ON device_operations(device_id)
 WHERE state IN ('queued','sent','uncertain');
CREATE INDEX operations_history ON device_operations(created_at,id);
CREATE TABLE matrix_events (
 device_id TEXT NOT NULL REFERENCES matrix_devices(device_id),
 event_id TEXT NOT NULL, sequence INTEGER NOT NULL, event_code INTEGER NOT NULL,
 occurred_at TEXT NOT NULL, fields TEXT NOT NULL,
 delivery_id BIGINT NOT NULL REFERENCES deliveries(id),
 PRIMARY KEY(device_id,event_id)
);
