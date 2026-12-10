"""End-to-end UI tests using Streamlit's AppTest (runs the real app script headlessly)."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent.parent
needs_real = pytest.mark.skipif(not (ROOT / "data/uploaded/products-100000.csv").exists(), reason="dataset missing")


def fresh() -> AppTest:
    return AppTest.from_file(str(ROOT / "app.py"), default_timeout=180).run()


def goto(at, page):
    at.sidebar.radio[0].set_value(page).run()
    return at


def test_app_starts_and_all_pages_render():
    at = fresh()
    assert not at.exception
    for page in at.sidebar.radio[0].options:
        goto(at, page)
        assert not at.exception, (page, [e.value for e in at.exception])


@needs_real
def test_filter_changes_caption_and_home_kpis():
    at = fresh()
    assert any("100,000" in c.value for c in at.sidebar.caption)
    cat = next(m for m in at.sidebar.multiselect if m.label == "Category")
    cat.set_value(["Audio"]).run()
    assert not at.exception
    assert any("10,436 of 100,000" in c.value for c in at.sidebar.caption)
    assert any("10,436" in m.value for m in at.markdown)               # Total products KPI updated


@needs_real
def test_pages_respect_filters_without_errors():
    at = fresh()
    next(m for m in at.sidebar.multiselect if m.label == "Category").set_value(["Decor", "Audio"]).run()
    for page in ("📈 Product Analysis", "📊 Data Visualization", "💡 Insights & Reports"):
        goto(at, page)
        assert not at.exception, page


@needs_real
def test_empty_filter_result_is_handled():
    at = fresh()
    stat = next(m for m in at.sidebar.multiselect if m.label == "Availability")
    stat.set_value(["Out of stock"]).run()
    next(m for m in at.sidebar.multiselect if m.label == "Category").set_value(["Audio"]).run()
    for page in ("📈 Product Analysis", "📊 Data Visualization", "💡 Insights & Reports"):
        goto(at, page)
        assert not at.exception, page


def test_scraping_page_buttons_show_result_or_clean_error():
    at = goto(fresh(), "🌐 Web Scraping")
    btn = next(b for b in at.button if b.label == "Test connection")
    btn.click().run()
    assert not at.exception
    assert at.success or at.error        # online -> success; offline -> readable error message
