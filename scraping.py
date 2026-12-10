from datetime import datetime

import math
import pandas as pd
import streamlit as st

from database import db
from modules import data_service as ds
from scrapers import SCRAPERS, ScrapeError
from utils.helpers import SCRAPED_DIR, fmt_int, save_dataframe, timestamp, to_csv_bytes, to_excel_bytes
from utils.ui import hero, kpi_row, section, show_df

LABELS = {"books": "📚 Books to Scrape", "ecommerce": "💻 WebScraper.io Test Site", "shop": "🎮 ScrapeMe Shop", "history": "🗂 Results & History"}
DEFAULTS = {"books": dict(all=True, limit=200, details=False), "ecommerce": dict(all=True, limit=150, details=None),
            "shop": dict(all=False, limit=160, details=True)}


def render(ctx):
    hero("Web Scraping", "Collect live product data from three public practice websites - polite, robots.txt-aware, no fabricated data")
    st.caption("Scrapers wait between requests, honour robots.txt and identify themselves. They never bypass CAPTCHAs, logins or anti-bot protection.")
    tabs = st.tabs(list(LABELS.values()))
    for key, tab in zip(SCRAPERS, tabs[:3]):
        with tab:
            _panel(key)
    with tabs[3]:
        _history()


def _panel(key: str):
    cls = SCRAPERS[key]
    d = DEFAULTS[key]
    st.markdown(f"**{cls.source_name}** · `{cls.base_url}` · prices in **{cls.currency}**")
    st.write(cls.description)
    c1, c2, c3 = st.columns([1.2, 1.2, 1])
    scrape_all = c1.checkbox("Scrape all products", value=d["all"], key=f"{key}_all")
    limit = c1.number_input("Max products", 1, 5000, d["limit"], disabled=scrape_all, key=f"{key}_limit")
    if d["details"] is None:
        details = False
        c2.caption("Detail pages are not needed for this site.")
    else:
        details = c2.checkbox("Also open product detail pages", value=d["details"], key=f"{key}_det",
                              help="Adds description and stock count, but needs one extra request per product (slower).")
    delay = c3.slider("Delay between requests (s)", 0.5, 5.0, 1.0, 0.5, key=f"{key}_delay")
    b1, b2, _ = st.columns([1, 1, 3])
    test = b1.button("Test connection", key=f"{key}_test")
    start = b2.button("Start scraping", type="primary", key=f"{key}_start")

    if test:
        with st.spinner("Checking robots.txt and connectivity..."):
            try:
                cls(delay=delay).check_access()
                st.success("Site is reachable and robots.txt permits scraping.")
            except ScrapeError as exc:
                st.error(f"Cannot scrape this site right now: {exc}")
            except Exception as exc:
                st.error(f"Unexpected error: {type(exc).__name__}: {exc}")

    if start:
        _run(key, cls, None if scrape_all else int(limit), details, delay)

    res = st.session_state.get(f"result_{key}")
    if res:
        _show_result(key, res)


def _run(key, cls, max_products, details, delay):
    bar = st.progress(0.0, text="Starting...")
    status = st.empty()

    def cb(done, total, message):
        frac = min(done / total, 1.0) if total else 1 - math.exp(-done / 300)
        bar.progress(max(0.0, min(frac, 1.0)), text=f"{done:,} products · {message}")

    started = datetime.now()
    try:
        scraper = cls(delay=delay)
        result = scraper.scrape(max_products=max_products, fetch_details=details, progress_cb=cb)
    except ScrapeError as exc:
        bar.empty()
        st.error(f"Scraping failed: {exc}")
        st.session_state.pop(f"result_{key}", None)
        return
    except Exception as exc:
        bar.empty()
        st.error(f"Unexpected error while scraping: {type(exc).__name__}: {exc}")
        return
    bar.progress(1.0, text=f"Finished: {len(result.df):,} products")
    paths = save_dataframe(result.df, SCRAPED_DIR, f"{key}_{timestamp()}", excel=True)
    try:
        run_id = db.save_scrape(result.source, result.df, result.started_at, result.finished_at, result.pages, len(result.errors))
    except Exception as exc:
        run_id = None
        st.warning(f"Data was saved to CSV/Excel but not to SQLite: {exc}")
    st.session_state[f"result_{key}"] = {"result": result, "paths": {k: str(v) for k, v in paths.items()}, "run_id": run_id}
    st.rerun()


def _show_result(key, res):
    r = res["result"]
    section("Last run")
    kpi_row([("Products extracted", fmt_int(len(r.df)), r.source, "good"), ("Pages fetched", fmt_int(r.pages), ""),
             ("HTTP requests", fmt_int(r.requests_made), ""), ("Duration", f"{r.seconds:.1f}s", ""),
             ], per_row=4)
    miss = r.df.isna().mean().mul(100).round(1)
    gaps = miss[miss > 0]
    if len(gaps):
        st.caption("Fields the site did not provide (left empty, never invented): " + ", ".join(f"{c} ({v}% empty)" for c, v in gaps.items()))
    if r.errors:
        with st.expander(f"⚠ {len(r.errors)} non-fatal issue(s) during the run"):
            for e in r.errors[:200]:
                st.write("•", e)
    show_df(r.df.head(200))
    st.caption(f"Previewing first 200 of {len(r.df):,} rows. Saved: " + ", ".join(f"`{p}`" for p in res["paths"].values()))
    c1, c2, _ = st.columns([1, 1, 3])
    c1.download_button("⬇ CSV", to_csv_bytes(r.df), f"{key}_products.csv", "text/csv", key=f"{key}_dl_csv")
    c2.download_button("⬇ Excel", to_excel_bytes(r.df), f"{key}_products.xlsx",
                       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key=f"{key}_dl_xlsx")


def _history():
    runs = db.list_runs()
    if runs.empty:
        st.info("No scraping runs yet. Start one in the tabs on the left.")
        return
    section("Run history (SQLite)")
    show_df(runs)
    section("Latest data per website")
    latest = ds.load_scraped_latest(db.db_version())
    if len(latest):
        counts = latest.groupby("source").size().reset_index(name="products")
        show_df(counts)
        c1, c2, _ = st.columns([1, 1, 3])
        out = latest.drop(columns=["run_id"], errors="ignore")
        c1.download_button("⬇ All latest (CSV)", to_csv_bytes(out), "scraped_latest.csv", "text/csv")
        if c2.button("Prepare Excel"):
            st.session_state["hist_xlsx"] = to_excel_bytes(out)
        if st.session_state.get("hist_xlsx"):
            c2.download_button("⬇ Excel", st.session_state["hist_xlsx"], "scraped_latest.xlsx",
                               "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    with st.expander("Danger zone"):
        if st.checkbox("I understand this deletes all scraped history from the SQLite database (CSV/Excel files stay on disk)"):
            if st.button("Clear scraped history"):
                db.clear_scrapes()
                for k in list(st.session_state):
                    if k.startswith("result_"):
                        del st.session_state[k]
                st.rerun()
