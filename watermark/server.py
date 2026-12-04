import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from watermark.ai import Assistant
from watermark.catalog import Catalog
from watermark.engine import WatermarkEngine
from watermark.home import WatermarkHome
from watermark.keys import KeyStore
from watermark.service import WatermarkService

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".woff2": "font/woff2",
}


class WatermarkServer:
    def __init__(self, root, command, browse, media_root=None):
        home = WatermarkHome(root, media_root=media_root)
        catalog = Catalog(home.catalog_path)
        keys = KeyStore(home.keys_dir, command, work_dir=home.output_dir)
        engine = WatermarkEngine(command, catalog, keys, library_dir=home.output_dir)
        assistant = Assistant(home.ai_path)
        self.service = WatermarkService(engine, catalog, keys, browse, assistant, home)
        assistant.actions = {
            "embed": lambda args: self.service.embed(args)[1],
            "detect": lambda args: self.service.detect(args)[1],
            "query": lambda args: self.service.query({
                "q": args.get("query", args.get("message", "")),
                "limit": "100",
            })[1],
            "open": lambda args: self.service._open(args.get("message", ""))[1],
            "propose": lambda args: self.service.propose(args)[1],
            "propose_rebind": lambda args: self.service.propose_rebind(args)[1],
        }
        self.static_dir = home.static_dir
        self.httpd = None
        self.thread = None

    def start(self, port=0):
        handler = build_handler(self.service, self.static_dir)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", port), handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def stop(self):
        if self.httpd is None:
            return
        self.httpd.shutdown()
        self.httpd.server_close()

    @property
    def url(self):
        host, port = self.httpd.server_address
        return f"http://{host}:{port}"


def build_handler(service, static_dir):
    root = Path(static_dir).resolve()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self._route("GET")

        def do_POST(self):
            self._route("POST")

        def do_PATCH(self):
            self._route("PATCH")

        def log_message(self, fmt, *args):
            return

        def _route(self, method):
            parsed = urlsplit(self.path)
            if method == "GET" and not parsed.path.startswith("/api/"):
                self._static(parsed.path)
                return
            query = dict(parse_qsl(parsed.query, keep_blank_values=True))
            try:
                body = self._body()
            except ValueError as exc:
                self._send(400, {"error": str(exc)})
                return
            status, payload = service.dispatch(method, parsed.path, query, body)
            self._send(status, payload)

        def _static(self, path):
            name = "index.html" if path in ("", "/") else path.lstrip("/")
            target = (root / name).resolve()
            if root != target and root not in target.parents:
                self._send(404, {"error": "没有这个文件"})
                return
            if not target.is_file():
                self._send(404, {"error": "没有这个文件"})
                return
            raw = target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", CONTENT_TYPES.get(target.suffix, "application/octet-stream"))
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _body(self):
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError as exc:
                raise ValueError("Content-Length 无效") from exc
            if length < 0:
                raise ValueError("Content-Length 无效")
            if length == 0:
                return {}
            try:
                raw = self.rfile.read(length).decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ValueError("请求内容不是 UTF-8") from exc
            try:
                body = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise ValueError("请求内容不是有效 JSON") from exc
            if not isinstance(body, dict):
                raise ValueError("请求内容必须是对象")
            return body

        def _send(self, status, payload):
            raw = json.dumps(payload, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            try:
                self.wfile.write(raw)
            except (BrokenPipeError, ConnectionResetError):
                return

    return Handler
