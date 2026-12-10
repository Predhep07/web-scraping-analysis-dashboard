"""Cleaning, validation, standardisation and merging of product datasets.

Rules:
* the input DataFrame is never modified (a copy is cleaned);
* no values are invented: invalid numbers become missing (NaN), never guessed;
* every change is counted in the returned report.
"""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

CORE_COLUMNS = ["sku", "product_name", "category", "cost", "price", "stock", "rating", "discontinued",
                "availability", "currency", "reviews", "description", "url", "source", "origin", "scraped_date"]
NUMERIC_COLUMNS = ["cost", "price", "stock", "rating", "reviews"]
TEXT_COLUMNS = ["sku", "product_name", "category", "availability", "currency", "description", "url", "source"]
MISSING_TOKENS = {"", "nan", "none", "null", "n/a", "na", "-", "?", "#n/a"}
TRUE_TOKENS = {"true", "t", "yes", "y", "1", "1.0"}
FALSE_TOKENS = {"false", "f", "no", "n", "0", "0.0"}

ALIASES = {
    "sku": ["product_id", "id", "item_id", "item_code", "product_code", "upc"],
    "product_name": ["name", "title", "product", "item_name", "product_title"],
    "category": ["product_category", "department", "categories"],
    "cost": ["unit_cost", "cost_price", "purchase_price"],
    "price": ["selling_price", "unit_price", "sale_price", "retail_price", "mrp"],
    "stock": ["quantity", "qty", "inventory", "stock_quantity", "units_in_stock"],
    "rating": ["ratings", "stars", "review_score", "avg_rating", "average_rating"],
    "discontinued": ["is_discontinued", "discontinued_flag"],
    "source": ["website", "site"],
    "scraped_date": ["scrape_date", "date_scraped"],
    "url": ["link", "product_url"],
    "reviews": ["review_count", "num_reviews"],
}
MISSING_STRATEGIES = {
    "keep": "Keep rows with missing values (recommended; analyses skip missing values)",
    "drop_missing_price": "Drop rows without a valid price",
    "drop_missing_core": "Drop rows missing sku, product name or price",
}


def _snake(name) -> str:
    s = re.sub(r"[^0-9a-zA-Z]+", "_", str(name).strip().lower()).strip("_")
    return s or "column"


def standardize_columns(df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, str]]:
    """snake_case + alias mapping (e.g. 'Product Name' / 'title' -> product_name)."""
    new_names, seen = [], {}
    for col in df.columns:
        base = _snake(col)
        seen[base] = seen.get(base, 0) + 1
        new_names.append(base if seen[base] == 1 else f"{base}_{seen[base]}")
    mapping = {str(o): n for o, n in zip(df.columns, new_names)}
    out = df.copy()
    out.columns = new_names
    for std, aliases in ALIASES.items():
        if std in out.columns:
            continue
        for alias in aliases:
            if alias in out.columns:
                out = out.rename(columns={alias: std})
                mapping = {k: (std if v == alias else v) for k, v in mapping.items()}
                break
    return out, mapping


def _clean_text(s: pd.Series) -> pd.Series:
    t = s.astype("string").str.strip().str.replace(r"\s+", " ", regex=True)
    return t.mask(t.str.lower().isin(MISSING_TOKENS))


def _to_numeric(s: pd.Series) -> pd.Series:
    if pd.api.types.is_bool_dtype(s):
        return s.astype("float64")
    if pd.api.types.is_numeric_dtype(s):
        return pd.to_numeric(s, errors="coerce").astype("float64")
    stripped = s.astype("string").str.replace(r"[^0-9.\-]", "", regex=True)
    return pd.to_numeric(stripped, errors="coerce").astype("float64")


def _to_bool(s: pd.Series) -> tuple[pd.Series, int]:
    if pd.api.types.is_bool_dtype(s):
        return s.astype("boolean"), 0
    low = s.astype("string").str.strip().str.lower()
    out = pd.Series(pd.NA, index=s.index, dtype="boolean")
    out[low.isin(TRUE_TOKENS).fillna(False).to_numpy(dtype=bool)] = True
    out[low.isin(FALSE_TOKENS).fillna(False).to_numpy(dtype=bool)] = False
    unparsed = int((out.isna() & s.notna() & ~low.isin(MISSING_TOKENS).fillna(False)).sum())
    return out, unparsed


def optimize_memory(df: pd.DataFrame, max_unique_ratio: float = 0.5) -> pd.DataFrame:
    """Turn repetitive text columns into 'category' dtype (big memory saving at 100K+ rows)."""
    out = df
    for col in out.columns:
        s = out[col]
        if col in ("sku", "description", "url"):
            continue
        if (pd.api.types.is_object_dtype(s) or pd.api.types.is_string_dtype(s)) and not isinstance(s.dtype, pd.CategoricalDtype):
            n = len(s)
            if n and s.nunique(dropna=True) / n <= max_unique_ratio:
                out[col] = s.astype("category")
    return out


def clean_dataframe(df: pd.DataFrame, source_name: str, origin: str = "uploaded",
                    drop_duplicates: bool = True, missing_strategy: str = "keep") -> tuple[pd.DataFrame, dict]:
    """Clean one dataset. Returns (clean_df, report)."""
    if missing_strategy not in MISSING_STRATEGIES:
        raise ValueError(f"Unknown missing_strategy '{missing_strategy}'")
    out, mapping = standardize_columns(df)
    rep: dict = {"source": source_name, "rows_in": int(len(out)), "column_mapping": mapping,
                 "text_trimmed": 0, "categories_normalized": 0, "missing_category_filled": 0,
                 "invalid_price": 0, "invalid_cost": 0, "invalid_rating": 0, "invalid_stock": 0,
                 "stock_rounded": 0, "non_numeric_coerced": 0, "unparseable_discontinued": 0,
                 "duplicates_found": 0, "duplicates_removed": 0, "rows_dropped_missing": 0, "notes": []}

    # --- text columns
    for col in [c for c in TEXT_COLUMNS if c in out.columns]:
        before = out[col]
        cleaned = _clean_text(before)
        changed = (before.astype("string").fillna("") != cleaned.fillna("")).sum()
        rep["text_trimmed"] += int(changed)
        out[col] = cleaned

    # --- category normalisation
    if "category" in out.columns:
        norm = out["category"].str.title()
        rep["categories_normalized"] = int((out["category"].fillna("") != norm.fillna("")).sum())
        missing = norm.isna()
        rep["missing_category_filled"] = int(missing.sum())
        out["category"] = norm.fillna("Uncategorized")
        if rep["missing_category_filled"]:
            rep["notes"].append("Missing categories were labelled 'Uncategorized' (a label, not an assumption about the product).")

    # --- numeric conversion + validation
    for col in [c for c in NUMERIC_COLUMNS if c in out.columns]:
        raw = out[col]
        num = _to_numeric(raw)
        if not pd.api.types.is_numeric_dtype(raw):
            rep["non_numeric_coerced"] += int((raw.notna() & num.isna()).sum())
        out[col] = num
    if "price" in out.columns:
        bad = (out["price"] <= 0).fillna(False)
        rep["invalid_price"] = int(bad.sum())
        out.loc[bad, "price"] = np.nan
    if "cost" in out.columns:
        bad = (out["cost"] < 0).fillna(False)
        rep["invalid_cost"] = int(bad.sum())
        out.loc[bad, "cost"] = np.nan
    if "rating" in out.columns:
        bad = ((out["rating"] < 0) | (out["rating"] > 5)).fillna(False)
        rep["invalid_rating"] = int(bad.sum())
        out.loc[bad, "rating"] = np.nan
        if rep["invalid_rating"]:
            rep["notes"].append("Ratings outside 0-5 were set to missing (no rescaling is guessed).")
    if "stock" in out.columns:
        bad = (out["stock"] < 0).fillna(False)
        rep["invalid_stock"] = int(bad.sum())
        out.loc[bad, "stock"] = np.nan
        frac = out["stock"].notna() & ((out["stock"] % 1) != 0)
        rep["stock_rounded"] = int(frac.sum())
        out["stock"] = out["stock"].round().astype("Int64")
    if "reviews" in out.columns:
        out["reviews"] = out["reviews"].round().astype("Int64")

    # --- discontinued flag
    if "discontinued" in out.columns:
        out["discontinued"], rep["unparseable_discontinued"] = _to_bool(out["discontinued"])

    # --- duplicates
    key = ["sku"] if "sku" in out.columns else None
    dup_mask = out.duplicated(subset=key, keep="first")
    if key:
        dup_mask &= out["sku"].notna()
    rep["duplicates_found"] = int(dup_mask.sum())
    if drop_duplicates and rep["duplicates_found"]:
        out = out.loc[~dup_mask]
        rep["duplicates_removed"] = rep["duplicates_found"]
    rep["duplicate_key"] = "sku" if key else "all columns"

    # --- missing-value strategy
    if missing_strategy != "keep":
        required = ["price"] if missing_strategy == "drop_missing_price" else [c for c in ("sku", "product_name", "price") if c in out.columns]
        required = [c for c in required if c in out.columns]
        if required:
            keep = out[required].notna().all(axis=1)
            rep["rows_dropped_missing"] = int((~keep).sum())
            out = out.loc[keep]

    # --- provenance
    if "source" not in out.columns:
        out["source"] = source_name
    else:
        out["source"] = out["source"].fillna(source_name)
    out["origin"] = origin
    out = out.reset_index(drop=True)
    out = optimize_memory(out)
    rep["rows_out"] = int(len(out))
    rep["missing_after"] = {c: int(out[c].isna().sum()) for c in out.columns if out[c].isna().any()}
    return out, rep


def ensure_schema(df: pd.DataFrame) -> pd.DataFrame:
    """Add absent core columns as missing so datasets with different structures can be merged."""
    out = df.copy()
    for col in CORE_COLUMNS:
        if col not in out.columns:
            out[col] = pd.NA
    return out


def merge_datasets(frames: list[pd.DataFrame]) -> pd.DataFrame:
    """Concatenate cleaned datasets into one unified frame (union of columns)."""
    frames = [f for f in frames if f is not None and len(f)]
    if not frames:
        return pd.DataFrame(columns=CORE_COLUMNS)
    prepared = []
    for f in frames:
        g = ensure_schema(f)
        for col in g.columns:  # avoid categorical-union surprises
            if isinstance(g[col].dtype, pd.CategoricalDtype):
                g[col] = g[col].astype("object")
        prepared.append(g)
    merged = pd.concat(prepared, ignore_index=True, sort=False)
    for col in ("cost", "price", "rating"):
        merged[col] = pd.to_numeric(merged[col], errors="coerce").astype("float64")
    merged["stock"] = pd.to_numeric(merged["stock"], errors="coerce").round().astype("Int64")
    merged["reviews"] = pd.to_numeric(merged["reviews"], errors="coerce").round().astype("Int64")
    merged["discontinued"] = merged["discontinued"].astype("boolean")
    merged["currency"] = merged["currency"].astype("object").where(merged["currency"].notna(), "Unspecified")
    return optimize_memory(merged)
