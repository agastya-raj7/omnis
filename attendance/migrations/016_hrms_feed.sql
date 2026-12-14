-- HRMS punch feed (docs/HRMS_FEED.md).
-- Freeze-on-match: the employee a punch belongs to is stored the first time it can be resolved and
-- never changes afterwards, so a punch is never served to the HRMS under two different people.
ALTER TABLE punches ADD COLUMN feed_employee_id TEXT;
ALTER TABLE punches ADD COLUMN feed_matched_at TEXT;
CREATE INDEX punches_feed ON punches(occurred_at) WHERE feed_employee_id IS NOT NULL;
-- The one read-only feed login. Only a SHA-256 of the generated password is kept.
CREATE TABLE hrms_feed_account (
 id INTEGER PRIMARY KEY CHECK(id=1),
 username TEXT NOT NULL,
 token_hash TEXT NOT NULL,
 allowed_networks TEXT NOT NULL,
 enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1)),
 created_at TEXT NOT NULL, rotated_at TEXT NOT NULL,
 last_used_at TEXT, last_used_ip TEXT NOT NULL DEFAULT ''
);
