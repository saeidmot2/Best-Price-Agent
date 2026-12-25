"""مدیریت Providerها با رمزگذاری Fernet و کلید محلی با مجوز محدود."""
import json, os, secrets
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
ROOT=Path(os.getenv("BESTPRICE_DATA_DIR", str(Path(__file__).resolve().parent))).resolve()
DATA=ROOT/"state"/"providers.enc"; KEY=ROOT/"state"/"providers.key"
def _fernet():
    try: from cryptography.fernet import Fernet
    except ImportError as exc:
        hint = "در Termux: pkg install python-cryptography؛ در Linux: python -m pip install -r requirements.txt"
        raise RuntimeError("کتابخانه رمزگذاری cryptography نصب نیست. " + hint) from exc
    KEY.parent.mkdir(parents=True,exist_ok=True)
    if os.getenv("BESTPRICE_MASTER_KEY"): raw=os.environ["BESTPRICE_MASTER_KEY"].encode()
    else:
        if not KEY.exists():
            temp=KEY.with_suffix(".tmp"); temp.write_bytes(Fernet.generate_key()); os.chmod(temp,0o600); temp.replace(KEY)
        raw=KEY.read_bytes().strip()
    return Fernet(raw)
def _read():
    if not DATA.exists(): return {"providers":[],"active_id":None}
    data=json.loads(_fernet().decrypt(DATA.read_bytes()).decode())
    return data if isinstance(data,dict) else {"providers":[],"active_id":None}
def _write(data):
    DATA.parent.mkdir(parents=True,exist_ok=True); temp=DATA.with_suffix(".tmp")
    temp.write_bytes(_fernet().encrypt(json.dumps(data,ensure_ascii=False).encode())); os.chmod(temp,0o600); temp.replace(DATA)
def public(p): return {k:p.get(k) for k in ("id","name","base_url","model","enabled","kind")} | {"has_key":bool(p.get("api_key"))}
def list_all():
    d=_read(); return {"providers":[public(p) for p in d["providers"]],"active_id":d.get("active_id")}
def save(v):
    name=str(v.get("name") or "").strip()[:80]; base=str(v.get("base_url") or "").strip().rstrip("/"); model=str(v.get("model") or "").strip()[:160]
    if not name or not model or not base.startswith("https://"): raise ValueError("نام سرویس، مدل و آدرس HTTPS معتبر الزامی است.")
    d=_read(); pid=str(v.get("id") or secrets.token_hex(8)); old=next((p for p in d["providers"] if p["id"]==pid),None)
    key=str(v.get("api_key") or "").strip()
    if not key and old and old.get("api_key"):
        if old.get("base_url")!=base: raise ValueError("آدرس سرویس عوض شده است؛ کلید API را دوباره وارد کنید.")
        key=old["api_key"]
    p={"id":pid,"name":name,"base_url":base,"model":model,"api_key":key,"enabled":bool(v.get("enabled",True)),"kind":str(v.get("kind") or "custom")}
    if old: d["providers"][d["providers"].index(old)]=p
    else: d["providers"].append(p)
    if v.get("activate",True):
        d["active_id"]=pid
        for item in d["providers"]: item["enabled"]=item["id"]==pid
    _write(d); return public(p)
def activate(pid):
    d=_read()
    if not any(p["id"]==pid for p in d["providers"]): raise ValueError("سرویس پیدا نشد")
    d["active_id"]=pid
    for p in d["providers"]: p["enabled"]=p["id"]==pid
    _write(d); return list_all()
def delete(pid):
    d=_read(); old=len(d["providers"]); d["providers"]=[p for p in d["providers"] if p["id"]!=pid]
    if len(d["providers"])==old: raise ValueError("سرویس پیدا نشد")
    if d.get("active_id")==pid: d["active_id"]=None
    _write(d); return list_all()
def active():
    d=_read(); return next((p for p in d["providers"] if p["id"]==d.get("active_id") and p.get("enabled")),None)
def _request(url,key,method="GET",body=None):
    req=Request(url,data=body,method=method,headers={"Authorization":"Bearer "+key,"Accept":"application/json","Content-Type":"application/json"})
    try:
        with urlopen(req,timeout=30) as r: return json.loads(r.read().decode())
    except HTTPError as e: raise ValueError("خطای API "+str(e.code)+": "+e.read(500).decode("utf-8","replace")) from e
    except (URLError,TimeoutError) as e: raise ValueError("اتصال برقرار نشد: "+str(e)) from e
def test(pid):
    p=next((x for x in _read()["providers"] if x["id"]==pid),None)
    if not p: raise ValueError("سرویس پیدا نشد")
    r=_request(p["base_url"]+"/chat/completions",p["api_key"],"POST",json.dumps({"model":p["model"],"messages":[{"role":"user","content":"Reply OK"}],"max_tokens":8}).encode())
    if not r.get("choices"): raise ValueError("پاسخ API قالب Chat Completions ندارد")
    return "اتصال موفق است؛ پاسخ مدل دریافت شد."
def models(pid):
    p=next((x for x in _read()["providers"] if x["id"]==pid),None)
    if not p: raise ValueError("سرویس پیدا نشد")
    r=_request(p["base_url"]+"/models",p["api_key"]); return [str(x.get("id")) for x in r.get("data",[]) if isinstance(x,dict) and x.get("id")]