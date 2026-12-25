"""Local HTTP API and static web UI for standalone TPAC."""
import json
import logging
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from . import wifi_profile as wp

LOG = logging.getLogger("tpac.api")
WEB_DIR = Path(__file__).resolve().parent.parent / "web"
API_VERSION = "0.2.0-dev"
MAX_REQUEST_BYTES = 256 * 1024


def _parse_wlans(controller, name: str, wlans: object) -> dict[str, wp.WifiNetwork]:
    if not isinstance(wlans, dict) or not wlans:
        raise ValueError("wlans must be a non-empty object keyed by slot name")
    existing = controller.profiles.get(name) or {}
    networks: dict[str, wp.WifiNetwork] = {}
    for slot, fields in wlans.items():
        if slot not in wp.SLOT_BY_NAME:
            raise ValueError(f"invalid WLAN slot: {slot!r}")
        if not isinstance(fields, dict):
            raise ValueError(f"slot {slot!r} must be an object")
        merged_fields = dict(fields)
        if "enabled" not in merged_fields and slot in existing:
            merged_fields["enabled"] = existing[slot].enabled
        networks[slot] = wp.network_from_json(merged_fields)
    return networks


def _origin_allowed(headers) -> bool:
    origin = headers.get("Origin")
    if not origin:
        return True
    host = headers.get("Host")
    if not host:
        return False
    parsed = urlsplit(origin)
    return parsed.scheme == "http" and parsed.netloc == host


def create_handler(controller):
    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(WEB_DIR), **kwargs)

        def log_message(self, format, *args):
            LOG.debug("%s - %s", self.address_string(), format % args)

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
                        "health": {"version": API_VERSION},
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
            path = urlsplit(self.path).path
            if not path.startswith("/api/"):
                return self.send_json({"error": "Method not allowed"}, 405)
            if not _origin_allowed(self.headers):
                return self.send_json({"error": "Cross-origin request rejected"}, 403)
            routes = {
                "/api/profiles/set": self._handle_profile_set,
                "/api/profiles/duplicate": self._handle_profile_duplicate,
                "/api/profiles/delete": self._handle_profile_delete,
                "/api/profiles/export": self._handle_profile_export,
                "/api/profiles/import": self._handle_profile_import,
            }
            handler = routes.get(path)
            if handler is None:
                return self.send_json({"error": "Not found"}, 404)
            payload = self._read_json_body()
            if payload is None:
                return
            try:
                handler(payload)
            except FileExistsError as error:
                self.send_json({"error": str(error)}, 409)
            except ValueError as error:
                self.send_json({"error": str(error)}, 400)
            except Exception:
                LOG.exception("API request failed for %s", path)
                self.send_json({"error": "Internal server error"}, 500)

        def _read_json_body(self) -> dict | None:
            raw_len = self.headers.get("Content-Length")
            if raw_len is None:
                return {}
            try:
                length = int(raw_len)
            except ValueError:
                self.send_json({"error": "Invalid Content-Length"}, 400)
                return None
            if length < 0:
                self.send_json({"error": "Invalid Content-Length"}, 400)
                return None
            if length > MAX_REQUEST_BYTES:
                self.send_json({"error": "Request body too large"}, 413)
                return None
            if length == 0:
                return {}
            body = self.rfile.read(length)
            try:
                data = json.loads(body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self.send_json({"error": "Invalid JSON body"}, 400)
                return None
            if not isinstance(data, dict):
                self.send_json({"error": "JSON body must be an object"}, 400)
                return None
            return data

        def _handle_profile_set(self, payload: dict) -> None:
            name = wp.validate_profile_name(payload.get("name"))
            networks = _parse_wlans(controller, name, payload.get("wlans"))
            controller.check_new_profile(name, networks)
            controller.profiles.merge(name, networks)
            pushed = controller.push_profile(name)
            LOG.info("profile %r saved (%d slot(s), pushed to %d device(s))", name, len(networks), len(pushed))
            self.send_json({
                "ok": True,
                "name": name,
                "profiles": controller.profiles.list(),
                "pushed": pushed,
            })

        def _handle_profile_duplicate(self, payload: dict) -> None:
            name = wp.validate_profile_name(payload.get("name"))
            new_name = wp.validate_profile_name(payload.get("new_name"))
            if not controller.profiles.duplicate(name, new_name):
                self.send_json({"error": f"profile {name!r} not found"}, 404)
                return
            LOG.info("profile %r duplicated to %r", name, new_name)
            self.send_json({
                "ok": True,
                "name": new_name,
                "profiles": controller.profiles.list(),
            })

        def _handle_profile_delete(self, payload: dict) -> None:
            name = wp.validate_profile_name(payload.get("name"))
            if not controller.delete_profile(name):
                self.send_json({"error": f"profile {name!r} not found"}, 404)
                return
            LOG.info("profile %r deleted", name)
            self.send_json({
                "ok": True,
                "name": name,
                "profiles": controller.profiles.list(),
            })

        def _handle_profile_export(self, _payload: dict) -> None:
            self.send_json(controller.export_profiles())

        def _handle_profile_import(self, payload: dict) -> None:
            data = payload.get("data", payload)
            result = controller.import_profiles(data)
            self.send_json({
                "ok": True,
                "imported": result["imported"],
                "profiles": controller.profiles.list(),
            })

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
    LOG.info("TPAC UI and local API: http://%s:%d", host, port)
    return server
