"""آیا باسلام و ترب شهر فروشنده را می‌دهند؟ python stores_probe.py مبل"""
import json, sys

import sources

q = sys.argv[1] if len(sys.argv) > 1 else "مبل"


def show(title, value, size=1200):
    print(f"\n== {title} ==\n{json.dumps(value, ensure_ascii=False)[:size]}")


try:
    data = sources.get_json("https://search.basalam.com/ai-engine/api/v2.0/product/search",
                            {"q": q, "rows": 3, "start": 0})
    first = (data.get("products") or [{}])[0]
    show("باسلام: کلیدها", sorted(first), 600)
    show("باسلام: غرفه", first.get("vendor"))
except Exception as exc:
    show("باسلام: خطا", f"{type(exc).__name__}: {exc}")

try:
    data = sources.get_json("https://api.torob.com/v4/base-product/search/", {"q": q, "page": 0, "size": 3})
    first = (data.get("results") or [{}])[0]
    show("ترب: کلیدهای پاسخ", sorted(data), 400)
    show("ترب: کالای اول", {k: v for k, v in first.items() if "url" not in k})
    sellers = sources.get_json("https://api.torob.com/v4/base-product/sellers/", {"prk": first.get("random_key")})
    show("ترب: فروشنده اول", (sellers.get("results") or [{}])[0], 1800)
    show("ترب: شهر فروشنده‌ها", [s.get("shop_name2") for s in sellers.get("results") or []][:40], 800)
except Exception as exc:
    show("ترب: خطا", f"{type(exc).__name__}: {exc}")
