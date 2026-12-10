import streamlit as st

from modules import data_analysis as da
from modules import visualization as viz
from utils.ui import hero, section, show_chart


def render(ctx):
    hero("Data Visualization", "Interactive charts built from the filtered data - change the sidebar filters and every chart updates")
    df = ctx["df"]
    if len(df) == 0:
        st.info("No products match the current selection/filters.")
        return
    if (note := da.mixed_currency_note(df)):
        st.warning(note)
    st.caption(f"{len(df):,} products plotted. Hover for details · drag to zoom · double-click to reset · camera icon saves a PNG.")
    tabs = st.tabs(["Distribution", "Pricing & cost", "Inventory", "Categories & profit", "Sources & top 10", "Static (Matplotlib)"])
    with tabs[0]:
        c1, c2 = st.columns(2)
        with c1:
            show_chart(viz.category_bar(df), "v_cat", "Category data unavailable.")
        with c2:
            show_chart(viz.rating_distribution(df), "v_rating", "Rating data unavailable.")
        show_chart(viz.price_histogram(df, bins=st.slider("Histogram bins", 10, 100, 40, key="bins")), "v_price", "Price data unavailable.")
    with tabs[1]:
        show_chart(viz.cost_vs_price(df), "v_cvp", "Needs both cost and price (scraped sites publish no cost).")
        show_chart(viz.category_avg_price(df), "v_cap", "Category/price data unavailable.")
    with tabs[2]:
        c1, c2 = st.columns([2, 3])
        with c1:
            show_chart(viz.stock_availability(df), "v_stock", "Stock data unavailable.")
        with c2:
            show_chart(viz.discontinued_vs_active(df), "v_disc", "No discontinued flag in the selected data.")
    with tabs[3]:
        show_chart(viz.profitability(df), "v_profit", "Profitability needs cost and price.")
    with tabs[4]:
        show_chart(viz.website_comparison(df), "v_web", "Source data unavailable.")
        by = st.radio("Top 10 by", ["price", "rating"], horizontal=True, format_func=str.title)
        show_chart(viz.top10_comparison(df, by), "v_top10", f"No {by} data available.")
        if by == "rating":
            st.caption("Many products can share the same rating; ties are broken by higher price.")
    with tabs[5]:
        st.write("A static Matplotlib overview for reports and slides.")
        if st.button("Generate static overview"):
            with st.spinner("Rendering..."):
                fig = viz.static_summary_figure(df)
                png = viz.fig_to_png_bytes(fig) if fig is not None else None
            st.session_state["static_png"] = png
        if st.session_state.get("static_png"):
            st.image(st.session_state["static_png"])
            st.download_button("⬇ Download PNG", st.session_state["static_png"], "static_overview.png", "image/png")
