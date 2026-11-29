# LogLens – Smart Log Analytics Dashboard

Upload application log files (`.log` / `.txt`), parse them into structured
entries, filter and search them, visualize severity distribution and error
frequency, and get rule-based debugging suggestions for recurring errors.
All parsed data is stored in a local SQLite database, so previously uploaded
files remain available across restarts.

## Features

- **Flexible parsing** — ISO 8601, `YYYY/MM/DD`, `DD-MM-YYYY`, syslog-style and
  epoch timestamps; DEBUG / INFO / WARNING / ERROR / CRITICAL levels (plus
  common aliases). Malformed lines are kept with `UNKNOWN` severity.
- **Filtering** — by severity level, date range, and free-text message search.
- **Analytics** — KPI cards (total / errors / warnings / critical), log-level
  distribution chart, log volume over time, and error frequency over time
  (Plotly, interactive).
- **Error Insights** — recurring errors are clustered by normalized message
  (numbers, IPs, UUIDs and hex masked) and paired with rule-based debugging
  suggestions.
- **Persistence** — uploads table + parsed entries in SQLite; raw uploaded
  files are also kept on disk under `data/uploads/`.
- **Graceful failures** — empty, binary or unparseable files produce a warning
  instead of crashing the app.

## Tech stack

Python · Streamlit · SQLite (`sqlite3`) · Pandas · Plotly · Docker

## Project structure

```
LogLens/
├── app.py              # Streamlit UI: upload, filters, metrics, charts, insights
├── parser.py           # Log parsing -> DataFrame (timestamp, level, message, raw_line)
├── database.py         # SQLite schema + CRUD + raw file storage
├── analytics.py        # Summary stats, Plotly figures, error-insight rules
├── test_parser.py      # Parser tests
├── test_database.py    # Database tests
├── test_analytics.py   # Analytics / insights tests
├── requirements.txt
├── Dockerfile
└── data/               # Created at runtime: logs.db + uploads/
```

## Quick start (local)

```bash
pip install -r requirements.txt
streamlit run app.py
```

Open http://localhost:8501 and upload a `.log` or `.txt` file.

## Run with Docker

```bash
docker build -t loglens .
docker run -p 8501:8501 -v loglens-data:/app/data loglens
```

The `-v` mount keeps `data/` (SQLite DB + raw uploads) across container restarts.

## Running tests

```bash
pip install pytest
python -m pytest -v
```

## 7-minute demo script

1. **Upload** a sample log file → show parse count and UNKNOWN count.
2. **KPIs + charts** — point out level distribution and error frequency spike.
3. **Filters** — select `ERROR`, narrow the date range, search a keyword.
4. **Error Insights** — show clustered pattern, count of 3, and the suggested fix.
5. **History** — reload the app / pick the file from "Stored log files" to prove
   SQLite persistence.
