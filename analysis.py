import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from database import db
from modules import data_analysis as da
from modules import data_service as ds
from modules import visualization as viz
from utils.helpers import fmt_int, fmt_money, fmt_num, fmt_pct, to_csv_bytes
from utils.ui import hero, kpi_row, paged_table, pretty_columns, section, show_chart, show_df

DISPLAY_COLS = ["sku", "product_name", "category", "cost", "price", "profit", "margin_pct", "stock", "rating",
                "availability_status", "discontinued", "source"]


def render(ctx):
    hero("Product Analysis", "Search, filter and analyse pricing, profit, stock, segments and competing sources")
    df = ctx["df"]
    if len(df) == 0:
        st.info("No products match the current selection/filters.")
        return
    if (note := da.mixed_currency_note(df)):
        st.warning(note)
    tabs = st.tabs(["🔎 Search & browse", "💰 Pricing & profit", "📦 Stock", "🏷 Segments & categories", "⚖ Compare products", "🌐 Websites & trends"])
    with tabs[0]:
        _search(df)
    with tabs[1]:
        _pricing(df)
    with tabs[2]:
        _stock(df, ctx["threshold"])
    with tabs[3]:
        _segments(df)
    with tabs[4]:
        _compare(df)
    with tabs[5]:
        _websites(df)


def _search(df):
    q = st.text_input("Search by SKU, product name, category or description", placeholder="e.g. lamp, SKU-30001, Furniture")
    res = da.search_products(df, q)
    cols = [c for c in DISPLAY_COLS if c in res.columns]
    c1, c2 = st.columns([3, 1])
    c1.caption(f"{len(res):,} matching products (filters from the sidebar apply)")
    c2.download_button("⬇ Download results (CSV)", to_csv_bytes(res[cols]), "product_search_results.csv", "text/csv")
    paged_table(res[cols], key="search_tbl", page_size=50)


def _pricing(df):
    ps = da.price_summary(df)
    k = da.kpis(df)
    if ps is None:
        st.info("No price data available.")
        return
    kpi_row([("Average price", fmt_money(ps["mean"]), f"median {fmt_money(ps['median'])}"), ("Minimum price", fmt_money(ps["min"]), ""),
             ("Maximum price", fmt_money(ps["max"]), ""), ("Average cost", fmt_money(k["avg_cost"]) if k["avg_cost"] is not None else "-", "")])
    if k["avg_profit"] is not None:
        kpi_row([("Avg profit / unit", fmt_money(k["avg_profit"]), "price − cost", "good"), ("Avg margin", fmt_pct(k["avg_margin_pct"]), "profit ÷ price"),
                 ("Negative-profit products", fmt_int(k["negative_profit_products"]), "price below cost", "bad" if k["negative_profit_products"] else "good"),
                 ("Std deviation", fmt_money(ps["std"]), f"skew {ps['skew']:.2f}")])
    else:
        st.caption("Profit analysis is disabled: it needs both `cost` and `price` columns.")
    section("Price statistics")
    show_df(pd.DataFrame([ps]).T.reset_index().rename(columns={"index": "statistic", 0: "value"}).round(3))
    if "margin_pct" in df.columns and df["margin_pct"].notna().any():
        section("Profitability by category")
        cs = da.category_stats(df)
        keep = [c for c in ("category", "products", "avg_price", "avg_cost", "avg_margin_pct", "total_profit_on_stock") if c in cs.columns]
        show_df(pretty_columns(cs[keep].round(2)))
        neg = da.negative_profit(df)
        section("Products with negative profit")
        if neg.empty:
            st.success("No product in the current selection is priced below its cost.")
        else:
            paged_table(neg, key="neg_tbl", page_size=25)
    corr = da.correlations(df)
    if not corr.empty:
        section("Correlation between numeric columns")
        show_df(corr.reset_index().rename(columns={"index": ""}))


def _stock(df, threshold):
    t = da.stock_status_counts(df)
    if t.empty:
        st.info("No stock/availability information available.")
        return
    show_chart(viz.stock_availability(df), key="an_stock", missing="Stock availability is unknown for the selected data.")
    show_df(t.round(2))
    section(f"Low-stock products (≤ {threshold} units, uploaded inventory)")
    inc = st.checkbox("Include discontinued products", value=False)
    low = da.low_stock(df, threshold, include_discontinued=inc)
    if low.empty:
        st.success("No low-stock products found.")
    else:
        c1, c2 = st.columns([3, 1])
        c1.caption(f"{len(low):,} products - sorted by lowest stock first")
        c2.download_button("⬇ Low-stock (CSV)", to_csv_bytes(low), "low_stock_products.csv", "text/csv")
        paged_table(low, key="low_tbl", page_size=25)
    if da.has_cols(df, "discontinued"):
        section("Discontinued product analysis")
        d = df[df["discontinued"].astype("boolean").fillna(False).astype(bool)]
        k1, k2, k3 = st.columns(3)
        k1.metric("Discontinued products", f"{len(d):,}")
        if da.has_cols(d, "stock"):
            k2.metric("Units still in stock", f"{int(pd.to_numeric(d['stock']).sum()):,}")
        if da.has_cols(d, "stock", "cost"):
            k3.metric("Value at cost", f"{float((pd.to_numeric(d['stock']) * pd.to_numeric(d['cost'])).sum()):,.0f}")


def _segments(df):
    c1, c2 = st.columns(2)
    with c1:
        section("Price range segmentation")
        t = da.segment_table(df, "price_segment")
        st.caption("Segments are percentile-based within each source (so different currencies stay comparable).")
        show_df(pretty_columns(t.round(2))) if not t.empty else st.info("No price data.")
    with c2:
        section("Rating segmentation")
        t = da.segment_table(df, "rating_band")
        show_df(pretty_columns(t.round(2))) if not t.empty else st.info("No rating data.")
    section("Category performance")
    cs = da.category_stats(df)
    if cs.empty:
        st.info("No category data.")
    else:
        sort_by = st.selectbox("Sort categories by", [c for c in cs.columns if c != "category"], index=0)
        show_df(pretty_columns(cs.sort_values(sort_by, ascending=False).round(2)))
        st.download_button("⬇ Category stats (CSV)", to_csv_bytes(cs), "category_stats.csv", "text/csv")
    section("High-value products (top 10% by price within source)")
    hv = da.high_value(df)
    st.caption(f"{len(hv):,} high-value products")
    if len(hv):
        paged_table(hv, key="hv_tbl", page_size=25)


def _compare(df):
    st.write("Pick 2-6 products to compare side by side. Search first - product names repeat, so SKUs identify products.")
    q = st.text_input("Find products to add", key="cmp_q", placeholder="SKU or name")
    pool = da.search_products(df, q) if q else df
    pool = pool.head(300)
    labels = (pool["sku"].astype(str) + " · " + pool["product_name"].astype(str)).tolist()
    chosen = st.multiselect("Products", labels, max_selections=6, key="cmp_sel")
    if len(chosen) < 2:
        st.info("Select at least two products." + (" Showing the first 300 matches only." if len(pool) == 300 else ""))
        return
    skus = [c.split(" · ")[0] for c in chosen]
    sel = df[df["sku"].astype(str).isin(skus)]
    cols = [c for c in ("sku", "product_name", "category", "price", "cost", "profit", "margin_pct", "rating", "stock", "availability_status", "source") if c in sel.columns]
    show_df(sel[cols].set_index("sku").T.reset_index().rename(columns={"index": "attribute"}).astype(str))
    metrics = [m for m in ("price", "cost", "profit", "rating", "stock") if m in sel.columns and sel[m].notna().any()]
    if metrics:
        metric = st.selectbox("Chart metric", metrics)
        fig = go.Figure(go.Bar(x=sel["sku"].astype(str), y=pd.to_numeric(sel[metric]), marker_color="#2563EB",
                               customdata=sel["product_name"].astype(str), hovertemplate="%{x} %{customdata}<br>" + metric + ": %{y:,.2f}<extra></extra>"))
        show_chart(viz._style(fig, f"Comparison by {metric}", "SKU", metric.title(), legend=False, height=380), key="cmp_chart")


def _websites(df):
    ss = da.source_stats(df)
    section("Website / dataset price comparison")
    show_df(pretty_columns(ss.round(2)))
    st.caption("Prices are shown in each source's own currency and are not converted.")
    show_chart(viz.website_comparison(df), key="an_web")
    section("Trend analysis")
    hist = ds.load_scrape_history(db.db_version())
    trend = da.price_trend(hist)
    if trend is None:
        st.info("Trend analysis needs scraped data from at least two different dates. "
                "Run the scrapers again on another day - history is stored in SQLite - and a price-over-time chart will appear here.")
    else:
        show_chart(viz.price_trend_chart(trend), key="an_trend")
        show_df(trend.round(2))
