"""Conservative collector for public Divar category pages.

It intentionally does not call private/mobile endpoints, submit text-search
query parameters, log in, solve CAPTCHAs, or bypass access controls.
"""
from html.parser import HTMLParser
import re
import time
import urllib.error
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (compatible; BestPriceAgent/1.0; public category reader)"
_CACHE = {}
_CACHE_TTL = 60
_CITY_RE = re.compile(r"^[a-z0-9-]{2,40}$")
_TOKEN_RE = re.compile(r"^/v/([a-zA-Z0-9_-]+)")
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_COMMON = {"خرید", "فروش", "اجاره", "آپارتمان", "مسکونی", "خانه", "ویلا", "بابل",
           "تهران", "مشهد", "اصفهان", "کرج", "تومان", "متر", "مربع"}

class _Cards(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.cards = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a":
            href = attrs.get("href", "")
            match = _TOKEN_RE.match(href)
            if match:
                self.current = {"token": match.group(1), "href": href, "text": [], "image": None}
        elif tag == "img" and self.current:
            self.current["image"] = attrs.get("src") or attrs.get("data-src")

    def handle_data(self, data):
        if self.current and data.strip():
            self.current["text"].append(data.strip())

    def handle_endtag(self, tag):
        if tag == "a" and self.current:
            self.cards.append(self.current)
            self.current = None


def _clean(value):
    value = str(value or "").translate(_DIGITS).replace("ي", "ی").replace("ك", "ک")
    return re.sub(r"\s+", " ", value).strip()


def _price(text):
    text = _clean(text)
    # Only accept a clearly labelled Toman amount; avoid mistaking area/room
    # numbers for price.
    match = re.search(r"([0-9][0-9,٬.]*)\s*(?:تومان|تومن)", text)
    if not match:
        return None
    digits = re.sub(r"\D", "", match.group(1))
    try:
        value = int(digits)
    except ValueError:
        return None
    return value if value > 0 else None


def _matches_query(title, query):
    terms = [t for t in re.findall(r"[\w\u0600-\u06ff]+", _clean(query).casefold())
             if len(t) > 1 and t not in _COMMON]
    if not terms:
        return True
    normalized = _clean(title).casefold()
    return any(term in normalized for term in terms)


def _route(city, category):
    city = (city or "").strip().lower()
    if not city or not _CITY_RE.fullmatch(city):
        return None
    paths = {
        "apartment-sell": "buy-residential",
        "house-villa-sell": "buy-residential",
        "apartment-rent": "rent-residential",
        "house-villa-rent": "rent-residential",
    }
    page = paths.get(category)
    if not page:
        return None
    return f"https://divar.ir/s/{urllib.parse.quote(city)}/{page}"


def _fetch(url):
    request = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "fa-IR,fa;q=0.9,en;q=0.7",
    })
    with urllib.request.urlopen(request, timeout=12) as response:
        if response.status != 200:
            raise RuntimeError(f"Divar public page returned HTTP {response.status}")
        body = response.read(5 * 1024 * 1024 + 1)
    if len(body) > 5 * 1024 * 1024:
        raise RuntimeError("Divar public page exceeded the 5 MB safety limit")
    return body.decode("utf-8", "replace")


def _to_offers(html, query, city, category):
    from sources import offer
    parser = _Cards()
    parser.feed(html)
    if not parser.cards:
        raise RuntimeError(
            "صفحه عمومی دیوار آگهی‌ها را در HTML قابل‌خواندن ارائه نکرد؛ "
            "احتمالاً فهرست آگهی‌ها با JavaScript بارگذاری می‌شود. "
            "برای جلوگیری از نمایش نتیجه صفرِ گمراه‌کننده، این جستجو ناموفق اعلام شد."
        )
    rows, seen = [], set()
    for card in parser.cards:
        token = card["token"]
        if token in seen:
            continue
        text = _clean(" ".join(card["text"]))
        if len(text) < 5 or not _matches_query(text, query):
            continue
        price = _price(text)
        if not price:
            continue
        seen.add(token)
        href = urllib.parse.urljoin("https://divar.ir", card["href"])
        image = card.get("image")
        if image and image.startswith("//"):
            image = "https:" + image
        elif image and image.startswith("/"):
            image = urllib.parse.urljoin("https://divar.ir", image)
        rows.append(offer("دیوار", text[:240], price, href,
                          image=image, location=city,
                          date_label="تاریخ ثبت در صفحه عمومی دیوار"))
        if len(rows) >= 40:
            break
    if not rows:
        raise RuntimeError(
            "دیوار صفحه آگهی را برگرداند، اما ساختار قیمت/عنوان آن قابل استخراج نبود؛ "
            "قالب صفحه ممکن است تغییر کرده باشد."
        )
    return rows


def search(query, city=None, category=None):
    """Return parsed public listings, None when no supported public route exists."""
    url = _route(city, category)
    if not url:
        return None
    now = time.monotonic()
    cached = _CACHE.get(url)
    if cached and now - cached[0] < _CACHE_TTL:
        html = cached[1]
    else:
        html = _fetch(url)
        _CACHE[url] = (now, html)
    return _to_offers(html, query, city, category)
