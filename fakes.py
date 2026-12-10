"""Mock HTTP layer + HTML snippets used ONLY by unit tests (never by the app).
The markup mirrors the structure of the three public practice sites so that parsers,
pagination, retries and error handling can be tested offline."""
import requests


class FakeResponse:
    def __init__(self, status=200, text="", headers=None):
        self.status_code, self.text, self.headers, self.encoding = status, text, headers or {}, "utf-8"
        self.apparent_encoding = "utf-8"


class FakeSession:
    def __init__(self, routes, default=404):
        self.routes, self.default, self.headers, self.calls = routes, default, {}, []

    def get(self, url, timeout=None):
        self.calls.append(url)
        item = self.routes.get(url)
        if item is None:
            return FakeResponse(self.default, "not found")
        if isinstance(item, Exception):
            raise item
        if isinstance(item, list):                       # sequence of responses (retry tests)
            r = item.pop(0) if len(item) > 1 else item[0]
            if isinstance(r, Exception):
                raise r
            return r
        return item


def ok(html):
    return FakeResponse(200, html)


ROBOTS_ALLOW = "User-agent: *\nAllow: /\n"
ROBOTS_DENY = "User-agent: *\nDisallow: /\n"

BOOKS_HOME = """<html><body><div class="side_categories"><ul class="nav-list"><li><a href="catalogue/category/books_1/index.html">Books</a>
<ul><li><a href="catalogue/category/books/travel_2/index.html"> Travel </a></li>
<li><a href="catalogue/category/books/mystery_3/index.html">Mystery</a></li></ul></li></ul></div></body></html>"""


def _book(title, id_, price, rating, avail="In stock"):
    return f"""<article class="product_pod"><h3><a href="../../../{title.lower().replace(' ', '-')}_{id_}/index.html" title="{title}">{title[:10]}...</a></h3>
<div class="product_price"><p class="price_color">Â£{price}</p><p class="instock availability"><i class="icon-ok"></i> {avail} </p></div>
<p class="star-rating {rating}"></p></article>"""


BOOKS_TRAVEL_P1 = ("<html><body>" + _book("It's Only the Himalayas", 981, "45.17", "Two") + _book("Full Moon", 980, "42.00", "Five", "Out of stock")
                   + '<ul class="pager"><li class="next"><a href="page-2.html">next</a></li></ul></body></html>')
BOOKS_TRAVEL_P2 = "<html><body>" + _book("Last Travel Book", 979, "10.50", "One") + "</body></html>"
BOOKS_MYSTERY = "<html><body>" + _book("Sharp Objects", 997, "47.82", "Four") + "<article class='product_pod'><p>broken card</p></article></body></html>"

BOOK_DETAIL = """<html><body><p class="instock availability"> In stock (22 available) </p>
<div id="product_description" class="sub-header"><h2>Product Description</h2></div><p>A great book about mountains.</p></body></html>"""

WSIO_BASE = "https://webscraper.io/test-sites/e-commerce/static"
WSIO_TOP = '<html><body><a href="/test-sites/e-commerce/static/{top}/{sub}">sub</a><a href="/test-sites/e-commerce/static/{top}">self</a></body></html>'


def _wsio_card(name, id_, price, stars, reviews):
    star_html = f'<p data-rating="{stars}"></p>' if stars is not None else ""
    return f"""<div class="col-md-4"><div class="card thumbnail"><div class="caption"><h4 class="price float-end">${price}</h4>
<h4><a href="/test-sites/e-commerce/static/product/{id_}" class="title" title="{name}">{name[:8]}...</a></h4>
<p class="description card-text">{name}, 15.6", 8GB</p></div><div class="ratings"><p class="review-count float-end">{reviews} reviews</p>{star_html}</div></div></div>"""


WSIO_LIST_P1 = ("<html><body>" + _wsio_card("Packard 255 G2", 31, "416.99", 3, 2) + _wsio_card("Aspire E1-510", 32, "1,306.99", None, 12)
                + f'<ul class="pagination"><li class="page-item"><a class="page-link" rel="next" href="{WSIO_BASE}/computers/laptops?page=2">›</a></li></ul></body></html>')
WSIO_LIST_P2 = ("<html><body>" + _wsio_card("ProBook", 34, "739.99", 4, 8)
                + '<ul class="pagination"><li class="page-item disabled"><a class="page-link" href="#">›</a></li></ul></body></html>')

SHOP_BASE = "https://scrapeme.live/shop/"


def _shop_li(name, price):
    return f"""<li class="product"><a href="{SHOP_BASE}{name}/" class="woocommerce-LoopProduct-link"><h2 class="woocommerce-loop-product__title">{name}</h2>
<span class="price"><span class="woocommerce-Price-amount amount"><span class="woocommerce-Price-currencySymbol">£</span>{price}</span></span></a></li>"""


SHOP_P1 = ("<html><body><ul class='products'>" + _shop_li("Bulbasaur", "63.00") + _shop_li("Ivysaur", "87.00")
           + f'</ul><a class="next page-numbers" href="{SHOP_BASE}page/2/">→</a></body></html>')
SHOP_P2 = "<html><body><ul class='products'>" + _shop_li("Venusaur", "105.00") + "</ul></body></html>"
SHOP_DETAIL = """<html><body><div class="woocommerce-product-details__short-description"><p>Bulbasaur can be seen napping.</p></div>
<p class="stock in-stock">45 in stock</p><div class="product_meta"><span class="sku_wrapper">SKU: <span class="sku">4391</span></span>
<span class="posted_in">Categories: <a href="/c/pokemon/">Pokemon</a>, <a href="/c/seed/">Seed</a></span></div></body></html>"""

NETWORK_DOWN = requests.ConnectionError("Name or service not known")
