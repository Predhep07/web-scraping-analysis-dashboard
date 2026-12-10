"""Shared paths, formatting helpers and export helpers (no Streamlit dependency)."""
from __future__ import annotations

import io
import re
from datetime import datetime
from pathlib import Path

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
UPLOADED_DIR = DATA_DIR / "uploaded"
SCRAPED_DIR = DATA_DIR / "scraped"
PROCESSED_DIR = DATA_DIR / "processed"
DB_DIR = BASE_DIR / "database"
REPORTS_DIR = BASE_DIR / "reports"
DB_PATH = DB_DIR / "products.db"

EXCEL_MAX_ROWS = 1_048_575


def ensure_dirs() -> None:
    for d in (UPLOADED_DIR, SCRAPED_DIR, PROCESSED_DIR, DB_DIR, REPORTS_DIR):
        d.mkdir(parents=True, exist_ok=True)


def safe_filename(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", str(name)).strip("._")
    return cleaned or "file"


def unique_path(directory: Path, filename: str) -> Path:
    """Return a path in `directory` that does not exist yet (never overwrites)."""
    directory.mkdir(parents=True, exist_ok=True)
    candidate = directory / safe_filename(filename)
    if not candidate.exists():
        return candidate
    stem, suffix = candidate.stem, candidate.suffix
    i = 1
    while True:
        candidate = directory / f"{stem}_{i}{suffix}"
        if not candidate.exists():
            return candidate
        i += 1


def timestamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


# ----------------------------------------------------------------- formatting
def _isnan(v) -> bool:
    try:
        return v is None or bool(pd.isna(v))
    except (TypeError, ValueError):
        return False


def fmt_int(v) -> str:
    return "-" if _isnan(v) else f"{int(round(float(v))):,}"


def fmt_num(v, decimals: int = 2) -> str:
    return "-" if _isnan(v) else f"{float(v):,.{decimals}f}"


def fmt_money(v, symbol: str = "") -> str:
    return "-" if _isnan(v) else f"{symbol}{float(v):,.2f}"


def fmt_pct(v, decimals: int = 1) -> str:
    return "-" if _isnan(v) else f"{float(v):.{decimals}f}%"


# -------------------------------------------------------------------- exports
def to_csv_bytes(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False).encode("utf-8")


def to_excel_bytes(sheets: dict[str, pd.DataFrame] | pd.DataFrame) -> bytes:
    """Write one or more DataFrames to an in-memory .xlsx file (openpyxl)."""
    if isinstance(sheets, pd.DataFrame):
        sheets = {"Data": sheets}
    for name, frame in sheets.items():
        if len(frame) > EXCEL_MAX_ROWS:
            raise ValueError(f"Sheet '{name}' has {len(frame):,} rows; Excel supports at most {EXCEL_MAX_ROWS:,}.")
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        for name, frame in sheets.items():
            frame.to_excel(writer, sheet_name=str(name)[:31], index=False)
            ws = writer.sheets[str(name)[:31]]
            ws.freeze_panes = "A2"
            if len(frame) <= 20_000:  # autofit only when cheap
                for idx, col in enumerate(frame.columns, start=1):
                    sample = [("" if _isnan(v) else str(v)) for v in frame[col].head(500)]
                    width = max([len(str(col))] + [len(x) for x in sample]) + 2
                    ws.column_dimensions[ws.cell(row=1, column=idx).column_letter].width = min(width, 60)
    return buf.getvalue()


def save_dataframe(df: pd.DataFrame, directory: Path, base_name: str, excel: bool = True) -> dict[str, Path]:
    """Save CSV (+ optional Excel) without overwriting existing files."""
    directory.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}
    csv_path = unique_path(directory, f"{base_name}.csv")
    df.to_csv(csv_path, index=False)
    paths["csv"] = csv_path
    if excel and len(df) <= EXCEL_MAX_ROWS:
        xlsx_path = unique_path(directory, f"{base_name}.xlsx")
        xlsx_path.write_bytes(to_excel_bytes(df))
        paths["xlsx"] = xlsx_path
    return paths
