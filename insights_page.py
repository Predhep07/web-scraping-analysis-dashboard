import streamlit as st

from modules import data_analysis as da
from modules import insights as ins
from modules import reports
from utils.helpers import to_csv_bytes
from utils.ui import hero, insight_card, section


def render(ctx):
    hero("Insights & Reports", "Findings generated automatically from the filtered data - every statement is computed, none is templated guesswork")
    df = ctx["df"]
    if len(df) == 0:
        st.info("No products match the current selection/filters.")
        return
    items = ins.generate_insights(df, ctx["threshold"])
    groups = list(dict.fromkeys(i["group"] for i in items))
    for g in groups:
        section(g)
        for it in (i for i in items if i["group"] == g):
            insight_card(it)

    section("Export")
    st.caption("The Excel report contains aggregated analysis sheets (KPIs, category stats, top 10s, low stock...). Use the CSV button for every filtered product row.")
    c1, c2, c3, c4 = st.columns(4)
    c1.download_button("⬇ Insights (Markdown)", ins.insights_to_markdown(items), "insights_report.md", "text/markdown")
    c2.download_button("⬇ Insights (CSV)", to_csv_bytes(ins.insights_to_frame(items)), "insights.csv", "text/csv")
    c3.download_button("⬇ Filtered products (CSV)", to_csv_bytes(df.drop(columns=[c for c in ("description", "url") if c in df.columns])),
                       "filtered_products.csv", "text/csv")
    if c4.button("Prepare Excel report"):
        with st.spinner("Building workbook..."):
            st.session_state["report_xlsx"] = reports.build_excel_report(df, ctx["threshold"])
    if st.session_state.get("report_xlsx"):
        st.download_button("⬇ Download Excel report", st.session_state["report_xlsx"], "product_analysis_report.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        st.caption("Prepared from the filters in effect when you clicked 'Prepare'.")
