"""رابط وب: python server.py  (برای دسترسی از گوشی در همان وای‌فای: python server.py --lan)"""
import errno, json, os, sys, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import agent

PAGE = Path(__file__).with_name("index.html")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        if url.path == "/":
            self.reply(PAGE.read_bytes(), "text/html")
        elif url.path == "/api/search":
            params = urllib.parse.parse_qs(url.query)
            q = params.get("q", [""])[0].strip()
            if not q:
                return self.send_error(400)
            self.reply(json.dumps(agent.search(q, params.get("mode", ["name"])[0],
                                                params.get("ai", ["1"])[0] == "1"), ensure_ascii=False).encode(), "application/json")
        else:
            self.send_error(404)

    def reply(self, body, kind):
        self.send_response(200)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    host = "0.0.0.0" if "--lan" in sys.argv else "127.0.0.1"
    for port in range(int(os.getenv("PORT", "8765")), 65536):
        try:
            server = ThreadingHTTPServer((host, port), Handler)
            break
        except OSError as e:
            if e.errno != errno.EADDRINUSE:
                raise
    else:
        sys.exit("پورت آزادی پیدا نشد")
    print(f"آماده: http://127.0.0.1:{port}")
    server.serve_forever()
