"""SQLite storage layer for LogLens.

Two tables:
    uploads      - one row per uploaded file (id, file_name, upload_time)
    log_entries  - one row per parsed log line (upload_id, timestamp, level, message)

All queries use parameterized SQL (? placeholders) to avoid injection.
Timestamps are stored as ISO-8601 strings; NULL when the parser found none.
"""

import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DB_PATH = BASE_DIR / "data" / "logs.db"
DEFAULT_UPLOADS_DIR = BASE_DIR / "data" / "uploads"

SCHEMA = """
CREATE TABLE IF NOT EXISTS uploads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_name TEXT NOT NULL,
    upload_time TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS log_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    upload_id INTEGER NOT NULL,
    timestamp TEXT,
    level TEXT NOT NULL,
    message TEXT NOT NULL,
    FOREIGN KEY (upload_id) REFERENCES uploads(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_entries_upload ON log_entries(upload_id);
CREATE INDEX IF NOT EXISTS idx_entries_level ON log_entries(level);
"""


def _connect(db_path=DEFAULT_DB_PATH):
    """Open a connection, creating the data dir if needed."""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(db_path=DEFAULT_DB_PATH):
    """Create tables/indexes if they don't exist. Returns the db path."""
    with _connect(db_path) as conn:
        conn.executescript(SCHEMA)
    return db_path


def save_file(file_name, db_path=DEFAULT_DB_PATH):
    """Record an uploaded file. Returns the new upload_id."""
    upload_time = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with _connect(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO uploads (file_name, upload_time) VALUES (?, ?)",
            (file_name, upload_time),
        )
        return cur.lastrowid


def save_entries(upload_id, df, db_path=DEFAULT_DB_PATH):
    """Insert parsed log rows for an upload.

    Args:
        upload_id: id returned by save_file()
        df: DataFrame from parser.parse_log_file() with columns
            timestamp, level, message (raw_line ignored here)
    """
    if df.empty:
        return 0

    rows = []
    for _, r in df.iterrows():
        ts = r["timestamp"]
        rows.append((
            upload_id,
            ts.isoformat() if pd.notna(ts) else None,
            str(r["level"]),
            str(r["message"]),
        ))

    with _connect(db_path) as conn:
        conn.executemany(
            "INSERT INTO log_entries (upload_id, timestamp, level, message) "
            "VALUES (?, ?, ?, ?)",
            rows,
        )
    return len(rows)


def save_raw_file(upload_id, file_name, content, upload_dir=DEFAULT_UPLOADS_DIR):
    """Persist the original uploaded bytes under data/uploads/.

    Filename is prefixed with the upload_id to avoid collisions.
    Returns the Path written.
    """
    upload_dir = Path(upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    safe_name = re.sub(r"[^\w.\-]", "_", file_name)
    path = upload_dir / f"{upload_id}_{safe_name}"
    path.write_bytes(content)
    return path


def list_uploads(db_path=DEFAULT_DB_PATH):
    """Return all uploads as a list of dicts, newest first."""
    init_db(db_path)
    with _connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        cur = conn.execute(
            "SELECT u.id, u.file_name, u.upload_time, "
            "       (SELECT COUNT(*) FROM log_entries e WHERE e.upload_id = u.id) AS entry_count "
            "FROM uploads u ORDER BY u.id DESC"
        )
        return [dict(row) for row in cur.fetchall()]


def load_entries(upload_id, db_path=DEFAULT_DB_PATH):
    """Load log entries for an upload as a DataFrame."""
    with _connect(db_path) as conn:
        df = pd.read_sql_query(
            "SELECT timestamp, level, message FROM log_entries "
            "WHERE upload_id = ? ORDER BY id",
            conn,
            params=(upload_id,),
        )
    if not df.empty:
        df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce")
    return df
