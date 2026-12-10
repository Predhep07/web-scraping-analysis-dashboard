"""Scraper for https://books.toscrape.com/ (static HTML, category + page pagination)."""
from __future__ import annotations

import re
from typing import Iterator

from bs4 import BeautifulSoup, Tag

from .base import BaseScraper, ScrapeError, clean_text, parse_price

RATING_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}


def parse_categories(soup: BeautifulSoup, base_url: str) -> list[tuple[str, str]]:
    """Sub-categories listed in the sidebar (the parent 'Books' link is skipped)."""
    from urllib.parse import urljoin
    links = soup.select("div.side_categories ul.nav-list > li > ul > li > a")
    if not links:
        links = soup.select("div.side_categories a")[1:]
    out = []
    for a in links:
        name, href = clean_text(a.get_text()), a.get("href")
        if name and href:
            out.append((name, urljoin(base_url, href)))
    return out


def parse_rating(card: Tag) -> int | None:
    el = card.select_one("p.star-rating")
    if not el:
        return None
    for cls in el.get("class", []):
        if cls.lower() in RATING_WORDS:
            return RATING_WORDS[cls.lower()]
    return None


def parse_book_card(card: Tag, page_url: str, category: str) -> dict | None:
    from urllib.parse import urljoin
    link = card.select_one("h3 a")
    if link is None:
        return None
    href = link.get("href", "")
    url = urljoin(page_url, href)
    m = re.search(r"_(\d+)/index\.html", url)
    avail = card.select_one("p.availability")
    return {
        "sku": f"BOOKS-{m.group(1)}" if m else None,
        "product_name": clean_text(link.get("title") or link.get_text()),
        "category": category,
        "price": parse_price(card.select_one("p.price_color").get_text() if card.select_one("p.price_color") else None),
        "rating": parse_rating(card),
        "availability": clean_text(avail.get_text()) if avail else None,
        "url": url,
    }


def parse_book_detail(soup: BeautifulSoup) -> dict:
    out: dict = {}
    desc = soup.select_one("#product_description ~ p")
    out["description"] = clean_text(desc.get_text()) if desc else None
    avail = soup.select_one("p.availability")
    if avail:
        text = clean_text(avail.get_text())
        out["availability"] = text
        m = re.search(r"\((\d+)\s+available\)", text or "")
        out["stock"] = int(m.group(1)) if m else None
    return out


class BooksScraper(BaseScraper):
    source_name = "Books to Scrape"
    base_url = "https://books.toscrape.com/"
    currency = "GBP"
    description = ("Fictional online bookshop (1,000 books, 50 categories). Listing pages give title, price, rating and "
                   "availability; detail pages (optional) add description and stock count.")

    def crawl(self) -> Iterator[dict]:
        home = self.fetch(self.base_url)
        categories = parse_categories(home, self.base_url)
        if not categories:
            raise ScrapeError("Books to Scrape: no category links found (HTML structure changed?).")
        for cat_name, cat_url in categories:
            page_url: str | None = cat_url
            while page_url:
                if self.limit_reached():
                    return
                try:
                    soup = self.fetch(page_url)
                except ScrapeError as exc:
                    self.errors.append(f"[{cat_name}] {exc}")
                    break
                for card in soup.select("article.product_pod"):
                    rec = parse_book_card(card, page_url, cat_name)
                    if rec is None:
                        self.errors.append(f"[{cat_name}] skipped a product card without a title link")
                        continue
                    if self.fetch_details and rec.get("url") and not self.limit_reached():
                        try:
                            rec.update({k: v for k, v in parse_book_detail(self.fetch(rec["url"])).items() if v is not None})
                        except ScrapeError as exc:
                            self.errors.append(f"[detail {rec['sku']}] {exc}")
                    yield rec
                    if self.limit_reached():
                        return
                nxt = soup.select_one("li.next a")
                page_url = self.abs_url(nxt["href"], page_url) if nxt and nxt.get("href") else None
                self.emit(f"{cat_name}: page done ({self.count} products so far)")
