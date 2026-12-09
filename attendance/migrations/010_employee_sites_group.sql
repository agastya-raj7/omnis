ALTER TABLE employees ADD COLUMN employee_group TEXT NOT NULL DEFAULT '';
CREATE TABLE employee_sites (
 employee_id TEXT NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
 site TEXT NOT NULL REFERENCES sites(name) ON UPDATE CASCADE,
 PRIMARY KEY(employee_id,site)
);
INSERT INTO employee_sites(employee_id,site) SELECT id,site FROM employees WHERE site IN (SELECT name FROM sites);
CREATE INDEX employee_sites_site ON employee_sites(site);
