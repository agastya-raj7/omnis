ALTER TABLE audit ADD COLUMN actor TEXT NOT NULL DEFAULT '';
CREATE TABLE sites (
 name TEXT PRIMARY KEY,
 active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
INSERT INTO sites(name,active,created_at,updated_at)
 SELECT site,1,'2026-12-02T00:00:00.000000+00:00','2026-12-02T00:00:00.000000+00:00'
 FROM (SELECT site FROM employees UNION SELECT site FROM devices) existing WHERE site<>'';
CREATE TABLE users (
 id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('owner','terminal_manager','hr_admin','enrolment_operator','viewer')),
 all_sites INTEGER NOT NULL DEFAULT 0 CHECK(all_sites IN (0,1)),
 contractor_name TEXT NOT NULL DEFAULT '',
 can_export INTEGER NOT NULL DEFAULT 0 CHECK(can_export IN (0,1)),
 active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
 password_hash TEXT NOT NULL DEFAULT '',
 totp_secret TEXT NOT NULL DEFAULT '',
 totp_enabled INTEGER NOT NULL DEFAULT 0 CHECK(totp_enabled IN (0,1)),
 totp_last_step BIGINT NOT NULL DEFAULT 0,
 failed_logins INTEGER NOT NULL DEFAULT 0, locked_until TEXT,
 password_changed_at TEXT, last_login_at TEXT, last_login_ip TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE user_sites (
 user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 site TEXT NOT NULL REFERENCES sites(name) ON UPDATE CASCADE,
 PRIMARY KEY(user_id,site)
);
CREATE TABLE user_sessions (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 stage TEXT NOT NULL CHECK(stage IN ('mfa','mfa_setup','full')),
 created_at TEXT NOT NULL, last_seen TEXT NOT NULL, expires_at TEXT NOT NULL,
 ip TEXT NOT NULL, user_agent TEXT NOT NULL
);
CREATE INDEX user_sessions_user ON user_sessions(user_id);
CREATE TABLE user_tokens (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 purpose TEXT NOT NULL CHECK(purpose IN ('setup','reset')),
 created_at TEXT NOT NULL, expires_at TEXT NOT NULL, used_at TEXT
);
CREATE TABLE recovery_codes (
 user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 code_hash TEXT NOT NULL, used_at TEXT,
 PRIMARY KEY(user_id,code_hash)
);
CREATE TABLE app_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL);
