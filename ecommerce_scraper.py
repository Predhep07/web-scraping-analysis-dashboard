"""Scraper for https://webscraper.io/test-sites/e-commerce/static (?page=N pagination)."""
from __future__ import annotations

import re
from typing import Iterator

from bs4 import BeautifulSoup, Tag

from .base import BaseScraper, ScrapeError, clean_text, parse_price

FALLBACK_CATEGORIES = [
    ("Computers / Laptops", "computers/laptops"),
    ("Computers / Tablets", "computers/tablets"),
    ("Phones / Touch", "phones/touch"),
]


def discover_subcategories(soup: BeautifulSoup, base_url: str, top: str) -> list[tuple[str, str]]:
    """Find /static/<top>/<sub> links on a top-level category page."""
    from urllib.parse import urljoin, urlparse
    found: dict[str, str] = {}
    for a in soup.select("a[href]"):
        path = urlparse(urljoin(base_url, a["href"])).path.rstrip("/")
        m = re.search(rf"/static/{top}/([a-z0-9-]+)$", path)
        if m and m.group(1) not in found:
            found[m.group(1)] = urljoin(base_url, a["href"])
    return [(f"{top.title()} / {slug.replace('-', ' ').title()}", url) for slug, url in found.items()]


def _card_for(anchor: Tag) -> Tag:
    for parent in anchor.parents:
        classes = " ".join(parent.get("class", []))
        if re.search(r"thumbnail|card|product", classes):
            return parent
    return anchor.parent.parent if anchor.parent and anchor.parent.parent else anchor.parent


def parse_rating(card: Tag) -> int | None:
    el = card.select_one("[data-rating]")
    if el is not None:
        try:
            return int(el["data-rating"])
        except (ValueError, KeyError):
            pass
    stars = len(card.select(".ws-icon-star"))
    return stars or None


def parse_listing(soup: BeautifulSoup, page_url: str, category: str) -> list[dict]:
    from urllib.parse import urljoin
    records = []
    for a in soup.select("a.title"):
        card = _card_for(a)
        href = a.get("href", "")
        url = urljoin(page_url, href)
        m = re.search(r"/product/(\d+)", url)
        price_el = card.select_one(".price") or card.find(re.compile(r"^h[1-6]$"), string=re.compile(r"[\d.]+"))
        desc_el = card.select_one(".description") or card.select_one(".card-text")
        reviews_m = re.search(r"(\d+)\s+reviews?", card.get_text(" ", strip=True))
        records.append({
            "sku": f"WSIO-{m.group(1)}" if m else None,
            "product_name": clean_text(a.get("title") or a.get_text()),
            "category": category,
            "price": parse_price(price_el.get_text() if price_el else None),
            "rating": parse_rating(card),
            "reviews": int(reviews_m.group(1)) if reviews_m else None,
            "description": clean_text(desc_el.get_text()) if desc_el else None,
            "availability": None,   # not published by this test site
            "url": url,
        })
    return records


def next_page_url(soup: BeautifulSoup, page_url: str) -> str | None:
    a = soup.select_one('a[rel="next"]')
    if a is None:
        for link in soup.select("ul.pagination a"):
            li = link.find_parent("li")
            if clean_text(link.get_text()) in {"›", "»", "Next"} and not (li and "disabled" in li.get("class", [])):
                a = link
                break
    if a is None or not a.get("href") or a["href"].startswith("#"):
        return None
    from urllib.parse import urljoin
    return urljoin(page_url, a["href"])


class EcommerceScraper(BaseScraper):
    source_name = "WebScraper.io Test Site"
    base_url = "https://webscraper.io/test-sites/e-commerce/static"
    currency = "USD"
    description = ("Static e-commerce training site (computers, tablets, phones). Pagination via ?page=N. "
                   "Gives name, price, description, star rating and review count; it publishes no stock information.")

    def crawl(self) -> Iterator[dict]:
        categories: list[tuple[str, str]] = []
        for top in ("computers", "phones"):
            try:
                top_soup = self.fetch(f"{self.base_url}/{top}")
                categories += discover_subcategories(top_soup, self.base_url + "/", top)
            except ScrapeError as exc:
                self.errors.append(f"[discover {top}] {exc}")
        if not categories:
            categories = [(n, f"{self.base_url}/{p}") for n, p in FALLBACK_CATEGORIES]
            self.errors.append("Sub-category discovery failed; used the built-in category list.")
        seen: set[str] = set()
        for cat_name, cat_url in categories:
            page_url: str | None = cat_url
            while page_url and page_url not in seen:
                if self.limit_reached():
                    return
                seen.add(page_url)
                try:
                    soup = self.fetch(page_url)
                except ScrapeError as exc:
                    self.errors.append(f"[{cat_name}] {exc}")
                    break
                for rec in parse_listing(soup, page_url, cat_name):
                    yield rec
                    if self.limit_reached():
                        return
                page_url = next_page_url(soup, page_url)
                self.emit(f"{cat_name}: page done ({self.count} products so far)")
