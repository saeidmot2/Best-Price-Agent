"""رابط وب: python server.py (برای دسترسی از گوشی در همان وای‌فای: python server.py --lan)"""
import errno, json, os, sys, traceback, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import agent

PAGE = Path(__file__).with_name("index.html")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        # درخواست‌ها و خطاها در ترمینال Termux قابل مشاهده باشند.
        sys.stderr.write("[%s] %s\n" % (self.log_date_time_string(), fmt % args))

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        if url.path == "/":
            try:
                self.reply(PAGE.read_bytes(), "text/html")
            except OSError:
                self.json_reply({"error": "فایل index.html پیدا نشد"}, 500)
        elif url.path == "/api/health":
            self.json_reply({"ok": True, "service": "Best-Price-Agent"})
        elif url.path == "/api/search":
            params = urllib.parse.parse_qs(url.query)
            q = params.get("q", [""])[0].strip()
            if not q:
                return self.json_reply({"error": "عبارت جستجو خالی است"}, 400)
            try:
                result = agent.search(q, params.get("mode", ["name"])[0],
                                      params.get("ai", ["1"])[0] == "1",
                                      params.get("stage", [None])[0])
                self.json_reply(result)
            except Exception as exc:
                traceback.print_exc()
                self.json_reply({"error": f"{type(exc).__name__}: {exc}",
                                 "message": "خطای داخلی هنگام پردازش جستجو؛ گزارش کامل در ترمینال موجود است."}, 500)
        else:
            self.send_error(404)

    def do_POST(self):
        # فقط از خود گوشی؛ نوع JSON و بررسی Host جلوی درخواست سایت‌های دیگر را می‌گیرد
        size = int(self.headers.get("Content-Length") or 0)
        host = (self.headers.get("Host") or "").split(":")[0]
        if (self.path != "/api/config" or self.client_address[0] != "127.0.0.1"
                or host not in ("127.0.0.1", "localhost")
                or self.headers.get("Content-Type") != "application/json" or not 0 < size <= 4000):
            return self.send_error(403)
        try:
            data = json.loads(self.rfile.read(size))
            message = agent.save_config(str(data["base"]), str(data.get("key", "")), str(data["model"]))
        except (ValueError, KeyError, TypeError):
            return self.send_error(400)
        self.json_reply({"message": message})

    def json_reply(self, data, status=200):
        self.reply(json.dumps(data, ensure_ascii=False).encode("utf-8"),
                   "application/json", status)

    def reply(self, body, kind, status=200):
        self.send_response(status)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    host = "0.0.0.0" if "--lan" in sys.argv else "127.0.0.1"
    requested_port = int(os.getenv("PORT", "8765"))
    for port in range(requested_port, 65536):
        try:
            server = ThreadingHTTPServer((host, port), Handler)
            break
        except OSError as e:
            if e.errno != errno.EADDRINUSE:
                raise
    else:
        sys.exit("پورت آزادی پیدا نشد")
    print(f"آماده: http://127.0.0.1:{port} (پورت درخواستی: {requested_port})", flush=True)
    server.serve_forever()
