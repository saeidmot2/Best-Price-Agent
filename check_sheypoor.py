"""بررسی خواندن شیپور: python check_sheypoor.py بابل"""
import sys

import sources

city = sys.argv[1] if len(sys.argv) > 1 else "بابل"
for label, category, q in (("خرید آپارتمان", "buy-apartment", ""), ("خودرو", "car", ""),
                           ("محله: کمربندی غربی", "buy-apartment", "کمربندی غربی"), ("کالا: مبل", None, "مبل")):
    try:
        rows = sources.sheypoor(q, city=city, category=category)
    except Exception as exc:
        print(f"\n{label}: خطا: {type(exc).__name__}: {exc}")
        continue
    print(f"\n{label}: {len(rows)} آگهی")
    for o in rows[:3]:
        print("-", o["title"], "|", o["price"] or "بدون قیمت", "|", o["location"], "|", o["posted_label"])
