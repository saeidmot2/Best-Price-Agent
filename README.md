# Best-Price-Agent


نیاز: فقط Python 3.9 یا بالاتر (بدون نصب کتابخانه).

## اجرا روی کامپیوتر
    python server.py
سپس در مرورگر: http://127.0.0.1:8765
گوشی در همان وای‌فای: `python server.py --lan` و آدرس `http://IP-کامپیوتر:8765`
(در این حالت هر کسی در همان شبکه می‌تواند از آن استفاده کند.)

## اجرا روی خود گوشی اندروید (Termux)
    pkg install python git
    git clone https://github.com/saeidmot2/Best-Price-Agent && cd Best-Price-Agent
    python server.py

## هوشمندتر کردن (اختیاری)
بدون مدل زبانی هم کار می‌کند. با یک سرویس سازگار با OpenAI یا مدل محلی، شرح‌های طولانی را
بهتر می‌فهمد و پیشنهاد خرید می‌نویسد:

    export LLM_BASE_URL=http://localhost:11434/v1
    export LLM_MODEL=نام-مدل
    export LLM_API_KEY=...

## اگر فروشگاهی خطا داد
فیلترشکن را خاموش کنید، بعد با `DEBUG=1 python server.py` اجرا کنید و فایل `debug_*.json`
و متن خطا را بفرستید. APIها غیررسمی‌اند و گاهی تغییر می‌کنند.
