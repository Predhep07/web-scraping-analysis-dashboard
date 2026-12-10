# Internship Project Report - Automated Web Scraping and Large-Scale Product Data Analysis Dashboard

## 1. Problem statement
Businesses hold large product catalogues (here 100,000 SKUs) and need to compare them with market data published on
websites. Collecting that data by hand is slow and error-prone, raw exports contain inconsistencies, and results are hard to
explore without interactive tools. This project automates collection, cleaning, analysis and reporting in one dashboard.

## 2. Objectives
1. Ingest CSV/Excel datasets of 100K+ records efficiently.
2. Scrape three websites responsibly (robots.txt, rate limits) into a common schema.
3. Clean and validate data without inventing values.
4. Perform EDA and advanced analytics (profit, margin, stock, segmentation, source comparison, trends).
5. Present results through interactive charts and a filterable dashboard.
6. Generate automatic insights and downloadable reports.

## 3. Existing system
Manual copy-paste or one-off scripts; spreadsheets that struggle beyond tens of thousands of rows; separate tools for scraping,
cleaning and charting; no unified view of internal and external prices.

## 4. Proposed system
One Streamlit application with modular back-end: loaders → cleaning → merge → analytics → visualisation/insights/reports,
with SQLite storing scrape history. Every filter recomputes all KPIs and charts.

## 5. System architecture
```
 CSV/Excel upload ──► dataset_loader ──► data_cleaning ─┐
                                                         ├─► merge (unified schema) ─► data_analysis ─► visualization
 3 scrapers ► base (robots, retry, delay) ─► SQLite ─────┘                                  │              insights / reports
                                                                                       Streamlit views (6 pages) + sidebar filters
```
Data flow: originals in `data/uploaded` (read-only) → cleaned copy in memory (cached) → merged frame with derived columns
(profit, margin %, price segment, rating band, availability status) → filtered view → pages.

## 6. Module descriptions
| Module | Responsibility |
|---|---|
| `modules/dataset_loader.py` | Safe CSV/Excel loading (encoding + delimiter fallback, ID columns as text), profiling (types, missing, duplicates, inconsistencies, common columns) |
| `modules/data_cleaning.py` | Column standardisation/aliases, trimming, category normalisation, numeric/boolean conversion, validation, de-duplication, missing strategies, merge, memory optimisation, cleaning report |
| `modules/data_analysis.py` | Derived columns, KPIs, category/source stats, price summary, histograms, segments, top-N, low stock, negative profit, correlations, trends, search, filters, pagination |
| `modules/visualization.py` | 10 Plotly charts + trend chart + Matplotlib static overview |
| `modules/insights.py`, `reports.py` | Data-driven findings; Markdown/CSV/Excel exports |
| `modules/data_service.py` | Streamlit caching layer |
| `scrapers/*` | `BaseScraper` (robots.txt, retries, back-off, delay, progress, partial-failure handling) and one module per site |
| `database/db.py` | SQLite run log + scraped rows + history |
| `views/*`, `app.py`, `utils/ui.py` | UI pages, sidebar filters, theme |

## 7. Technologies
Python, Pandas, NumPy, Requests, BeautifulSoup, Plotly, Matplotlib, Streamlit, SQLite, OpenPyXL, pytest.

## 8. Dataset description (`products-100000.csv`, inspected before development)
* 100,000 rows × 8 columns, 5.6 MB: `sku` (text, unique, SKU-30001 … SKU-130000), `product_name` (16 distinct names), `category` (7: Furniture 20,501; Decor 17,145; Kitchen 13,884; Lighting 13,864; Textiles 13,800; Audio 10,436; Office 10,370), `cost` (4.00-90.00), `price` (6.45-287.68), `stock` (0-850), `rating` (2.6-5.0, one decimal), `discontinued` (True 7,923 / False 92,077).
* Quality: 0 missing values, 0 duplicate rows, 0 duplicate SKUs, no whitespace/case problems, no product priced below cost (margins 37.5-68.8%).
* Observations: `product_name` is not a unique identifier (SKU is); 2,104 products tie at rating 5.0; category averages (price, rating, margin) are nearly identical, so category differences are small - the insights state this instead of overstating it.

## 9. Implementation details
* Cleaning is non-destructive (works on a copy) and reports every change count. Invalid values become missing, never guessed.
* Availability status: uploaded → numeric stock vs threshold; scraped → site text; discontinued overrides.
* Scrapers: robots.txt fetched first (401/403 = disallow, 404 = allow, 5xx = abort); retries with exponential back-off, 429 handling, configurable delay (≥0.5 s); encoding repair for "£"; partial failures recorded while good rows are kept; zero extracted rows raises an error.
* Performance: categorical dtypes, cached shared read-only frame (`cache_resource`), mask-based filtering, pre-binned histograms, sampled scatter, paginated tables.

## 10. Testing (actually executed)
35 pytest tests, all passing under pandas 3.0.6 and pandas 2.2.3:
* 100K dataset: load/clean/derive < 10 s; KPIs, category stats, filters and availability counts match independent pandas calculations; all charts build; scatter sampling; PNG export; Excel report round-trip.
* Messy data: currency strings, whitespace/case, duplicates, invalid ranges, boolean variants, alias columns; original untouched.
* Edge cases: empty/header-only/corrupt/unsupported files, semicolon & Latin-1 CSV, empty frames in every analytic and chart.
* Scrapers (mock HTTP using markup modelled on the sites' verified structure): fields, pagination, limits, detail pages, retries, 429/5xx, robots disallow, network-down error, partial failure, changed-HTML error.
* SQLite: runs, latest-per-source, history, trend.
* UI (Streamlit AppTest): startup, all six pages, filters changing KPIs, empty filter result, scraping button.

**Not verified in the build environment:** live scraping of the three sites (the development sandbox had no outbound internet).
Site reachability and HTML structure were confirmed through a separate page fetch, but you should run each scraper once on your own machine
and report any selector mismatch. Visual appearance (theme/CSS) and the browser file-upload widget were also not exercised headlessly.

## 11. Results and screenshots
Run the app and capture: Home dashboard, Dataset Management (profile + cleaning report), Web Scraping (after a run), Product Analysis, Data Visualization (all tabs), Insights & Reports. Insert them here.
Key findings on the supplied data: mean price 112.62, mean rating 3.80, mean margin 56.7%, 7.9% discontinued products holding ≈3.37 M units (≈157 M at cost), 5,383 low-stock active products (≤50 units), no negative-profit products.

## 12. Limitations
See README: live-site dependence, first Excel sheet only, no currency conversion, trends need ≥2 scrape dates, Excel row limit.

## 13. Future enhancements
Currency conversion, scheduled scraping, more sources, price alerts, column-mapping UI, PDF reports, authentication, forecasting.

## 14. Conclusion
The system turns a 100,000-record catalogue plus three scraped sources into a single interactive, filterable analytics product with
reproducible cleaning, honest handling of missing data, and exportable insights.

---
## Suggested internship report structure
1. Title page, certificate, declaration, acknowledgement, abstract
2. Introduction (company/domain, motivation)
3. Problem statement & objectives
4. Literature / existing systems
5. Requirement analysis (functional, non-functional, hardware/software)
6. System design (architecture, data-flow, module design, DB schema: `scrape_runs`, `scraped_products`)
7. Implementation (per module, key code excerpts, ethical scraping)
8. Testing (table from section 10, bugs found and fixed)
9. Results (screenshots, insights)
10. Limitations & future work
11. Conclusion, references, appendices (code listing, sample outputs)

## Interview talking points
* Why SKU not product name is the key; why cleaning marks invalid values missing instead of imputing.
* Why price segments are per-source; why currencies are not averaged blindly.
* How robots.txt / rate limiting / retry back-off work; what happens on partial failure.
* Why categorical dtypes, boolean masks, pre-binned histograms and sampling make 100K rows responsive.
* Bugs the tests caught (semicolon CSV, SKU leading zeros, Excel autofit on empty cells, mis-counted rounding).
