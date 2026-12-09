ALTER TABLE matrix_devices ADD COLUMN previous_address TEXT;
ALTER TABLE matrix_devices ADD COLUMN address_changed_at TEXT;
CREATE INDEX audit_action_at ON audit(action, at)
