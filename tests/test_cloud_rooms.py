"""Tests for Cloud Multi-Room Mode (4-digit room codes + host_token auth)."""
from __future__ import annotations

import json
import re
import threading
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import server


class _CloudClient:
    def __init__(self, base: str):
        self.base = base

    def request_json(self, method: str, path: str, payload=None, headers=None):
        hdrs = dict(headers or {})
        data = None
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            hdrs["Content-Type"] = "application/json"
        req = Request(self.base + path, data=data, headers=hdrs, method=method)
        try:
            with urlopen(req, timeout=10) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))


class TestCloudRooms(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = TemporaryDirectory()
        cls.save_path = Path(cls._tmp.name) / "save.json"
        cls.httpd = server.make_server("127.0.0.1", 0, cls.save_path, cloud=True)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        cls.client = _CloudClient(f"http://127.0.0.1:{cls.port}")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join(timeout=5)
        cls._tmp.cleanup()

    def test_healthz_and_meta_report_cloud_mode(self) -> None:
        st, h = self.client.request_json("GET", "/healthz")
        self.assertEqual(st, 200)
        self.assertTrue(h["ok"])
        self.assertTrue(h["cloud"])

        st, m = self.client.request_json("GET", "/api/meta")
        self.assertEqual(st, 200)
        self.assertTrue(m["meta"]["cloud_mode"])

    def test_create_room_4_digit_code_and_lookup(self) -> None:
        st, res = self.client.request_json("POST", "/api/rooms", {})
        self.assertEqual(st, 200)
        self.assertTrue(res["ok"])
        code = res["room_code"]
        self.assertRegex(code, r"^\d{4}$")
        self.assertTrue(len(res["host_token"]) >= 16)

        st, info = self.client.request_json("GET", f"/api/rooms/{code}")
        self.assertEqual(st, 200)
        self.assertTrue(info["exists"])
        self.assertEqual(info["room_code"], code)
        self.assertFalse(info["has_game"])

        st404, missing = self.client.request_json("GET", "/api/rooms/9999")
        if not missing.get("ok"):
            self.assertEqual(st404, 404)
            self.assertEqual(missing["code"], "room_not_found")

    def test_host_token_auth_and_room_isolation(self) -> None:
        _, r1 = self.client.request_json("POST", "/api/rooms", {})
        _, r2 = self.client.request_json("POST", "/api/rooms", {})
        c1, h1 = r1["room_code"], r1["host_token"]
        c2, h2 = r2["room_code"], r2["host_token"]
        self.assertNotEqual(c1, c2)

        # Guest without host_token gets 403 even from 127.0.0.1 in cloud mode
        st_guest, err_guest = self.client.request_json(
            "POST",
            "/api/new-game",
            {"players": [{"name": "A"}, {"name": "B"}]},
            headers={"X-Room-Code": c1},
        )
        self.assertEqual(st_guest, 403)
        self.assertEqual(err_guest["code"], "host_only")

        # Host of room 2 cannot start game in room 1
        st_wrong, err_wrong = self.client.request_json(
            "POST",
            "/api/new-game",
            {"players": [{"name": "A"}, {"name": "B"}]},
            headers={"X-Room-Code": c1, "X-Host-Token": h2},
        )
        self.assertEqual(st_wrong, 403)
        self.assertEqual(err_wrong["code"], "host_only")

        # Host of room 1 starts game in room 1; room 2 stays empty
        st_ok, g1 = self.client.request_json(
            "POST",
            "/api/new-game",
            {"players": [{"name": "Alice"}, {"name": "Bob"}], "theme": "china"},
            headers={"X-Room-Code": c1, "X-Host-Token": h1},
        )
        self.assertEqual(st_ok, 200)
        self.assertTrue(g1["ok"])
        self.assertEqual(g1["state"]["theme"], "china")

        _, s1 = self.client.request_json("GET", "/api/state", headers={"X-Room-Code": c1, "X-Host-Token": h1})
        _, s2 = self.client.request_json("GET", "/api/state", headers={"X-Room-Code": c2, "X-Host-Token": h2})
        self.assertTrue(s1["is_host"])
        self.assertIsNotNone(s1["state"])
        self.assertTrue(s2["is_host"])
        self.assertIsNone(s2["state"])

        # Guest in room 1 sees is_host=False and can claim seat & act
        _, s1_guest = self.client.request_json("GET", "/api/state", headers={"X-Room-Code": c1})
        self.assertFalse(s1_guest["is_host"])
        _, claimed = self.client.request_json(
            "POST", "/api/seat/claim", {"player": 0, "label": "iPhone"}, headers={"X-Room-Code": c1}
        )
        self.assertTrue(claimed["ok"])
        self.assertEqual(claimed["my_seat"], 0)

    def test_create_room_keep_alive_drains_body(self) -> None:
        import http.client
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request("POST", "/api/rooms", body="{}", headers={"Content-Type": "application/json"})
            r1 = conn.getresponse()
            d1 = json.loads(r1.read().decode("utf-8"))
            self.assertEqual(r1.status, 200)
            code = d1["room_code"]
            # Second request on the exact same HTTP/1.1 keep-alive socket must return 200 (not 501)
            conn.request("GET", "/api/state", headers={"X-Room-Code": code, "X-Host-Token": d1["host_token"]})
            r2 = conn.getresponse()
            d2 = json.loads(r2.read().decode("utf-8"))
            self.assertEqual(r2.status, 200)
            self.assertTrue(d2["ok"])
            self.assertTrue(d2["is_host"])
        finally:
            conn.close()

    def test_idle_room_pruning(self) -> None:
        with TemporaryDirectory() as tmp:
            mgr = server.RoomManager(Path(tmp) / "save.json", cloud_mode=True)
            room = mgr.create_room()
            code = room.room_code
            self.assertIsNotNone(mgr.get_room(code))
            room.last_active_at = time.time() - mgr.ROOM_IDLE_TTL - 10
            removed = mgr.prune_idle_rooms()
            self.assertEqual(removed, 1)
            self.assertIsNone(mgr.get_room(code))


if __name__ == "__main__":
    unittest.main()
