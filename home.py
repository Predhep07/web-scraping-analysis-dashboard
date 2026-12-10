import pandas as pd
import streamlit as st

from modules import data_analysis as da
from modules import data_service as ds
from modules import visualization as viz
from utils.helpers import fmt_int, fmt_money, fmt_num
from utils.ui import hero, kpi_row, section, show_chart, show_df


def render(ctx):
    hero("Product Data Analysis Dashboard",
         "Automated web scraping + large-scale product analytics · uploaded datasets, three scraped websites, one unified view")
    df, full = ctx["df"], ctx["all_df"]
    if len(full) == 0:
        st.info("No data loaded yet. Open **Dataset Management** to upload a CSV/Excel file, or **Web Scraping** to collect data.")
        return
    k = da.kpis(df)
    if len(df) != len(full):
        st.caption(f"Filters active: showing {len(df):,} of {len(full):,} products.")
    if (note := da.mixed_currency_note(df)):
        st.warning(note)
    kpi_row([
        ("Total products", fmt_int(k["total_products"]), "after cleaning & filters"),
        ("Total datasets", fmt_int(len(ctx["selection"])), f"{len(ds.uploaded_files())} uploaded · {len(ds.scraped_sources())} scraped"),
        ("Scraped products", fmt_int(k["scraped_products"]), "from live websites", "good"),
        ("Average price", fmt_money(k["avg_price"]), "mean selling price"),
        ("Average rating", fmt_num(k["avg_rating"]) if k["avg_rating"] is not None else "-", "out of 5"),
        ("Total available stock", fmt_int(k["total_stock"]), "units on hand"),
        ("Active products", fmt_int(k["active"]), "not discontinued", "good"),
        ("Discontinued products", fmt_int(k["discontinued"]), (f"{k['discontinued'] / max(k['active'] + k['discontinued'], 1) * 100:.1f}% of known" if k["discontinued"] is not None else ""), "warn"),
    ])
    section("Overview")
    c1, c2 = st.columns(2)
    with c1:
        show_chart(viz.category_bar(df), key="home_cat", missing="Category column not available.")
    with c2:
        show_chart(viz.discontinued_vs_active(df), key="home_disc", missing="No discontinued flag in the selected data.")
    section("Loaded datasets")
    summary = ds.dataset_summary()
    show_df(summary)
    section("About this project")
    st.markdown("""
<div class="card">
<b>Pipeline:</b> upload CSV/Excel &rarr; clean &amp; validate (duplicates, types, ranges, categories) &rarr; optionally scrape
<i>Books to Scrape</i>, <i>WebScraper.io test site</i> and <i>ScrapeMe shop</i> (robots.txt respected, rate-limited)
&rarr; merge into one schema &rarr; EDA, profitability, stock and segmentation analytics &rarr; interactive charts, automatic insights and exportable reports.<br><br>
Use the <b>sidebar</b> to navigate and to filter by category, price, rating, availability and source - every KPI, table and chart responds to those filters.
</div>""", unsafe_allow_html=True)
