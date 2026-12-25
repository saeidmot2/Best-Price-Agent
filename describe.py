"""شرح کاربرد -> نام‌های احتمالی کالا، با قواعد ساده (وقتی مدل زبانی تنظیم نشده)."""
import re

# (نشانه در شرح، نام‌های کالا)
RULES = [
    (r"دیوار|آویز|آویزون", ["پایه دیواری", "براکت"]),
    (r"(روی|رو) ?(آن|اون|ش)?\b.*(قرار|بذار|بگذار|بزار|بچین)|زیر ?(آن|اون)?\b.*(قرار|بذار|بگذار)", ["پایه", "میز"]),
    (r"نگه ?دار|نگه داش|نگه داره", ["پایه نگهدارنده", "هولدر"]),
    (r"خنک", ["خنک کننده"]),
    (r"گرم (کن|نگه|بشه|شود)", ["گرم کن"]),
    (r"شارژ (کن|کرد|بشه|شود)|شارژ کنم", ["شارژر"]),
    (r"تمیز|پاک کن|جارو", ["تمیز کننده", "جارو"]),
    (r"خرد|ریز کن", ["خردکن"]),
    (r"حمل|ببرم|با خودم", ["کیف"]),
]
FEATURES = [(r"تنظیم", "قابل تنظیم"), (r"تاشو|تا بشه|تا شود|جمع بشه|جمع شود", "تاشو"),
            (r"شارژی", "شارژی"), (r"بی ?سیم|بدون سیم|بلوتوث", "بی سیم"), (r"چرخ", "چرخدار")]
FILLER = set("""چیزی چیز یه یک وسیله وسیله‌ای ای که را رو روی زیر آن اون این با و یا از در به تا برای
می خواهم خوام میخواهم میخوام خواستم دنبال هستم بتوان بشه بشود بتونم بتوانم باشد باشه داشته
قرار دهم بدم بذارم بگذارم بزارم کنم کرد کنه کند شود داد دار نگه ارتفاع ارتفاعش آنرا اونو قابل تنظیم
تاشو شارژی بلوتوثی سیم بی بدون دیوار آویزان آویز خنک گرم شارژ تمیز پاک جارو خرد ریز حمل ببرم خودم
چرخ چرخدار جمع هم خیلی مثلا لطفا کالا""".split())


# قطر اسمی لوله: اینچ -> میلی‌متر (لوله پلیمری)
MM = {1: 32, 2: 63, 3: 90, 4: 110, 6: 160}
NUMBER_WORDS = {"یک": "1", "دو": "2", "سه": "3", "چهار": "4", "شش": "6"}


def reducer(text):
    """«وصل کردن دو سایز مختلف» یعنی تبدیل؛ عدد بزرگ‌تر اول می‌آید."""
    if not re.search(r"وصل|متصل|اتصال|تبدیل", text):
        return None
    for word, digit in NUMBER_WORDS.items():
        text = re.sub(rf"\b{word}\b(?= ?(اینچ|به ))", digit, text)
    found = re.search(r"(\d+)\s*(?:اینچ\S*)?\s*(?:را |رو )?به\s*(?:لوله )?(\d+)\s*(اینچ)?", text)
    if not found or found[1] == found[2]:
        return None
    big, small = sorted((int(found[1]), int(found[2])), reverse=True)
    names = [(f"تبدیل {big} به {small}", "اینچ" if found[3] else ""), (f"بوشن تبدیلی {big} به {small}", "")]
    if found[3] and big in MM and small in MM:
        names.append((f"تبدیل {MM[big]} به {MM[small]}", "لوله"))
    return names


def guess(description):
    """برمی‌گرداند: [(هسته جستجو، ویژگی‌ها), ...]"""
    text = description.replace("ي", "ی").replace("ك", "ک").replace("\u200c", " ")
    sizes = reducer(text)
    if sizes:
        return sizes
    words = [w for w in re.findall(r"[\w]+", text) if w not in FILLER and len(w) > 1]
    thing = " ".join(words[:3])
    features = " ".join(name for pattern, name in FEATURES if re.search(pattern, text))
    heads = next((names for pattern, names in RULES if re.search(pattern, text)), [""])
    cores = [f"{head} {thing}".strip() for head in heads]
    return [(core, features) for core in cores if core] or [(description, "")]
