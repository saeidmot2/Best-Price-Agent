"""بررسی نشانی شهرها در دیوار و شیپور: python check_cities.py  یا  python check_cities.py لار بم خوی"""
import re, sys, time

import sources

cities = sys.argv[1:] or ["تهران", "بابل", "آمل", "قائم‌شهر", "ساری", "لاهیجان", "نیشابور", "کاشان"]
slugs = {name: slug for slug, name in sources._DIVAR_CITY_NAMES.items()}

for city in cities:
    slug = slugs.get(city)
    if not slug:
        print(city, "| نشانی ثبت نشده؛ جستجوی سراسری")
        continue
    line = [city, slug]
    for name, url, pattern in (
            ("دیوار", f"https://divar.ir/s/{slug}", r'"city_persian"\s*:\s*"([^"\\]+)"'),
            ("شیپور", f"https://www.sheypoor.com/s/{slug}", None)):
        time.sleep(2)  # فاصله بین درخواست‌ها
        try:
            page = sources._fetch_page(url)
            found = (re.findall(pattern, page) if pattern else
                     [str(o["location"] or "").split("،")[0].strip()
                      for o in sources.parse_sheypoor_page(page, keep_unpriced=True)[0]])
            ok = found and not sources._wrong_city(found, slug)
            line.append(f"{name}: {'درست' if ok else 'نادرست (' + (found[0] if found else 'بدون آگهی') + ')'}")
        except Exception as exc:
            line.append(f"{name}: خطا {getattr(exc, 'code', type(exc).__name__)}")
    print(" | ".join(line))
