"""SQLite persistence for scraped data (history is what enables trend analysis)."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime

import pandas as pd

from utils.helpers import DB_PATH, ensure_dirs


@contextmanager
def connect():
    ensure_dirs()
    conn = sqlite3.connect(DB_PATH)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with connect() as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS scrape_runs (
                run_id INTEGER PRIMARY KEY AUTOINCREMENT,
                source TEXT NOT NULL,
                started_at TEXT, finished_at TEXT,
                records INTEGER, pages INTEGER, errors INTEGER, status TEXT)"""
        )


def _table_exists(conn, name: str) -> bool:
    row = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()
    return row is not None


def save_scrape(source: str, df: pd.DataFrame, started_at: datetime, finished_at: datetime,
                pages: int, errors: int) -> int:
    """Store one scrape run and its rows. Returns run_id."""
    init_db()
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO scrape_runs(source, started_at, finished_at, records, pages, errors, status) VALUES (?,?,?,?,?,?,?)",
            (source, started_at.isoformat(timespec="seconds"), finished_at.isoformat(timespec="seconds"),
             int(len(df)), int(pages), int(errors), "ok" if errors == 0 else "partial"),
        )
        run_id = int(cur.lastrowid)
        if len(df):
            out = df.copy()
            out.insert(0, "run_id", run_id)
            out.to_sql("scraped_products", conn, if_exists="append", index=False)
    return run_id


def list_runs() -> pd.DataFrame:
    init_db()
    with connect() as conn:
        return pd.read_sql_query("SELECT * FROM scrape_runs ORDER BY run_id DESC", conn)


def load_latest_scrapes() -> pd.DataFrame:
    """Rows of the most recent non-empty run for every source."""
    init_db()
    with connect() as conn:
        if not _table_exists(conn, "scraped_products"):
            return pd.DataFrame()
        return pd.read_sql_query(
            """SELECT p.* FROM scraped_products p WHERE p.run_id IN (
                   SELECT MAX(run_id) FROM scrape_runs WHERE records > 0 GROUP BY source)""",
            conn,
        )


def load_history() -> pd.DataFrame:
    """All scraped rows from every run (used for trend analysis)."""
    init_db()
    with connect() as conn:
        if not _table_exists(conn, "scraped_products"):
            return pd.DataFrame()
        return pd.read_sql_query("SELECT * FROM scraped_products", conn)


def db_version() -> str:
    """Cheap cache-busting token."""
    try:
        st = DB_PATH.stat()
        return f"{st.st_mtime_ns}-{st.st_size}"
    except FileNotFoundError:
        return "none"


def clear_scrapes() -> None:
    with connect() as conn:
        conn.execute("DROP TABLE IF EXISTS scraped_products")
        conn.execute("DELETE FROM scrape_runs")
