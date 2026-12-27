"""گزارش قالب صفحه‌های دیوار برای توسعه: python divar_probe.py بابل
فقط ۴ صفحه عمومی را می‌خواند و نتیجه را در divar_probe.txt می‌نویسد."""
import json, re, sys, time

import sources

city = sys.argv[1] if len(sys.argv) > 1 else "بابل"
slug = {name: s for s, name in sources._DIVAR_CITY_NAMES.items()}.get(city, city)
base = f"https://divar.ir/s/{slug}/buy-apartment"
report = []


def add(title, text=""):
    report.append(f"\n===== {title} =====\n{text}")


def fetch(url):
    time.sleep(2)  # فاصله بین درخواست‌ها
    try:
        return sources._fetch_page(url)
    except Exception as exc:
        add("خطا", f"{url}\n{exc}")
        return ""


def around(page, words, size=600):
    for word in words:
        i = page.find(word)
        add(f"{word} (تعداد {page.count(word)})", page[max(0, i - 200):i + size] if i >= 0 else "")


def tokens(page):
    return [c["href"].rsplit("/", 1)[-1] for c in sources._divar_embedded_cards(page)]


first = fetch(base)
rows = list(sources._POST_ROW_RE.finditer(first))
for match in rows[:2]:
    add("داده یک آگهی", first[match.end():match.end() + 2000])
around(first, ["has_next_page", "hasNextPage", "last_post_date", "pagination", "ld+json", "district"])
for number in (1, 2):
    other = tokens(fetch(f"{base}?page={number}"))
    add(f"صفحه page={number}", f"آگهی: {len(other)} | جدید نسبت به صفحه اصلی: {len(set(other) - set(tokens(first)))}")
if rows:
    ad = fetch(f"https://divar.ir/v/{tokens(first)[0]}")
    widgets = sorted(set(re.findall('"widget_type":"([A-Z_]+)"', ad)))
    add("صفحه آگهی", f"حجم: {len(ad)} | ویجت‌ها: {widgets}")
    around(ad, ["GROUP_INFO_ROW", "DESCRIPTION_ROW", "UNEXPANDABLE_ROW", "ld+json", "district", "متراژ"], 900)

with open("divar_probe.txt", "w", encoding="utf-8") as f:
    f.write("\n".join(report))
print("گزارش در divar_probe.txt ذخیره شد")
