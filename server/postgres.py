"""PostgreSQL implementation of the small storage interface used by the workbench."""
from __future__ import annotations
import re

_PRIMARY_ORDER = {
    'candidates':'id', 'criteria':'group_index,code',
    'measurements':'candidate_id,code', 'judgments':'expert_id,level,pair_i,pair_j',
    'experts':'id', 'observations':'id', 'runs':'id', 'audit':'id', 'settings':'key',
}
_GENERATED_IDS = {'experts','observations','runs','audit'}

class Record(dict):
    """Match SQLite's named and positional row access."""
    def __getitem__(self, key):
        if isinstance(key,int):
            return tuple(self.values())[key]
        return super().__getitem__(key)

class Cursor:
    def __init__(self, cursor, lastrowid=None):
        self.cursor=cursor
        self.lastrowid=lastrowid

    def fetchone(self):
        row=self.cursor.fetchone()
        return Record(row) if row is not None else None

    def fetchall(self):
        return [Record(row) for row in self.cursor.fetchall()]

    def __iter__(self):
        return (Record(row) for row in self.cursor)

class Connection:
    def __init__(self, connection):
        self.connection=connection

    def execute(self, statement, parameters=()):
        # Statements and identifiers are internal constants. Values are always bound.
        sql=statement.strip()
        if sql.startswith('INSERT OR IGNORE INTO '):
            sql=sql.replace('INSERT OR IGNORE INTO ','INSERT INTO ',1)+' ON CONFLICT DO NOTHING'
        match=re.fullmatch(r'SELECT \* FROM (\w+) ORDER BY rowid',sql)
        if match:
            table=match.group(1)
            sql=f'SELECT * FROM {table} ORDER BY {_PRIMARY_ORDER[table]}'
        insert=re.match(r'INSERT INTO (\w+)\(',sql)
        generated=bool(insert and insert.group(1) in _GENERATED_IDS)
        if generated:
            sql+=' RETURNING id'
        cursor=self.connection.execute(sql.replace('?', '%s'),parameters)
        lastrowid=cursor.fetchone()['id'] if generated else None
        return Cursor(cursor,lastrowid)

def schema_for_postgres(schema):
    return (schema.replace('INTEGER PRIMARY KEY AUTOINCREMENT','BIGSERIAL PRIMARY KEY')
                  .replace('expert_id INTEGER','expert_id BIGINT')
                  .replace(' REAL',' DOUBLE PRECISION'))
