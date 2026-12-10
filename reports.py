"""Excel / Markdown report builders for the Insights & Reports page."""
from __future__ import annotations

import pandas as pd

from . import data_analysis as da
from . import insights as ins
from utils.helpers import to_excel_bytes

MAX_DETAIL_ROWS = 5000


def build_report_sheets(df: pd.DataFrame, low_stock_threshold: int = 50) -> dict[str, pd.DataFrame]:
    """Aggregated analysis sheets (never the full 100K rows - use the CSV export for that)."""
    sheets: dict[str, pd.DataFrame] = {}
    insight_list = ins.generate_insights(df, low_stock_threshold)
    sheets["Insights"] = ins.insights_to_frame(insight_list)
    k = da.kpis(df)
    sheets["KPIs"] = pd.DataFrame({"metric": list(k.keys()), "value": list(k.values())})
    for name, frame in (
        ("Category stats", da.category_stats(df)),
        ("Source stats", da.source_stats(df)),
        ("Price segments", da.segment_table(df, "price_segment")),
        ("Rating bands", da.segment_table(df, "rating_band")),
        ("Stock status", da.stock_status_counts(df)),
        ("Top 10 priced", da.top_n(df, "price", 10, tie_break=None)),
        ("Top 10 rated", da.top_n(df, "rating", 10)),
        ("Low stock (max 5000)", da.low_stock(df, low_stock_threshold).head(MAX_DETAIL_ROWS)),
        ("Negative profit (max 5000)", da.negative_profit(df).head(MAX_DETAIL_ROWS)),
    ):
        if frame is not None and len(frame):
            sheets[name] = frame
    return {k: v for k, v in sheets.items() if len(v)}


def build_excel_report(df: pd.DataFrame, low_stock_threshold: int = 50) -> bytes:
    return to_excel_bytes(build_report_sheets(df, low_stock_threshold))
