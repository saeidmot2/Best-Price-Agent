"""ساخت config.json برای فهم بهتر «شرح کالا»: python setup.py"""
import json
from pathlib import Path

path = Path(__file__).with_name("config.json")
base = input("آدرس سرویس (مثلاً https://.../v1): ").strip()
key = input("کلید API: ").strip()
model = input("نام مدل: ").strip()
if not (base.startswith("http") and model):
    raise SystemExit("آدرس باید با http شروع شود و نام مدل لازم است. چیزی ذخیره نشد.")
path.write_text(json.dumps({"llm_base_url": base, "llm_api_key": key, "llm_model": model}, ensure_ascii=False, indent=2), encoding="utf-8")
path.chmod(0o600)
print("ذخیره شد. حالا برنامه را دوباره اجرا کنید: python server.py")
