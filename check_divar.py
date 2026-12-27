"""بررسی خواندن دیوار: python check_divar.py بابل
صفحه دریافتی در divar_page.html ذخیره می‌شود تا در صورت خطا قابل بررسی باشد."""
import sys, urllib.parse

import sources

city = sys.argv[1] if len(sys.argv) > 1 else "بابل"
slugs = {name: slug for slug, name in sources._DIVAR_CITY_NAMES.items()}
if city in slugs:
    url = f"https://divar.ir/s/{slugs[city]}/buy-apartment"
else:
    url = "https://divar.ir/s/iran/buy-apartment?" + urllib.parse.urlencode({"q": city})
print("URL:", url)
page = sources._fetch_page(url)
with open("divar_page.html", "w", encoding="utf-8") as f:
    f.write(page)
offers, cards = sources.parse_divar_page(page, city, keep_unpriced=True)
print("حجم صفحه:", len(page), "| لینک آگهی:", page.count('href="/v/'),
      "| آگهی داده‌ای:", len(sources._divar_embedded_cards(page)),
      "| کارت:", cards, "| آگهی خوانده‌شده:", len(offers), "| قیمت‌دار:", sum(bool(o["price"]) for o in offers))
for o in offers[:5]:
    print("-", o["title"], "|", o["price"] or "بدون قیمت")

# صفحه‌های بازه قیمت و جزئیات یک آگهی
everything = sources.divar_web("", city=city, category="buy-apartment")
print("با بازه‌های قیمت:", len(everything), "آگهی")
if everything:
    detail = sources.divar_detail(everything[0]["url"].rsplit("/", 1)[-1])
    print("جزئیات:", detail["info"][:4], "| محله:", detail["district"] or "-", "|", detail["posted"] or "-")
