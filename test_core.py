import io
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from modules import data_analysis as da
from modules import data_cleaning as dc
from modules import dataset_loader as dl
from modules import insights as ins
from modules import reports
from modules import visualization as viz
from utils.helpers import to_csv_bytes, to_excel_bytes, unique_path

REAL = Path(__file__).resolve().parent.parent / "data" / "uploaded" / "products-100000.csv"
needs_real = pytest.mark.skipif(not REAL.exists(), reason="uploaded 100K dataset not present")


@pytest.fixture(scope="module")
def real_raw():
    return dl.load_dataset(REAL)


@pytest.fixture(scope="module")
def real_df(real_raw):
    clean, _ = dc.clean_dataframe(real_raw, "products-100000")
    return da.add_derived(dc.merge_datasets([clean]), 50)


# ------------------------------------------------------------ real 100K dataset
@needs_real
def test_large_dataset_loads_detects_count_and_is_fast(real_raw):
    t = time.time()
    raw = dl.load_dataset(REAL)
    clean, rep = dc.clean_dataframe(raw, "x")
    df = da.add_derived(dc.merge_datasets([clean]), 50)
    assert time.time() - t < 10
    assert len(raw) == sum(1 for _ in open(REAL, encoding="utf-8")) - 1 == len(df)  # count is detected, not hard-coded
    assert list(raw.columns) == ["sku", "product_name", "category", "cost", "price", "stock", "rating", "discontinued"]
    assert rep["rows_in"] == rep["rows_out"] == 100_000


@needs_real
def test_cleaning_is_memory_efficient_and_does_not_touch_original(real_raw):
    snapshot = real_raw.copy()
    clean, _ = dc.clean_dataframe(real_raw, "x")
    pd.testing.assert_frame_equal(real_raw, snapshot)
    assert dl.memory_mb(clean) < dl.memory_mb(real_raw)


@needs_real
def test_kpis_match_pandas_ground_truth(real_raw, real_df):
    k = da.kpis(real_df)
    assert k["total_products"] == len(real_raw)
    assert k["avg_price"] == pytest.approx(real_raw["price"].mean())
    assert k["avg_rating"] == pytest.approx(real_raw["rating"].mean())
    assert k["total_stock"] == int(real_raw["stock"].sum())
    assert k["discontinued"] == int(real_raw["discontinued"].sum())
    assert k["active"] == int((~real_raw["discontinued"]).sum())
    assert k["avg_margin_pct"] == pytest.approx(((real_raw.price - real_raw.cost) / real_raw.price * 100).mean())
    assert k["negative_profit_products"] == int((real_raw.price < real_raw.cost).sum()) == 0


@needs_real
def test_category_stats_sum_and_values(real_raw, real_df):
    cs = da.category_stats(real_df)
    assert cs["products"].sum() == len(real_raw)
    manual = real_raw.groupby("category")["price"].mean()
    for row in cs.itertuples():
        assert row.avg_price == pytest.approx(manual[row.category])


@needs_real
def test_filters_match_manual_masks_and_are_fast(real_raw, real_df):
    full_p, full_r = (real_df.price.min(), real_df.price.max()), (real_df.rating.min(), real_df.rating.max())
    t = time.time()
    f = da.apply_filters(real_df, ["Audio", "Decor"], (20, 150), (3.0, 4.5), ["In stock"], None, full_p, full_r)
    assert time.time() - t < 1
    m = real_raw
    manual = m[m.category.isin(["Audio", "Decor"]) & m.price.between(20, 150) & m.rating.between(3.0, 4.5) & (m.stock > 50) & (~m.discontinued)]
    assert len(f) == len(manual)
    assert len(da.apply_filters(real_df, None, full_p, full_r, None, None, full_p, full_r)) == len(real_df)  # untouched sliders keep all rows


@needs_real
def test_availability_status_rules(real_raw, real_df):
    vc = real_df["availability_status"].value_counts()
    assert vc["Discontinued"] == int(real_raw.discontinued.sum())
    active = real_raw[~real_raw.discontinued]
    assert vc["Out of stock"] == int((active.stock == 0).sum())
    assert vc["Low stock"] == int(((active.stock > 0) & (active.stock <= 50)).sum())


@needs_real
def test_search_pagination_top_n(real_df):
    assert len(da.search_products(real_df, "SKU-30001")) == 1
    assert len(da.search_products(real_df, "")) == len(real_df)
    assert da.search_products(real_df, "zzzz-no-match").empty
    page, pages = da.paginate(real_df, 3, 100)
    assert len(page) == 100 and pages == 1000
    assert da.paginate(real_df, 10_000, 100)[0].shape[0] == 100       # page is clamped
    t10 = da.top_n(real_df, "price", 10)
    assert len(t10) == 10 and t10["price"].is_monotonic_decreasing and t10["price"].iloc[0] == real_df["price"].max()


@needs_real
def test_all_charts_build_on_100k(real_df):
    for name in ["category_bar", "price_histogram", "rating_distribution", "cost_vs_price", "stock_availability",
                 "discontinued_vs_active", "website_comparison", "category_avg_price", "profitability"]:
        fig = getattr(viz, name)(real_df)
        assert fig is not None and len(fig.data) > 0, name
    assert len(viz.top10_comparison(real_df, "price").data) == 2
    assert viz.top10_comparison(real_df, "rating") is not None
    sc = viz.cost_vs_price(real_df)
    assert max(len(t.x) for t in sc.data) <= viz.MAX_SCATTER_POINTS     # scatter is sampled
    png = viz.fig_to_png_bytes(viz.static_summary_figure(real_df))
    assert png[:8] == b"\x89PNG\r\n\x1a\n"


@needs_real
def test_insights_and_excel_report(real_df):
    items = ins.generate_insights(real_df, 50)
    titles = {i["title"] for i in items}
    assert {"Most expensive product", "Lowest-priced product", "Low-stock products", "Products sold below cost"} <= titles
    top = next(i for i in items if i["title"] == "Most expensive product")
    assert f"{real_df.price.max():,.2f}" in top["text"]
    sheets = reports.build_report_sheets(real_df, 50)
    xlsx = reports.build_excel_report(real_df, 50)
    back = pd.read_excel(io.BytesIO(xlsx), sheet_name=None)
    assert set(back) == set(sheets) and "Category stats" in back


# ------------------------------------------------------------------ messy data
def _messy():
    return pd.DataFrame({
        "Product ID": ["A1", "A2", "A2", "A3", "A4", None],
        "Title": ["  Lamp  ", "Desk", "Desk", "Chair", "Rug", "Mug"],
        "Product Category": [" furniture ", "OFFICE", "OFFICE", None, "decor  items", "kitchen"],
        "Unit Cost": ["10", "$20.50", "20.5", "-5", "abc", "3"],
        "Selling Price": ["$1,234.50", "40", "40", "0", "15", "9"],
        "Qty": [5, 0, 0, -3, 2.6, 7],
        "Stars": [4.5, 7, 7, 3, None, 5],
        "Is Discontinued": ["Yes", "no", "no", "TRUE", "maybe", "0"],
    })


def test_messy_cleaning_rules_and_report():
    raw = _messy()
    snapshot = raw.copy()
    clean, rep = dc.clean_dataframe(raw, "messy")
    pd.testing.assert_frame_equal(raw, snapshot)                       # original untouched
    assert {"sku", "product_name", "category", "cost", "price", "stock", "rating", "discontinued"} <= set(clean.columns)
    assert rep["duplicates_removed"] == 1 and len(clean) == 5          # duplicate A2 dropped (row with sku None kept)
    assert clean.loc[clean.sku == "A1", "price"].iloc[0] == 1234.50    # currency string parsed
    assert clean.loc[clean.sku == "A1", "product_name"].iloc[0] == "Lamp"
    assert set(clean["category"].astype(str)) == {"Furniture", "Office", "Uncategorized", "Decor Items", "Kitchen"}
    assert rep["invalid_price"] == 1 and rep["invalid_cost"] == 1 and rep["invalid_rating"] == 2 and rep["invalid_stock"] == 1   # rating 7 sits on A2 and its duplicate: validation counts input rows
    a3 = clean[clean.sku == "A3"].iloc[0]
    assert pd.isna(a3.price) and pd.isna(a3.cost) and pd.isna(a3.stock)  # invalid -> missing, never guessed
    assert clean.loc[clean.sku == "A4", "stock"].iloc[0] == 3 and rep["stock_rounded"] == 1
    assert clean.loc[clean.sku == "A1", "discontinued"].iloc[0] is True or bool(clean.loc[clean.sku == "A1", "discontinued"].iloc[0])
    assert pd.isna(clean.loc[clean.sku == "A4", "discontinued"].iloc[0]) and rep["unparseable_discontinued"] == 1


def test_missing_strategies_and_keep_duplicates():
    clean, rep = dc.clean_dataframe(_messy(), "m", drop_duplicates=False)
    assert rep["duplicates_found"] == 1 and rep["duplicates_removed"] == 0 and len(clean) == 6
    dropped, rep2 = dc.clean_dataframe(_messy(), "m", missing_strategy="drop_missing_price")
    assert dropped["price"].notna().all() and rep2["rows_dropped_missing"] >= 1
    with pytest.raises(ValueError):
        dc.clean_dataframe(_messy(), "m", missing_strategy="nonsense")


def test_merge_different_schemas_and_graceful_disable():
    a, _ = dc.clean_dataframe(pd.DataFrame({"sku": ["1", "2"], "price": [10, 20], "cost": [5, 8], "category": ["x", "y"]}), "A")
    b, _ = dc.clean_dataframe(pd.DataFrame({"name": ["n1"], "price": [3.5], "rating": [4]}), "B", origin="scraped")
    m = da.add_derived(dc.merge_datasets([a, b]), 10)
    assert len(m) == 3 and set(m["source"].astype(str)) == {"A", "B"}
    assert m["profit"].notna().sum() == 2                                 # profit only where cost exists
    nocost = da.add_derived(dc.merge_datasets([b]), 10)
    assert viz.profitability(nocost) is None and viz.cost_vs_price(nocost) is None
    assert da.mixed_currency_note(m) is None


# --------------------------------------------------------------- invalid / empty
def test_invalid_empty_and_unsupported_files(tmp_path):
    with pytest.raises(dl.DatasetError):
        dl.load_dataset(io.BytesIO(b""), "empty.csv")
    with pytest.raises(dl.DatasetError):
        dl.load_dataset(io.BytesIO(b"a,b,c\n"), "header_only.csv")
    with pytest.raises(dl.DatasetError):
        dl.load_dataset(io.BytesIO(b"hello"), "notes.txt")
    with pytest.raises(dl.DatasetError):
        dl.load_dataset(io.BytesIO(b"this is not a zip"), "fake.xlsx")
    with pytest.raises(dl.DatasetError):
        dl.load_dataset(tmp_path / "missing.csv")
    semi = dl.load_dataset(io.BytesIO(b"a;b;c\n1;2;3\n4;5;6\n"), "semi.csv")
    assert semi.shape == (2, 3)
    latin = dl.load_dataset(io.BytesIO("name,price\ncafé,3\n".encode("latin-1")), "latin.csv")
    assert latin.shape == (1, 2)


def test_excel_roundtrip_and_upload_never_overwrites(tmp_path):
    df = pd.DataFrame({"sku": ["1", "2"], "price": [1.5, 2.5]})
    xlsx = tmp_path / "t.xlsx"
    xlsx.write_bytes(to_excel_bytes(df))
    pd.testing.assert_frame_equal(dl.load_dataset(xlsx), df)
    assert dl.load_dataset(io.BytesIO(xlsx.read_bytes()), "t.xlsx").shape == (2, 2)
    p1 = unique_path(tmp_path, "t.xlsx")
    assert p1.name == "t_1.xlsx" and xlsx.exists()
    csv_back = pd.read_csv(io.BytesIO(to_csv_bytes(df)))
    pd.testing.assert_frame_equal(csv_back.astype({"sku": str}), df)


def test_empty_frames_do_not_crash_analytics():
    empty = da.add_derived(dc.merge_datasets([]), 50)
    assert da.kpis(empty)["total_products"] == 0
    assert da.category_stats(empty).empty and da.source_stats(empty).empty and da.stock_status_counts(empty).empty
    assert da.price_summary(empty) is None and da.top_n(empty, "price").empty
    assert ins.generate_insights(empty)[0]["title"] == "No data"
    assert viz.category_bar(empty) is None and viz.static_summary_figure(empty) is None
    assert reports.build_excel_report(empty, 50)  # still produces a valid (insights-only) workbook


def test_dataset_profiling_functions():
    raw = pd.DataFrame({"sku": ["a", "a", "b"], "cat": ["Toys ", "toys", "Toys"], "v": [1, 1, None]})
    assert dl.duplicate_report(raw)["id_duplicates"] == 1
    inc = dl.inconsistency_report(raw)
    assert inc.loc[inc.column == "cat", "case/spacing variants"].iloc[0] == 1
    info = dl.column_info(raw)
    assert info.loc[info.column == "v", "missing"].iloc[0] == 1
    common = dl.find_common_columns({"A": pd.DataFrame(columns=["sku", "price"]), "B": pd.DataFrame(columns=["SKU", "name"])})
    assert common["all"] == ["sku"]


def test_trend_requires_real_history():
    one_day = pd.DataFrame({"scraped_date": ["2026-01-01"] * 2, "price": [1, 2], "source": ["S"] * 2})
    assert da.price_trend(one_day) is None and viz.price_trend_chart(None) is None
    two_days = pd.DataFrame({"scraped_date": ["2026-01-01", "2026-01-02"], "price": [1, 3], "source": ["S", "S"]})
    t = da.price_trend(two_days)
    assert list(t["avg_price"]) == [1, 3] and viz.price_trend_chart(t) is not None
