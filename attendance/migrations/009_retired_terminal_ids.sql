CREATE TABLE retired_terminal_ids (
 device_id TEXT NOT NULL REFERENCES matrix_devices(device_id),
 terminal_user_id TEXT NOT NULL, reference_id INTEGER NOT NULL,
 employee_id TEXT NOT NULL, employee_name TEXT NOT NULL,
 retired_at TEXT NOT NULL, retired_by TEXT NOT NULL DEFAULT '',
 PRIMARY KEY(device_id,terminal_user_id)
);
CREATE INDEX retired_terminal_reference ON retired_terminal_ids(device_id,reference_id);
