"""Automatic, data-driven findings. Every sentence is computed from the (filtered) data;
nothing is generated for columns that do not exist."""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import data_analysis as da


def _money(v: float, cur: str = "") -> str:
    return f"{cur}{v:,.2f}"


def _cur(df: pd.DataFrame, row_source=None) -> str:
    """Currency symbol only when it is unambiguous."""
    if "currency" not in df.columns:
        return ""
    vals = df["currency"].astype("string").dropna().unique()
    if len(vals) == 1 and vals[0] not in ("Unspecified",):
        return {"GBP": "£", "USD": "$", "EUR": "€", "INR": "₹"}.get(vals[0], vals[0] + " ")
    return ""


def _item(title: str, text: str, level: str = "info", group: str = "General") -> dict:
    return {"group": group, "level": level, "title": title, "text": text}


def generate_insights(df: pd.DataFrame, low_stock_threshold: int = 50) -> list[dict]:
    out: list[dict] = []
    if df is None or len(df) == 0:
        return [_item("No data", "No products match the current filters or no dataset is loaded.", "warn")]
    cur = _cur(df)
    n = len(df)
    out.append(_item("Dataset size", f"The current selection contains {n:,} products from {df['source'].nunique()} source(s)"
                     f" and {df['category'].nunique() if 'category' in df.columns else 0} categories.", "info", "Overview"))
    note = da.mixed_currency_note(df)
    if note:
        out.append(_item("Mixed currencies", note, "warn", "Overview"))

    # --- price
    if da.has_cols(df, "price"):
        top = da.top_n(df, "price", 1, tie_break=None).iloc[0]
        low = da.top_n(df, "price", 1, ascending=True, tie_break=None).iloc[0]
        ps = da.price_summary(df)
        out.append(_item("Most expensive product", f"{top['product_name']} ({top['sku']}, {top.get('category', 'n/a')}) at {_money(top['price'], cur)}.", "info", "Pricing"))
        out.append(_item("Lowest-priced product", f"{low['product_name']} ({low['sku']}, {low.get('category', 'n/a')}) at {_money(low['price'], cur)}.", "info", "Pricing"))
        out.append(_item("Price distribution", f"Mean {_money(ps['mean'], cur)}, median {_money(ps['median'], cur)}, 90th percentile {_money(ps['p90'], cur)}. "
                         f"Skewness is {ps['skew']:.2f} ({'right-skewed' if ps['skew'] > 0.5 else 'left-skewed' if ps['skew'] < -0.5 else 'roughly symmetric'}).", "info", "Pricing"))

    # --- ratings
    if da.has_cols(df, "rating"):
        r = pd.to_numeric(df["rating"], errors="coerce")
        best = r.max()
        tied = int((r == best).sum())
        if tied > 1:
            out.append(_item("Highest-rated products", f"{tied:,} products share the top rating of {best:.1f}; no single product is 'the' highest rated.", "good", "Ratings"))
        else:
            row = df.loc[r.idxmax()]
            out.append(_item("Highest-rated product", f"{row['product_name']} ({row['sku']}) with a rating of {best:.1f}.", "good", "Ratings"))
        poor = int((r < 3).sum())
        out.append(_item("Rating profile", f"Average rating {r.mean():.2f}. {poor:,} products ({poor / r.notna().sum() * 100:.1f}%) are rated below 3.0; "
                         f"{int((r >= 4.5).sum()):,} ({(r >= 4.5).sum() / r.notna().sum() * 100:.1f}%) are rated 4.5 or higher.", "info", "Ratings"))

    # --- category comparisons
    cs = da.category_stats(df)
    if len(cs) >= 2:
        if "avg_rating" in cs.columns and cs["avg_rating"].notna().any():
            b, w = cs.loc[cs["avg_rating"].idxmax()], cs.loc[cs["avg_rating"].idxmin()]
            spread = b["avg_rating"] - w["avg_rating"]
            out.append(_item("Best category by average rating", f"{b['category']} ({b['avg_rating']:.2f}); lowest is {w['category']} ({w['avg_rating']:.2f}). Spread between categories: {spread:.2f} rating points"
                             + (" - practically no difference." if spread < 0.05 else "."), "good", "Categories"))
        if "avg_price" in cs.columns and cs["avg_price"].notna().any():
            h, l = cs.loc[cs["avg_price"].idxmax()], cs.loc[cs["avg_price"].idxmin()]
            pct = (h["avg_price"] / l["avg_price"] - 1) * 100 if l["avg_price"] else np.nan
            out.append(_item("Category with highest average price", f"{h['category']} ({_money(h['avg_price'], cur)}); lowest is {l['category']} ({_money(l['avg_price'], cur)}), "
                             f"a gap of {pct:.1f}%" + (" - categories are priced almost identically." if pct < 3 else "."), "info", "Categories"))
        if "avg_margin_pct" in cs.columns and cs["avg_margin_pct"].notna().any():
            h, l = cs.loc[cs["avg_margin_pct"].idxmax()], cs.loc[cs["avg_margin_pct"].idxmin()]
            out.append(_item("Margin by category", f"Highest average margin: {h['category']} ({h['avg_margin_pct']:.1f}%); lowest: {l['category']} ({l['avg_margin_pct']:.1f}%).", "info", "Categories"))
        big = cs.iloc[0]
        out.append(_item("Largest category", f"{big['category']} holds {int(big['products']):,} products ({big['products'] / cs['products'].sum() * 100:.1f}% of the selection).", "info", "Categories"))

    # --- profitability
    if "profit" in df.columns and df["profit"].notna().any():
        neg = int((df["profit"] < 0).sum())
        zero = int((df["profit"] == 0).sum())
        m = df["margin_pct"]
        if neg:
            out.append(_item("Products sold below cost", f"{neg:,} products have price below cost (negative profit); worst loss per unit: {_money(df['profit'].min(), cur)}.", "warn", "Profitability"))
        else:
            out.append(_item("Products sold below cost", "No product has a negative profit; every price is at or above cost" + (f" ({zero:,} at break-even)." if zero else "."), "good", "Profitability"))
        out.append(_item("Margins", f"Average margin {m.mean():.1f}% (range {m.min():.1f}% - {m.max():.1f}%); average profit per unit {_money(df['profit'].mean(), cur)}.", "info", "Profitability"))
        corr = df[["price", "margin_pct"]].apply(pd.to_numeric, errors="coerce").corr().iloc[0, 1]
        if pd.notna(corr) and abs(corr) >= 0.3:
            out.append(_item("Price and margin", f"Margin % rises with price (correlation {corr:.2f}): expensive products are proportionally more profitable.", "info", "Profitability"))

    # --- stock
    if da.has_cols(df, "stock") and "origin" in df.columns:
        inv = df[df["origin"].astype("string") == "uploaded"]
        if da.has_cols(inv, "stock"):
            active = inv[~inv["discontinued"].astype("boolean").fillna(False).astype(bool)] if da.has_cols(inv, "discontinued") else inv
            stock = pd.to_numeric(active["stock"], errors="coerce")
            low = int(((stock > 0) & (stock <= low_stock_threshold)).sum())
            oos = int((stock == 0).sum())
            level = "warn" if (low or oos) else "good"
            out.append(_item("Low-stock products", f"{low:,} active products have between 1 and {low_stock_threshold} units left and {oos:,} are out of stock "
                             f"({(low + oos) / max(len(active), 1) * 100:.1f}% of active inventory).", level, "Stock"))
            if da.has_cols(inv, "discontinued", "stock"):
                d = inv[inv["discontinued"].astype("boolean").fillna(False).astype(bool)]
                units = int(pd.to_numeric(d["stock"], errors="coerce").sum())
                txt = f"{len(d):,} discontinued products ({len(d) / len(inv) * 100:.1f}%) still hold {units:,} units"
                if da.has_cols(d, "cost"):
                    tied = float((pd.to_numeric(d["stock"], errors="coerce") * pd.to_numeric(d["cost"], errors="coerce")).sum())
                    txt += f", worth {_money(tied, cur)} at cost."
                else:
                    txt += "."
                out.append(_item("Stock tied up in discontinued products", txt, "warn" if units else "good", "Stock"))

    # --- website comparison
    ss = da.source_stats(df)
    if len(ss) >= 2:
        parts = [f"{r.source}: {r.products:,} products" + (f", avg price {_money(r.avg_price, '')} {r.currency}" if pd.notna(r.avg_price) else "") for r in ss.itertuples()]
        out.append(_item("Source comparison", "; ".join(parts) + ". Prices are not currency-converted.", "info", "Sources"))
    return out


def insights_to_markdown(insights: list[dict], title: str = "Product Insights Report") -> str:
    lines = [f"# {title}", ""]
    group = None
    for it in insights:
        if it["group"] != group:
            group = it["group"]
            lines += [f"## {group}", ""]
        lines.append(f"- **{it['title']}** - {it['text']}")
    return "\n".join(lines) + "\n"


def insights_to_frame(insights: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(insights)[["group", "title", "text", "level"]] if insights else pd.DataFrame(columns=["group", "title", "text", "level"])
