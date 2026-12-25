"""اتصال به فروشگاه‌ها. همه قیمت‌ها به «تومان» برگردانده می‌شوند.
این APIها رسمی و مستند نیستند و ممکن است تغییر کنند؛ با DEBUG=1 پاسخ خام ذخیره می‌شود."""
import http.cookiejar, json, os, urllib.error, urllib.parse, urllib.request

UA = "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/124 Mobile Safari/537.36"
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def get_json(url, params=None, tag="raw"):
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    for attempt in (1, 2):
        try:
            with _opener.open(req, timeout=15) as r:
                body = r.read().decode("utf-8", "replace")
            break
        except urllib.error.HTTPError:
            raise
        except OSError:
            if attempt == 2:
                raise
    if os.getenv("DEBUG"):
        with open(f"debug_{tag}.json", "w", encoding="utf-8") as f:
            f.write(body)
    return json.loads(body)


def walk(node):
    """همه دیکشنری‌های تو در تو؛ تا تغییر جزئی ساختار پاسخ، کد را خراب نکند."""
    if isinstance(node, dict):
        yield node
        node = list(node.values())
    if isinstance(node, list):
        for x in node:
            yield from walk(x)


def image_of(node):
    """اولین آدرس https داخل ساختار عکس (شکل آن در هر فروشگاه فرق دارد)."""
    if isinstance(node, str):
        return node if node.startswith("https://") else None
    if isinstance(node, dict):
        node = [node[k] for k in ("main", "url", "MEDIUM", "md", "SMALL", "sm", "original") if k in node] \
            or list(node.values())
    if isinstance(node, list):
        for x in node:
            found = image_of(x)
            if found:
                return found
    return None


USED_TERMS = ("دست دوم", "دست‌دوم", "کارکرده", "کارکرد", "استوک", "استعمال شده", "استعمال‌شده",
              "used", "pre-owned", "second hand", "second-hand", "refurbished")
NEW_TERMS = ("نو", "آکبند", "پلمپ", "پلمب", "new", "brand new")


def classify_condition(*values):
    """تشخیص محافظه‌کارانه وضعیت کالا؛ فقط با نشانه صریح آن را دست‌دوم می‌زند."""
    text = " ".join(str(value or "") for value in values).translate(
        str.maketrans("يكۀةأإ۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "یکههاا01234567890123456789")
    ).lower().replace("\u200c", " ")
    compact = " ".join(text.split())
    if any(term in compact for term in USED_TERMS):
        return "used"
    if any(term in compact for term in NEW_TERMS):
        return "new"
    return "unknown"


def offer(source, title, price, url, **extra):
    condition = extra.get("condition") or classify_condition(
        title, extra.get("description"), extra.get("status"), extra.get("attributes")
    )
    return {"source": source, "title": title, "price": int(price), "url": url,
            "seller": extra.get("seller"), "rating": extra.get("rating"),
            "votes": extra.get("votes"), "old_price": extra.get("old_price"),
            "image": extra.get("image"), "key": extra.get("key"),
            "condition": condition, "used": condition == "used",
            "description": extra.get("description"), "status": extra.get("status")}


def digikala(q):
    data = get_json("https://api.digikala.com/discovery/api/v2/search", {"q": q}, "digikala")
    out, seen = [], set()
    for d in walk(data):
        title, variant = d.get("title_fa"), d.get("default_variant")
        if not title or d.get("id") in seen:
            continue
        variant = variant if isinstance(variant, dict) else d
        price = variant.get("price")
        if not isinstance(price, dict) or not price.get("selling_price"):
            continue  # ناموجود
        seen.add(d.get("id"))
        uri = (d.get("url") or {}).get("uri") or f"/product/dkp-{d.get('id')}/"
        rating = d.get("rating") or {}
        rrp = price.get("rrp_price") or 0
        out.append(offer(
            "دیجی‌کالا", title, price["selling_price"] // 10,  # ریال -> تومان
            "https://www.digikala.com" + uri,
            seller=(variant.get("seller") or {}).get("title"),
            rating=round(rating["rate"] / 20, 1) if rating.get("rate") else None,
            votes=rating.get("count"),
            old_price=rrp // 10 if rrp > price["selling_price"] else None,
            image=image_of(d.get("images"))))
    return out


def torob(q):
    data = get_json("https://api.torob.com/v4/base-product/search/",
                    {"q": q, "page": 0, "size": 20}, "torob")
    out = []
    for p in data.get("results", []):
        if not p.get("price") or not p.get("web_client_absolute_url"):
            continue
        out.append(offer("ترب", p.get("name1", ""), p["price"],  # تومان
                         urllib.parse.urljoin("https://torob.com", p["web_client_absolute_url"]),
                         seller=p.get("shop_text"), image=image_of(p.get("image_url")),
                         key=p.get("random_key")))
    return out


def torob_sellers(prk, title):
    """فروشگاه‌های یک کالا در ترب (اسنپ‌شاپ و فروشگاه‌های دیگر). ممکن است ضدربات مسدودش کند."""
    data = get_json("https://api.torob.com/v4/base-product/sellers/", {"prk": prk}, "torob_sellers")
    out = []
    for s in data.get("results", []):
        if s.get("price") and s.get("page_url"):
            out.append(offer("ترب ← فروشگاه", s.get("name1") or title, s["price"],
                             s["page_url"], seller=s.get("shop_name")))
    return out


def basalam(q):
    data = get_json("https://search.basalam.com/ai-engine/api/v2.0/product/search",
                    {"q": q, "rows": 20, "start": 0}, "basalam")
    out = []
    for p in data.get("products", []):
        title, price = p.get("name") or p.get("title"), p.get("price")
        if not title or not price or not p.get("id"):
            continue
        vendor = p.get("vendor") or {}
        rating = p.get("rating") or {}
        out.append(offer("باسلام", title, price // 10,  # ریال -> تومان
                         f"https://basalam.com/p/{p['id']}",
                         seller=vendor.get("name"), rating=rating.get("average"),
                         votes=rating.get("count"), image=image_of(p.get("photo"))))
    return out


SOURCES = {"دیجی‌کالا": digikala, "ترب": torob, "باسلام": basalam}
