"""اتصال به فروشگاه‌ها. همه قیمت‌ها به «تومان» برگردانده می‌شوند.
این APIها رسمی و مستند نیستند و ممکن است تغییر کنند؛ با DEBUG=1 پاسخ خام ذخیره می‌شود."""
import time
from concurrent.futures import ThreadPoolExecutor
import html.parser, http.cookiejar, json, os, re, urllib.error, urllib.parse, urllib.request

UA = "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/124 Mobile Safari/537.36"
# به‌طور پیش‌فرض از HTTP_PROXY/HTTPS_PROXY سیستم استفاده می‌کنیم؛
# در صورت خطای پروکسی، یک بار اتصال مستقیم هم امتحان می‌شود.
_cookiejar = http.cookiejar.CookieJar()


def _open(req, timeout=15):
    proxy_url = os.getenv("BESTPRICE_PROXY_URL", "").strip()
    if proxy_url:
        proxy = urllib.request.ProxyHandler({"http": proxy_url, "https": proxy_url})
    else:
        proxy = urllib.request.ProxyHandler()  # احترام به تنظیمات استاندارد محیط
    proxied = urllib.request.build_opener(proxy, urllib.request.HTTPCookieProcessor(_cookiejar))
    direct = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                         urllib.request.HTTPCookieProcessor(_cookiejar))
    try:
        return proxied.open(req, timeout=timeout)
    except urllib.error.HTTPError as exc:
        # اگر مسیر پروکسی با خطای دسترسی/درگاه پاسخ داد، مسیر مستقیم را هم بیازمای.
        if exc.code in (403, 407, 429, 502, 503, 504) and (
            proxy_url or os.getenv("HTTP_PROXY") or os.getenv("HTTPS_PROXY")
        ):
            return direct.open(req, timeout=timeout)
        raise
    except (OSError, urllib.error.URLError):
        if proxy_url or os.getenv("HTTP_PROXY") or os.getenv("HTTPS_PROXY"):
            return direct.open(req, timeout=timeout)
        raise


def get_json(url, params=None, tag="raw", headers=None):
    if params:
        url += "?" + urllib.parse.urlencode(params)
    request_headers = {"User-Agent": UA, "Accept": "application/json"}
    if headers:
        request_headers.update(headers)
    req = urllib.request.Request(url, headers=request_headers)
    last_error = None
    for attempt in (1, 2):
        try:
            with _open(req, timeout=10) as r:
                body = r.read().decode("utf-8", "replace")
            break
        except urllib.error.HTTPError:
            raise
        except (OSError, urllib.error.URLError) as exc:
            last_error = exc
            slow = isinstance(getattr(exc, "reason", exc), TimeoutError)
            if attempt == 2 or slow:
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


USED_TERMS = ("دست دوم", "در حد نو", "درحد نو", "دست‌دوم", "کارکرده", "کارکرد", "استوک", "استعمال شده", "استعمال‌شده",
              "used", "pre-owned", "second hand", "second-hand", "refurbished")
NEW_TERMS = ("نو", "آکبند", "پلمپ", "پلمب", "new", "brand new")


def classify_condition(*values):
    """تشخیص وضعیت فقط با عبارت مستقل؛ «نو» نباید بخشی از نام برند مثل نوکیا باشد."""
    text = " ".join(str(value or "") for value in values).translate(
        str.maketrans("يكۀةأإ۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "یکههاا01234567890123456789")
    ).lower().replace("\u200c", " ").replace("‌", " ")
    text = re.sub(r"[‐‑‒–—-]+", " ", text)
    text = " ".join(text.split())

    def contains_term(term):
        term = term.lower().replace("‌", " ")
        term = re.sub(r"[‐‑‒–—-]+", " ", term)
        term = " ".join(term.split())
        # عبارت‌های کوتاه مانند «نو» باید مرزبندی واژه داشته باشند.
        return re.search(r"(?<![\w])" + re.escape(term) + r"(?![\w])", text) is not None

    if any(contains_term(term) for term in USED_TERMS):
        return "used"
    if any(contains_term(term) for term in NEW_TERMS):
        return "new"
    return "unknown"


def counterfeit_reason(*values):
    """تشخیص نشانه‌های صریح کالای تقلبی/طرح؛ ادعای «اصل» به‌تنهایی اصالت را ثابت نمی‌کند."""
    text = " ".join(str(value or "") for value in values).lower().replace("\u200c", " ")
    text = re.sub(r"[‐‑‒–—-]+", " ", text)
    text = " ".join(text.split())
    # کالاهای مربوط به کپی‌کردن، تقلبی نیستند.
    text = re.sub(r"(?:کاغذ|دستگاه|تونر|کارتریج|درام)\s*(?:a[345]\s*)?(?:فتو\s*)?کپی|فتو\s*کپی|کپی\s*برداری|"
                  r"(?:پرینت(?:ر)?|اسکن(?:ر)?|چاپ|فکس)\s*(?:[،,/]\s*)?(?:و\s*)?کپی", " ", text)
    if re.search(r"ماکت|مقیاس|دیکست|scale|diecast", text):
        text = re.sub(r"1\s*[:/：]\s*1(?!\d)", " ", text)
    explicit = (
        r"(?<![\w])(?:فیک|fake|replica|replica\s+grade|clone|counterfeit|بدل|کپی|های\s*کپی|high\s*copy|"
        r"کپی\s*برابر\s*اصل|1\s*[:/：-]\s*1|AAA|grade\s*[abc]|گرید\s*[abc]|"
        r"غیر\s*اصل|غیراصل|غیر\s*اورجینال|non\s*original)(?![\w])"
    )
    match = re.search(explicit, text)
    if match:
        return match.group(0)
    # «طرح/مشابه» فقط در کنار شناسه مدل یا نام برند، نشانه تقلب تلقی می‌شود.
    model_or_brand = re.search(r"(?<![a-z0-9])(?:[a-z]{1,12}\s*[- ]?\d{1,5}[a-z0-9]*|iphone|ipad|galaxy|redmi|thinkpad|macbook|samsung|apple|anker|jbl|sony|سامسونگ|اپل|آیفون|انکر|سونی|شیائومی)(?![a-z0-9])", text)
    if model_or_brand and re.search(r"(?<![\w])(?:طرح|مشابه|طرح\s*اصل|های\s*کپی)(?![\w])", text):
        return "طرح/مشابه یا گرید غیراصلی در عنوان"
    return None


def is_unregistered(*values):
    """فقط وقتی آگهی صریحاً نوشته باشد گوشی رجیستری ندارد."""
    text = " ".join(str(value or "") for value in values).translate(str.maketrans("يك", "یک")).lower()
    text = " ".join(re.sub(r"[\u200c_\-]+", " ", text).split())
    reg = r"(?:کد\s*)?(?:رجیستر(?:ی)?|ریجستر(?:ی)?)"
    return bool(re.search(
        rf"(?:بدون|فاقد|غیر)\s*{reg}|{reg}\s*(?:نشده|ندارد|نداره|نیست)|آن\s*رجیستر|انرجیستر|"
        r"(?<![a-z])(?:unregistered|not registered|non registered)(?![a-z])", text))


def offer(source, title, price, url, **extra):
    condition = extra.get("condition") or classify_condition(
        title, extra.get("description"), extra.get("status"), extra.get("attributes")
    )
    counterfeit = counterfeit_reason(title, extra.get("description"), extra.get("status"))
    return {"source": source, "title": title, "price": int(price), "url": url,
            "seller": extra.get("seller"), "rating": extra.get("rating"),
            "votes": extra.get("votes"), "old_price": extra.get("old_price"),
            "image": extra.get("image"), "key": extra.get("key"),
            "condition": condition, "used": condition == "used",
            "unregistered": is_unregistered(title, extra.get("description"), extra.get("status"),
                                            extra.get("attributes")),
            "counterfeit": bool(counterfeit), "counterfeit_reason": counterfeit,
            "authenticity": "suspected_counterfeit" if counterfeit else "unverified",
            "description": extra.get("description"), "status": extra.get("status"),
            "location": extra.get("location"), "posted_at": extra.get("posted_at") or extra.get("created_at") or extra.get("last_modified_at"), "date_label": extra.get("date_label") or "تاریخ ثبت آگهی"}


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


def torob_city_sellers(products):
    """فروشنده‌های آنلاین و مغازه‌های حضوری چند کالای ترب، همراه شهر فروشگاه (shop_name2)."""
    def fetch(job):
        product, list_type = job
        try:
            data = get_json("https://api.torob.com/v4/base-product/sellers/",
                            {"prk": product["key"], "list_type": list_type}, "torob_sellers")
            return product, list_type, data.get("results") or [], None
        except Exception as exc:
            return product, list_type, [], exc

    jobs = [(p, kind) for p in products for kind in ("products_info", "products_in_store_info")]
    with ThreadPoolExecutor(max_workers=8) as pool:
        replies = list(pool.map(fetch, jobs))
    failures = [exc for *_, exc in replies if exc]
    if failures and len(failures) == len(replies):
        raise failures[0]
    out = []
    for product, list_type, rows, _ in replies:
        in_store = list_type == "products_in_store_info"
        for s in rows:
            city, price = str(s.get("shop_name2") or "").strip(), s.get("price")
            if not city or not price or s.get("availability") is False:
                continue
            # در فهرست مغازه‌های حضوری، name1 نشانی مغازه است نه نام کالا
            url = None if in_store else s.get("page_url")
            url = url or f"{product['url']}#shop-{s.get('shop_id')}"
            item = offer("ترب ← فروشگاه", product["title"], price, url,
                         seller=s.get("shop_name"), image=product.get("image"), location=city)
            if in_store and s.get("name1"):
                item["info"] = [{"title": "نشانی", "value": s["name1"]}]
            out.append(item)
    return out


def _seller_city(vendor):
    """شهر غرفه، اگر در داده فروشگاه آمده باشد."""
    owner = vendor.get("owner") if isinstance(vendor.get("owner"), dict) else {}
    for value in (vendor.get("city"), owner.get("city")):
        if isinstance(value, dict):
            value = value.get("title") or value.get("name")
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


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
                         location=_seller_city(vendor),
                         votes=rating.get("count"), image=image_of(p.get("photo"))))
    return out


def _money_from_listing(prices):
    """Extract the first concrete listing price; Sheypoor amounts may be IRR or IRT."""
    if not isinstance(prices, list):
        return None
    for p in prices:
        if not isinstance(p, dict):
            continue
        amount = p.get("amount")
        if amount in (None, ""):
            continue
        digits = "".join(ch for ch in str(amount) if ch.isdigit())
        if not digits:
            continue
        value = int(digits)
        currency = str(p.get("currency") or "").upper()
        label = str(p.get("label") or "")
        if currency in ("IRR", "RIAL", "ریال") or "ریال" in label:
            value //= 10
        elif currency in ("IRT", "TOMAN", "TOMANS", "تومان") or "تومان" in label:
            pass
        if value > 0:
            return value
    return None


_NEXT_CHUNK_RE = re.compile(r'self\.__next_f\.push\(\[1,\s*("(?:[^"\\]|\\.)*")\]\)')


def _next_data(page):
    """متن داده‌ای که صفحه‌های Next.js تکه‌تکه درون اسکریپت‌ها می‌گذارند."""
    parts = []
    for match in _NEXT_CHUNK_RE.finditer(page):
        try:
            parts.append(json.loads(match.group(1)))
        except ValueError:
            continue
    return "".join(parts)


def parse_sheypoor_page(page, keep_unpriced=False):
    """آگهی‌های صفحه عمومی شیپور؛ برمی‌گرداند (آگهی‌ها، تعداد دیده‌شده). شماره تماس خوانده نمی‌شود."""
    data, decoder = _next_data(page), json.JSONDecoder()
    out, seen = {}, 0
    for match in re.finditer(r'"attributes":\s*(?=\{)', data):
        try:
            attrs, end = decoder.raw_decode(data, match.end())
        except ValueError:
            continue
        title, url = str(attrs.get("title") or "").strip(), str(attrs.get("url") or "")
        url = urllib.parse.urljoin("https://www.sheypoor.com", url)
        if not title or "/v/" not in url or not url.startswith("https://www.sheypoor.com/"):
            continue
        seen += 1
        price = _money_from_listing(attrs.get("price"))
        if not (price or keep_unpriced):
            continue
        full = attrs.get("fullAttributes")
        extra = re.compile(r'\s*,\s*"fullAttributes":\s*').match(data, end)
        if extra:
            try:
                full = decoder.raw_decode(data, extra.end())[0]
            except ValueError:
                pass
        info = {str(a["key"]): str(a["value"]) for a in full or []
                if isinstance(a, dict) and a.get("key") and a.get("value") not in (None, "")}
        words = []
        for key, value in info.items():  # با واحد، تا فیلتر متراژ و کارکرد هم کار کند
            unit = " متر" if key == "متراژ" else " کیلومتر" if key.startswith("کارکرد") else ""
            words.append(f"{key}: {value}{unit}")
        thumbnails = (attrs.get("images") or {}).get("thumbnails") if isinstance(attrs.get("images"), dict) else None
        image = str((thumbnails or {}).get("landscape") or "")
        row = offer("شیپور", title, price or 0, urllib.parse.quote(url, safe=":/%?=&#-_.~"),
                    description=" | ".join(words), location=str(attrs.get("location") or "") or None,
                    image=image if image.startswith("https://") else None)
        row["info"] = [{"title": k, "value": v} for k, v in info.items()]
        row["posted_label"] = str(attrs.get("timePassedLabel") or "")
        out[row["url"]] = row
    return list(out.values()), seen


def sheypoor(q, city=None, category=None):
    """جستجوی صفحه عمومی شیپور (بدون کلید و ورود)؛ API قبلی شهر را نادیده می‌گرفت."""
    wanted = (city or "").strip()
    slugs = {name: slug for slug, name in _DIVAR_CITY_NAMES.items()}
    slug = slugs.get(wanted, wanted.lower()) or "iran"
    if not re.fullmatch(r"[a-z-]+", slug):
        if wanted not in q:
            q = f"{q} {wanted}"
        slug = "iran"
    elif slug in _DIVAR_CITY_NAMES:
        q = _drop_city(q, _DIVAR_CITY_NAMES[slug])
    section = ("/vehicles" if category == "car"
               else "/houses-apartments-for-sale" if category in ("buy-apartment", "buy-villa")
               else "/real-estate" if category else "")
    tail = section + ("?" + urllib.parse.urlencode({"q": q.strip()[:128]}) if q.strip() else "")
    keep = bool(category) and category != "car"
    url, page = _fetch_city(lambda s: f"https://www.sheypoor.com/s/{s}{tail}", slug, "شیپور")
    offers, seen = parse_sheypoor_page(page, keep_unpriced=keep) if page else ([], 0)
    if slug != "iran" and slug in _DIVAR_CITY_NAMES and (not seen or _wrong_city(
            [str(o["location"] or "").split("،")[0].strip() for o in offers], slug)):
        query = f"{q} {_DIVAR_CITY_NAMES[slug]}".strip()
        url = f"https://www.sheypoor.com/s/iran{section}?" + urllib.parse.urlencode({"q": query[:128]})
        offers, seen = parse_sheypoor_page(_fetch_page(url), keep_unpriced=keep)
    if not seen:
        raise RuntimeError("آگهی‌ای در صفحه شیپور خوانده نشد (شاید نتیجه‌ای نیست یا ساختار صفحه تغییر کرده).")
    kinds = {"buy-apartment": "آپارتمان", "buy-villa": "ویلا"}
    for row in offers:
        kind = next((x["value"] for x in row["info"] if x["title"] == "نوع ملک"), None)
        if category in kinds and kind == kinds[category]:
            row["verified_kind"] = True
    return offers


def _walk_dicts(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk_dicts(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk_dicts(value)


class _DivarCards(html.parser.HTMLParser):
    """کارت‌های آگهی صفحه عمومی جستجوی دیوار: لینک /v/ و متن‌های داخل آن."""
    _FIELDS = {"kt-post-card__title": "title", "kt-post-card__description": "lines",
               "kt-post-card__bottom-description": "bottom", "kt-post-card__red-text": "lines"}

    def __init__(self):
        super().__init__()
        self.cards, self.card, self.field, self.depth = [], None, None, 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a" and str(attrs.get("href") or "").startswith("/v/"):
            self.card = {"href": attrs["href"], "title": "", "lines": [], "bottom": "", "image": None}
            self.field = None
            return
        if self.card is None:
            return
        if tag == "img":
            src = attrs.get("data-src") or attrs.get("src") or ""
            if src.startswith("https://"):
                self.card["image"] = self.card["image"] or src
            return
        if self.field:
            if tag == self.field[1]:
                self.depth += 1
            return
        for name in str(attrs.get("class") or "").split():
            if name in self._FIELDS:
                self.field, self.depth = (self._FIELDS[name], tag), 1
                if self.field[0] == "lines":
                    self.card["lines"].append("")
                return

    def handle_endtag(self, tag):
        if self.field and tag == self.field[1]:
            self.depth -= 1
            if not self.depth:
                self.field = None
        if tag == "a" and self.card is not None:
            self.cards.append(self.card)
            self.card = self.field = None

    def handle_data(self, data):
        if not self.field:
            return
        name = self.field[0]
        if name == "lines":
            self.card["lines"][-1] += data
        else:
            self.card[name] += data


_POST_ROW_RE = re.compile(r'"widget_type"\s*:\s*"POST_ROW"\s*,\s*"data"\s*:\s*')


def _divar_embedded_cards(page):
    """آگهی‌هایی که صفحه دیوار به‌صورت JSON (widget_type=POST_ROW) درون خود دارد."""
    cards, decoder = [], json.JSONDecoder()
    for match in _POST_ROW_RE.finditer(page):
        try:
            data, _ = decoder.raw_decode(page, match.end())
            token = data["action"]["payload"]["token"]
        except (ValueError, KeyError, TypeError):
            continue
        if not isinstance(token, str) or not re.fullmatch(r"[\w-]+", token):
            continue
        text = lambda name: data[name] if isinstance(data.get(name), str) else ""
        image = text("image_url")
        cards.append({"href": f"/v/{token}", "title": text("title"),
                      "lines": [text(n) for n in ("top_description_text", "middle_description_text",
                                                  "red_text")],
                      "bottom": text("bottom_description_text"),
                      "image": image if image.startswith("https://") else None})
    return cards


_FA_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def _divar_price(lines):
    """قیمت تومانی کارت؛ در اجاره، ودیعه و اگر نبود مبلغ اجاره. «توافقی» قیمت ندارد."""
    for label in ("ودیعه", "", "اجاره"):
        for line in lines:
            text = line.translate(_FA_DIGITS)
            if "تومان" not in text or (label and label not in text):
                continue
            if not label and ("ودیعه" in text or "اجاره" in text):
                continue
            match = re.search(r"\d[\d,٬،]*", text)
            if match:
                value = int(re.sub(r"\D", "", match.group(0)))
                if value:
                    return value
    return None


def parse_divar_page(page, city_label=None, keep_unpriced=False):
    parser = _DivarCards()
    parser.feed(page)
    # هر آگهی یک بار: کلید، شناسه انتهای نشانی است
    cards = {}
    for card in parser.cards + _divar_embedded_cards(page):
        cards.setdefault(card["href"].split("?")[0].rstrip("/").rsplit("/", 1)[-1], card)
    # زمان انتشار (یا آخرین نردبان) هر آگهی، به میکروثانیه در داده صفحه
    dates = {token: int(stamp) // 1_000_000 for token, stamp in
             re.findall(r'"token"\s*:\s*"([\w-]+)"\s*,\s*"sort_date"\s*:\s*"(\d{16})"', page)}
    out = {}
    for token, card in cards.items():
        title, price = card["title"].strip(), _divar_price(card["lines"])
        if not title or not (price or keep_unpriced):
            continue
        url = urllib.parse.urljoin("https://divar.ir", card["href"])
        details = " | ".join(x.strip() for x in card["lines"] + [card["bottom"]] if x.strip())
        used = bool(re.search(r"کارکرده|کارکرد|در حد نو|دست دوم|[1-9][\d,٬]*\s*کیلومتر",
                              f"{title} {details}".translate(_FA_DIGITS)))
        out[url] = offer("دیوار", title, price or 0, url, description=details, image=card["image"],  # صفر: بدون قیمت
                         condition="used" if used else None, location=city_label,
                         posted_at=dates.get(token), date_label="تاریخ انتشار یا نردبان")
    return list(out.values()), len(cards)


_DIVAR_CITY_NAMES = {
    "tehran": "تهران", "mashhad": "مشهد", "isfahan": "اصفهان", "karaj": "کرج", "shiraz": "شیراز",
    "tabriz": "تبریز", "qom": "قم", "ahvaz": "اهواز", "kermanshah": "کرمانشاه", "urmia": "ارومیه",
    "rasht": "رشت", "zahedan": "زاهدان", "kerman": "کرمان", "yazd": "یزد", "arak": "اراک",
    "bandar-abbas": "بندرعباس", "sanandaj": "سنندج", "hamedan": "همدان", "sari": "ساری",
    "gorgan": "گرگان", "birjand": "بیرجند", "bojnurd": "بجنورد", "bushehr": "بوشهر", "ilam": "ایلام",
    "shahrekord": "شهرکرد", "yasuj": "یاسوج", "zanjan": "زنجان", "qazvin": "قزوین", "semnan": "سمنان",
    "khorramabad": "خرم‌آباد", "ardabil": "اردبیل", "babol": "بابل", "amol": "آمل",
    # بقیه شهرهای فهرست برنامه؛ اگر نشانی‌ای درست نباشد، جستجوی سراسری جایگزین می‌شود
    "abadan": "آبادان",
    "eslamshahr": "اسلام‌شهر",
    "andisheh": "اندیشه",
    "andimeshk": "اندیمشک",
    "ahar": "اهر",
    "izeh": "ایذه",
    "iranshahr": "ایرانشهر",
    "baneh": "بانه",
    "borazjan": "برازجان",
    "borujerd": "بروجرد",
    "bam": "بم",
    "bandar-anzali": "بندر انزلی",
    "mahshahr": "بندرماهشهر",
    "bukan": "بوکان",
    "behbahan": "بهبهان",
    "pakdasht": "پاکدشت",
    "torbat-jam": "تربت جام",
    "torbat-heydarieh": "تربت حیدریه",
    "jahrom": "جهرم",
    "jiroft": "جیرفت",
    "chabahar": "چابهار",
    "khorramshahr": "خرمشهر",
    "khomeyni-shahr": "خمینی‌شهر",
    "khoy": "خوی",
    "dezful": "دزفول",
    "dorud": "دورود",
    "robat-karim": "رباط کریم",
    "rafsanjan": "رفسنجان",
    "zabol": "زابل",
    "saveh": "ساوه",
    "sabzevar": "سبزوار",
    "saqqez": "سقز",
    "sirjan": "سیرجان",
    "shahroud": "شاهرود",
    "shahin-shahr": "شاهین‌شهر",
    "shushtar": "شوشتر",
    "shahreza": "شهرضا",
    "shahriar": "شهریار",
    "fardis": "فردیس",
    "fasa": "فسا",
    "qaemshahr": "قائم‌شهر",
    "qods": "قدس",
    "qarchak": "قرچک",
    "quchan": "قوچان",
    "kashan": "کاشان",
    "kamal-shahr": "کمال‌شهر",
    "kashmar": "کاشمر",
    "golestan": "گلستان",
    "gonbad-kavus": "گنبد کاووس",
    "lahijan": "لاهیجان",
    "mohammadshahr": "محمدشهر",
    "maragheh": "مراغه",
    "marand": "مرند",
    "marvdasht": "مرودشت",
    "marivan": "مریوان",
    "masjed-soleyman": "مسجدسلیمان",
    "malard": "ملارد",
    "malayer": "ملایر",
    "mahabad": "مهاباد",
    "miandoab": "میاندوآب",
    "najafabad": "نجف‌آباد",
    "nasimshahr": "نسیم‌شهر",
    "nazarabad": "نظرآباد",
    "neyshabur": "نیشابور",
    "varamin": "ورامین",
    "abhar": "ابهر",
    "mianeh": "میانه",
    "parand": "پرند",
    "gachsaran": "دوگنبدان",
    "kazerun": "کازرون",
    "behshahr": "بهشهر",
    "alvand": "الوند",
    "parsabad": "پارس‌آباد",
    "salmas": "سلماس",
    "sadra": "صدرا",
    "bandar-imam-khomeini": "بندر امام خمینی",
    "qorveh": "قروه",
    "shush": "شوش",
    "eslamabad-gharb": "اسلام‌آباد غرب",
    "mohammadieh": "محمدیه",
    "aligudarz": "الیگودرز",
    "kuhdasht": "کوهدشت",
    "fuladshahr": "فولادشهر",
    "bonab": "بناب",
    "baghestan": "باغستان",
    "shirvan": "شیروان",
    "sahand": "سهند",
    "naqadeh": "نقده",
    "meybod": "میبد",
    "takestan": "تاکستان",
    "langarud": "لنگرود",
    "bumehen": "بومهن",
    "baharestan": "بهارستان",
    "pardis": "پردیس",
    "minab": "میناب",
    "khomein": "خمین",
    "darab": "داراب",
    "mobarakeh": "مبارکه",
    "omidiyeh": "امیدیه",
    "firuzabad": "فیروزآباد",
    "aran-va-bidgol": "آران و بیدگل",
    "baghershahr": "باقرشهر",
    "chalus": "چالوس",
    "mahdasht": "ماهدشت",
    "lar": "لار",
    "meshkin-dasht": "مشکین‌دشت",
    "neka": "نکا",
    "zarand": "زرند",
    "kangan": "بندر کنگان",
    "kut-abdollah": "کوت عبدالله",
    "abyek": "آبیک",
    "saravan": "سراوان",
    "babolsar": "بابلسر",
    "esfarayen": "اسفراین",
    "pishva": "پیشوا",
    "abadeh": "آباده",
    "damghan": "دامغان",
    "golpayegan": "گلپایگان",
    "salehieh": "صالحیه",
    "kamyaran": "کامیاران",
    "borujen": "بروجن",
    "dehdasht": "دهدشت",
    "khash": "خاش",
    "taybad": "تایباد",
    "zarrin-shahr": "زرین‌شهر",
    "asadabad": "اسدآباد",
    "hashtgerd": "هشتگرد",
    "tonekabon": "تنکابن",
    "khorramdarreh": "خرمدره",
    "eqbaliyeh": "اقبالیه",
    "javanrud": "جوانرود",
    "hashtpar": "هشتپر",
    "sabashahr": "صباشهر",
    "bandar-torkaman": "بندر ترکمن",
    "aliabad-katul": "علی‌آباد کتول",
    "kahnuj": "کهنوج",
    "hamidia": "حمیدیا",
    "shahr-babak": "شهربابک",
    "nahavand": "نهاوند",
    "ardakan": "اردکان",
    "ramhormoz": "رامهرمز",
    "meshgin-shahr": "مشگین‌شهر",
    "ganaveh": "بندر گناوه",
}


def divar_property_category(transaction, kind):
    """نشانی دسته ملکی دیوار؛ اگر دسته مطمئنی نبود None (جستجوی متنی)."""
    buy = transaction != "اجاره"
    if kind == "آپارتمان":
        return "buy-apartment" if buy else "rent-apartment"
    if kind in ("ویلا", "منزل ویلایی"):
        return "buy-villa" if buy else "rent-villa"
    if kind == "زمین" and buy:
        return "buy-old-house"  # «زمین و کلنگی»
    return None


MAX_PAGE_BYTES = 5 * 1024 * 1024


def _fetch_page(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html",
                                               "Accept-Language": "fa-IR,fa;q=0.9"})
    with _open(req, timeout=20) as response:
        body = response.read(MAX_PAGE_BYTES + 1)
    if len(body) > MAX_PAGE_BYTES:
        raise RuntimeError("حجم صفحه دیوار بیش از حد مجاز است.")
    return body.decode("utf-8", "replace")


def _divar_more(url, page, offers, label, keep_unpriced):
    """صفحه عمومی فقط حدود ۲۴ آگهی دارد و page= اثری ندارد؛ با چند بازه قیمت آگهی‌های بیشتری می‌گیریم."""
    prices = sorted(o["price"] for o in offers if o["price"])
    if not re.search(r'"has_next_page"\s*:\s*true', page) or len(prices) < 8:
        return offers
    low, mid, high = (prices[len(prices) * n // 4] for n in (1, 2, 3))
    found = {o["url"]: o for o in offers}
    def fetch(band):
        try:
            return _fetch_page(url + ("&" if "?" in url else "?") + f"price={band}")
        except (OSError, RuntimeError):
            return None  # نتایج گرفته‌شده را نگه می‌داریم

    # فقط دو درخواست هم‌زمان، تا به سرور دیوار فشار نیاوریم
    with ThreadPoolExecutor(max_workers=2) as pool:
        pages = list(pool.map(fetch, (f"-{low}", f"{low}-{mid}", f"{mid}-{high}", f"{high}-")))
    for extra in filter(None, pages):
        for o in parse_divar_page(extra, label, keep_unpriced=keep_unpriced)[0]:
            found.setdefault(o["url"], o)
    return list(found.values())


def _divar_widgets(page, kind):
    """داده همه ویجت‌های یک نوع در صفحه آگهی."""
    decoder = json.JSONDecoder()
    for match in re.finditer(r'"widget_type"\s*:\s*"%s"\s*,\s*"data"\s*:\s*' % kind, page):
        try:
            data, _ = decoder.raw_decode(page, match.end())
        except ValueError:
            continue
        if isinstance(data, dict):
            yield data


def parse_divar_detail(page):
    text = lambda value: value.strip() if isinstance(value, str) else ""
    info, features, texts, published, posted, district = {}, [], [], "", "", ""
    for data in _divar_widgets(page, "GROUP_INFO_ROW"):
        for item in data.get("items") or []:
            if isinstance(item, dict) and text(item.get("title")) and text(item.get("value")):
                info[text(item["title"])] = text(item["value"])
    for data in _divar_widgets(page, "UNEXPANDABLE_ROW"):
        title, value = text(data.get("title")), text(data.get("value"))
        if title and value and "تصویر" not in title:
            info[title] = value
    for data in _divar_widgets(page, "GROUP_FEATURE_ROW"):
        features += [text(i.get("title")) for i in data.get("items") or []
                     if isinstance(i, dict) and text(i.get("title"))]
    for data in _divar_widgets(page, "DESCRIPTION_ROW"):
        value = text(data.get("text"))
        if value.startswith("انتشار آگهی"):
            published = value
        elif value:
            texts.append(value)
    for kind, key in (("EXPANDABLE_SECTION", "title"), ("LEGEND_TITLE_ROW", "subtitle")):
        for data in _divar_widgets(page, kind):
            if not posted and re.search(r"(پیش|دیروز|امروز).* در ", text(data.get(key))):
                posted = text(data[key])
    match = re.search(r'"district_persian"\s*:\s*("(?:[^"\\]|\\.)*")', page)
    if match:
        district = text(json.loads(match.group(1)))
    return {"info": [{"title": k, "value": v} for k, v in info.items()],
            "features": list(dict.fromkeys(features)), "description": max(texts, key=len, default="")[:3000],
            "published": published, "posted": posted, "district": district}


_DIVAR_DETAILS = {}


def divar_detail(token):
    """جزئیات یک آگهی از صفحه عمومی آن (بدون اطلاعات تماس)."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{4,20}", token or ""):
        raise ValueError("شناسه آگهی معتبر نیست")
    if token not in _DIVAR_DETAILS:
        detail = parse_divar_detail(_fetch_page(f"https://divar.ir/v/{token}"))
        if not any(detail.values()):
            raise RuntimeError("جزئیاتی در صفحه آگهی خوانده نشد.")
        if len(_DIVAR_DETAILS) >= 500:
            _DIVAR_DETAILS.clear()
        _DIVAR_DETAILS[token] = detail
    return _DIVAR_DETAILS[token]


# شیپور برای بعضی شهرها نشانی دیگری دارد
_SHEYPOOR_SLUGS = {"qaemshahr": "qaem-shahr"}


def _city_slugs(slug, site):
    """شکل‌های محتمل نشانی یک شهر؛ شهرهای چندبخشی گاهی خط تیره دارند و گاهی نه."""
    first = _SHEYPOOR_SLUGS.get(slug, slug) if site == "شیپور" else slug
    return list(dict.fromkeys([first, slug, slug.replace("-", "")]))


def _fetch_city(build, slug, site):
    """نخستین نشانی موجود شهر را می‌خواند؛ None یعنی هیچ‌کدام پیدا نشد."""
    for candidate in _city_slugs(slug, site):
        url = build(candidate)
        try:
            return url, _fetch_page(url)
        except urllib.error.HTTPError as exc:
            if exc.code != 404 or slug == "iran":
                raise
    return None, None


def _drop_city(q, name):
    """نام شهر را فقط به‌صورت واژه کامل حذف کن (مثلاً «لار» در «دلار» دست نخورد)."""
    return " ".join(re.sub(rf"(?<![آ-ی]){re.escape(name)}(?![آ-ی])", " ", q).split())


def _plain_city(name):
    return str(name or "").replace("\u200c", "").replace(" ", "").replace("ي", "ی")


def known_city(name):
    """نام ثبت‌شده شهر، حتی اگر دستی با فاصله، سرهم یا حروف عربی نوشته شده باشد."""
    wanted = _plain_city(name).replace("ك", "ک")
    return next((n for n in _DIVAR_CITY_NAMES.values() if _plain_city(n) == wanted), name)


def _wrong_city(names, slug):
    """آیا صفحه‌ای که با این نشانی باز شد برای شهر دیگری است؟"""
    names = {_plain_city(n) for n in names if n}
    return bool(names) and _plain_city(_DIVAR_CITY_NAMES.get(slug)) not in names


def divar_web(q, city=None, category=None, more=False):
    """جستجوی صفحه عمومی دیوار، بدون کلید و ورود؛ فقط صفحه اول نتایج."""
    wanted = (city or os.getenv("DIVAR_CITY", "")).strip()
    slugs = {name: slug for slug, name in _DIVAR_CITY_NAMES.items()}
    slug = slugs.get(wanted, wanted.lower())
    other_city = None  # شهری که نشانی اختصاصی‌اش را نمی‌دانیم
    if not re.fullmatch(r"[a-z-]+", slug):
        other_city, slug = wanted or None, "iran"
    elif slug in _DIVAR_CITY_NAMES:
        q = _drop_city(q, _DIVAR_CITY_NAMES[slug])  # نام شهر در نشانی هست
    query = f"{q} {other_city}" if other_city and other_city not in q else q
    tail = (f"/{category}" if category else "") + ("?" + urllib.parse.urlencode({"q": query[:128]}) if query else "")
    url, page = _fetch_city(lambda s: f"https://divar.ir/s/{s}{tail}", slug, "دیوار")
    if slug in _DIVAR_CITY_NAMES and slug != "iran" and (page is None or _wrong_city(
            re.findall(r'"city_persian"\s*:\s*"([^"\\]+)"', page), slug)):
        other_city, slug = _DIVAR_CITY_NAMES[slug], "iran"
        query = q if other_city in q else f"{q} {other_city}".strip()
        url = f"https://divar.ir/s/iran" + (f"/{category}" if category else "") + "?" + urllib.parse.urlencode({"q": query[:128]})
        page = _fetch_page(url)
    if page is None:
        raise RuntimeError("صفحه شهر در دیوار پیدا نشد.")
    label = None if slug == "iran" else _DIVAR_CITY_NAMES.get(slug, slug)
    property_page = bool(category) and category != "car"
    offers, cards = parse_divar_page(page, label, keep_unpriced=property_page)
    if more or (category and not category.startswith("rent-")):
        offers = _divar_more(url, page, offers, label, property_page)
    if property_page:
        for o in offers:
            o["verified_kind"] = True  # نوع ملک و معامله را خود دسته دیوار تعیین کرده است
    if other_city:
        # در جستجوی سراسری فقط آگهی‌ای را از آن شهر می‌دانیم که نامش را آورده باشد
        mention = re.compile(rf"(?<![آ-ی]){re.escape(other_city)}(?![آ-ی])")
        for o in offers:
            if mention.search(f"{o['title']} {o['description']}"):
                o["location"] = other_city
    if not cards and "kt-post-card" not in page:
        raise RuntimeError("آگهی‌ای در صفحه دیوار خوانده نشد (شاید ساختار صفحه تغییر کرده یا دسترسی محدود است).")
    return offers


# نام دسته‌های صفحه وب در API رسمی کنار
_KENAR_CATEGORIES = {"car": "light", "buy-apartment": "apartment-sell", "rent-apartment": "apartment-rent",
                     "buy-villa": "house-villa-sell", "rent-villa": "house-villa-rent", "buy-old-house": "plot-old"}


def divar(q, city=None, category=None, query=None, more=False):
    """دیوار: با DIVAR_API_KEY از API رسمی کنار، وگرنه از صفحه عمومی سایت."""
    api_key = os.getenv("DIVAR_API_KEY", "").strip()
    if not api_key:
        return divar_web(q, city=city, category=category, more=more)
    url = "https://open-api.divar.ir/v2/open-platform/finder/post"
    city_slug = (city or os.getenv("DIVAR_CITY", "")).strip().lower()
    # دسته و فیلتر ساختاریافته (برند و مدل) دقیق‌تر از متن آزادند
    body = {}
    if category:
        body["category"] = _KENAR_CATEGORIES.get(category, category)
    if query:
        body["query"] = query
    if not category and not query:
        body["query_text"] = q[:128]
    if city_slug and city_slug.isascii():  # API فقط شناسه انگلیسی شهر را می‌شناسد
        body["city"] = city_slug
    req = urllib.request.Request(
        url, data=json.dumps(body, ensure_ascii=False).encode("utf-8"), method="POST",
        headers={"User-Agent": UA, "Accept": "application/json",
                 "Content-Type": "application/json", "X-API-Key": api_key})
    with _open(req, timeout=15) as response:
        data = json.loads(response.read().decode("utf-8", "replace"))
    out, seen = [], set()
    posts = data.get("posts", []) if isinstance(data, dict) else []
    for item in posts:
        if not isinstance(item, dict):
            continue
        token = item.get("token") or item.get("post_token")
        title = item.get("title") or item.get("subject")
        if not title or not token or token in seen:
            continue
        seen.add(token)
        details = item.get("data") if isinstance(item.get("data"), dict) else {}
        nested_status = next((node.get("status") or node.get("condition")
                              for node in _walk_dicts(item)
                              if node.get("status") or node.get("condition")), None)
        nested_description = next((node.get("description") for node in _walk_dicts(item)
                                   if node.get("description")), None)
        price_info = item.get("price") or details.get("price") or item.get("amount")
        if isinstance(price_info, dict):
            price_info = price_info.get("value") or price_info.get("amount")
        try:
            price = int("".join(ch for ch in str(price_info or "") if ch.isdigit()))
        except ValueError:
            continue
        if not price:
            continue
        # Official Kenar docs specify the search price value in Toman.
        post_url = item.get("url") or f"https://divar.ir/v/{token}"
        out.append(offer("دیوار", str(title), price, post_url,
                         description=details.get("description") or item.get("description") or nested_description,
                         status=nested_status, location=item.get("city") or city_slug or None,
                         posted_at=(item.get("last_modified_at") or item.get("created_at") or
                                    item.get("createdAt") or item.get("date")),
                         date_label="آخرین به‌روزرسانی آگهی"))
    return out


SOURCES = {"دیجی‌کالا": digikala, "ترب": torob, "باسلام": basalam,
           "شیپور": sheypoor, "دیوار": divar}
