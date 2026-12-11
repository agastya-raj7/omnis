-- Second-factor failures get their own counter/lock: a correct password must not reset it.
ALTER TABLE users ADD COLUMN mfa_failed INTEGER NOT NULL DEFAULT 0;
ALTER TABLE users ADD COLUMN mfa_locked_until TEXT;
-- Addresses a user has fully signed in from. Wrong passwords from such an address are counted
-- per (user, address), so a stranger locking the account does not lock the real user out.
CREATE TABLE user_login_ips (
 user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 ip TEXT NOT NULL,
 last_success TEXT NOT NULL,
 failed INTEGER NOT NULL DEFAULT 0,
 locked_until TEXT,
 PRIMARY KEY(user_id, ip)
);
