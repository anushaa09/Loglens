"""Basic tests for database.py — run with: python -m pytest test_database.py -v"""

import pandas as pd
import pytest

import database


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "test_logs.db"
    database.init_db(path)
    return path


def _sample_df():
    return pd.DataFrame({
        "timestamp": [pd.Timestamp("2024-01-15 10:00:00"), pd.NaT, pd.Timestamp("2024-01-15 10:02:00")],
        "level": ["INFO", "ERROR", "UNKNOWN"],
        "message": ["started", "boom", "weird line"],
        "raw_line": ["a", "b", "c"],
    })


def test_init_db_creates_tables(db):
    import sqlite3
    with sqlite3.connect(db) as conn:
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"uploads", "log_entries"} <= tables


def test_save_file_returns_id(db):
    uid = database.save_file("app.log", db)
    assert isinstance(uid, int) and uid > 0
    uid2 = database.save_file("other.log", db)
    assert uid2 > uid


def test_save_and_load_entries(db):
    uid = database.save_file("app.log", db)
    n = database.save_entries(uid, _sample_df(), db)
    assert n == 3

    df = database.load_entries(uid, db)
    assert len(df) == 3
    assert df["level"].tolist() == ["INFO", "ERROR", "UNKNOWN"]
    assert df["timestamp"].notna().sum() == 2  # NaT stored as NULL, re-parsed as NaT


def test_save_empty_df(db):
    uid = database.save_file("empty.log", db)
    assert database.save_entries(uid, pd.DataFrame(), db) == 0
    assert database.load_entries(uid, db).empty


def test_list_uploads_newest_first(db):
    uid1 = database.save_file("first.log", db)
    uid2 = database.save_file("second.log", db)
    database.save_entries(uid1, _sample_df(), db)

    uploads = database.list_uploads(db)
    assert [u["id"] for u in uploads] == [uid2, uid1]
    assert uploads[1]["file_name"] == "first.log"
    assert uploads[1]["entry_count"] == 3
    assert uploads[0]["entry_count"] == 0


def test_save_raw_file(tmp_path):
    upload_dir = tmp_path / "uploads"
    path = database.save_raw_file(7, "my app.log", b"line1\nline2", upload_dir)
    assert path.exists()
    assert path.name == "7_my_app.log"  # unsafe chars sanitized, id-prefixed
    assert path.read_bytes() == b"line1\nline2"


def test_entries_isolated_per_upload(db):
    uid1 = database.save_file("a.log", db)
    uid2 = database.save_file("b.log", db)
    database.save_entries(uid1, _sample_df(), db)
    database.save_entries(uid2, _sample_df().head(1), db)

    assert len(database.load_entries(uid1, db)) == 3
    assert len(database.load_entries(uid2, db)) == 1
