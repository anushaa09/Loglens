"""Tests for analytics.py — run with: python -m pytest test_analytics.py -v"""

import pandas as pd
import pytest

import analytics


def _df():
    return pd.DataFrame({
        "timestamp": pd.to_datetime([
            "2024-01-15 10:00:00", "2024-01-15 10:01:00", "2024-01-15 10:02:00",
            "2024-01-15 10:03:00", "2024-01-15 10:04:00", None,
        ]),
        "level": ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL", "ERROR"],
        "message": ["a", "b", "c", "d", "e", "f"],
    })


def test_summary_stats():
    s = analytics.summary_stats(_df())
    assert s["total"] == 6
    assert s["errors"] == 2
    assert s["warnings"] == 1
    assert s["critical"] == 1
    assert s["level_counts"]["INFO"] == 1


def test_summary_stats_empty():
    s = analytics.summary_stats(pd.DataFrame(columns=["level"]))
    assert s["total"] == 0 and s["errors"] == 0


def test_level_distribution_fig():
    fig = analytics.level_distribution_fig(_df())
    assert len(fig.data) == 1
    # All six canonical levels appear on the x-axis
    assert len(fig.data[0].x) == 6


def test_level_distribution_empty():
    fig = analytics.level_distribution_fig(pd.DataFrame(columns=["level"]))
    assert len(fig.data) == 0


def test_logs_over_time_fig():
    fig = analytics.logs_over_time_fig(_df())
    assert len(fig.data) == 1
    # 5 timestamped rows over ~4 min span -> 1min buckets, non-empty series
    assert len(fig.data[0].y) >= 1


def test_logs_over_time_no_timestamps():
    df = _df()
    df["timestamp"] = pd.NaT
    fig = analytics.logs_over_time_fig(df)
    assert len(fig.data) == 0


def test_errors_over_time_fig():
    fig = analytics.errors_over_time_fig(_df())
    assert len(fig.data) == 1
    # Only ERROR/CRITICAL rows count: timestamps at 10:03 (ERROR) and 10:04 (CRITICAL)
    assert sum(fig.data[0].y) == 2


# ------------------------------------------------------- error insights ----

def test_normalize_message_groups_similar_errors():
    a = analytics.normalize_message("Connection timeout after 30 seconds to 10.0.0.1")
    b = analytics.normalize_message("Connection timeout after 99 seconds to 192.168.1.5")
    assert a == b
    assert "<N>" in a and "<IP>" in a


def test_normalize_message_handles_uuid_and_hex():
    out = analytics.normalize_message("failed for req 550e8400-e29b-41d4-a716-446655440000 at 0xdeadbeef")
    assert "<UUID>" in out and "<HEX>" in out
    assert "550e8400" not in out


def test_suggest_for_known_patterns():
    assert "network" in analytics.suggest_for("connection timeout to <IP>").lower()
    assert "credential" in analytics.suggest_for("401 unauthorized: invalid token").lower()
    assert "memory" in analytics.suggest_for("out of memory allocating buffer").lower()
    assert "disk" in analytics.suggest_for("no space left on device").lower()


def test_suggest_for_unknown_pattern_uses_default():
    s = analytics.suggest_for("something completely unexpected happened")
    assert s == analytics.DEFAULT_SUGGESTION


def _error_df():
    return pd.DataFrame({
        "timestamp": pd.to_datetime(["2024-01-15 10:00"] * 6),
        "level": ["ERROR"] * 4 + ["CRITICAL"] * 2,
        "message": [
            "Connection timeout to 10.0.0.1",
            "Connection timeout to 10.0.0.2",
            "Connection timeout to 10.0.0.3",
            "database disk full",
            "database disk full",
            "a unique weird failure xyz",
        ],
    })


def test_frequent_errors_groups_and_ranks():
    out = analytics.frequent_errors(_error_df())
    assert list(out.columns) == ["pattern", "count", "levels", "example", "suggestion"]
    # timeout pattern: 3 occurrences -> ranked first
    assert out.iloc[0]["count"] == 3
    assert "timeout" in out.iloc[0]["pattern"]
    assert "network" in out.iloc[0]["suggestion"].lower()
    # disk pattern second with 2
    assert out.iloc[1]["count"] == 2


def test_frequent_errors_empty_and_no_errors():
    assert analytics.frequent_errors(pd.DataFrame(columns=["level", "message"])).empty
    df = pd.DataFrame({"level": ["INFO", "DEBUG"], "message": ["a", "b"]})
    assert analytics.frequent_errors(df).empty


def test_frequent_errors_respects_top_n():
    out = analytics.frequent_errors(_error_df(), top_n=1)
    assert len(out) == 1
