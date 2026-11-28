import sqlite3, json
from pathlib import Path
from contextlib import contextmanager
SCHEMA = 'CREATE TABLE IF NOT EXISTS traces(tenant TEXT,id TEXT,created TEXT,data TEXT NOT NULL,PRIMARY KEY(tenant,id));\nCREATE TABLE IF NOT EXISTS reviews(tenant TEXT,id TEXT,trace_id TEXT,created TEXT,data TEXT NOT NULL,PRIMARY KEY(tenant,id),FOREIGN KEY(tenant,trace_id) REFERENCES traces(tenant,id));\nCREATE TABLE IF NOT EXISTS models(tenant TEXT,id TEXT,created TEXT,data TEXT NOT NULL,PRIMARY KEY(tenant,id));\nCREATE TABLE IF NOT EXISTS audit(tenant TEXT,id TEXT,created TEXT,data TEXT NOT NULL,PRIMARY KEY(tenant,id));\nCREATE TABLE IF NOT EXISTS tests(tenant TEXT,id TEXT,created TEXT,data TEXT NOT NULL,PRIMARY KEY(tenant,id));'
TABLES = {'traces', 'reviews', 'models', 'audit', 'tests', 'jobs', 'safety_runs', 'releases', 'provider_runs', 'proposals'}
SCHEMA += '\n' + '\n'.join((f'CREATE TABLE IF NOT EXISTS {name}(tenant TEXT,id TEXT,created TEXT,data TEXT NOT NULL,PRIMARY KEY(tenant,id)); CREATE INDEX IF NOT EXISTS idx_{name}_created ON {name}(tenant,created);' for name in TABLES - {'traces', 'reviews', 'models', 'audit', 'tests'}))
SCHEMA += 'CREATE INDEX IF NOT EXISTS idx_reviews_trace ON reviews(tenant,trace_id,created); CREATE INDEX IF NOT EXISTS idx_traces_created ON traces(tenant,created);'
SCHEMA_VERSION = 1

class Store:

    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.db() as db:
            db.execute('PRAGMA journal_mode=WAL')
            version = db.execute('PRAGMA user_version').fetchone()[0]
            if version > SCHEMA_VERSION:
                raise RuntimeError('Database schema requires a newer Incident Autopilot version')
            if version < 1:
                db.executescript('BEGIN IMMEDIATE;\n' + SCHEMA + '\nPRAGMA user_version=1;\nCOMMIT;')

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        try:
            with db:
                yield db
        finally:
            db.close()

    def get(self, table, tenant, id):
        if table not in TABLES:
            raise ValueError('Unknown table')
        with self.db() as db:
            r = db.execute(f'SELECT data FROM {table} WHERE tenant=? AND id=?', (tenant, id)).fetchone()
            return json.loads(r[0]) if r else None

    def rows(self, table, tenant):
        if table not in TABLES:
            raise ValueError('Unknown table')
        with self.db() as db:
            return [json.loads(r[0]) for r in db.execute(f'SELECT data FROM {table} WHERE tenant=? ORDER BY created,id', (tenant,))]

    def put(self, table, tenant, id, created, data, replace=False):
        if table not in TABLES:
            raise ValueError('Unknown table')
        with self.db() as db:
            verb = 'INSERT OR REPLACE' if replace else 'INSERT'
            if table == 'reviews':
                db.execute(f'{verb} INTO reviews VALUES(?,?,?,?,?)', (tenant, id, data['trace_id'], created, json.dumps(data)))
            elif replace:
                db.execute(f'INSERT INTO {table} VALUES(?,?,?,?) ON CONFLICT(tenant,id) DO UPDATE SET data=excluded.data', (tenant, id, created, json.dumps(data)))
            else:
                db.execute(f'INSERT INTO {table} VALUES(?,?,?,?)', (tenant, id, created, json.dumps(data)))
