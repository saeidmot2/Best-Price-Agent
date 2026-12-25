"""Bridge to the backend without starting an HTTP server."""
import json
import os
import sys
from pathlib import Path

_root = None
_server_module = None


def initialize(data_dir):
    global _root, _server_module
    _root = Path(data_dir).resolve()
    _root.mkdir(parents=True, exist_ok=True)
    (_root / "state").mkdir(parents=True, exist_ok=True)
    os.environ["BESTPRICE_DATA_DIR"] = str(_root)
    if str(_root) not in sys.path:
        sys.path.insert(0, str(_root))
    import agent, providers, server
    agent.CONFIG_FILE = _root / "config.json"
    providers.ROOT = _root
    providers.DATA = _root / "state" / "providers.enc"
    providers.KEY = _root / "state" / "providers.key"
    server.DATA_DIR = _root
    server.PAGE = _root / "index.html"
    server.REPORTS_FILE = _root / "state" / "manual_suspicious.json"
    _server_module = server
    return "ready"


def request(path, method="GET", body=""):
    if _server_module is None:
        raise RuntimeError("موتور برنامه هنوز آماده نشده است")
    data, status = _server_module.api_call(str(method).upper(), str(path), str(body or ""))
    return json.dumps({"status": status, "body": data}, ensure_ascii=False)
