-- Wrong current-password / authenticator-code attempts made inside a signed-in session.
ALTER TABLE user_sessions ADD COLUMN guess_failures INTEGER NOT NULL DEFAULT 0;
