ALTER TABLE employees ADD COLUMN contractor_name TEXT NOT NULL DEFAULT '';
CREATE INDEX employees_contractor_name ON employees(contractor_name,id);
CREATE INDEX punches_time_device ON punches(occurred_at,device_id);
ALTER TABLE employees ADD COLUMN device_version INTEGER NOT NULL DEFAULT 1;
UPDATE employees SET device_version=version;
