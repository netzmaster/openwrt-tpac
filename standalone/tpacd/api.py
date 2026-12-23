"""Read-only local HTTP API and static web UI for standalone TPAC."""
import json
import logging
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

LOG = logging.getLogger("tpac.api")
WEB_DIR = Path(__file__).resolve().parent.parent / "web"


def create_handler(controller):
    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(WEB_DIR), **kwargs)

        def do_GET(self):
            path = urlsplit(self.path).path
            if path == "/api/state":
                try:
                    devices = controller.devices()
                    profiles = controller.profiles.list()
                    sources = sorted({d.get("source_ip") for d in devices if d.get("source_ip")})
                    data = {
                        "devices": devices,
                        "profiles": profiles,
                        "left_at": controller.left_at(),
                        "stats": {
                            "packets": controller.counters["discovery_requests"],
                            "sources": [{"address": ip} for ip in sources],
                            "last_received": controller.last_request_at,
                        },
                        "health": {"version": "0.1.0-dev"},
                    }
                    return self.send_json(data)
                except Exception:
                    LOG.exception("Cannot read controller state")
                    return self.send_json({"error": "Internal server error"}, 500)
            if path.startswith("/api/"):
                return self.send_json({"error": "Not found"}, 404)
            if path == "/":
                self.path = "/index.html"
            return super().do_GET()

        def do_POST(self):
            self.send_json({"error": "Read-only preview: writes disabled"}, 405)

        def send_json(self, data, status=200):
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
    return Handler


def start_api(controller, host="127.0.0.1", port=8081):
    if not WEB_DIR.is_dir():
        raise FileNotFoundError(f"Web directory missing: {WEB_DIR}")
    server = ThreadingHTTPServer((host, port), create_handler(controller))
    threading.Thread(target=server.serve_forever, name="tpac-api", daemon=True).start()
    LOG.info("TPAC UI and read-only API: http://%s:%d", host, port)
    return server
