"""Shared scraping infrastructure: polite HTTP, robots.txt, retries, result container.

Rules enforced for every scraper:
* robots.txt is fetched and honoured before any page is requested;
* a delay is kept between requests (default 1 s);
* identifiable User-Agent, no CAPTCHA/login/anti-bot bypassing;
* failures raise ScrapeError / are recorded - nothing is ever fabricated.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Callable, Iterator
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import pandas as pd
import requests
from bs4 import BeautifulSoup

USER_AGENT = "ProductAnalysisInternshipBot/1.0 (educational project; respects robots.txt)"

SCRAPE_COLUMNS = [
    "sku", "product_name", "category", "price", "currency", "rating", "reviews",
    "availability", "stock", "description", "url", "source", "scraped_date",
]

ProgressCb = Callable[[int, "int | None", str], None]


class ScrapeError(Exception):
    """Raised when a website cannot be scraped (unreachable, blocked, robots.txt...)."""


@dataclass
class ScrapeResult:
    source: str
    df: pd.DataFrame
    errors: list[str] = field(default_factory=list)
    pages: int = 0
    requests_made: int = 0
    started_at: datetime = field(default_factory=datetime.now)
    finished_at: datetime = field(default_factory=datetime.now)

    @property
    def seconds(self) -> float:
        return (self.finished_at - self.started_at).total_seconds()


class _StopCrawl(Exception):
    pass


def parse_price(text: str | None) -> float | None:
    """'£51.77' -> 51.77, '$1,239.20' -> 1239.2, garbage -> None."""
    if not text:
        return None
    m = re.search(r"\d[\d,]*\.?\d*", str(text))
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", ""))
    except ValueError:
        return None


def clean_text(text: str | None) -> str | None:
    if text is None:
        return None
    out = re.sub(r"\s+", " ", str(text)).strip()
    return out or None


class BaseScraper:
    """Template: subclasses implement `crawl()` (a generator of product dicts)."""

    source_name = ""
    base_url = ""
    currency = ""
    description = ""

    def __init__(self, delay: float = 1.0, timeout: float = 15.0, retries: int = 3,
                 session: requests.Session | None = None):
        self.delay = max(0.0, float(delay))
        self.timeout = timeout
        self.retries = max(1, int(retries))
        self.session = session or requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "en"})
        self._reset(None, None, False, None)

    # ---------------------------------------------------------------- state
    def _reset(self, max_products, max_pages, fetch_details, progress_cb):
        self.max_products = max_products
        self.max_pages = max_pages
        self.fetch_details = fetch_details
        self.progress_cb = progress_cb
        self.errors: list[str] = []
        self.pages = 0
        self.requests_made = 0
        self.count = 0
        self._last_request = 0.0
        self._robots: RobotFileParser | None = None

    def emit(self, message: str) -> None:
        if self.progress_cb:
            self.progress_cb(self.count, self.max_products, message)

    def limit_reached(self) -> bool:
        if self.max_products is not None and self.count >= self.max_products:
            return True
        if self.max_pages is not None and self.pages >= self.max_pages:
            return True
        return False

    # ------------------------------------------------------------- HTTP/robots
    def _sleep_if_needed(self):
        wait = self.delay - (time.monotonic() - self._last_request)
        if self._last_request and wait > 0:
            time.sleep(wait)

    def _load_robots(self) -> RobotFileParser:
        if self._robots is not None:
            return self._robots
        parsed = urlparse(self.base_url)
        robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
        rp = RobotFileParser()
        try:
            self._sleep_if_needed()
            resp = self.session.get(robots_url, timeout=self.timeout)
            self._last_request = time.monotonic()
            self.requests_made += 1
        except requests.RequestException as exc:
            raise ScrapeError(f"{self.source_name} is unreachable ({type(exc).__name__}: {exc}).") from exc
        if resp.status_code in (401, 403):
            rp.disallow_all = True
        elif resp.status_code >= 500:
            raise ScrapeError(f"{self.source_name}: robots.txt returned HTTP {resp.status_code}; not scraping.")
        elif resp.status_code >= 400:
            rp.allow_all = True  # no robots.txt -> everything allowed (standard behaviour)
        else:
            rp.parse(resp.text.splitlines())
        self._robots = rp
        return rp

    def allowed(self, url: str) -> bool:
        return self._load_robots().can_fetch(USER_AGENT, url)

    def fetch(self, url: str) -> BeautifulSoup:
        """GET a page politely with retries; returns parsed HTML."""
        if not self.allowed(url):
            raise ScrapeError(f"robots.txt of {self.source_name} disallows fetching {url}.")
        last_exc: Exception | None = None
        for attempt in range(1, self.retries + 1):
            try:
                self._sleep_if_needed()
                resp = self.session.get(url, timeout=self.timeout)
                self._last_request = time.monotonic()
                self.requests_made += 1
                if resp.status_code == 429:
                    retry_after = resp.headers.get("Retry-After", "")
                    time.sleep(min(float(retry_after) if retry_after.isdigit() else 5.0 * attempt, 30.0))
                    last_exc = ScrapeError("HTTP 429 (rate limited)")
                    continue
                if resp.status_code >= 500:
                    last_exc = ScrapeError(f"HTTP {resp.status_code}")
                    time.sleep(min(2.0 ** attempt, 10.0))
                    continue
                if resp.status_code >= 400:
                    raise ScrapeError(f"HTTP {resp.status_code} for {url}")
                if resp.encoding is None or resp.encoding.lower() == "iso-8859-1":
                    resp.encoding = resp.apparent_encoding or "utf-8"
                self.pages += 1
                return BeautifulSoup(resp.text, "html.parser")
            except ScrapeError:
                raise
            except requests.RequestException as exc:
                last_exc = exc
                time.sleep(min(2.0 ** attempt, 10.0))
        raise ScrapeError(f"Failed to fetch {url} after {self.retries} attempts: {last_exc}")

    def check_access(self) -> None:
        """Verify robots.txt allows scraping and the site answers."""
        if not self.allowed(self.base_url):
            raise ScrapeError(f"robots.txt of {self.source_name} does not allow scraping {self.base_url}.")
        self.fetch(self.base_url)

    # ------------------------------------------------------------ template
    def crawl(self) -> Iterator[dict]:  # pragma: no cover - implemented by subclasses
        raise NotImplementedError

    def scrape(self, max_products: int | None = None, max_pages: int | None = None,
               fetch_details: bool = False, progress_cb: ProgressCb | None = None) -> ScrapeResult:
        """Run the scraper. Raises ScrapeError if the site cannot be reached at all."""
        self._reset(max_products, max_pages, fetch_details, progress_cb)
        started = datetime.now()
        records: list[dict] = []
        self.emit(f"Checking robots.txt and connectivity for {self.source_name}...")
        try:
            for rec in self.crawl():
                records.append(rec)
                self.count = len(records)
                if self.count % 5 == 0 or self.count == 1:
                    self.emit(f"Extracted {self.count} products from {self.pages} pages")
                if self.limit_reached():
                    break
        except _StopCrawl:
            pass
        except ScrapeError as exc:
            if not records:
                raise
            self.errors.append(str(exc))
        if not records:
            raise ScrapeError(f"{self.source_name}: the site was reachable but no products could be extracted "
                              f"(its HTML structure may have changed).")
        self.emit(f"Done: {len(records)} products")
        return ScrapeResult(self.source_name, self._to_frame(records), list(self.errors), self.pages,
                            self.requests_made, started, datetime.now())

    def _to_frame(self, records: list[dict]) -> pd.DataFrame:
        df = pd.DataFrame(records)
        for col in SCRAPE_COLUMNS:
            if col not in df.columns:
                df[col] = None
        df["source"] = self.source_name
        df["currency"] = self.currency
        df["scraped_date"] = date.today().isoformat()
        for col in ("price", "rating", "stock", "reviews"):
            df[col] = pd.to_numeric(df[col], errors="coerce")
        return df[SCRAPE_COLUMNS]

    def abs_url(self, href: str, base: str | None = None) -> str:
        return urljoin(base or self.base_url, href)
