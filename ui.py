"""Streamlit styling and small reusable UI components."""
from __future__ import annotations

import html

import pandas as pd
import streamlit as st

CSS = """
<style>
.block-container {padding-top: 1.4rem; padding-bottom: 3rem; max-width: 1500px;}
footer, #MainMenu {visibility: hidden;}
h1, h2, h3 {color: #0B1F3A; letter-spacing: -0.01em;}
.hero {background: linear-gradient(120deg, #0B1F3A 0%, #12408F 60%, #2563EB 100%); color: #fff; padding: 26px 30px;
       border-radius: 16px; margin-bottom: 20px; box-shadow: 0 8px 24px rgba(11,31,58,.18);}
.hero h1 {color: #fff; margin: 0 0 4px 0; font-size: 1.9rem;}
.hero p {margin: 0; color: #CFE0FF; font-size: 1.0rem;}
.kpi {background: #fff; border-radius: 14px; padding: 16px 18px; border: 1px solid #E2E8F0; border-left: 5px solid #2563EB;
      box-shadow: 0 2px 10px rgba(15,23,42,.05); height: 100%;}
.kpi .label {font-size: .78rem; text-transform: uppercase; letter-spacing: .06em; color: #64748B; font-weight: 600;}
.kpi .value {font-size: 1.75rem; font-weight: 700; color: #0B1F3A; line-height: 1.25;}
.kpi .sub {font-size: .78rem; color: #64748B;}
.kpi.warn {border-left-color: #F59E0B;} .kpi.good {border-left-color: #14B8A6;} .kpi.bad {border-left-color: #EF4444;}
.section {font-size: 1.15rem; font-weight: 700; color: #0B1F3A; margin: 22px 0 8px 0; padding-bottom: 6px; border-bottom: 2px solid #DBE6F7;}
.card {background: #fff; border: 1px solid #E2E8F0; border-radius: 14px; padding: 16px 20px; box-shadow: 0 2px 10px rgba(15,23,42,.05);}
.insight {background: #fff; border-radius: 12px; padding: 12px 16px; margin-bottom: 10px; border: 1px solid #E2E8F0; border-left: 5px solid #2563EB;}
.insight.good {border-left-color: #14B8A6;} .insight.warn {border-left-color: #F59E0B;}
.insight .t {font-weight: 700; color: #0B1F3A;} .insight .g {float: right; font-size: .72rem; color: #64748B; text-transform: uppercase;}
.insight .x {color: #334155; margin-top: 2px;}
[data-testid="stSidebar"] .brand {font-size: 1.15rem; font-weight: 700; color: #fff; padding: 4px 0 2px 0;}
[data-testid="stSidebar"] .brandsub {font-size: .78rem; color: #93B4E6; margin-bottom: 8px;}
[data-testid="stSidebar"] hr {border-color: #27467A;}
.stTabs [data-baseweb="tab"] {font-weight: 600;}
div[data-testid="stDataFrame"] {border: 1px solid #E2E8F0; border-radius: 10px;}
</style>
"""

_VER = tuple(int(x) for x in (st.__version__.split(".") + ["0", "0"])[:2])
_NEW_WIDTH_API = _VER >= (1, 50)
PLOTLY_CONFIG = {"displaylogo": False, "toImageButtonOptions": {"format": "png", "scale": 2}}


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def hero(title: str, subtitle: str) -> None:
    st.markdown(f'<div class="hero"><h1>{html.escape(title)}</h1><p>{html.escape(subtitle)}</p></div>', unsafe_allow_html=True)


def section(title: str) -> None:
    st.markdown(f'<div class="section">{html.escape(title)}</div>', unsafe_allow_html=True)


def kpi_card(label: str, value: str, sub: str = "", tone: str = "") -> str:
    return (f'<div class="kpi {tone}"><div class="label">{html.escape(label)}</div>'
            f'<div class="value">{html.escape(value)}</div><div class="sub">{html.escape(sub) or "&nbsp;"}</div></div>')


def kpi_row(items: list[tuple], per_row: int = 4) -> None:
    """items: (label, value, sub[, tone])"""
    for start in range(0, len(items), per_row):
        cols = st.columns(per_row)
        for col, it in zip(cols, items[start:start + per_row]):
            col.markdown(kpi_card(*it), unsafe_allow_html=True)
        st.write("")


def insight_card(item: dict) -> None:
    st.markdown(f'<div class="insight {item["level"]}"><span class="g">{html.escape(item["group"])}</span>'
                f'<div class="t">{html.escape(item["title"])}</div><div class="x">{html.escape(item["text"])}</div></div>',
                unsafe_allow_html=True)


def show_chart(fig, key: str | None = None, missing: str | None = None) -> None:
    """Render a Plotly figure, or an info box when the chart is unavailable."""
    if fig is None:
        st.info(missing or "This chart needs columns that are not available in the current data.")
        return
    if _NEW_WIDTH_API:
        st.plotly_chart(fig, width="stretch", key=key, config=PLOTLY_CONFIG)
    else:
        st.plotly_chart(fig, use_container_width=True, key=key, config=PLOTLY_CONFIG)


def show_df(df: pd.DataFrame, height: int | None = None, **kw) -> None:
    if height is not None:
        kw["height"] = height
    if _NEW_WIDTH_API:
        st.dataframe(df, width="stretch", hide_index=True, **kw)
    else:
        st.dataframe(df, use_container_width=True, hide_index=True, **kw)


def pretty_columns(df: pd.DataFrame) -> pd.DataFrame:
    return df.rename(columns=lambda c: str(c).replace("_", " ").title().replace("Pct", "%").replace("Sku", "SKU"))


def paged_table(df: pd.DataFrame, key: str, page_size: int = 100) -> None:
    """Paginated table - only one page is sent to the browser."""
    from modules.data_analysis import paginate
    total = len(df)
    c1, c2, c3 = st.columns([1, 1, 3])
    size = c1.selectbox("Rows per page", [25, 50, 100, 250, 500], index=[25, 50, 100, 250, 500].index(page_size), key=f"{key}_size")
    pages = max(1, -(-total // size))
    page = c2.number_input("Page", 1, pages, 1, key=f"{key}_page")
    view, _ = paginate(df, int(page), int(size))
    c3.caption(f"Showing rows {((int(page) - 1) * size) + 1:,}-{min(int(page) * size, total):,} of {total:,}" if total else "No rows")
    show_df(view)
