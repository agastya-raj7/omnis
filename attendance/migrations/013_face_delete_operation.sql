CREATE TABLE device_operations_v13 (
 id TEXT PRIMARY KEY, device_id TEXT NOT NULL REFERENCES matrix_devices(device_id),
 employee_id TEXT NOT NULL REFERENCES employees(id),
 kind TEXT NOT NULL CHECK(kind IN ('user_sync','enroll_face','enroll_finger','enroll_card','face_read','face_write','face_delete')),
 state TEXT NOT NULL CHECK(state IN ('queued','sent','succeeded','failed','cancelled','uncertain')),
 parameters TEXT NOT NULL, employee_version INTEGER NOT NULL, result TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
INSERT INTO device_operations_v13(id,device_id,employee_id,kind,state,parameters,employee_version,result,created_at,updated_at)
 SELECT id,device_id,employee_id,kind,state,parameters,employee_version,result,created_at,updated_at FROM device_operations;
DROP TABLE device_operations;
ALTER TABLE device_operations_v13 RENAME TO device_operations;
CREATE UNIQUE INDEX one_pending_operation_per_device ON device_operations(device_id)
 WHERE state IN ('queued','sent','uncertain');
CREATE INDEX operations_history ON device_operations(created_at,id);
