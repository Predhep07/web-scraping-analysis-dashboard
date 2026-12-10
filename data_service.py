"""Cached data access for the Streamlit app (load once, reuse across reruns/pages)."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

from database import db
from modules import data_analysis as da
from modules import data_cleaning as dc
from modules import dataset_loader as dl
from utils.helpers import UPLOADED_DIR, ensure_dirs


# ----------------------------------------------------------------- raw / clean
@st.cache_data(show_spinner=False, max_entries=8)
def load_raw(path: str, mtime: float) -> pd.DataFrame:
    """Original file contents (read-only). `mtime` only busts the cache."""
    return dl.load_dataset(path)


@st.cache_data(show_spinner=False, max_entries=8)
def load_clean_uploaded(path: str, mtime: float) -> tuple[pd.DataFrame, dict]:
    raw = load_raw(path, mtime)
    return dc.clean_dataframe(raw, source_name=Path(path).stem, origin="uploaded")


@st.cache_data(show_spinner=False, max_entries=4)
def load_scraped_latest(db_version: str) -> pd.DataFrame:
    return db.load_latest_scrapes()


@st.cache_data(show_spinner=False, max_entries=4)
def load_scrape_history(db_version: str) -> pd.DataFrame:
    return db.load_history()


# ------------------------------------------------------------------- registry
def uploaded_files() -> list[Path]:
    ensure_dirs()
    return dl.list_files(UPLOADED_DIR)


def scraped_sources() -> list[str]:
    df = load_scraped_latest(db.db_version())
    return sorted(df["source"].dropna().unique().tolist()) if len(df) else []


def available_sources() -> list[str]:
    """Labels like 'file: products-100000.csv' / 'web: Books to Scrape'."""
    return [f"file: {p.name}" for p in uploaded_files()] + [f"web: {s}" for s in scraped_sources()]


def dataset_summary() -> pd.DataFrame:
    rows = []
    for p in uploaded_files():
        try:
            clean, rep = load_clean_uploaded(str(p), p.stat().st_mtime)
            rows.append({"dataset": p.name, "type": "uploaded", "records (raw)": rep["rows_in"],
                         "records (clean)": rep["rows_out"], "columns": clean.shape[1], "status": "ok"})
        except dl.DatasetError as exc:
            rows.append({"dataset": p.name, "type": "uploaded", "records (raw)": 0, "records (clean)": 0,
                         "columns": 0, "status": f"error: {exc}"})
    sc = load_scraped_latest(db.db_version())
    if len(sc):
        for src, g in sc.groupby("source"):
            rows.append({"dataset": src, "type": "scraped", "records (raw)": len(g), "records (clean)": len(g),
                         "columns": g.shape[1], "status": "ok"})
    return pd.DataFrame(rows, columns=["dataset", "type", "records (raw)", "records (clean)", "columns", "status"])


# ------------------------------------------------------------------- combined
def _data_version(selection: tuple[str, ...]) -> str:
    parts = []
    for label in selection:
        if label.startswith("file: "):
            p = UPLOADED_DIR / label[6:]
            parts.append(f"{label}:{p.stat().st_mtime_ns if p.exists() else 0}")
        else:
            parts.append(label)
    parts.append(db.db_version())
    return "|".join(parts)


@st.cache_resource(show_spinner=False, max_entries=4)
def _build_combined(selection: tuple[str, ...], low_stock_threshold: int, version: str) -> tuple[pd.DataFrame, list[str]]:
    """Merged + derived frame. Cached as a shared read-only resource (never mutate it)."""
    frames, warnings = [], []
    for label in selection:
        if label.startswith("file: "):
            p = UPLOADED_DIR / label[6:]
            try:
                clean, _ = load_clean_uploaded(str(p), p.stat().st_mtime)
                frames.append(clean)
            except (dl.DatasetError, FileNotFoundError) as exc:
                warnings.append(f"{label}: {exc}")
        elif label.startswith("web: "):
            sc = load_scraped_latest(db.db_version())
            sub = sc[sc["source"] == label[5:]] if len(sc) else sc
            if len(sub):
                clean, _ = dc.clean_dataframe(sub.drop(columns=["run_id"], errors="ignore"), source_name=label[5:], origin="scraped")
                frames.append(clean)
    merged = dc.merge_datasets(frames)
    return da.add_derived(merged, low_stock_threshold), warnings


def get_combined(selection: tuple[str, ...], low_stock_threshold: int) -> tuple[pd.DataFrame, list[str]]:
    return _build_combined(tuple(selection), int(low_stock_threshold), _data_version(selection))
