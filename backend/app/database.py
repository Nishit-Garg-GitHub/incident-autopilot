import json, sqlite3
from pathlib import Path
from contextlib import contextmanager
from .config import settings

SQLITE_PREFIX = "sqlite:///"
if not settings.database_url.startswith(SQLITE_PREFIX):
    raise ValueError("DATABASE_URL must be a SQLite URL beginning with 'sqlite:///'")

DB_PATH = settings.database_url[len(SQLITE_PREFIX):]
if DB_PATH != ":memory:":
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)

@contextmanager
def connect():
    conn = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()

def init_db():
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS incidents (
            id TEXT PRIMARY KEY, title TEXT NOT NULL, summary TEXT NOT NULL,
            severity TEXT NOT NULL, score INTEGER NOT NULL, status TEXT NOT NULL,
            root_cause TEXT NOT NULL, agent TEXT NOT NULL, trace_id TEXT NOT NULL,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            analysis_json TEXT NOT NULL, events_json TEXT NOT NULL,
            resolution_note TEXT, regression_tests_json TEXT NOT NULL DEFAULT '[]',
            source TEXT NOT NULL DEFAULT 'ingested'
        );
        CREATE TABLE IF NOT EXISTS traces (
            id TEXT PRIMARY KEY, agent TEXT NOT NULL, environment TEXT NOT NULL,
            created_at TEXT NOT NULL, payload_json TEXT NOT NULL, analysis_json TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT 'ingested'
        );
        CREATE TABLE IF NOT EXISTS incident_feedback (
            id TEXT PRIMARY KEY, incident_id TEXT NOT NULL, feedback_type TEXT NOT NULL,
            reviewer TEXT NOT NULL, comment TEXT NOT NULL, accepted_fix TEXT,
            recommended_fix TEXT NOT NULL, created_at TEXT NOT NULL,
            FOREIGN KEY(incident_id) REFERENCES incidents(id)
        );
        CREATE TABLE IF NOT EXISTS incident_memory (
            incident_id TEXT PRIMARY KEY, memory_text TEXT NOT NULL,
            embedding_json TEXT NOT NULL, updated_at TEXT NOT NULL,
            FOREIGN KEY(incident_id) REFERENCES incidents(id)
        );
        CREATE TABLE IF NOT EXISTS prompt_versions (
            version TEXT PRIMARY KEY, prompt_text TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS evaluation_runs (
            id TEXT PRIMARY KEY, model TEXT NOT NULL, prompt_version TEXT NOT NULL,
            benchmark_size INTEGER NOT NULL, valid_outputs INTEGER NOT NULL,
            mean_latency_ms REAL NOT NULL, input_tokens INTEGER NOT NULL,
            output_tokens INTEGER NOT NULL, estimated_cost_usd REAL,
            reviewer_alignment REAL, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS remediation_proposals (
            id TEXT PRIMARY KEY, incident_id TEXT NOT NULL, proposal_json TEXT NOT NULL,
            status TEXT NOT NULL, decision_note TEXT, replay_json TEXT,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            FOREIGN KEY(incident_id) REFERENCES incidents(id)
        );
        CREATE INDEX IF NOT EXISTS idx_incidents_created ON incidents(created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_incidents_status ON incidents(status);
        CREATE INDEX IF NOT EXISTS idx_feedback_incident ON incident_feedback(incident_id, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_remediation_incident ON remediation_proposals(incident_id, created_at DESC);
        """)
        columns = {row["name"] for row in db.execute("PRAGMA table_info(incidents)")}
        if "resolution_note" not in columns:
            db.execute("ALTER TABLE incidents ADD COLUMN resolution_note TEXT")
        if "regression_tests_json" not in columns:
            db.execute("ALTER TABLE incidents ADD COLUMN regression_tests_json TEXT NOT NULL DEFAULT '[]'")
        if "source" not in columns:
            db.execute("ALTER TABLE incidents ADD COLUMN source TEXT NOT NULL DEFAULT 'ingested'")
        trace_columns = {row["name"] for row in db.execute("PRAGMA table_info(traces)")}
        if "source" not in trace_columns:
            db.execute("ALTER TABLE traces ADD COLUMN source TEXT NOT NULL DEFAULT 'ingested'")
        db.execute("UPDATE traces SET source='synthetic_example' WHERE id LIKE 'tr_demo_%'")
        db.execute("UPDATE incidents SET source='synthetic_example' WHERE trace_id LIKE 'tr_demo_%'")

def row_to_incident(row):
    if not row: return None
    item = dict(row)
    for key in ("analysis_json", "events_json", "regression_tests_json"):
        item[key.removesuffix("_json")] = json.loads(item.pop(key) or "{}")
    return item
