"""Local status page and OBS overlay for a self-hosted Archipelago room."""

from __future__ import annotations

import argparse
import asyncio
import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from .session import SessionError, StatusSession, parse_archipelago_uri


WEB_ROOT = Path(__file__).resolve().parent / "web"
DEFAULT_PORT = 38282


class StatusApp:
    def __init__(self) -> None:
        self.session = StatusSession()
        self.loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def _run_loop(self) -> None:
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def call(self, coro):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(timeout=40)

    def state(self) -> dict:
        return self.session.snapshot()

    def connect(self, server: str, slot: str, password: str) -> dict:
        try:
            self.call(self.session.connect(server, slot, password))
        except SessionError as exc:
            self.session.error = str(exc)
        except Exception as exc:
            self.session.error = str(exc)
            self.session.connected = False
        return self.state()

    def disconnect(self) -> dict:
        self.call(self.session.disconnect())
        return self.state()


def make_handler(app: StatusApp):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args) -> None:
            return

        def do_GET(self) -> None:
            path = urlparse(self.path).path
            if path == "/api/state":
                self._json(app.state())
                return
            files = {
                "/": "index.html",
                "/overlay": "overlay.html",
                "/app.css": "app.css",
                "/app.js": "app.js",
            }
            name = files.get(path)
            if not name:
                self.send_error(404)
                return
            self._file(WEB_ROOT / name)

        def do_POST(self) -> None:
            path = urlparse(self.path).path
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            try:
                payload = json.loads(raw.decode("utf-8") or "{}")
            except json.JSONDecodeError:
                self._json({"error": "Invalid JSON"}, status=400)
                return
            if path == "/api/connect":
                self._json(
                    app.connect(
                        str(payload.get("server") or ""),
                        str(payload.get("slot") or ""),
                        str(payload.get("password") or ""),
                    )
                )
                return
            if path == "/api/disconnect":
                self._json(app.disconnect())
                return
            self.send_error(404)

        def _json(self, payload: dict, status: int = 200) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _file(self, path: Path) -> None:
            if not path.is_file():
                self.send_error(404)
                return
            body = path.read_bytes()
            content_type = {
                ".html": "text/html; charset=utf-8",
                ".css": "text/css; charset=utf-8",
                ".js": "application/javascript; charset=utf-8",
            }.get(path.suffix, "application/octet-stream")
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return Handler


def serve(port: int = DEFAULT_PORT) -> tuple[StatusApp, ThreadingHTTPServer]:
    app = StatusApp()
    last_error = None
    for candidate in range(port, port + 20):
        try:
            server = ThreadingHTTPServer(("127.0.0.1", candidate), make_handler(app))
            return app, server
        except OSError as exc:
            last_error = exc
    raise RuntimeError(f"Could not open a local status port: {last_error}")


def launch_app(*args: str) -> None:
    parser = argparse.ArgumentParser(description="Show Archipelago check counts for a self-hosted room.")
    parser.add_argument("uri", nargs="?", default="")
    parser.add_argument("--server", default="")
    parser.add_argument("--slot", default="")
    parser.add_argument("--password", default="")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--no-browser", action="store_true")
    parsed = parser.parse_args([arg for arg in args if arg])

    server_name = parsed.server
    slot = parsed.slot
    password = parsed.password
    if parsed.uri:
        uri = parse_archipelago_uri(parsed.uri)
        server_name = server_name or uri["server"]
        slot = slot or uri["slot"]
        password = password or uri["password"]

    app, httpd = serve(parsed.port)
    url = f"http://127.0.0.1:{httpd.server_address[1]}/"
    if server_name and slot:
        app.connect(server_name, slot, password)
    if not parsed.no_browser:
        webbrowser.open(url)
    print(f"Archipelago Status: {url}")
    print(f"OBS overlay: {url}overlay")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        app.disconnect()
        httpd.server_close()
