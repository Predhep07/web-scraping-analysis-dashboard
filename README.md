# Automated Web Scraping and Large-Scale Product Data Analysis Dashboard

A Streamlit application that combines **uploaded product datasets (100,000+ rows)** with **live data scraped from three
public practice websites**, cleans and validates it, runs exploratory and advanced analytics, draws interactive charts,
generates data-driven insights and exports reports.

## Install & run (Windows + VS Code)

1. Install **Python 3.10+** from python.org (tick *Add python.exe to PATH*).
2. Unzip the project, then in VS Code: **File → Open Folder → `Web_Scraping_Analysis`**.
3. Open a terminal (**Terminal → New Terminal**, PowerShell) and run:

```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

If PowerShell blocks activation: `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`, then activate again.
Shortcut: double-click `run_app.bat`. The app opens at <http://localhost:8501>.

Run the tests: `python -m pytest tests -q`

## Using the app
| Page | What it does |
|---|---|
| Home Dashboard | KPI cards (products, datasets, scraped, avg price/rating, stock, active/discontinued), overview charts |
| Dataset Management | Upload CSV/Excel, preview, column info, missing/duplicate/inconsistency analysis, cleaning, download |
| Web Scraping | Three scrapers with progress, counts, preview, error handling, CSV + Excel export, SQLite history |
| Product Analysis | Search, pricing & profit, low stock, segments, category performance, product comparison, website comparison, trends |
| Data Visualization | 10 interactive Plotly charts + a static Matplotlib overview (PNG download) |
| Insights & Reports | Automatic findings; Markdown / CSV / Excel report export |

Sidebar filters (category, price range, rating, availability, source) drive every metric and chart.
Your original files are copied into `data/uploaded/` and **never modified or overwritten** (duplicates get `_1`, `_2` suffixes).
The provided `products-100000.csv` is already in `data/uploaded/`.

## Project structure
```
app.py                  Streamlit entry point (sidebar, global filters, routing)
views/                  one module per page
scrapers/               base.py (robots.txt, retries, rate limit) + books / ecommerce / shop scrapers
modules/                dataset_loader, data_cleaning, data_analysis, visualization, insights, reports, data_service (cache)
database/db.py          SQLite persistence of scrape runs + history
utils/                  helpers.py (paths, exports), ui.py (theme/components)
data/{uploaded,scraped,processed}   inputs / scraped exports / cleaned exports
tests/                  35 pytest tests (core, scrapers, SQLite, UI)
docs/PROJECT_REPORT.md  full documentation + internship report structure
```

## Scraped websites
| Site | Fields | Notes |
|---|---|---|
| books.toscrape.com | name, price (GBP), rating, availability, category; optional detail pages: description, stock | 50 categories, pagination |
| webscraper.io static e-commerce | name, price (USD), description, rating, reviews, category | `?page=N` pagination; publishes no stock |
| scrapeme.live/shop | name, price (GBP); detail pages: description, stock, SKU, category | 755 products / 48 pages; detail pages need 1 request per product |

Fields a site does not provide are left empty - nothing is invented. Prices are kept in each site's own currency and are
**not converted**; the app warns whenever averages would mix currencies.

## Design decisions worth knowing
* **Uploaded data schema is detected, not assumed.** Column names are standardised (aliases such as `title`→`product_name`); analyses whose columns are missing are disabled.
* **Cleaning never guesses.** Invalid prices (≤0), ratings outside 0–5, negative stock become *missing*, never replaced. Duplicates are detected by `sku`.
* **Availability status**: uploaded inventory uses `stock` (0 = out, ≤ threshold = low); scraped rows use the site's availability text; discontinued overrides both.
* **Price segments** are percentile-based *within each source*, so different currencies stay comparable.
* **Performance**: categorical dtypes (8.4 → 5.6 MB), cached loading/merging, vectorised boolean-mask filters (~4 ms on 100K rows), paginated tables, histograms pre-binned with NumPy, scatter sampled to 5,000 points.
* **ID columns** (sku, id, upc…) are read as text so leading zeros survive.

## Limitations
* Live scraping depends on the three sites staying online and keeping their HTML structure; if a layout changes the scraper reports an error rather than returning wrong data.
* Excel uploads: only the first sheet is read. Excel export is limited to 1,048,575 rows.
* Trend analysis needs scrapes from at least two different dates.
* Cross-currency comparison is not converted (no exchange-rate source is used).

## Future enhancements
Currency conversion, scheduled scraping, additional sites, price-change alerts, user-defined column mapping UI, PDF reports, authentication.
