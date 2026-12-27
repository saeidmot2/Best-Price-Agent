"""گزارش قالب صفحه‌های شیپور برای توسعه: python sheypoor_probe.py babol
فقط چند صفحه عمومی را می‌خواند و نتیجه کوتاه را در sheypoor_probe.txt می‌نویسد."""
import re, sys, time

import sources

slug = sys.argv[1] if len(sys.argv) > 1 else "babol"
report = []


def add(title, text=""):
    report.append(f"\n== {title} ==\n{text}")


def fetch(url):
    time.sleep(2)  # فاصله بین درخواست‌ها
    try:
        page = sources._fetch_page(url)
    except Exception as exc:
        add(url, f"خطا: {type(exc).__name__}: {exc}"[:200])
        return ""
    add(url, f"حجم: {len(page)}")
    return page


def around(page, word, before=150, size=500):
    i = page.find(word)
    add(f"{word} (تعداد {page.count(word)})", page[max(0, i - before):i + size] if i >= 0 else "")


def links(page):
    found = re.findall(r'href="((?:https://www\.sheypoor\.com)?/v/[^"]+)"', page)
    return list(dict.fromkeys(found))


try:  # روش فعلی برنامه
    rows = sources.sheypoor("آپارتمان", city=slug)
    add("API فعلی", f"آگهی: {len(rows)} | " + str([(r['title'], r['price'], r['location']) for r in rows[:2]])[:400])
except Exception as exc:
    add("API فعلی", f"خطا: {type(exc).__name__}: {exc}"[:200])

base = f"https://www.sheypoor.com/s/{slug}/real-estate"
first = fetch(base)
ads = links(first)
add("لینک آگهی", f"{len(ads)} | {ads[:2]}")
add("نشانه‌ها", str({w: first.count(w) for w in
                     ["__NEXT_DATA__", "self.__next_f", "ld+json", "<article", "تومان", "floorSize"]}))
around(first, "<article", 0, 1800)
around(first, "application/ld+json", 0, 600)
second = links(fetch(base + "?page=2"))
add("صفحه ۲", f"لینک: {len(second)} | جدید: {len(set(second) - set(ads))}")
fetch(f"https://www.sheypoor.com/s/{slug}/vehicles")
if ads:
    url = ads[0] if ads[0].startswith("http") else "https://www.sheypoor.com" + ads[0]
    ad = fetch(url)
    around(ad, "application/ld+json", 0, 900)
    around(ad, "متراژ", 300, 700)

with open("sheypoor_probe.txt", "w", encoding="utf-8") as f:
    f.write("\n".join(report))
print("\n".join(report)[:9000])
