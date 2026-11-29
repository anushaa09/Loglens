"""Flexible log file parser for LogLens.

Parses raw log text into a pandas DataFrame with columns:
    timestamp  - datetime (NaT if not found)
    level      - DEBUG | INFO | WARNING | ERROR | CRITICAL | UNKNOWN
    message    - the log message text
    raw_line   - the original line, unchanged

Supported formats (best-effort, per line):
    - ISO 8601:        2024-01-15T10:30:00  /  2024-01-15 10:30:00.123
    - Common:          2024/01/15 10:30:00, 15-01-2024 10:30:00
    - Syslog-style:    Jan 15 10:30:00
    - Epoch seconds:   1705314600
    - Severity keyword anywhere: INFO, WARNING/WARN, ERROR/ERR, CRITICAL/CRIT, DEBUG/TRACE
"""

import re
from datetime import datetime

import pandas as pd

SEVERITY_LEVELS = ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL", "UNKNOWN"]

# Ordered: most specific / longest keywords first so e.g. CRITICAL wins over ERROR.
SEVERITY_PATTERNS = [
    ("CRITICAL", re.compile(r"\b(critical|crit|fatal|panic|emerg)\b", re.IGNORECASE)),
    ("ERROR", re.compile(r"\b(error|err|exception|traceback)\b", re.IGNORECASE)),
    ("WARNING", re.compile(r"\b(warning|warn|warning:)\b", re.IGNORECASE)),
    ("INFO", re.compile(r"\b(info|notice)\b", re.IGNORECASE)),
    ("DEBUG", re.compile(r"\b(debug|trace|verbose)\b", re.IGNORECASE)),
]

# Timestamp regexes: (compiled pattern, strptime format or None for fromisoformat)
TIMESTAMP_PATTERNS = [
    # ISO-ish: 2024-01-15T10:30:00(.123)(+05:30)?  or  2024-01-15 10:30:00
    (re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[+-]\d{2}:?\d{2}|Z)?"), "iso"),
    # 2024/01/15 10:30:00
    (re.compile(r"\d{4}/\d{2}/\d{2}[ T]\d{2}:\d{2}:\d{2}"), "%Y/%m/%d %H:%M:%S"),
    # 15-01-2024 10:30:00  (day-first, common outside US)
    (re.compile(r"\d{2}-\d{2}-\d{4} \d{2}:\d{2}:\d{2}"), "%d-%m-%Y %H:%M:%S"),
    # Syslog: Jan 15 10:30:00  (no year -> use current year)
    (re.compile(r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+\d{1,2}\s+\d{2}:\d{2}:\d{2}\b"), "syslog"),
    # Epoch seconds (10 digits, reasonable range)
    (re.compile(r"(?<![\d.])(1[5-9]\d{8}|2\d{9})(?![\d.])"), "epoch"),
]


def _parse_timestamp(text, kind):
    """Try to parse the first regex match in text. Returns datetime or None."""
    if kind == "iso":
        m = TIMESTAMP_PATTERNS[0][0].search(text)
        if not m:
            return None
        raw = m.group(0)
        try:
            return datetime.fromisoformat(raw.replace("Z", "+00:00").replace(" ", "T", 1))
        except ValueError:
            return None
    if kind == "epoch":
        m = TIMESTAMP_PATTERNS[4][0].search(text)
        if not m:
            return None
        try:
            return datetime.fromtimestamp(int(m.group(0)))
        except (ValueError, OSError, OverflowError):
            return None
    if kind == "syslog":
        m = TIMESTAMP_PATTERNS[3][0].search(text)
        if not m:
            return None
        try:
            dt = datetime.strptime(m.group(0), "%b %d %H:%M:%S")
            return dt.replace(year=datetime.now().year)
        except ValueError:
            return None
    # strptime-based formats (indexes 1 and 2)
    for pat, f in TIMESTAMP_PATTERNS[1:3]:
        m = pat.search(text)
        if m:
            try:
                return datetime.strptime(m.group(0), f)
            except ValueError:
                return None
    return None


def _detect_level(text):
    """Return the highest-priority severity keyword found, else UNKNOWN."""
    for level, pattern in SEVERITY_PATTERNS:
        if pattern.search(text):
            return level
    return "UNKNOWN"


def _extract_message(line, level):
    """Message = line with the timestamp portion removed and level keyword stripped.

    Keeps it simple: drop the matched timestamp span, strip brackets/colons around
    the level token, collapse whitespace. Falls back to the whole line.
    """
    message = line
    for pat, _ in TIMESTAMP_PATTERNS:
        m = pat.search(message)
        if m:
            message = message[: m.start()] + message[m.end():]
            break
    # Remove a leading severity token like [ERROR], ERROR:, or - INFO -
    message = re.sub(
        r"^\s*[\[\(\-–—:]*\s*(critical|crit|fatal|panic|emerg|error|err|exception|"
        r"warning|warn|info|notice|debug|trace|verbose)\b[\]\)\-–—:]*\s*",
        "",
        message,
        flags=re.IGNORECASE,
    )
    return re.sub(r"\s+", " ", message).strip()


def parse_log_file(text):
    """Parse raw log text into a DataFrame.

    Args:
        text: str contents of a log file (may be empty or contain bad lines).

    Returns:
        pd.DataFrame with columns [timestamp, level, message, raw_line].
    """
    if not text or not text.strip():
        return pd.DataFrame(columns=["timestamp", "level", "message", "raw_line"])

    rows = []
    for raw_line in text.splitlines():
        raw_line = raw_line.rstrip("\r\n")
        timestamp = None
        for pat, kind in TIMESTAMP_PATTERNS:
            if pat.search(raw_line):
                timestamp = _parse_timestamp(raw_line, kind)
                if timestamp is not None:
                    break
        level = _detect_level(raw_line)
        message = _extract_message(raw_line, level)
        rows.append({
            "timestamp": timestamp,
            "level": level,
            "message": message if message else raw_line.strip(),
            "raw_line": raw_line,
        })

    df = pd.DataFrame(rows, columns=["timestamp", "level", "message", "raw_line"])
    df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce")
    return df
