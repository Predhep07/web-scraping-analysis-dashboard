"""EDA and advanced analytics with Pandas/NumPy.

Every function works on whatever columns exist; analyses whose columns are missing
(or entirely empty) return None / empty frames instead of inventing values.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

STATUS_ORDER = ["In stock", "Low stock", "Out of stock", "Discontinued", "Unknown"]
PRICE_SEGMENTS = ["Budget (bottom 25%)", "Mid-range", "High (top 25%)", "Premium (top 10%)"]
RATING_BANDS = ["Poor (<3.0)", "Average (3.0-3.9)", "Good (4.0-4.4)", "Excellent (4.5+)"]


# ------------------------------------------------------------------ utilities
def has_cols(df: pd.DataFrame, *cols: str) -> bool:
    """True if every column exists and holds at least one non-missing value."""
    return df is not None and len(df) > 0 and all(c in df.columns and df[c].notna().any() for c in cols)


def _num(df: pd.DataFrame, col: str) -> pd.Series:
    return pd.to_numeric(df[col], errors="coerce").astype("float64")


def _is_true(s: pd.Series) -> pd.Series:
    return s.astype("boolean").fillna(False).astype(bool)


def _obs(df: pd.DataFrame, by):
    return df.groupby(by, observed=True)


# ------------------------------------------------------------ derived columns
def add_derived(df: pd.DataFrame, low_stock_threshold: int = 50) -> pd.DataFrame:
    """Add profit, margin, price segment, rating band and availability status.

    Availability status rules:
    * uploaded inventory rows: numeric `stock` decides (0 = Out of stock, <= threshold = Low stock);
    * scraped rows: the website's availability text decides (numeric counts of a public shop are not
      comparable with an internal low-stock threshold);
    * rows flagged discontinued are always 'Discontinued'; unknown otherwise.
    """
    out = df.copy()
    n = len(out)
    if n == 0:
        for c in ("profit", "margin_pct", "price_segment", "rating_band", "availability_status", "stock_value_cost"):
            out[c] = pd.Series(dtype="object")
        return out

    if has_cols(out, "price", "cost"):
        price, cost = _num(out, "price"), _num(out, "cost")
        out["profit"] = price - cost
        out["margin_pct"] = (out["profit"] / price.where(price > 0)) * 100
    else:
        out["profit"] = np.nan
        out["margin_pct"] = np.nan
    if has_cols(out, "stock", "cost"):
        out["stock_value_cost"] = _num(out, "stock") * _num(out, "cost")
    else:
        out["stock_value_cost"] = np.nan

    # price segments are relative *within each source* (sources may use different currencies)
    if has_cols(out, "price"):
        pct = _obs(out.assign(_p=_num(out, "price")), "source")["_p"].rank(pct=True)
        out["price_segment"] = pd.cut(pct, [0, 0.25, 0.75, 0.90, 1.0], labels=PRICE_SEGMENTS, include_lowest=True)
    else:
        out["price_segment"] = pd.Series([pd.NA] * n, dtype="category")

    if has_cols(out, "rating"):
        out["rating_band"] = pd.cut(_num(out, "rating"), [0, 3, 4, 4.5, 5.01], labels=RATING_BANDS,
                                    right=False, include_lowest=True)
    else:
        out["rating_band"] = pd.Series([pd.NA] * n, dtype="category")

    status = np.full(n, "Unknown", dtype=object)
    if "availability" in out.columns:
        txt = out["availability"].astype("string").str.lower().fillna("")
        txt_out = txt.str.contains("out of stock", regex=False).to_numpy(dtype=bool)
        txt_in = txt.str.contains("in stock", regex=False).to_numpy(dtype=bool) & ~txt_out
        status[txt_in] = "In stock"
        status[txt_out] = "Out of stock"
    if "stock" in out.columns:
        stock = _num(out, "stock").to_numpy()
        uploaded = (out["origin"].astype("string") == "uploaded").fillna(False).to_numpy(dtype=bool) if "origin" in out.columns else np.ones(n, bool)
        known = uploaded & ~np.isnan(stock)
        status[known & (stock <= 0)] = "Out of stock"
        status[known & (stock > 0) & (stock <= low_stock_threshold)] = "Low stock"
        status[known & (stock > low_stock_threshold)] = "In stock"
    if "discontinued" in out.columns:
        status[_is_true(out["discontinued"]).to_numpy()] = "Discontinued"
    out["availability_status"] = pd.Categorical(status, categories=STATUS_ORDER)
    return out


# ----------------------------------------------------------------------- KPIs
def kpis(df: pd.DataFrame) -> dict:
    k: dict = {"total_products": int(len(df))}
    k["datasets"] = int(df["source"].nunique()) if "source" in df.columns else 0
    k["scraped_products"] = int((df["origin"].astype("string") == "scraped").sum()) if "origin" in df.columns else 0
    k["avg_price"] = float(_num(df, "price").mean()) if has_cols(df, "price") else None
    k["min_price"] = float(_num(df, "price").min()) if has_cols(df, "price") else None
    k["max_price"] = float(_num(df, "price").max()) if has_cols(df, "price") else None
    k["avg_cost"] = float(_num(df, "cost").mean()) if has_cols(df, "cost") else None
    k["avg_rating"] = float(_num(df, "rating").mean()) if has_cols(df, "rating") else None
    k["total_stock"] = int(_num(df, "stock").sum()) if has_cols(df, "stock") else None
    if has_cols(df, "discontinued"):
        d = df["discontinued"].astype("boolean")
        k["discontinued"] = int((d == True).sum())  # noqa: E712
        k["active"] = int((d == False).sum())       # noqa: E712
    else:
        k["discontinued"] = k["active"] = None
    if "profit" in df.columns and df["profit"].notna().any():
        k["avg_profit"] = float(df["profit"].mean())
        k["avg_margin_pct"] = float(df["margin_pct"].mean())
        k["negative_profit_products"] = int((df["profit"] < 0).sum())
    else:
        k["avg_profit"] = k["avg_margin_pct"] = k["negative_profit_products"] = None
    return k


def mixed_currency_note(df: pd.DataFrame) -> str | None:
    """Warn when price averages combine different currencies / unspecified-currency sources."""
    if "currency" not in df.columns or len(df) == 0:
        return None
    cur = df["currency"].astype("string").dropna().unique()
    if len(cur) > 1:
        return ("Selected data mixes currencies (" + ", ".join(sorted(map(str, cur))) +
                "); averages across sources are not currency-converted. Use the Source filter or the website comparison for like-for-like prices.")
    return None


# -------------------------------------------------------------- aggregations
def category_stats(df: pd.DataFrame) -> pd.DataFrame:
    if not has_cols(df, "category"):
        return pd.DataFrame()
    g = _obs(df.assign(_price=_num(df, "price") if "price" in df.columns else np.nan,
                       _cost=_num(df, "cost") if "cost" in df.columns else np.nan,
                       _rating=_num(df, "rating") if "rating" in df.columns else np.nan,
                       _stock=_num(df, "stock") if "stock" in df.columns else np.nan), "category")
    out = pd.DataFrame({
        "products": g.size(),
        "avg_price": g["_price"].mean(), "min_price": g["_price"].min(), "max_price": g["_price"].max(),
        "avg_cost": g["_cost"].mean(), "avg_rating": g["_rating"].mean(), "total_stock": g["_stock"].sum(min_count=1),
    })
    if "margin_pct" in df.columns:
        out["avg_margin_pct"] = _obs(df, "category")["margin_pct"].mean()
        out["total_profit_on_stock"] = _obs(df.assign(_pot=df["profit"] * _num(df, "stock")), "category")["_pot"].sum(min_count=1) \
            if has_cols(df, "stock") else np.nan
    if has_cols(df, "discontinued"):
        flag = _obs(df.assign(_d=df["discontinued"].astype("boolean").astype("float64")), "category")["_d"]
        out["discontinued_count"] = flag.sum()
        out["discontinued_%"] = flag.mean() * 100
    out = out.dropna(axis=1, how="all").reset_index()
    out["category"] = out["category"].astype(str)
    return out.sort_values("products", ascending=False).reset_index(drop=True)


def source_stats(df: pd.DataFrame) -> pd.DataFrame:
    if not has_cols(df, "source"):
        return pd.DataFrame()
    g = _obs(df.assign(_price=_num(df, "price") if "price" in df.columns else np.nan,
                       _rating=_num(df, "rating") if "rating" in df.columns else np.nan), "source")
    out = pd.DataFrame({
        "products": g.size(),
        "currency": _obs(df, "source")["currency"].agg(lambda s: ", ".join(sorted(map(str, s.dropna().unique())))) if "currency" in df.columns else "",
        "avg_price": g["_price"].mean(), "median_price": g["_price"].median(),
        "min_price": g["_price"].min(), "max_price": g["_price"].max(), "avg_rating": g["_rating"].mean(),
    }).reset_index()
    out["source"] = out["source"].astype(str)
    return out.sort_values("products", ascending=False).reset_index(drop=True)


def price_summary(df: pd.DataFrame) -> dict | None:
    if not has_cols(df, "price"):
        return None
    p = _num(df, "price").dropna()
    q = p.quantile([0.25, 0.5, 0.75, 0.9, 0.99])
    return {"count": int(p.size), "mean": float(p.mean()), "median": float(q[0.5]), "std": float(p.std()),
            "min": float(p.min()), "p25": float(q[0.25]), "p75": float(q[0.75]), "p90": float(q[0.9]),
            "p99": float(q[0.99]), "max": float(p.max()), "skew": float(p.skew())}


def histogram(values: pd.Series, bins: int = 40, edges: np.ndarray | None = None) -> pd.DataFrame:
    v = pd.to_numeric(values, errors="coerce").dropna().to_numpy(dtype=float)
    if v.size == 0:
        return pd.DataFrame(columns=["left", "right", "count"])
    counts, e = np.histogram(v, bins=edges if edges is not None else bins)
    return pd.DataFrame({"left": e[:-1], "right": e[1:], "count": counts})


def segment_table(df: pd.DataFrame, col: str) -> pd.DataFrame:
    """Count / share / avg price / avg rating per segment column (price_segment, rating_band, ...)."""
    if col not in df.columns or not df[col].notna().any():
        return pd.DataFrame()
    g = _obs(df.assign(_p=_num(df, "price") if "price" in df.columns else np.nan,
                       _r=_num(df, "rating") if "rating" in df.columns else np.nan), col)
    out = pd.DataFrame({"products": g.size(), "avg_price": g["_p"].mean(), "avg_rating": g["_r"].mean()}).reset_index()
    out["share_%"] = out["products"] / out["products"].sum() * 100
    out[col] = out[col].astype(str)
    return out


def stock_status_counts(df: pd.DataFrame) -> pd.DataFrame:
    if "availability_status" not in df.columns or len(df) == 0:
        return pd.DataFrame()
    vc = df["availability_status"].value_counts().reindex(STATUS_ORDER, fill_value=0)
    out = vc.rename_axis("status").reset_index(name="products")
    out["share_%"] = out["products"] / max(out["products"].sum(), 1) * 100
    return out[out["products"] > 0].reset_index(drop=True)


def top_n(df: pd.DataFrame, col: str, n: int = 10, ascending: bool = False, tie_break: str | None = "price") -> pd.DataFrame:
    if not has_cols(df, col):
        return pd.DataFrame()
    sort_cols = [col] + ([tie_break] if tie_break and tie_break != col and tie_break in df.columns else [])
    cols = [c for c in ("sku", "product_name", "category", "source", "price", "cost", "rating", "stock", "margin_pct", "currency")
            if c in df.columns]
    return df.dropna(subset=[col]).sort_values(sort_cols, ascending=ascending, kind="mergesort").head(n)[cols].reset_index(drop=True)


def low_stock(df: pd.DataFrame, threshold: int, include_discontinued: bool = False) -> pd.DataFrame:
    """Uploaded-inventory rows with 0 < stock <= threshold (out-of-stock rows are listed too)."""
    if not has_cols(df, "stock"):
        return pd.DataFrame()
    mask = (_num(df, "stock") <= threshold).fillna(False)
    if "origin" in df.columns:
        mask &= (df["origin"].astype("string") == "uploaded").fillna(False)
    if not include_discontinued and has_cols(df, "discontinued"):
        mask &= ~_is_true(df["discontinued"])
    cols = [c for c in ("sku", "product_name", "category", "stock", "price", "cost", "rating", "discontinued", "source") if c in df.columns]
    return df.loc[mask, cols].sort_values("stock").reset_index(drop=True)


def negative_profit(df: pd.DataFrame) -> pd.DataFrame:
    if "profit" not in df.columns or not df["profit"].notna().any():
        return pd.DataFrame()
    cols = [c for c in ("sku", "product_name", "category", "cost", "price", "profit", "margin_pct", "source") if c in df.columns]
    return df.loc[df["profit"] < 0, cols].sort_values("profit").reset_index(drop=True)


def high_value(df: pd.DataFrame) -> pd.DataFrame:
    if "price_segment" not in df.columns:
        return pd.DataFrame()
    cols = [c for c in ("sku", "product_name", "category", "price", "cost", "rating", "source") if c in df.columns]
    return df.loc[df["price_segment"] == PRICE_SEGMENTS[-1], cols].sort_values("price", ascending=False).reset_index(drop=True)


def correlations(df: pd.DataFrame) -> pd.DataFrame:
    cols = [c for c in ("cost", "price", "stock", "rating", "margin_pct") if c in df.columns and df[c].notna().sum() > 2]
    if len(cols) < 2:
        return pd.DataFrame()
    return df[cols].apply(pd.to_numeric, errors="coerce").astype("float64").corr().round(3)


def price_trend(history: pd.DataFrame) -> pd.DataFrame | None:
    """Average price per source and scrape date; needs >= 2 distinct dates (real history only)."""
    if history is None or len(history) == 0 or not {"scraped_date", "price", "source"} <= set(history.columns):
        return None
    t = history.dropna(subset=["scraped_date", "price"]).copy()
    if t["scraped_date"].nunique() < 2:
        return None
    t["price"] = pd.to_numeric(t["price"], errors="coerce")
    out = t.groupby(["scraped_date", "source"], observed=True)["price"].agg(["mean", "count"]).reset_index()
    return out.rename(columns={"mean": "avg_price", "count": "products"}).sort_values("scraped_date")


# ----------------------------------------------------------- search & filters
def search_products(df: pd.DataFrame, query: str) -> pd.DataFrame:
    q = (query or "").strip()
    if not q:
        return df
    mask = pd.Series(False, index=df.index)
    for col in ("sku", "product_name", "category", "description"):
        if col in df.columns:
            mask |= df[col].astype("string").str.contains(q, case=False, regex=False, na=False)
    return df[mask]


def apply_filters(df: pd.DataFrame, categories=None, price_range=None, rating_range=None,
                  statuses=None, sources=None, price_full=None, rating_full=None) -> pd.DataFrame:
    """Boolean-mask filtering (fast on 100K+ rows). Rows with a missing price/rating stay visible while
    the corresponding slider is untouched (full range)."""
    mask = np.ones(len(df), dtype=bool)
    if categories and "category" in df.columns:
        mask &= df["category"].isin(categories).to_numpy()
    if sources and "source" in df.columns:
        mask &= df["source"].isin(sources).to_numpy()
    if statuses and "availability_status" in df.columns:
        mask &= df["availability_status"].isin(statuses).to_numpy()
    if price_range and "price" in df.columns:
        if price_full is None or tuple(price_range) != tuple(price_full):
            p = df["price"].to_numpy(dtype=float)
            mask &= (p >= price_range[0]) & (p <= price_range[1])
    if rating_range and "rating" in df.columns:
        if rating_full is None or tuple(rating_range) != tuple(rating_full):
            r = df["rating"].to_numpy(dtype=float)
            mask &= (r >= rating_range[0]) & (r <= rating_range[1])
    return df[mask]


def paginate(df: pd.DataFrame, page: int, page_size: int) -> tuple[pd.DataFrame, int]:
    pages = max(1, int(np.ceil(len(df) / page_size)))
    page = min(max(1, page), pages)
    return df.iloc[(page - 1) * page_size: page * page_size], pages
