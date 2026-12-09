"""Small DB-API compatibility layer; PostgreSQL is the deployment backend."""
class Row(dict):
    def __getitem__(self, key):
        return tuple(self.values())[key] if isinstance(key, int) else super().__getitem__(key)


def row_factory(cursor):
    names = [column.name for column in (cursor.description or [])]
    return lambda values: Row(zip(names, values))


class Connection:
    def __init__(self, db):
        self.db = db

    def execute(self, sql, params=()):
        return self.db.execute(sql.replace('?', '%s'), params)

    def executemany(self, sql, rows):
        with self.db.cursor() as cursor:
            cursor.executemany(sql.replace('?', '%s'), rows)
