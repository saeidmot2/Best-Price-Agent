"""گزارش ساختار کارت‌های آگهی شیپور: python sheypoor_probe.py babol"""
import re, sys, time

import sources

slug = sys.argv[1] if len(sys.argv) > 1 else "babol"
report = []


def add(title, text=""):
    report.append(f"\n== {title} ==\n{text}")


def fetch(url):
    time.sleep(2)
    try:
        return sources._fetch_page(url)
    except Exception as exc:
        add(url, f"خطا: {type(exc).__name__}: {exc}"[:200])
        return ""


def short(text):
    # نشانی‌های بلند و مسیرهای svg گزارش را شلوغ می‌کنند
    text = re.sub(r"(%[0-9A-F]{2}){6,}", "…", text)
    return re.sub(r'\b(d|srcset|srcSet)="[^"]{60,}"', r'\1="…"', text)


def cards(page):
    return [m.start() for m in re.finditer(r'href="/v/', page)]


page = fetch(f"https://www.sheypoor.com/s/{slug}/real-estate")
spots = cards(page)
if spots:
    add("کارت اول", short(page[max(0, spots[0] - 700):spots[0] + 6000])[:3200])
if len(spots) > 3:
    add("کارت چهارم", short(page[spots[3] - 200:spots[3] + 5000])[:1800])
    ad_id = re.search(r"-(\d{6,})\.html", page[spots[0]:spots[0] + 2000])
    start = page.find("self.__next_f")
    where = page.find(ad_id.group(1), start) if ad_id and start >= 0 else -1
    add("داده صفحه", short(page[where - 600:where + 2500])[:2000] if where >= 0 else "یافت نشد")

page = fetch(f"https://www.sheypoor.com/s/{slug}/vehicles")
spots = cards(page)
add("خودرو", f"لینک: {len(spots)}")
if spots:
    add("کارت خودرو", short(page[spots[0] - 200:spots[0] + 5000])[:1500])

with open("sheypoor_probe.txt", "w", encoding="utf-8") as f:
    f.write("\n".join(report))
print("\n".join(report))
