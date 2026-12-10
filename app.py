"""Automated Web Scraping and Large-Scale Product Data Analysis Dashboard - Streamlit entry point.

Run:  streamlit run app.py
"""
from __future__ import annotations

import hashlib

import pandas as pd
import streamlit as st

st.set_page_config(page_title="Product Analytics Dashboard", page_icon="📊", layout="wide", initial_sidebar_state="expanded")

from database import db  # noqa: E402
from modules import data_analysis as da  # noqa: E402
from modules import data_service as ds  # noqa: E402
from utils.helpers import ensure_dirs  # noqa: E402
from utils.ui import inject_css  # noqa: E402
from views import analysis, datasets, home, insights_page, scraping, visualization_page  # noqa: E402

PAGES = {
    "🏠 Home Dashboard": home,
    "🗄 Dataset Management": datasets,
    "🌐 Web Scraping": scraping,
    "📈 Product Analysis": analysis,
    "📊 Data Visualization": visualization_page,
    "💡 Insights & Reports": insights_page,
}
FILTERED_PAGES = {"🏠 Home Dashboard", "📈 Product Analysis", "📊 Data Visualization", "💡 Insights & Reports"}


def _token(*parts) -> str:
    return hashlib.md5("|".join(map(str, parts)).encode()).hexdigest()[:8]


def sidebar() -> tuple[str, dict]:
    ensure_dirs()
    db.init_db()
    with st.sidebar:
        st.markdown('<div class="brand">📊 Product Analytics</div><div class="brandsub">Scraping · Cleaning · Insights</div>', unsafe_allow_html=True)
        page = st.radio("Navigate", list(PAGES), label_visibility="collapsed")
        st.divider()

        options = ds.available_sources()
        sel_token = _token(*options)
        with st.expander("Data sources", expanded=False):
            selection = tuple(st.multiselect("Included datasets", options, default=options, key=f"src_{sel_token}")) if options else ()
        threshold = st.number_input("Low-stock threshold (units)", 1, 10_000, 50, 5, help="Uploaded inventory with stock at or below this is 'Low stock'.")

        ctx = {"selection": selection, "threshold": int(threshold), "warnings": []}
        if selection:
            with st.spinner("Loading data..."):
                all_df, warnings = ds.get_combined(selection, int(threshold))
        else:
            all_df, warnings = pd.DataFrame(), []
        ctx.update(all_df=all_df, warnings=warnings, df=all_df)

        if page in FILTERED_PAGES and len(all_df):
            ctx["df"] = _filters(all_df, _token(selection, threshold, db.db_version()))
            st.caption(f"{len(ctx['df']):,} of {len(all_df):,} products match")
    return page, ctx


def _filters(df: pd.DataFrame, ver: str) -> pd.DataFrame:
    st.markdown("**Filters**")
    cats = sorted(df["category"].astype(str).unique()) if da.has_cols(df, "category") else []
    sel_cats = st.multiselect("Category", cats, key=f"f_cat_{ver}", placeholder="All categories") if cats else None
    srcs = sorted(df["source"].astype(str).unique())
    sel_src = st.multiselect("Website / source", srcs, key=f"f_src_{ver}", placeholder="All sources") if len(srcs) > 1 else None
    price_range = price_full = rating_range = rating_full = None
    if da.has_cols(df, "price"):
        lo, hi = float(df["price"].min()), float(df["price"].max())
        if lo < hi:
            price_full = (lo, hi)
            price_range = st.slider("Price range", lo, hi, (lo, hi), key=f"f_price_{ver}")
    if da.has_cols(df, "rating"):
        lo, hi = float(df["rating"].min()), float(df["rating"].max())
        if lo < hi:
            rating_full = (lo, hi)
            rating_range = st.slider("Rating", lo, hi, (lo, hi), step=0.1, key=f"f_rating_{ver}")
    statuses = [s for s in da.STATUS_ORDER if s in set(df["availability_status"].astype(str))]
    sel_status = st.multiselect("Availability", statuses, key=f"f_stat_{ver}", placeholder="Any availability") if len(statuses) > 1 else None
    return da.apply_filters(df, sel_cats, price_range, rating_range, sel_status, sel_src, price_full, rating_full)


def main():
    inject_css()
    page, ctx = sidebar()
    for w in ctx["warnings"]:
        st.warning(w)
    if page in FILTERED_PAGES and not ctx["selection"]:
        st.title(page)
        st.info("No datasets selected or available. Go to **Dataset Management** to upload a CSV/Excel file or to **Web Scraping** to collect data.")
        return
    PAGES[page].render(ctx)


main()
