"""رابط وب: python server.py (برای دسترسی از گوشی در همان وای‌فای: python server.py --lan)"""
import difflib, errno, hashlib, json, os, re, sys, time, traceback, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import agent, providers, sources

DATA_DIR = Path(os.getenv("BESTPRICE_DATA_DIR", str(Path(__file__).resolve().parent)))
PAGE = DATA_DIR / "index.html"
REPORTS_FILE = DATA_DIR / "state" / "manual_suspicious.json"


def _normalized_words(value):
    text = str(value or "").lower().translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
    text = re.sub(r"[^a-z0-9\u0600-\u06ff]+", " ", text)
    ignored = {"گوشی", "موبایل", "سامسونگ", "samsung", "اصل", "اورجینال", "قیمت", "فروش", "فروشی", "آکبند", "نو"}
    return set(text.split()) - ignored


_COLORS = {"مشکی", "سفید", "آبی", "قرمز", "سبز", "زرد", "صورتی", "خاکستری", "طوسی", "قهوه", "کرم",
           "بنفش", "نارنجی", "نقره", "طلایی", "سرمه", "black", "white", "blue", "red", "green"}


def _similar_words(words, flagged):
    """شباهت دو عنوان؛ عنوان خیلی کلی یا رنگ متفاوت «مشابه» حساب نمی‌شود."""
    if not words or not flagged:
        return False
    if words == flagged:
        return True
    ours, theirs = words & _COLORS, flagged & _COLORS
    if ours and theirs and not ours & theirs:
        return False
    if len(words & flagged) / max(len(words), len(flagged)) >= 0.7:
        return True
    return difflib.SequenceMatcher(None, " ".join(sorted(words)), " ".join(sorted(flagged))).ratio() >= 0.85


def _capacity_tokens(value):
    # ارقام فارسی/عربی و نیم‌فاصله را پیش از استخراج ظرفیت استاندارد کن.
    text = agent.normalize_product_text(value).lower().replace("‌", " ")
    found = set()
    for amount, unit in re.findall(r"(?<!\d)(\d{2,5})\s*(gb|گیگ(?:ابایت)?|tb|ترابایت)", text, re.I):
        found.add(("tb:" if unit.lower() in ("tb", "ترابایت") else "gb:") + amount)
    return found


def load_manual_reports():
    try:
        data = json.loads(REPORTS_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            return []
        for report in data:
            if not isinstance(report, dict):
                continue
            identity = "|".join(str(report.get(key) or "") for key in ("action", "url", "seller", "source", "title"))
            report.setdefault("id", hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16])
            report.setdefault("active", True)
        return [report for report in data if isinstance(report, dict)]
    except (OSError, ValueError):
        return []


def _write_manual_reports(reports):
    REPORTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp = REPORTS_FILE.with_suffix(".tmp")
    temp.write_text(json.dumps(reports[-1000:], ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(REPORTS_FILE)


def list_manual_reports():
    return [{"id": item["id"], "action": item.get("action", "similar"),
             "title": item.get("title") or item.get("url") or "آگهی بدون عنوان",
             "url": item.get("url", ""), "seller": item.get("seller", ""),
             "source": item.get("source", ""), "price": item.get("price", 0),
             "active": item.get("active", True)} for item in load_manual_reports()]


def delete_manual_report(report_id):
    reports = load_manual_reports()
    kept = [item for item in reports if item.get("id") != str(report_id)]
    if len(kept) == len(reports):
        raise ValueError("معیار حذف موردنظر پیدا نشد")
    _write_manual_reports(kept)
    return len(kept)


def set_manual_report_active(report_id, active):
    reports = load_manual_reports()
    for report in reports:
        if report.get("id") == str(report_id):
            report["active"] = bool(active)
            _write_manual_reports(reports)
            return True
    raise ValueError("قانون حذف موردنظر پیدا نشد")


def save_manual_report(payload):
    title = str(payload.get("title") or "").strip()[:500]
    url = str(payload.get("url") or "").strip()[:2000]
    action = str(payload.get("action") or "similar").strip()
    allowed = {"exact", "seller", "similar_price", "model", "similar", "source"}
    if action not in allowed:
        raise ValueError("نوع حذف معتبر نیست")
    if not url.startswith(("https://", "http://")):
        raise ValueError("لینک آگهی معتبر نیست")
    seller = str(payload.get("seller") or "").strip()[:300]
    source = str(payload.get("source") or "").strip()[:100]
    if action == "seller" and not seller:
        raise ValueError("نام فروشنده در اطلاعات این آگهی موجود نیست؛ حذف فروشنده ممکن نیست.")
    if action == "source" and not source:
        raise ValueError("منبع آگهی مشخص نیست.")
    words = sorted(_normalized_words(title))
    identity = "|".join((action, url, seller, source, title))
    report = {"id": hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16],
              "title": title, "url": url, "words": words, "action": action,
              "seller": seller, "source": source, "active": True}
    try:
        report["price"] = int(payload.get("price") or 0)
    except (TypeError, ValueError):
        report["price"] = 0
    reports = load_manual_reports()
    key = (action, url, seller.casefold(), source.casefold())
    existing = next((x for x in reports
                     if (x.get("action", "similar"), x.get("url"), str(x.get("seller") or "").casefold(),
                         str(x.get("source") or "").casefold()) == key), None)
    if existing:
        existing["active"] = True
    else:
        reports.append(report)
    _write_manual_reports(reports)
    return len(reports)


def _same_reported_model(current_title, flagged_title):
    """مدل یکسان را با حذف تفاوت فاصله/زبان و برندهای ناقص تشخیص می‌دهد."""
    current_model = agent.model_of(current_title)
    flagged_model = agent.model_of(flagged_title)
    if not current_model or not flagged_model:
        return False
    current_signature = agent._model_signature(current_model)
    flagged_signature = agent._model_signature(flagged_model)
    if not current_signature or current_signature != flagged_signature:
        return False
    current_brand = agent.brand_of(current_title)
    flagged_brand = agent.brand_of(flagged_title)
    # اگر هر دو برند مشخص باشند باید یکسان باشند؛ نبودن برند در یکی از آگهی‌ها
    # نباید مانع حذف نسخه‌های هم‌مدل شود.
    return not (current_brand and flagged_brand and current_brand != flagged_brand)


def filter_manual_suspicious(result):
    if not isinstance(result, dict) or not isinstance(result.get("results"), list):
        return result
    reports = load_manual_reports()
    if not reports:
        result["manual_hidden_count"] = 0
        return result
    kept, hidden = [], 0
    for offer in result["results"]:
        title = str(offer.get("title") or "")
        url = str(offer.get("url") or "")
        words = _normalized_words(title)
        blocked = False
        for report in reports:
            if not report.get("active", True):
                continue
            if url and url == report.get("url"):
                blocked = True
                break
            action = report.get("action", "similar")
            if action == "exact":
                continue
            if action == "seller":
                if report.get("seller") and str(offer.get("seller") or "").strip().casefold() == str(report["seller"]).strip().casefold():
                    blocked = True
                    break
                continue
            if action == "source":
                if report.get("source") and str(offer.get("source") or "").casefold() == str(report["source"]).casefold():
                    flagged = set(report.get("words") or [])
                    if _similar_words(words, flagged):
                        blocked = True
                        break
                continue
            flagged_title = report.get("title") or ""
            # برای مدل‌های دقیق (و گزینه «مشابه / فیک») شناسه مدل را
            # مستقل از فاصله، زبان و برچسب ناقص برند مقایسه می‌کنیم.
            # این کار اختلاف iPhone18 / iPhone 18 / آیفون ۱۸ را پوشش می‌دهد.
            current_capacity = _capacity_tokens(title)
            flagged_capacity = _capacity_tokens(flagged_title)
            # برای «مشابه / فیک» ظرفیت‌های متفاوت را با هم حذف نکن؛
            # اما گزینه «همین مدل» عمداً همه ظرفیت‌های آن مدل را پوشش می‌دهد.
            if action != "model" and current_capacity and flagged_capacity and current_capacity.isdisjoint(flagged_capacity):
                continue
            current_model = agent.model_of(title)
            flagged_model = agent.model_of(flagged_title)
            current_signature = agent._model_signature(current_model)
            flagged_signature = agent._model_signature(flagged_model)
            current_brand = agent.brand_of(title)
            flagged_brand = agent.brand_of(flagged_title)
            # وقتی هر دو آگهی مدل مشخص دارند، شباهت متنی نباید نسخه متفاوت
            # (مثلاً iPhone 18 Pro) یا برند متفاوت را به‌عنوان همان کالای فیک حذف کند.
            if action == "similar":
                if current_signature and flagged_signature and current_signature != flagged_signature:
                    continue
                if current_brand and flagged_brand and current_brand != flagged_brand:
                    continue
            same_model = _same_reported_model(title, flagged_title)
            if action == "model" and same_model:
                blocked = True
                break
            if action == "model":
                continue
            if action == "similar" and same_model:
                blocked = True
                break
            flagged = set(report.get("words") or _normalized_words(flagged_title))
            if not words or not flagged:
                continue
            similar = _similar_words(words, flagged)
            if action == "similar_price":
                price = int(offer.get("price") or 0)
                reference = int(report.get("price") or 0)
                similar = similar and price > 0 and reference > 0 and abs(price-reference) / max(price, reference) <= 0.20
            if action in ("model", "similar", "similar_price") and similar:
                blocked = True
                break
        if blocked:
            hidden += 1
        else:
            kept.append(offer)
    result["results"] = kept
    result["manual_hidden_count"] = hidden
    return result


def _parse_city_list(raw):
    """Parse selected city slugs/names from an optional JSON array."""
    if not raw:
        return []
    try:
        values = json.loads(raw)
    except (TypeError, ValueError):
        return []
    if not isinstance(values, list):
        return []
    result, seen = [], set()
    for item in values:
        value = str(item or "").strip()
        key = value.casefold()
        if value and key not in seen:
            seen.add(key)
            result.append(value)
    return result


_SEARCH_CACHE = {}
CACHE_SECONDS = 180


def cached_search(*args, **kwargs):
    """همان جستجو تا سه دقیقه دوباره از منابع گرفته نمی‌شود."""
    key = json.dumps([args, kwargs], ensure_ascii=False, sort_keys=True)
    saved = _SEARCH_CACHE.get(key)
    if saved and time.monotonic() - saved[0] < CACHE_SECONDS:
        return dict(json.loads(saved[1]), cached=True)
    result = agent.search(*args, **kwargs)
    late = any("منتظر نماندیم" in str(v) for v in (result.get("errors") or {}).values())
    if result.get("results") and not late:
        if len(_SEARCH_CACHE) >= 20:
            _SEARCH_CACHE.clear()
        _SEARCH_CACHE[key] = (time.monotonic(), json.dumps(result, ensure_ascii=False))
    return result


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        sys.stderr.write("[%s] %s\n" % (self.log_date_time_string(), fmt % args))

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        if url.path == "/":
            try:
                self.reply(PAGE.read_bytes(), "text/html")
            except OSError:
                self.json_reply({"error": "فایل index.html پیدا نشد"}, 500)
        elif url.path == "/api/health":
            self.json_reply({"ok": True, "service": "Best-Price-Agent", "port": 8001})
        elif url.path == "/api/ai-status":
            self.json_reply({"connected": agent.ai_connected()})
        elif url.path == "/api/providers":
            self.json_reply(providers.list_all())
        elif url.path == "/api/reports":
            host = (self.headers.get("Host") or "").split(":")[0]
            if self.client_address[0] != "127.0.0.1" or host not in ("127.0.0.1", "localhost"):
                return self.send_error(403)
            self.json_reply({"reports": list_manual_reports()})
        elif url.path == "/api/divar-detail":
            token = urllib.parse.parse_qs(url.query).get("token", [""])[0]
            try:
                self.json_reply(sources.divar_detail(token))
            except ValueError as exc:
                self.json_reply({"error": str(exc)}, 400)
            except (OSError, RuntimeError) as exc:
                self.json_reply({"error": f"{type(exc).__name__}: {exc}"}, 502)
        elif url.path == "/api/search":
            params = urllib.parse.parse_qs(url.query)
            q = params.get("q", [""])[0].strip()
            if not q and params.get("search_kind", ["product"])[0] == "product":
                return self.json_reply({"error": "عبارت جستجو خالی است"}, 400)
            try:
                result = cached_search(q, params.get("mode", ["name"])[0],
                                      params.get("ai", ["1"])[0] == "1",
                                      params.get("stage", [None])[0],
                                      params.get("divar", ["0"])[0] == "1",
                                      params.get("sheypoor", ["0"])[0] == "1",
                                      search_kind=params.get("search_kind", ["product"])[0],
                                      city=params.get("city", [""])[0],
                                      cities=_parse_city_list(params.get("cities", [""])[0]),
                                      transaction_type=params.get("transaction_type", ["خرید"])[0],
                                      property_type=params.get("property_type", ["آپارتمان"])[0],
                                      vehicle_make=params.get("vehicle_make", [""])[0],
                                      vehicle_model=params.get("vehicle_model", [""])[0],
                                      vehicle_part=params.get("vehicle_part", [""])[0],
                                      area=params.get("area", [""])[0][:80])
                self.json_reply(filter_manual_suspicious(result))
            except Exception as exc:
                traceback.print_exc()
                self.json_reply({"error": f"{type(exc).__name__}: {exc}",
                                 "message": "خطای داخلی هنگام پردازش جستجو؛ گزارش کامل در ترمینال موجود است."}, 500)
        else:
            self.send_error(404)

    def do_POST(self):
        _SEARCH_CACHE.clear()
        size = int(self.headers.get("Content-Length") or 0)
        host = (self.headers.get("Host") or "").split(":")[0]
        if self.path not in ("/api/config", "/api/report", "/api/report-status", "/api/report-delete", "/api/providers", "/api/providers/activate", "/api/providers/delete", "/api/providers/test", "/api/providers/models") or self.client_address[0] != "127.0.0.1" \
                or host not in ("127.0.0.1", "localhost") \
                or self.headers.get("Content-Type", "").split(";")[0] != "application/json" or not 0 < size <= 8000:
            return self.send_error(403)
        try:
            data = json.loads(self.rfile.read(size))
            if self.path == "/api/report":
                count = save_manual_report(data)
                return self.json_reply({"ok": True, "reports": count, "message": "قانون حذف ذخیره شد؛ نتایج دوباره از منابع جستجو می‌شوند."})
            if self.path == "/api/report-status":
                changed = set_manual_report_active(data.get("id"), data.get("active"))
                return self.json_reply({"ok": changed, "reports": list_manual_reports()})
            if self.path == "/api/report-delete":
                count = delete_manual_report(data.get("id"))
                return self.json_reply({"ok": True, "reports": list_manual_reports(), "count": count})
            if self.path == "/api/providers":
                item = providers.save(data)
                return self.json_reply({"ok": True, "provider": item, "providers": providers.list_all()})
            if self.path == "/api/providers/activate":
                return self.json_reply(providers.activate(str(data.get("id") or "")))
            if self.path == "/api/providers/delete":
                return self.json_reply(providers.delete(str(data.get("id") or "")))
            if self.path == "/api/providers/test":
                return self.json_reply({"message": providers.test(str(data.get("id") or ""))})
            if self.path == "/api/providers/models":
                return self.json_reply({"models": providers.models(str(data.get("id") or ""))})
            message = agent.save_config(str(data["base"]), str(data.get("key", "")), str(data["model"]))
        except (ValueError, KeyError, TypeError, RuntimeError) as exc:
            return self.json_reply({"error": str(exc)}, 400)
        self.json_reply({"message": message})

    def json_reply(self, data, status=200):
        self.reply(json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json", status)

    def reply(self, body, kind, status=200):
        self.send_response(status)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    host = "0.0.0.0" if "--lan" in sys.argv else "127.0.0.1"
    requested_port = 8001
    try:
        server = ThreadingHTTPServer((host, requested_port), Handler)
    except OSError as e:
        if e.errno == errno.EADDRINUSE:
            sys.exit("پورت 8001 اشغال است؛ سرور قبلی را متوقف کنید. برنامه پورت دیگری انتخاب نمی‌کند.")
        raise
    print(f"آماده: http://127.0.0.1:{requested_port}", flush=True)
    server.serve_forever()


def api_call(method, request_path, body=""):
    """اجرای مستقیم API داخلی برای نسخه اندروید؛ بدون HTTP و بدون بازکردن پورت."""
    parsed = urllib.parse.urlparse(request_path)
    path = parsed.path
    params = urllib.parse.parse_qs(parsed.query)
    try:
        if method == "GET" and path == "/api/ai-status":
            return {"connected": agent.ai_connected()}, 200
        if method == "GET" and path == "/api/providers":
            return providers.list_all(), 200
        if method == "GET" and path == "/api/reports":
            return {"reports": list_manual_reports()}, 200
        if method == "GET" and path == "/api/divar-detail":
            return sources.divar_detail(params.get("token", [""])[0]), 200
        if method == "GET" and path == "/api/search":
            q = params.get("q", [""])[0].strip()
            search_kind = params.get("search_kind", ["product"])[0]
            if not q and search_kind == "product":
                return {"error": "عبارت جستجو خالی است"}, 400
            result = cached_search(q, params.get("mode", ["name"])[0],
                                 params.get("ai", ["1"])[0] == "1",
                                 params.get("stage", [None])[0],
                                 params.get("divar", ["0"])[0] == "1",
                                 params.get("sheypoor", ["0"])[0] == "1",
                                 search_kind=search_kind,
                                 city=params.get("city", [""])[0],
                                 cities=_parse_city_list(params.get("cities", [""])[0]),
                                 transaction_type=params.get("transaction_type", ["خرید"])[0],
                                 property_type=params.get("property_type", ["آپارتمان"])[0],
                                 vehicle_make=params.get("vehicle_make", [""])[0],
                                 vehicle_model=params.get("vehicle_model", [""])[0],
                                 vehicle_part=params.get("vehicle_part", [""])[0],
                                 area=params.get("area", [""])[0][:80])
            return filter_manual_suspicious(result), 200
        if method == "POST":
            _SEARCH_CACHE.clear()
            data = json.loads(body or "{}")
            if path == "/api/report":
                count = save_manual_report(data)
                return {"ok": True, "reports": count, "message": "قانون حذف ذخیره شد؛ نتایج دوباره از منابع جستجو می‌شوند."}, 200
            if path == "/api/report-status":
                changed = set_manual_report_active(data.get("id"), data.get("active"))
                return {"ok": changed, "reports": list_manual_reports()}, 200
            if path == "/api/report-delete":
                count = delete_manual_report(data.get("id"))
                return {"ok": True, "reports": list_manual_reports(), "count": count}, 200
            if path == "/api/providers":
                item = providers.save(data)
                return {"ok": True, "provider": item, "providers": providers.list_all()}, 200
            if path == "/api/providers/activate":
                return providers.activate(str(data.get("id") or "")), 200
            if path == "/api/providers/delete":
                return providers.delete(str(data.get("id") or "")), 200
            if path == "/api/providers/test":
                return {"message": providers.test(str(data.get("id") or ""))}, 200
            if path == "/api/providers/models":
                return {"models": providers.models(str(data.get("id") or ""))}, 200
            if path == "/api/config":
                message = agent.save_config(str(data["base"]), str(data.get("key", "")), str(data["model"]))
                return {"message": message}, 200
        return {"error": "مسیر درخواست پشتیبانی نمی‌شود"}, 404
    except (ValueError, KeyError, TypeError, RuntimeError) as exc:
        return {"error": str(exc)}, 400
    except Exception as exc:
        traceback.print_exc()
        return {"error": f"{type(exc).__name__}: {exc}", "message": "خطای داخلی هنگام پردازش درخواست."}, 500
