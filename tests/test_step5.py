import json
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from server import App, make_server


class TestStep5MultiplayerReliability(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.save_path = Path(self.tmp.name) / "save.json"
        self.app = App(save_path=self.save_path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_game_id_rotates_on_new_game_and_import(self):
        r1 = self.app.new_game({"players": [{"name": "A"}, {"name": "B"}]})
        gid1 = r1.get("game_id")
        self.assertTrue(isinstance(gid1, str) and len(gid1) >= 8)

        exported = json.loads(self.app.store.export_text(self.app.game))
        r2 = self.app.new_game({"players": [{"name": "C"}, {"name": "D"}]})
        gid2 = r2.get("game_id")
        self.assertNotEqual(gid1, gid2)

        r3 = self.app.import_save(exported)
        gid3 = r3.get("game_id")
        self.assertNotEqual(gid2, gid3)

    def test_claim_seat_custom_name_and_icon_persisted(self):
        self.app.new_game({"players": [{"name": "P1"}, {"name": "P2"}]})
        res = self.app.claim_seat(1, label="iPhone", custom_name="Alice", token_icon="cat")
        self.assertTrue(bool(res.get("token")))
        self.assertEqual(self.app.game.players[1].name, "Alice")
        seat1 = [s for s in res["seats"] if s["player"] == 1][0]
        self.assertEqual(seat1["icon"], "cat")
        self.assertTrue(seat1["online"])

        # Manual save slot persists match across restart while unsaved games start fresh
        slots = self.app.save_slot(1, "Friday Match")
        self.assertFalse(slots[0]["empty"])
        self.assertEqual(slots[0]["name"], "Friday Match")

        app2 = App(save_path=self.save_path)
        self.assertIsNone(app2.game)
        self.assertFalse(app2.list_slots()[0]["empty"])
        loaded = app2.load_slot(1)
        self.assertEqual(loaded["state"]["players"][1]["name"], "Alice")
        slots_after = app2.delete_slot(1)
        self.assertTrue(slots_after[0]["empty"])

    def test_server_side_turn_timeout_watchdog(self):
        self.app.new_game({"players": [{"name": "A"}, {"name": "B"}], "turnTimer": 30})
        v0 = self.app.game.version
        # Push turn_started_at into the past beyond 30s
        self.app.turn_started_at = time.time() - 35
        acted = self.app.check_turn_timeout()
        self.assertTrue(acted)
        self.assertGreater(self.app.game.version, v0)

    def test_host_only_http_guards(self):
        httpd = make_server(host="127.0.0.1", port=0, save_path=self.save_path)
        httpd.app.new_game({"players": [{"name": "Host"}, {"name": "Guest"}]})
        claim = httpd.app.claim_seat(1, label="Phone")
        self.assertTrue(bool(claim.get("token")))

        port = httpd.server_address[1]
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        try:
            base = f"http://127.0.0.1:{port}"

            # 1. Localhost request sees is_host=True
            with urllib.request.urlopen(f"{base}/api/state") as resp:
                body = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(body["is_host"])

            # 2. Forwarded request (simulating Cloudflare tunnel guest) sees is_host=False
            req = urllib.request.Request(f"{base}/api/state", headers={"CF-Connecting-IP": "203.0.113.5"})
            with urllib.request.urlopen(req) as resp:
                body = json.loads(resp.read().decode("utf-8"))
                self.assertFalse(body["is_host"])

            # 3. Guest cannot POST /api/new-game (403 host_only)
            req_ng = urllib.request.Request(
                f"{base}/api/new-game",
                data=json.dumps({"players": [{"name": "X"}, {"name": "Y"}]}).encode("utf-8"),
                headers={"Content-Type": "application/json", "CF-Connecting-IP": "203.0.113.5"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req_ng)
            self.assertEqual(ctx.exception.code, 403)
            err_body = json.loads(ctx.exception.read().decode("utf-8"))
            self.assertEqual(err_body["code"], "host_only")

            # 4. Guest cannot force-release another player's seat (403 host_only)
            req_rel = urllib.request.Request(
                f"{base}/api/seat/release",
                data=json.dumps({"player": 1, "force": True}).encode("utf-8"),
                headers={"Content-Type": "application/json", "X-Forwarded-For": "198.51.100.9"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx2:
                urllib.request.urlopen(req_rel)
            self.assertEqual(ctx2.exception.code, 403)
            err_body2 = json.loads(ctx2.exception.read().decode("utf-8"))
            self.assertEqual(err_body2["code"], "host_only")

            # 5. Host CAN force-release seat 1
            req_host_rel = urllib.request.Request(
                f"{base}/api/seat/release",
                data=json.dumps({"player": 1, "force": True}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req_host_rel) as resp:
                rel_body = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(rel_body["ok"])
                seat1 = [s for s in rel_body["seats"] if s["player"] == 1][0]
                self.assertFalse(seat1["claimed"])
        finally:
            httpd.shutdown()
            httpd.server_close()



    def test_sse_chunked_stream_receives_roll_and_move_live(self):
        import http.client
        httpd = make_server(host="127.0.0.1", port=0, save_path=self.save_path)
        httpd.app.new_game({"players": [{"name": "Host"}, {"name": "Mobile"}]})
        port = httpd.server_address[1]
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        conn = None
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("GET", "/api/events")
            resp = conn.getresponse()
            self.assertEqual(resp.status, 200)
            self.assertEqual(resp.getheader("Transfer-Encoding"), "chunked")
            self.assertIn("no-transform", resp.getheader("Cache-Control") or "")

            # Read initial chunk (: connected)
            pad_line = resp.readline().decode("utf-8", errors="ignore")
            self.assertTrue(pad_line.startswith(":"))
            init_line = resp.readline().decode("utf-8", errors="ignore")
            self.assertIn("retry:", init_line)

            # Drain rest of initial chunk
            while True:
                line = resp.readline().decode("utf-8", errors="ignore")
                if line.strip() == "":
                    break

            # Trigger a roll action on host side via HTTP POST
            ver = httpd.app.game.version
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/action",
                data=json.dumps({"type": "roll", "state_version": ver}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req) as r2:
                self.assertEqual(r2.status, 200)

            # SSE stream must immediately receive event: state containing roll & move
            received = ""
            for _ in range(20):
                chunk = resp.readline().decode("utf-8", errors="ignore")
                received += chunk
                if "event: state" in received and '"type": "roll"' in received and '"type": "move"' in received:
                    break
            self.assertIn("event: state", received)
            self.assertIn('"type": "roll"', received)
            self.assertIn('"type": "move"', received)
        finally:
            if conn:
                conn.close()
            httpd.shutdown()
            httpd.server_close()



    def test_long_poll_wakes_immediately_on_host_roll(self):
        httpd = make_server(host="127.0.0.1", port=0, save_path=self.save_path)
        httpd.app.new_game({"players": [{"name": "Host"}, {"name": "Mobile"}]})
        port = httpd.server_address[1]
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        try:
            ver0 = httpd.app.game.version
            seq0 = httpd.app.state_seq
            result = {}

            def mobile_long_poll():
                t0 = time.monotonic()
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/state?since={ver0}&seq={seq0}&wait=8",
                    headers={"CF-Connecting-IP": "203.0.113.9"},
                )
                with urllib.request.urlopen(req, timeout=10) as resp:
                    result["body"] = json.loads(resp.read().decode("utf-8"))
                    result["elapsed"] = time.monotonic() - t0

            poll_thread = threading.Thread(target=mobile_long_poll)
            poll_thread.start()
            time.sleep(0.12)

            # Host rolls on PC
            req_roll = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/action",
                data=json.dumps({"type": "roll", "state_version": ver0}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req_roll) as r2:
                self.assertEqual(r2.status, 200)

            poll_thread.join(timeout=3)
            self.assertIn("body", result)
            self.assertFalse(result["body"].get("unchanged", False))
            self.assertGreater(result["body"]["state"]["version"], ver0)
            self.assertLess(result["elapsed"], 1.5)
        finally:
            httpd.shutdown()
            httpd.server_close()


    def test_stale_seat_token_and_seat_switching(self):
        """Stale client tokens must get my_seat=None & is_mine=False, and switching seats must release the old seat."""
        with tempfile.TemporaryDirectory() as td:
            httpd = make_server("127.0.0.1", 0, Path(td) / "save.json")
            port = httpd.server_address[1]
            th = threading.Thread(target=httpd.serve_forever, daemon=True)
            th.start()
            try:
                def req_json(method, path, body=None, headers=None):
                    h = dict(headers or {})
                    data = None
                    if body is not None:
                        data = json.dumps(body).encode("utf-8")
                        h["Content-Type"] = "application/json"
                    r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, headers=h, method=method)
                    with urllib.request.urlopen(r, timeout=5) as resp:
                        return json.loads(resp.read().decode("utf-8"))

                req_json("POST", "/api/new-game", {
                    "players": [{"name": "P1", "color": "#E53935"}, {"name": "P2", "color": "#1E88E5"}]
                })
                claim0 = req_json("POST", "/api/seat/claim", {"player": 0, "label": "HostPC"})
                host_tok = claim0["token"]
                self.assertEqual(claim0["my_seat"], 0)
                self.assertTrue(claim0["seats"][0]["is_mine"])

                # Remote guest with a stale localStorage token from a previous session
                guest_state = req_json("GET", "/api/state", headers={
                    "CF-Connecting-IP": "1.2.3.4",
                    "X-Seat-Token": "stale_old_token_xyz",
                })
                self.assertFalse(guest_state["is_host"])
                self.assertIsNone(guest_state["my_seat"])
                self.assertTrue(guest_state["seats"][0]["claimed"])
                self.assertFalse(guest_state["seats"][0]["is_mine"])

                guest_lan = req_json("GET", "/api/lan-info", headers={
                    "CF-Connecting-IP": "1.2.3.4",
                    "X-Seat-Token": "stale_old_token_xyz",
                })
                self.assertIsNone(guest_lan["my_seat"])
                self.assertFalse(guest_lan["seats"][0]["is_mine"])

                # Valid host token gets my_seat=0 and can cleanly switch to seat 1 (releasing seat 0)
                host_state = req_json("GET", "/api/state", headers={"X-Seat-Token": host_tok})
                self.assertEqual(host_state["my_seat"], 0)
                self.assertTrue(host_state["seats"][0]["is_mine"])

                claim1 = req_json("POST", "/api/seat/claim", {"player": 1, "label": "HostPC"}, headers={"X-Seat-Token": host_tok})
                self.assertEqual(claim1["my_seat"], 1)
                self.assertEqual(claim1["token"], host_tok)
                self.assertFalse(claim1["seats"][0]["claimed"])
                self.assertTrue(claim1["seats"][1]["claimed"])
                self.assertTrue(claim1["seats"][1]["is_mine"])
            finally:
                httpd.shutdown()

    def test_sse_snapshot_omits_is_mine_to_prevent_spectator_drop(self):
        """Broadcast snapshot_payload() must NOT include is_mine=False, otherwise mobile guests drop to spectator mode."""
        with tempfile.TemporaryDirectory() as td:
            httpd = make_server("127.0.0.1", 0, Path(td) / "save.json")
            app = httpd.app
            try:
                app.new_game({"players": [{"name": "P1", "color": "#E53935"}, {"name": "P2", "color": "#1E88E5"}]})
                res = app.claim_seat(1, "iPhone", "")
                self.assertTrue(res["seats"][1]["is_mine"])
                snap = app.snapshot_payload()
                for s in snap["seats"]:
                    self.assertNotIn("is_mine", s)
            finally:
                httpd.server_close()

if __name__ == "__main__":
    unittest.main()
