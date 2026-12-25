"""Start the bundled Best-Price-Agent backend inside the Android app."""
import os
import sys
import threading
from pathlib import Path

_server = None
_thread = None


def start(data_dir):
    global _server, _thread
    root = Path(data_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    (root / "state").mkdir(parents=True, exist_ok=True)
    os.environ["BESTPRICE_DATA_DIR"] = str(root)
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))

    if _server is not None:
        return "already-running"

    import server
    server.DATA_DIR = root
    server.PAGE = root / "index.html"
    server.REPORTS_FILE = root / "state" / "manual_suspicious.json"
    _server = server.ThreadingHTTPServer(("127.0.0.1", 8001), server.Handler)
    _thread = threading.Thread(target=_server.serve_forever, name="bestprice-http", daemon=True)
    _thread.start()
    return "started"
