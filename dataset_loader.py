"""Loading and profiling of CSV / Excel datasets. Original files are never modified."""
from __future__ import annotations

import io
from pathlib import Path

import pandas as pd

SUPPORTED_EXTENSIONS = {".csv", ".xlsx", ".xlsm", ".xls"}


class DatasetError(Exception):
    """Raised for unreadable, empty or unsupported files."""


def list_files(directory: Path) -> list[Path]:
    if not directory.exists():
        return []
    return sorted(p for p in directory.iterdir() if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS)


ID_LIKE = {"sku", "product_id", "id", "item_id", "item_code", "product_code", "upc", "barcode", "ean"}


def _id_dtypes(columns) -> dict:
    """Identifier-like columns are read as text so '00123' keeps its leading zeros."""
    return {c: str for c in columns if str(c).strip().lower().replace(" ", "_") in ID_LIKE}


def load_dataset(source, filename: str | None = None) -> pd.DataFrame:
    """Load a CSV or Excel file from a path or a file-like object (read-only).

    Excel workbooks: the first sheet is loaded. Raises DatasetError with a readable message.
    """
    name = filename or (Path(source).name if isinstance(source, (str, Path)) else getattr(source, "name", ""))
    ext = Path(name).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise DatasetError(f"Unsupported file type '{ext or 'unknown'}'. Please upload .csv, .xlsx or .xls files.")
    try:
        if ext == ".csv":
            df = _read_csv(source)
        else:
            engine = "xlrd" if ext == ".xls" else "openpyxl"
            if hasattr(source, "seek"):
                source.seek(0)
            header = pd.read_excel(source, sheet_name=0, engine=engine, nrows=0)
            if hasattr(source, "seek"):
                source.seek(0)
            df = pd.read_excel(source, sheet_name=0, engine=engine, dtype=_id_dtypes(header.columns))
    except DatasetError:
        raise
    except ImportError as exc:
        raise DatasetError(f"Missing library to read {ext} files: {exc}") from exc
    except pd.errors.EmptyDataError as exc:
        raise DatasetError("The file is empty.") from exc
    except Exception as exc:  # corrupt zip, bad encoding, parser error ...
        raise DatasetError(f"Could not read '{name}': {type(exc).__name__}: {exc}") from exc
    if df.shape[1] == 0 or df.shape[0] == 0:
        raise DatasetError(f"'{name}' contains no data rows." if df.shape[1] else f"'{name}' has no columns.")
    return df


def _read_csv(source) -> pd.DataFrame:
    def _read(encoding, sniff=False, **kw):
        if hasattr(source, "seek"):
            source.seek(0)
        opts = dict(sep=None, engine="python") if sniff else dict(low_memory=False)
        return pd.read_csv(source, encoding=encoding, **opts, **kw)

    df, used_enc = None, None
    for enc in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            header = _read(enc, nrows=0)
            df = _read(enc, dtype=_id_dtypes(header.columns))
            used_enc = enc
            break
        except UnicodeDecodeError:
            continue
    if df is None:
        raise DatasetError("Could not decode the CSV file (tried UTF-8 and Latin-1).")
    if df.shape[1] == 1:  # maybe ';' or tab separated -> let pandas sniff the delimiter
        try:
            header = _read(used_enc, sniff=True, nrows=0)
            alt = _read(used_enc, sniff=True, dtype=_id_dtypes(header.columns))
            if alt.shape[1] > 1:
                df = alt
        except Exception:
            pass
    return df


def excel_sheet_names(source) -> list[str]:
    try:
        if hasattr(source, "seek"):
            source.seek(0)
        return pd.ExcelFile(source).sheet_names
    except Exception:
        return []


# ------------------------------------------------------------------ profiling
def column_info(df: pd.DataFrame) -> pd.DataFrame:
    n = len(df)
    rows = []
    for col in df.columns:
        s = df[col]
        missing = int(s.isna().sum())
        non_null = s.dropna()
        rows.append({
            "column": col,
            "dtype": str(s.dtype),
            "non_null": n - missing,
            "missing": missing,
            "missing_%": round(missing / n * 100, 2) if n else 0.0,
            "unique": int(s.nunique(dropna=True)),
            "example": "" if non_null.empty else str(non_null.iloc[0])[:40],
        })
    return pd.DataFrame(rows)


def duplicate_report(df: pd.DataFrame) -> dict:
    """Full-row duplicates plus duplicates of the identifier column (sku/id) if present."""
    out = {"full_row_duplicates": int(df.duplicated().sum()), "id_column": None, "id_duplicates": 0}
    for cand in ("sku", "product_id", "id", "item_id"):
        match = next((c for c in df.columns if str(c).strip().lower() == cand), None)
        if match is not None:
            out["id_column"] = match
            out["id_duplicates"] = int(df.duplicated(subset=[match]).sum())
            break
    return out


def inconsistency_report(df: pd.DataFrame, max_rows: int = 200_000) -> pd.DataFrame:
    """Detect text columns with whitespace problems, case variants or mixed missing tokens."""
    sample = df if len(df) <= max_rows else df.sample(max_rows, random_state=0)
    rows = []
    for col in sample.columns:
        s = sample[col]
        if pd.api.types.is_numeric_dtype(s) or pd.api.types.is_bool_dtype(s):
            continue
        txt = s.dropna().astype(str)
        if txt.empty:
            continue
        ws = int((txt != txt.str.strip()).sum())
        blanks = int((txt.str.strip() == "").sum())
        tokens = int(txt.str.strip().str.lower().isin({"nan", "none", "null", "n/a", "na", "-", "?"}).sum())
        norm = txt.str.strip().str.lower().str.replace(r"\s+", " ", regex=True)
        variants = 0
        if txt.nunique() <= 5000:
            grp = pd.DataFrame({"raw": txt.str.strip(), "norm": norm}).drop_duplicates().groupby("norm")["raw"].nunique()
            variants = int((grp > 1).sum())
        if ws or blanks or tokens or variants:
            rows.append({"column": col, "leading/trailing whitespace": ws, "blank strings": blanks,
                         "missing-like tokens": tokens, "case/spacing variants": variants})
    return pd.DataFrame(rows, columns=["column", "leading/trailing whitespace", "blank strings",
                                       "missing-like tokens", "case/spacing variants"])


def find_common_columns(frames: dict[str, pd.DataFrame]) -> dict:
    """Columns shared by all datasets and by each pair."""
    names = list(frames)
    sets = {n: {str(c).strip().lower() for c in frames[n].columns} for n in names}
    common_all = sorted(set.intersection(*sets.values())) if sets else []
    pairs = {}
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            pairs[f"{a}  &  {b}"] = sorted(sets[a] & sets[b])
    return {"all": common_all, "pairs": pairs}


def memory_mb(df: pd.DataFrame) -> float:
    return float(df.memory_usage(deep=True).sum() / 1e6)
