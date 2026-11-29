"""Basic tests for parser.py — run with: python -m pytest test_parser.py -v"""

import pandas as pd
import pytest

from parser import parse_log_file, SEVERITY_LEVELS


def test_iso_timestamp_with_level():
    df = parse_log_file("2024-01-15T10:30:00 INFO Server started on port 8080")
    assert len(df) == 1
    row = df.iloc[0]
    assert row["level"] == "INFO"
    assert row["timestamp"] == pd.Timestamp("2024-01-15 10:30:00")
    assert "Server started" in row["message"]
    assert "INFO" not in row["message"]


def test_bracketed_error():
    df = parse_log_file("2024-01-15 10:30:05 [ERROR] Connection refused to db-host:5432")
    row = df.iloc[0]
    assert row["level"] == "ERROR"
    assert row["timestamp"] is not pd.NaT
    assert "Connection refused" in row["message"]


def test_syslog_style():
    df = parse_log_file("Jan 15 10:30:00 myhost CRITICAL kernel panic - not syncing")
    row = df.iloc[0]
    assert row["level"] == "CRITICAL"
    assert row["timestamp"] is not pd.NaT
    assert row["timestamp"].month == 1 and row["timestamp"].day == 15


def test_malformed_line_is_unknown():
    df = parse_log_file("this is not a log line at all {{{")
    row = df.iloc[0]
    assert row["level"] == "UNKNOWN"
    assert pd.isna(row["timestamp"])
    assert row["raw_line"] == "this is not a log line at all {{{"
    assert row["message"]  # message falls back to the raw line


def test_empty_file():
    for text in ["", "   \n\n", None]:
        df = parse_log_file(text or "")
        assert list(df.columns) == ["timestamp", "level", "message", "raw_line"]
        assert len(df) == 0


def test_multiple_lines_and_levels():
    text = "\n".join([
        "2024-01-15T10:00:00 DEBUG entering function foo",
        "2024-01-15T10:01:00 INFO request handled",
        "2024-01-15T10:02:00 WARNING disk usage at 90%",
        "2024-01-15T10:03:00 ERROR timeout connecting to api",
        "2024-01-15T10:04:00 CRITICAL out of memory",
        "garbage line without level",
    ])
    df = parse_log_file(text)
    assert len(df) == 6
    assert df["level"].tolist() == ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL", "UNKNOWN"]
    assert df["timestamp"].notna().sum() == 5


def test_warn_and_err_aliases():
    df = parse_log_file("WARN low memory\nERR socket closed")
    assert df["level"].tolist() == ["WARNING", "ERROR"]


def test_columns_and_dtypes():
    df = parse_log_file("2024-01-15 10:30:00 INFO hello")
    assert list(df.columns) == ["timestamp", "level", "message", "raw_line"]
    assert set(df["level"].unique()) <= set(SEVERITY_LEVELS)
