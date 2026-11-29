"""LogLens – Smart Log Analytics Dashboard.

Streamlit UI. Flow:
    upload file -> parser.parse_log_file() -> database.save_file/save_entries
    -> database.load_entries() -> filters -> metrics + charts + table

Also supports browsing previously uploaded files from SQLite.
"""

from datetime import timedelta

import pandas as pd
import streamlit as st

import analytics
import database
from parser import parse_log_file

st.set_page_config(page_title="LogLens", page_icon="📄", layout="wide")

st.title("LogLens – Smart Log Analytics Dashboard")

database.init_db()

# ---------------------------------------------------------------- upload ----
st.subheader("Upload a log file")
uploaded_file = st.file_uploader(
    "Log file (.log / .txt)",
    type=["log", "txt"],
    accept_multiple_files=False,
    label_visibility="collapsed",
)

if uploaded_file is not None:
    # Process each distinct upload once (keyed by name + size).
    file_key = f"{uploaded_file.name}:{uploaded_file.size}"
    if st.session_state.get("processed_key") != file_key:
        raw_bytes = uploaded_file.getvalue()

        if not raw_bytes.strip():
            st.error(f"**{uploaded_file.name}** is empty — nothing to parse.")
        else:
            try:
                text = raw_bytes.decode("utf-8", errors="replace")
                parsed = parse_log_file(text)

                if parsed.empty:
                    st.warning(
                        f"**{uploaded_file.name}** produced no log entries "
                        "(file may be binary or unsupported)."
                    )
                else:
                    upload_id = database.save_file(uploaded_file.name)
                    database.save_entries(upload_id, parsed)
                    database.save_raw_file(upload_id, uploaded_file.name, raw_bytes)

                    unknown = int((parsed["level"] == "UNKNOWN").sum())
                    st.session_state["upload_id"] = upload_id
                    st.session_state["processed_key"] = file_key
                    st.success(
                        f"Saved **{uploaded_file.name}** — {len(parsed)} lines parsed "
                        f"({unknown} unrecognized), upload #{upload_id}."
                    )
            except Exception as exc:  # never let a bad file crash the app
                st.error(f"Could not process **{uploaded_file.name}**: {exc}")

# ------------------------------------------------------- previous uploads ----
uploads = database.list_uploads()
if not uploads:
    st.info("No log files stored yet. Upload one above to begin.")
    st.stop()


def _upload_label(uid):
    u = next(x for x in uploads if x["id"] == uid)
    return f"{u['file_name']}  —  {u['upload_time'][:19].replace('T', ' ')}  —  {u['entry_count']} entries"


upload_ids = [u["id"] for u in uploads]
current_id = st.session_state.get("upload_id")
default_idx = upload_ids.index(current_id) if current_id in upload_ids else 0

selected_id = st.selectbox(
    "Stored log files",
    upload_ids,
    index=default_idx,
    format_func=_upload_label,
)
st.session_state["upload_id"] = selected_id

df = database.load_entries(selected_id)
if df.empty:
    st.warning("This upload has no parsed entries.")
    st.stop()

# ---------------------------------------------------------------- filters ----
st.subheader("Filters")
col_lvl, col_date, col_search = st.columns([2, 3, 3])

all_levels = sorted(df["level"].unique())
selected_levels = col_lvl.multiselect(
    "Severity", all_levels, default=all_levels
)

filtered = df[df["level"].isin(selected_levels)] if selected_levels else df.iloc[0:0]

# Date range filter (only when timestamps exist)
ts = filtered["timestamp"].dropna()
if not ts.empty:
    min_d, max_d = ts.min().date(), ts.max().date()
    with col_date:
        picked = st.date_input(
            "Date range",
            value=(min_d, max_d),
            min_value=min_d,
            max_value=max_d,
        )
    if isinstance(picked, tuple) and len(picked) == 2:
        start = pd.Timestamp(picked[0])
        end = pd.Timestamp(picked[1]) + timedelta(days=1)
        filtered = filtered[
            filtered["timestamp"].isna()
            | filtered["timestamp"].between(start, end)
        ]

query = col_search.text_input("Search messages", placeholder="e.g. timeout, connection")
if query:
    filtered = filtered[
        filtered["message"].str.contains(query, case=False, na=False)
    ]

# ---------------------------------------------------------------- metrics ----
st.subheader("Overview")
stats = analytics.summary_stats(filtered)
m1, m2, m3, m4 = st.columns(4)
m1.metric("Total logs", stats["total"])
m2.metric("Errors", stats["errors"])
m3.metric("Warnings", stats["warnings"])
m4.metric("Critical", stats["critical"])

# ----------------------------------------------------------------- charts ----
st.subheader("Analytics")
c1, c2 = st.columns(2)
c1.plotly_chart(analytics.level_distribution_fig(filtered), use_container_width=True)
c2.plotly_chart(analytics.logs_over_time_fig(filtered), use_container_width=True)
st.plotly_chart(analytics.errors_over_time_fig(filtered), use_container_width=True)

# ---------------------------------------------------------- error insights ----
st.subheader("Error Insights")
insights = analytics.frequent_errors(filtered)
if insights.empty:
    st.info("No ERROR or CRITICAL entries in the current selection.")
else:
    st.dataframe(
        insights,
        use_container_width=True,
        hide_index=True,
        column_config={
            "pattern": st.column_config.TextColumn("Error pattern"),
            "count": st.column_config.NumberColumn("Count"),
            "levels": st.column_config.TextColumn("Levels"),
            "example": st.column_config.TextColumn("Example message"),
            "suggestion": st.column_config.TextColumn("Suggested action"),
        },
    )

# ------------------------------------------------------------------ table ----
st.subheader("Log entries")
st.caption(f"Showing {len(filtered)} of {len(df)} entries")
st.dataframe(
    filtered[["timestamp", "level", "message"]],
    use_container_width=True,
    hide_index=True,
)
