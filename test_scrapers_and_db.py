from datetime import datetime

import pandas as pd
import pytest
import requests

from database import db
from scrapers import SCRAPE_COLUMNS, BooksScraper, EcommerceScraper, ScrapeError, ShopScraper
from scrapers.base import parse_price
from tests import fakes as F


def make(cls, routes, **kw):
    base = cls.base_url
    host = base.split("/")[0] + "//" + base.split("/")[2]
    routes = {f"{host}/robots.txt": F.ok(F.ROBOTS_ALLOW), **routes}
    return cls(delay=0, session=F.FakeSession(routes), **kw)


def test_parse_price():
    assert parse_price("£51.77") == 51.77 and parse_price("$1,239.20") == 1239.2 and parse_price("Â£10") == 10.0
    assert parse_price("free") is None and parse_price(None) is None


# --------------------------------------------------------------------- books
def books_routes():
    b = "https://books.toscrape.com/"
    return {b: F.ok(F.BOOKS_HOME),
            b + "catalogue/category/books/travel_2/index.html": F.ok(F.BOOKS_TRAVEL_P1),
            b + "catalogue/category/books/travel_2/page-2.html": F.ok(F.BOOKS_TRAVEL_P2),
            b + "catalogue/category/books/mystery_3/index.html": F.ok(F.BOOKS_MYSTERY)}


def test_books_scraper_pagination_categories_and_fields():
    res = make(BooksScraper, books_routes()).scrape()
    df = res.df
    assert list(df.columns) == SCRAPE_COLUMNS and len(df) == 4         # 2 + 1 (page 2) + 1; broken card skipped
    assert set(df.category) == {"Travel", "Mystery"}
    row = df[df.product_name == "It's Only the Himalayas"].iloc[0]
    assert row.price == 45.17 and row.rating == 2 and row.currency == "GBP" and row.sku == "BOOKS-981"
    assert df[df.product_name == "Full Moon"].iloc[0].rating == 5 and "Out of stock" in df[df.product_name == "Full Moon"].iloc[0].availability
    assert any("broken" in e or "skipped" in e for e in res.errors)    # missing fields are reported, not invented
    assert res.pages == 4 and df.scraped_date.nunique() == 1 and (df.source == "Books to Scrape").all()


def test_books_limits_and_detail_pages():
    res = make(BooksScraper, books_routes(), ).scrape(max_products=2)
    assert len(res.df) == 2
    routes = books_routes()
    for u in list(routes):
        pass
    routes["https://books.toscrape.com/catalogue/it's-only-the-himalayas_981/index.html"] = F.ok(F.BOOK_DETAIL)
    routes["https://books.toscrape.com/catalogue/full-moon_980/index.html"] = F.ok(F.BOOK_DETAIL)
    res = make(BooksScraper, routes).scrape(max_products=2, fetch_details=True)
    r = res.df.iloc[0]
    assert r.stock == 22 and "mountains" in r.description


def test_progress_callback_is_called():
    seen = []
    make(BooksScraper, books_routes()).scrape(progress_cb=lambda d, t, m: seen.append((d, t, m)))
    assert seen and seen[-1][0] == 4 and "Done" in seen[-1][2]


# ---------------------------------------------------------------- webscraper.io
def wsio_routes():
    b = F.WSIO_BASE
    return {f"{b}/computers": F.ok(F.WSIO_TOP.format(top="computers", sub="laptops")),
            f"{b}/phones": F.ok("<html><body></body></html>"),
            f"{b}/computers/laptops": F.ok(F.WSIO_LIST_P1),
            f"{b}/computers/laptops?page=2": F.ok(F.WSIO_LIST_P2)}


def test_ecommerce_scraper_discovery_pagination_ratings():
    res = make(EcommerceScraper, wsio_routes()).scrape()
    df = res.df
    assert len(df) == 3 and set(df.category) == {"Computers / Laptops"}
    p = df[df.product_name == "Packard 255 G2"].iloc[0]
    assert p.price == 416.99 and p.rating == 3 and p.reviews == 2 and p.sku == "WSIO-31" and p.currency == "USD"
    q = df[df.product_name == "Aspire E1-510"].iloc[0]
    assert q.price == 1306.99 and pd.isna(q.rating)                   # missing rating stays missing
    assert df.availability.isna().all() and df.stock.isna().all()


# ------------------------------------------------------------------ scrapeme
def shop_routes():
    s = F.SHOP_BASE
    return {s: F.ok(F.SHOP_P1), s + "page/2/": F.ok(F.SHOP_P2), s + "Bulbasaur/": F.ok(F.SHOP_DETAIL)}


def test_shop_scraper_listing_and_details():
    res = make(ShopScraper, shop_routes()).scrape()
    assert list(res.df.product_name) == ["Bulbasaur", "Ivysaur", "Venusaur"] and list(res.df.price) == [63.0, 87.0, 105.0]
    assert res.df.sku.tolist() == ["SHOP-Bulbasaur", "SHOP-Ivysaur", "SHOP-Venusaur"]
    res = make(ShopScraper, shop_routes()).scrape(max_products=1, fetch_details=True)
    r = res.df.iloc[0]
    assert r.stock == 45 and r.category == "Pokemon / Seed" and r.sku == "SHOP-4391" and "napping" in r.description


# ---------------------------------------------------------------- error handling
def test_network_down_raises_readable_error():
    s = BooksScraper(delay=0, session=F.FakeSession({"https://books.toscrape.com/robots.txt": F.NETWORK_DOWN}))
    with pytest.raises(ScrapeError, match="unreachable"):
        s.scrape()
    with pytest.raises(ScrapeError, match="unreachable"):
        BooksScraper(delay=0, session=F.FakeSession({"https://books.toscrape.com/robots.txt": F.NETWORK_DOWN})).check_access()


def test_robots_disallow_is_respected_and_nothing_fetched():
    sess = F.FakeSession({"https://books.toscrape.com/robots.txt": F.ok(F.ROBOTS_DENY), "https://books.toscrape.com/": F.ok(F.BOOKS_HOME)})
    with pytest.raises(ScrapeError, match="robots.txt"):
        BooksScraper(delay=0, session=sess).scrape()
    assert sess.calls == ["https://books.toscrape.com/robots.txt"]
    sess = F.FakeSession({"https://books.toscrape.com/robots.txt": F.FakeResponse(403)})
    with pytest.raises(ScrapeError):
        BooksScraper(delay=0, session=sess).scrape()


def test_retry_then_success_and_permanent_failure(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    routes = books_routes()
    routes["https://books.toscrape.com/"] = [F.FakeResponse(503), requests.Timeout("slow"), F.ok(F.BOOKS_HOME)]
    assert len(make(BooksScraper, routes).scrape().df) == 4
    routes["https://books.toscrape.com/"] = F.FakeResponse(500)
    with pytest.raises(ScrapeError, match="after 3 attempts"):
        make(BooksScraper, routes).scrape()


def test_partial_failure_keeps_good_data_and_reports_errors(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    routes = books_routes()
    routes["https://books.toscrape.com/catalogue/category/books/mystery_3/index.html"] = F.FakeResponse(404)
    res = make(BooksScraper, routes).scrape()
    assert len(res.df) == 3 and any("Mystery" in e for e in res.errors)


def test_site_reachable_but_structure_changed_gives_error_not_fake_rows():
    routes = {"https://books.toscrape.com/": F.ok("<html><body>redesigned</body></html>")}
    with pytest.raises(ScrapeError, match="no category links"):
        make(BooksScraper, routes).scrape()
    routes = {F.SHOP_BASE: F.ok("<html><body><p>new layout</p></body></html>")}
    with pytest.raises(ScrapeError, match="no products could be extracted"):
        make(ShopScraper, routes).scrape()


def test_real_network_failure_path_is_clean():
    """Hits the real network: passes either way (success when online, ScrapeError when offline) - never a crash."""
    try:
        res = BooksScraper(delay=0.2, timeout=5, retries=1).scrape(max_products=3)
        assert 0 < len(res.df) <= 3
    except ScrapeError as exc:
        assert str(exc)


# ---------------------------------------------------------------------- SQLite
@pytest.fixture()
def tmpdb(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr("utils.helpers.DB_DIR", tmp_path)
    return tmp_path


def _frame(source, price, date):
    df = pd.DataFrame({c: [None, None] for c in SCRAPE_COLUMNS})
    df["source"], df["price"], df["scraped_date"], df["product_name"] = source, price, date, ["a", "b"]
    return df


def test_db_runs_latest_and_history(tmpdb):
    assert db.load_latest_scrapes().empty and db.list_runs().empty
    now = datetime.now()
    db.save_scrape("S1", _frame("S1", [1.0, 2.0], "2026-01-01"), now, now, 2, 0)
    db.save_scrape("S1", _frame("S1", [3.0, 4.0], "2026-01-02"), now, now, 2, 1)
    db.save_scrape("S2", _frame("S2", [9.0, 9.0], "2026-01-02"), now, now, 1, 0)
    latest = db.load_latest_scrapes()
    assert sorted(latest.source.unique()) == ["S1", "S2"] and len(latest) == 4
    assert sorted(latest[latest.source == "S1"].price) == [3.0, 4.0]       # only the newest run per source
    assert len(db.load_history()) == 6 and len(db.list_runs()) == 3
    from modules import data_analysis as da
    assert da.price_trend(db.load_history()) is not None                   # real history -> trend available
    db.clear_scrapes()
    assert db.load_latest_scrapes().empty
