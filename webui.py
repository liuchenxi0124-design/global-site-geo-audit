"""Single-user browser interface, served only on an ephemeral loopback port."""
import json
import os
import secrets
import tempfile
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote

from audit import run
from transport import clean_url


class LocalApp:
    def __init__(self, output):
        self.output = output
        self.lock = threading.Lock()
        self.cancel = threading.Event()
        self.state = {"phase": "idle", "message": ""}
        self.files = []
        self.last_request = time.monotonic()

    def start(self, data):
        if not isinstance(data, dict):
            raise ValueError("请求格式有误。")
        url = clean_url(data.get("url", ""))
        market = str(data.get("market", "")).strip()[:150]
        question = str(data.get("question", "")).strip()[:2000]
        api = data.get("api") is True
        if api and (not question or not os.environ.get("OPENAI_API_KEY")):
            raise ValueError("启用 API 需要先设置 OPENAI_API_KEY，并填写待测问题。")
        csv = data.get("csv", "")
        if not isinstance(csv, str) or len(csv.encode("utf-8")) > 1024 * 1024:
            raise ValueError("回答 CSV 应小于 1 MB。")
        with self.lock:
            if self.state["phase"] == "running":
                raise ValueError("请先等待当前诊断结束，或取消该次诊断。")
            self.files = []
            self.cancel = threading.Event()
            self.state = {"phase": "running", "message": "正在读取官网入口…", "url": url}
        def progress(stage, detail):
            with self.lock:
                self.state.update(message=stage.split(" / ")[0], url=detail)
        def worker():
            try:
                with tempfile.TemporaryDirectory() as folder:
                    source = None
                    if csv.strip():
                        source = Path(folder) / "observations.csv"
                        source.write_text(csv, encoding="utf-8")
                    result = run(url, self.output, progress, data.get("render") is True,
                                 data.get("screenshots") is True, self.cancel, market, api, question, source)
                files = sorted(result.glob("*.docx"), key=lambda p: p.name.isascii())
                files.extend(result.glob("*.csv"))
                with self.lock:
                    self.files = files
                    self.state = {"phase": "done", "message": "诊断已结束", "files": [p.name for p in files]}
            except Exception as error:
                with self.lock:
                    self.state = {"phase": "error", "message": "已取消" if self.cancel.is_set() else str(error)}
        threading.Thread(target=worker, daemon=True).start()


def serve(output, *, opened=None):
    app = LocalApp(output)
    token = "/" + secrets.token_urlsafe(28) + "/"
    html = Path(__file__).with_name("web.html").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, code, payload, mime="application/json; charset=utf-8", filename=None):
            body = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", mime)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            if filename:
                self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(filename))
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except (ConnectionError, OSError):
                pass

        def route(self):
            if self.headers.get("Host") != host or not self.path.startswith(token):
                self.send(404, {}); return None
            app.last_request = time.monotonic()
            return self.path[len(token):]

        def do_GET(self):
            route = self.route()
            if route is None: return
            if route == "": return self.send(200, html, "text/html; charset=utf-8")
            with app.lock:
                if route == "status": return self.send(200, dict(app.state))
                if route in ("download/0", "download/1", "download/2"):
                    index = int(route[-1])
                    if index < len(app.files):
                        file = app.files[index]
                        if file.is_file():
                            return self.send(200, file.read_bytes(), "text/csv; charset=utf-8" if file.suffix.lower()==".csv" else "application/vnd.openxmlformats-officedocument.wordprocessingml.document", file.name)
            self.send(404, {})

        def do_POST(self):
            route = self.route()
            if route is None: return
            if self.headers.get("Origin") != "http://" + host or self.headers.get("X-Local-Audit") != "1":
                return self.send(403, {})
            try:
                if route == "start":
                    n = int(self.headers.get("Content-Length", "0"))
                    if n < 2 or n > 2_000_000: raise ValueError("请求内容大小超出限制。")
                    app.start(json.loads(self.rfile.read(n)))
                elif route == "cancel":
                    app.cancel.set()
                elif route == "quit":
                    with app.lock:
                        if app.state["phase"] == "running": raise ValueError("请先取消或等待当前报告完成。")
                    threading.Thread(target=server.shutdown, daemon=True).start()
                else: return self.send(404, {})
                self.send(200, {"ok": True})
            except (ValueError, TypeError, OSError) as error:
                self.send(400, {"error": str(error)})

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        host = "127.0.0.1:" + str(server.server_port)
        address = "http://" + host + token
        def expire():
            while True:
                time.sleep(30)
                with app.lock:
                    idle = app.state["phase"] != "running" and time.monotonic() - app.last_request > 600
                if idle:
                    server.shutdown()
                    return
        threading.Thread(target=expire, daemon=True).start()
        if opened: opened(address)
        else: webbrowser.open(address)
        server.serve_forever()
