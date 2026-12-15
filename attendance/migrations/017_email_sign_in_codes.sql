-- Second sign-in step by emailed code, as an alternative to the authenticator app.
-- An Owner chooses per user: app (default), email, or both (the user picks at sign-in).
-- Only roles ticked under Settings may use email. Owner and Terminal Manager never can.
ALTER TABLE users ADD COLUMN mfa_method TEXT NOT NULL DEFAULT 'app' CHECK(mfa_method IN ('app','email','both'));
-- One row per emailed code. Only a hash is kept. A code works once, for the sign-in that asked for it.
CREATE TABLE user_email_codes (
 id TEXT PRIMARY KEY,
 user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 session_id TEXT NOT NULL,
 code_hash TEXT NOT NULL,
 created_at TEXT NOT NULL, expires_at TEXT NOT NULL, used_at TEXT
);
CREATE INDEX user_email_codes_user ON user_email_codes(user_id, created_at);
