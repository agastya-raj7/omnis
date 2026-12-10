ALTER TABLE face_copies ADD COLUMN read_route TEXT NOT NULL DEFAULT 'push';
ALTER TABLE face_copies ADD COLUMN write_route TEXT NOT NULL DEFAULT 'push';
CREATE TABLE face_library (
 id TEXT PRIMARY KEY,
 employee_id TEXT NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
 source_device TEXT NOT NULL,
 sha256 TEXT NOT NULL,
 size INTEGER NOT NULL,
 sealed TEXT NOT NULL,
 captured_at TEXT NOT NULL,
 UNIQUE(employee_id, sha256)
);
CREATE INDEX face_library_employee ON face_library(employee_id, captured_at);
CREATE TABLE matrix_device_api (
 device_id TEXT PRIMARY KEY REFERENCES matrix_devices(device_id),
 address TEXT NOT NULL,
 username TEXT NOT NULL,
 sealed_password TEXT NOT NULL,
 updated_at TEXT NOT NULL
);
