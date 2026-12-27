"""بررسی جستجوی ملک مانند خود برنامه: python check_search.py "قائم‌شهر" [اجاره]"""
import sys

import agent, sources

city = sys.argv[1] if len(sys.argv) > 1 else "قائم‌شهر"
deal = sys.argv[2] if len(sys.argv) > 2 else "خرید"
category = sources.divar_property_category(deal, "آپارتمان")

try:
    rows = sources.divar("", city=sources.known_city(city), category=category)
    print("خواندن مستقیم دیوار:", len(rows), "| شهرها:", sorted({str(o["location"]) for o in rows}))
    for o in rows[:3]:
        print("-", o["title"], "|", o["price"])
except Exception as exc:
    print("خواندن مستقیم دیوار: خطا:", type(exc).__name__, exc)

result = agent.search("", use_ai=False, search_kind="real_estate", cities=[city],
                      transaction_type=deal, include_divar=True)
print("نتیجه برنامه:", len(result["results"]), "| خطا:", result["errors"] or "-")
