"""Analytics layer for LogLens.

Pure functions that turn a parsed log DataFrame (columns: timestamp, level,
message) into summary stats and Plotly figures. No Streamlit or DB imports,
so everything here is unit-testable.
"""

import re

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

LEVEL_COLORS = {
    "DEBUG": "#636EFA",
    "INFO": "#00CC96",
    "WARNING": "#EF553B",
    "ERROR": "#AB63FA",
    "CRITICAL": "#FFA15A",
    "UNKNOWN": "#B0B0B0",
}


def summary_stats(df):
    """Return KPI numbers: total, per-level counts."""
    counts = df["level"].value_counts() if not df.empty else pd.Series(dtype=int)
    return {
        "total": int(len(df)),
        "errors": int(counts.get("ERROR", 0)),
        "warnings": int(counts.get("WARNING", 0)),
        "critical": int(counts.get("CRITICAL", 0)),
        "level_counts": counts.to_dict(),
    }


def level_distribution_fig(df):
    """Bar chart of log counts per severity level."""
    if df.empty:
        return go.Figure()
    counts = df["level"].value_counts().reindex(
        ["CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG", "UNKNOWN"], fill_value=0
    )
    fig = go.Figure(go.Bar(
        x=counts.index.tolist(),
        y=counts.values.tolist(),
        marker_color=[LEVEL_COLORS[l] for l in counts.index],
    ))
    fig.update_layout(
        title="Log Level Distribution",
        xaxis_title="Level",
        yaxis_title="Count",
        showlegend=False,
    )
    return fig


def _resample_freq(df):
    """Pick a sensible time bucket based on the data's time span."""
    ts = df["timestamp"].dropna()
    if ts.empty:
        return None
    span_seconds = (ts.max() - ts.min()).total_seconds()
    if span_seconds <= 2 * 3600:
        return "1min"
    if span_seconds <= 2 * 86400:
        return "5min"
    if span_seconds <= 14 * 86400:
        return "1h"
    return "1D"


def logs_over_time_fig(df):
    """Line chart of total log volume over time (auto-bucketed)."""
    freq = _resample_freq(df)
    if freq is None:
        return go.Figure()
    ts = df.dropna(subset=["timestamp"]).set_index("timestamp")
    counts = ts.resample(freq).size()
    fig = px.line(
        x=counts.index, y=counts.values,
        labels={"x": "Time", "y": "Logs"},
        title="Log Volume Over Time",
    )
    fig.update_traces(line_shape="hv")
    return fig


def errors_over_time_fig(df):
    """Line chart of ERROR + CRITICAL frequency over time."""
    freq = _resample_freq(df)
    if freq is None:
        return go.Figure()
    bad = df[df["level"].isin(["ERROR", "CRITICAL"])].dropna(subset=["timestamp"])
    counts = bad.set_index("timestamp")["level"].resample(freq).size()
    fig = px.line(
        x=counts.index, y=counts.values,
        labels={"x": "Time", "y": "Errors"},
        title="Error Frequency Over Time",
    )
    fig.update_traces(line_shape="hv", line_color="#EF553B")
    return fig


# ------------------------------------------------------- error insights ----

# Patterns replaced during normalization so "error at line 42" and
# "error at line 99" group into the same recurring-error pattern.
_NORMALIZE_RULES = [
    (re.compile(r"0x[0-9a-fA-F]+"), "<HEX>"),
    (re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"), "<UUID>"),
    (re.compile(r"\b\d+\.\d+\.\d+\.\d+\b"), "<IP>"),
    (re.compile(r"\d+"), "<N>"),
]

# Rule-based debugging suggestions, checked in order (first match wins).
SUGGESTION_RULES = [
    (re.compile(r"timed?\s*out|timeout|connection refused|connection reset|"
                r"unreachable|no route|network is unreachable", re.I),
     "Likely a network or service-availability issue. Check that the target "
     "service is running, hostnames/IPs are correct, and firewalls allow the connection."),
    (re.compile(r"unauthorized|forbidden|invalid.*(token|key|credential|password)|"
                r"\b40[13]\b|access denied", re.I),
     "Authentication or authorization failure. Verify credentials, API keys, "
     "tokens and user permissions; check for expired secrets."),
    (re.compile(r"out of memory|memoryerror|cannot allocate|heap", re.I),
     "Memory exhaustion. Look for memory leaks, unbounded caches or large "
     "payloads; consider raising memory limits or adding pagination."),
    (re.compile(r"no space left|disk full|enospc", re.I),
     "Disk space issue. Check disk usage, log rotation settings and cleanup "
     "of old files or temporary data."),
    (re.compile(r"file not found|no such file|filenotfounderror|enoent", re.I),
     "Missing file or wrong path. Verify file paths, working directory, and "
     "that required files are deployed with the application."),
    (re.compile(r"keyerror|indexerror|attributeerror|typeerror|nonetype|nullpointer|null reference", re.I),
     "Likely a code bug (missing key, wrong type, null reference). Inspect the "
     "stack trace and the data shape around the failing call."),
    (re.compile(r"syntaxerror|indentationerror|importerror|modulenotfounderror", re.I),
     "Dependency or syntax problem. Check that required packages are "
     "installed and the code was deployed without syntax errors."),
    (re.compile(r"division by zero|zerodivision", re.I),
     "Division by zero. Add a guard for zero/empty values before dividing."),
]

DEFAULT_SUGGESTION = (
    "Review the full stack trace and surrounding log lines for context. "
    "Check recent deployments or config changes that coincide with first occurrence."
)


def normalize_message(message):
    """Lowercase and mask volatile parts (numbers, hex, UUIDs, IPs) so similar
    error messages group into one recurring pattern."""
    text = str(message).lower()
    for pattern, repl in _NORMALIZE_RULES:
        text = pattern.sub(repl, text)
    return re.sub(r"\s+", " ", text).strip()


def suggest_for(pattern):
    """Return a rule-based debugging suggestion for a normalized pattern."""
    for regex, suggestion in SUGGESTION_RULES:
        if regex.search(pattern):
            return suggestion
    return DEFAULT_SUGGESTION


def frequent_errors(df, top_n=5):
    """Group ERROR/CRITICAL entries by normalized message.

    Returns a DataFrame (possibly empty) with columns:
        pattern, count, levels, example, suggestion
    sorted by count descending, limited to top_n.
    """
    cols = ["pattern", "count", "levels", "example", "suggestion"]
    if df.empty:
        return pd.DataFrame(columns=cols)

    errs = df[df["level"].isin(["ERROR", "CRITICAL"])].copy()
    if errs.empty:
        return pd.DataFrame(columns=cols)

    errs["pattern"] = errs["message"].map(normalize_message)
    grouped = (
        errs.groupby("pattern")
        .agg(
            count=("message", "size"),
            levels=("level", lambda s: "/".join(sorted(set(s)))),
            example=("message", "first"),
        )
        .sort_values("count", ascending=False)
        .head(top_n)
        .reset_index()
    )
    grouped["suggestion"] = grouped["pattern"].map(suggest_for)
    return grouped[cols]
