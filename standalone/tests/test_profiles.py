"""Unit and HTTP API tests for standalone TPAC ProfileStore operations."""
from __future__ import annotations

import json
import stat
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

STANDALONE_DIR = Path(__file__).resolve().parent.parent
if str(STANDALONE_DIR) not in sys.path:
    sys.path.insert(0, str(STANDALONE_DIR))

from tpacd import api, wifi_profile as wp
from tpacd.controller import Controller


class _FakeController:
    """Minimal controller facade backed by a real ProfileStore (no UDP socket)."""

    PROFILE_FILE_FORMAT = Controller.PROFILE_FILE_FORMAT
    PROFILE_FILE_VERSION = Controller.PROFILE_FILE_VERSION
    BAND_FLAGS = Controller.BAND_FLAGS

    def __init__(self, state_dir: Path) -> None:
        self.profiles = wp.ProfileStore(state_dir / "tpac-profiles.json")
        self.counters = {"discovery_requests": 0}
        self.last_request_at = None
        self.pushed_names: list[str] = []

    def devices(self) -> list[dict]:
        return []

    def left_at(self) -> dict:
        return {}

    def push_profile(self, name: str) -> dict:
        self.pushed_names.append(name)
        return {}

    def delete_profile(self, name: str) -> bool:
        return self.profiles.delete(name)

    _slot_order = staticmethod(Controller._slot_order)
    check_new_profile = Controller.check_new_profile
    export_profiles = Controller.export_profiles
    import_profiles = Controller.import_profiles


class ProfileStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "tpac-profiles.json"
        self.store = wp.ProfileStore(self.path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_builtin_profiles_seeded_and_mode_600(self) -> None:
        names = [p["name"] for p in self.store.list()]
        self.assertEqual(names, ["default", "guest", "iot"])
        mode = stat.S_IMODE(self.path.stat().st_mode)
        self.assertEqual(mode, 0o600)

    def test_save_and_reload_persistence(self) -> None:
        self.store.save("office", {
            "radio1_wlan3": wp.WifiNetwork(ssid="Office-2G", password="secret-password", vlan=10),
            "radio2_wlan1": wp.WifiNetwork(ssid="Office-5G", password="secret-password", vlan=10),
        })
        reloaded = wp.ProfileStore(self.path)
        office = reloaded.get("office")
        self.assertIsNotNone(office)
        self.assertEqual(office["radio1_wlan3"].ssid, "Office-2G")
        self.assertEqual(office["radio1_wlan3"].password, "secret-password")
        self.assertEqual(office["radio2_wlan1"].vlan, 10)
        # list() must never expose stored passwords.
        listed = next(p for p in reloaded.list() if p["name"] == "office")
        self.assertNotIn("password", listed["wlans"]["radio1_wlan3"])

    def test_merge_default_locks_vlans_and_preserves_password(self) -> None:
        self.store.merge("default", {
            "radio1_wlan1": wp.WifiNetwork(ssid="Home24", password="pw1", vlan=999, enabled=True),
        })
        self.store.merge("default", {
            "radio1_wlan1": wp.WifiNetwork(ssid="Home24-New", password="", vlan=123, enabled=False),
        })
        default = self.store.get("default")
        self.assertEqual(default["radio1_wlan1"].ssid, "Home24-New")
        self.assertEqual(default["radio1_wlan1"].password, "pw1")
        self.assertEqual(default["radio1_wlan1"].vlan, 0)
        self.assertFalse(default["radio1_wlan1"].enabled)

    def test_merge_default_rejects_extra_slot(self) -> None:
        with self.assertRaises(ValueError):
            self.store.merge("default", {"radio1_wlan3": wp.WifiNetwork(ssid="Bad", password="pw")})

    def test_duplicate_is_isolated_and_rejects_overwrite(self) -> None:
        self.store.save("src", {"radio1_wlan3": wp.WifiNetwork(ssid="Src", password="pw1")})
        self.assertTrue(self.store.duplicate("src", "dst"))
        self.assertFalse(self.store.duplicate("missing", "dst2"))
        with self.assertRaises(FileExistsError):
            self.store.duplicate("src", "dst")
        with self.assertRaises(ValueError):
            self.store.duplicate("src", "default")
        # Mutating duplicate must not affect original.
        self.store.merge("dst", {"radio1_wlan3": wp.WifiNetwork(ssid="Dst", password="pw2")})
        self.assertEqual(self.store.get("src")["radio1_wlan3"].ssid, "Src")
        self.assertEqual(self.store.get("src")["radio1_wlan3"].password, "pw1")

    def test_delete_rules(self) -> None:
        with self.assertRaises(ValueError):
            self.store.delete("default")
        self.assertFalse(self.store.delete("nonexistent"))
        self.assertTrue(self.store.delete("guest"))
        self.assertIsNone(wp.ProfileStore(self.path).get("guest"))

    def test_validation_rejects_invalid_inputs(self) -> None:
        invalid_names = ["", " leading", "trailing ", "bad\nname", "a" * 65]
        for bad in invalid_names:
            with self.assertRaises(ValueError, msg=f"name={bad!r}"):
                self.store.save(bad, {"radio1_wlan3": wp.WifiNetwork(ssid="OK", password="pw")})
        with self.assertRaises(ValueError):
            self.store.save("bad-slot", {"radio9_wlan1": wp.WifiNetwork(ssid="OK", password="pw")})
        invalid_networks = [
            wp.WifiNetwork(ssid="", password="pw"),
            wp.WifiNetwork(ssid="   ", password="pw"),
            wp.WifiNetwork(ssid="a" * 33, password="pw"),
            wp.WifiNetwork(ssid="中" * 11, password="pw"),  # 33 UTF-8 bytes
            wp.WifiNetwork(ssid="OK", password="p" * 64),
            wp.WifiNetwork(ssid="OK", password="pw", vlan=-1),
            wp.WifiNetwork(ssid="OK", password="pw", vlan=4095),
            wp.WifiNetwork(ssid="OK", password="pw", vlan=True),  # type: ignore[arg-type]
            wp.WifiNetwork(ssid="OK", password="pw", security="wep"),
            wp.WifiNetwork(ssid="OK", password="pw", auth="wpa3"),
            wp.WifiNetwork(ssid="OK", password="pw", cipher="none"),
            wp.WifiNetwork(ssid="OK", password="pw", hidden="yes"),  # type: ignore[arg-type]
            wp.WifiNetwork(ssid="OK", password="pw", enabled=1),  # type: ignore[arg-type]
        ]
        for net in invalid_networks:
            with self.assertRaises(ValueError, msg=f"network={net!r}"):
                self.store.save("bad-net", {"radio1_wlan3": net})


class ProfileApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.controller = _FakeController(Path(self.tmp.name))
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), api.create_handler(self.controller))
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.port}"

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def _get(self, path: str) -> tuple[int, dict]:
        try:
            with urllib.request.urlopen(f"{self.base}{path}") as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            with err:
                return err.code, json.loads(err.read().decode("utf-8"))

    def _post(self, path: str, body: dict | bytes, headers: dict | None = None) -> tuple[int, dict]:
        data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        req_headers = {"Content-Type": "application/json"}
        if headers:
            req_headers.update(headers)
        req = urllib.request.Request(f"{self.base}{path}", data=data, headers=req_headers, method="POST")
        try:
            with urllib.request.urlopen(req) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            with err:
                return err.code, json.loads(err.read().decode("utf-8"))

    def test_state_endpoint(self) -> None:
        status, data = self._get("/api/state")
        self.assertEqual(status, 200)
        self.assertEqual(data["health"]["version"], api.API_VERSION)
        self.assertEqual([p["name"] for p in data["profiles"]], ["default", "guest", "iot"])

    def test_profile_lifecycle_and_password_and_enabled_preservation(self) -> None:
        # New profile without password must fail.
        status, _ = self._post("/api/profiles/set", {
            "name": "studio",
            "wlans": {"radio1_wlan3": {"ssid": "Studio", "password": ""}},
        })
        self.assertEqual(status, 400)

        # Create new profile.
        status, body = self._post("/api/profiles/set", {
            "name": "studio",
            "wlans": {"radio1_wlan3": {"ssid": "Studio", "password": "initial-password", "enabled": False, "vlan": 20}},
        })
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"])
        self.assertIn("studio", self.controller.pushed_names)

        # Edit existing profile omitting enabled and password -> both preserved.
        status, _ = self._post("/api/profiles/set", {
            "name": "studio",
            "wlans": {"radio1_wlan3": {"ssid": "Studio-Renamed", "password": "", "vlan": 25}},
        })
        self.assertEqual(status, 200)
        saved = self.controller.profiles.get("studio")["radio1_wlan3"]
        self.assertEqual(saved.ssid, "Studio-Renamed")
        self.assertEqual(saved.password, "initial-password")
        self.assertFalse(saved.enabled)
        self.assertEqual(saved.vlan, 25)

        # Duplicate profile.
        status, _ = self._post("/api/profiles/duplicate", {"name": "studio", "new_name": "studio-copy"})
        self.assertEqual(status, 200)
        status, _ = self._post("/api/profiles/duplicate", {"name": "studio", "new_name": "studio-copy"})
        self.assertEqual(status, 409)
        status, _ = self._post("/api/profiles/duplicate", {"name": "missing", "new_name": "x"})
        self.assertEqual(status, 404)

        # Export & import round-trip into a fresh controller.
        status, exported = self._post("/api/profiles/export", {})
        self.assertEqual(status, 200)
        self.assertEqual(exported["format"], "tpac-profiles")
        self.assertEqual(exported["profiles"]["studio"]["Studio-Renamed"]["password"], "initial-password")

        # Invalid import must not partially write.
        bad_import = {
            "format": "tpac-profiles",
            "version": 1,
            "profiles": {
                "should_not_exist": {"Valid": {"2.4G": True, "password": "pw"}},
                "broken": {"Bad": {"2.4G": False, "5G": False, "password": "pw"}},
            },
        }
        status, _ = self._post("/api/profiles/import", {"data": bad_import})
        self.assertEqual(status, 400)
        self.assertIsNone(self.controller.profiles.get("should_not_exist"))

        # Valid import via wrapped {"data": ...}.
        status, imported = self._post("/api/profiles/import", {"data": exported})
        self.assertEqual(status, 200)
        self.assertIn("studio-copy", imported["imported"])

        # Delete rules.
        status, _ = self._post("/api/profiles/delete", {"name": "default"})
        self.assertEqual(status, 400)
        status, _ = self._post("/api/profiles/delete", {"name": "studio-copy"})
        self.assertEqual(status, 200)
        status, _ = self._post("/api/profiles/delete", {"name": "studio-copy"})
        self.assertEqual(status, 404)

        # Reload from disk confirms full persistence.
        reloaded = wp.ProfileStore(Path(self.tmp.name) / "tpac-profiles.json")
        self.assertIsNotNone(reloaded.get("studio"))
        self.assertIsNone(reloaded.get("studio-copy"))

    def test_security_checks(self) -> None:
        status, _ = self._post(
            "/api/profiles/delete",
            {"name": "guest"},
            headers={"Origin": "http://evil.example"},
        )
        self.assertEqual(status, 403)
        status, _ = self._post("/api/profiles/set", b"{not-json")
        self.assertEqual(status, 400)
        status, _ = self._post("/api/profiles/set", b"a" * (api.MAX_REQUEST_BYTES + 1))
        self.assertEqual(status, 413)
        status, _ = self._post("/api/unknown", {})
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
