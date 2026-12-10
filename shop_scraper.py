"""Scraper for https://scrapeme.live/shop/ (WooCommerce, /shop/page/N/ pagination)."""
from __future__ import annotations

import re
from typing import Iterator

from bs4 import BeautifulSoup

from .base import BaseScraper, ScrapeError, clean_text, parse_price


def parse_listing(soup: BeautifulSoup, page_url: str) -> list[dict]:
    from urllib.parse import urljoin
    recs = []
    for li in soup.select("li.product"):
        link = li.select_one("a.woocommerce-LoopProduct-link") or li.select_one("a[href]")
        title = li.select_one(".woocommerce-loop-product__title") or li.select_one("h2")
        price = li.select_one(".woocommerce-Price-amount")
        if link is None or title is None:
            continue
        url = urljoin(page_url, link.get("href", ""))
        recs.append({
            "product_name": clean_text(title.get_text()),
            "price": parse_price(price.get_text() if price else None),
            "url": url,
            "sku": None,
        })
    return recs


def parse_detail(soup: BeautifulSoup) -> dict:
    out: dict = {}
    desc = soup.select_one(".woocommerce-product-details__short-description")
    out["description"] = clean_text(desc.get_text()) if desc else None
    stock = soup.select_one("p.stock")
    if stock:
        text = clean_text(stock.get_text())
        out["availability"] = text
        m = re.search(r"(\d+)\s+in stock", text or "", re.I)
        if m:
            out["stock"] = int(m.group(1))
        elif text and "out of stock" in text.lower():
            out["stock"] = 0
    sku = soup.select_one("span.sku")
    if sku:
        out["sku"] = f"SHOP-{clean_text(sku.get_text())}"
    cats = [clean_text(a.get_text()) for a in soup.select("span.posted_in a")]
    cats = [c for c in cats if c]
    out["category"] = " / ".join(cats) if cats else None
    rating = soup.select_one(".star-rating")
    if rating and rating.get("aria-label"):
        m = re.search(r"([\d.]+)\s+out of 5", rating["aria-label"])
        out["rating"] = float(m.group(1)) if m else None
    return out


class ShopScraper(BaseScraper):
    source_name = "ScrapeMe Shop"
    base_url = "https://scrapeme.live/shop/"
    currency = "GBP"
    description = ("WooCommerce demo shop (755 Pokemon products, 48 pages). Listing pages give name and price only; "
                   "detail pages (recommended) add description, stock count, SKU and category.")

    def crawl(self) -> Iterator[dict]:
        page_url: str | None = self.base_url
        seen: set[str] = set()
        while page_url and page_url not in seen:
            if self.limit_reached():
                return
            seen.add(page_url)
            try:
                soup = self.fetch(page_url)
            except ScrapeError as exc:
                if not seen - {page_url}:
                    raise
                self.errors.append(str(exc))
                return
            for rec in parse_listing(soup, page_url):
                if self.fetch_details and not self.limit_reached():
                    try:
                        rec.update({k: v for k, v in parse_detail(self.fetch(rec["url"])).items() if v is not None})
                    except ScrapeError as exc:
                        self.errors.append(f"[detail {rec['product_name']}] {exc}")
                if not rec.get("sku"):
                    m = re.search(r"/shop/([^/]+)/", rec["url"])
                    rec["sku"] = f"SHOP-{m.group(1)}" if m else None
                yield rec
                if self.limit_reached():
                    return
            nxt = soup.select_one("a.next.page-numbers")
            page_url = self.abs_url(nxt["href"], page_url) if nxt and nxt.get("href") else None
            self.emit(f"Listing page done ({self.count} products so far)")
