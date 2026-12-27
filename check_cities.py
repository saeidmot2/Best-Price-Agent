"""بررسی نشانی شهرها در دیوار و شیپور: python check_cities.py  یا  python check_cities.py لار بم خوی"""
import re, sys, time

import sources

slugs = {name: slug for slug, name in sources._DIVAR_CITY_NAMES.items()}
# بدون ورودی: شهرهای چندبخشی که نشانی‌شان بیشتر احتمال خطا دارد
cities = sys.argv[1:] or ["بابل", "آمل", "قائم‌شهر"] + [n for n, s in slugs.items() if "-" in s and n != "قائم‌شهر"]

for city in cities:
    slug = slugs.get(city)
    if not slug:
        print(city, "| نشانی ثبت نشده؛ جستجوی سراسری")
        continue
    line = [city]
    for name, build, pattern in (
            ("دیوار", lambda s: f"https://divar.ir/s/{s}", r'"city_persian"\s*:\s*"([^"\\]+)"'),
            ("شیپور", lambda s: f"https://www.sheypoor.com/s/{s}/real-estate", None)):
        time.sleep(2)  # فاصله بین درخواست‌ها
        try:
            url, page = sources._fetch_city(build, slug, name)
            if page is None:
                line.append(f"{name}: پیدا نشد")
                continue
            found = (re.findall(pattern, page) if pattern else
                     [str(o["location"] or "").split("،")[0].strip()
                      for o in sources.parse_sheypoor_page(page, keep_unpriced=True)[0]])
            ok = found and not sources._wrong_city(found, slug)
            used = url.split("/s/")[1].split("/")[0]
            line.append(f"{name}: {'درست ' + used if ok else 'نادرست (' + (found[0] if found else 'بدون آگهی') + ')'}")
        except Exception as exc:
            line.append(f"{name}: خطا {getattr(exc, 'code', type(exc).__name__)}")
    print(" | ".join(line), flush=True)
