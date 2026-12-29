CREATE TABLE contractors (
 name TEXT PRIMARY KEY,
 active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
INSERT INTO contractors(name,active,created_at,updated_at)
 SELECT contractor_name,1,'2026-12-29T00:00:00.000000+00:00','2026-12-29T00:00:00.000000+00:00'
 FROM (SELECT contractor_name FROM employees UNION SELECT contractor_name FROM users) existing WHERE contractor_name<>'';
