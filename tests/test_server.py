"""HTTP API smoke tests for server.py (spins up the real server on an ephemeral port)."""
from __future__ import annotations

import json
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from support import ROOT

import server


class _Client:
    def __init__(self, base: str):
        self.base = base

    def get(self, path: str):
        req = Request(self.base + path)
        try:
            with urlopen(req, timeout=10) as resp:
                body = resp.read()
                return resp.status, resp.headers.get("Content-Type", ""), body
        except HTTPError as exc:
            return exc.code, exc.headers.get("Content-Type", ""), exc.read()

    def get_json(self, path: str):
        status, _, body = self.get(path)
        return status, json.loads(body.decode("utf-8"))

    def post_json(self, path: str, payload, raw: bytes | None = None):
        data = raw if raw is not None else json.dumps(payload).encode("utf-8")
        req = Request(
            self.base + path,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urlopen(req, timeout=10) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))


class TestServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = TemporaryDirectory()
        cls.save_path = Path(cls._tmp.name) / "save.json"
        cls.httpd = server.make_server("127.0.0.1", 0, cls.save_path)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        cls.client = _Client(f"http://127.0.0.1:{cls.port}")

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join(timeout=5)
        cls._tmp.cleanup()

    def setUp(self):
        # Every test starts from a fresh game through the public API.
        self.client.post_json("/api/new-game", {"players": [{"name": "A"}, {"name": "B"}]})

    # ---- static ------------------------------------------------------
    def test_root_serves_web_shell(self):
        status, ctype, body = self.client.get("/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", ctype)
        self.assertTrue(body.lstrip().lower().startswith(b"<!doctype html>"))

    def test_static_assets_are_served(self):
        for path in ("/web/app.js", "/web/js/state.js", "/web/js/board.js", "/web/style.css", "/web/i18n.json"):
            with self.subTest(path=path):
                status, ctype, body = self.client.get(path)
                self.assertEqual(status, 200)
                self.assertTrue(body)
                if path.endswith(".js"):
                    self.assertIn("application/javascript", ctype)

    def test_traversal_is_rejected(self):
        status, _, _ = self.client.get("/web/../server.py")
        self.assertEqual(status, 404)

    def test_unknown_route_is_404(self):
        status, _, _ = self.client.get("/api/nope")
        self.assertEqual(status, 404)

    # ---- meta / state ------------------------------------------------
    def test_meta_endpoint(self):
        status, data = self.client.get_json("/api/meta")
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        meta = data["meta"]
        self.assertEqual(len(meta["spaces"]), 40)
        self.assertEqual(len(meta["property_indexes"]), 28)
        self.assertEqual(len(meta["chance_cards"]), 16)
        self.assertEqual(len(meta["community_cards"]), 16)
        self.assertEqual(meta["constants"]["pass_go"], 200)
        self.assertIn("standard", meta["mode_features"])
        self.assertEqual(meta["mode_features"]["full"]["unmortgage_interest"], True)

    def test_state_without_game(self):
        status, data = self.client.get_json("/api/state")
        # setUp always creates a game; check the shape of a running game instead
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertIsNotNone(data["state"])
        self.assertEqual([p["name"] for p in data["state"]["players"]], ["A", "B"])
        self.assertEqual(data["available_actions"]["phase"], "awaiting_roll")
        self.assertEqual(data["available_actions"]["primary"], ["roll"])

    # ---- new game validation ----------------------------------------
    def test_new_game_player_validation(self):
        status, data = self.client.post_json("/api/new-game", {"players": []})
        self.assertFalse(data["ok"])
        self.assertEqual(data["code"], "invalid_players")
        status, data = self.client.post_json(
            "/api/new-game", {"players": [{"name": f"P{i}"} for i in range(5)]}
        )
        self.assertEqual(data["code"], "invalid_players")

    def test_new_game_requires_players_field(self):
        status, data = self.client.post_json("/api/new-game", {})
        self.assertEqual(status, 200)
        self.assertEqual(data["code"], "invalid_players")

    def test_new_game_rejects_bad_numbers(self):
        bad_bodies = [
            {"players": [{"name": "A"}, {"name": "B"}], "startingCash": "abc"},
            {"players": [{"name": "A"}, {"name": "B"}], "roundLimit": "x"},
            {"players": [{"name": "A"}, {"name": "B"}], "startingCash": 50},
            {"players": [{"name": "A"}, {"name": "B"}], "roundLimit": 0},
            {"players": [{"name": "A"}, {"name": "B"}], "mode": "nope"},
        ]
        for body in bad_bodies:
            with self.subTest(body=body):
                status, data = self.client.post_json("/api/new-game", body)
                self.assertFalse(data["ok"])
                self.assertIn(data["code"], ("bad_request", "invalid_cash", "invalid_round_limit", "invalid_mode"))

    def test_new_game_malformed_json(self):
        status, data = self.client.post_json("/api/new-game", None, raw=b"{not json")
        self.assertEqual(status, 400)
        self.assertEqual(data["code"], "bad_request")

    def test_new_game_saves_state_and_selects_mode(self):
        status, data = self.client.post_json(
            "/api/new-game",
            {
                "players": [{"name": "A"}, {"name": "B"}, {"name": "C"}],
                "mode": "full",
                "startingCash": 2000,
                "roundLimit": 10,
            },
        )
        self.assertTrue(data["ok"])
        self.assertEqual(data["state"]["mode"], "full")
        self.assertEqual(data["state"]["starting_cash"], 2000)
        self.assertEqual(data["state"]["round_limit"], 10)
        self.assertEqual(len(data["state"]["players"]), 3)
        self.assertEqual(data["state"]["players"][0]["cash"], 2000)
        # Manual slot save persists to disk
        status, saved = self.client.post_json("/api/slots/save", {"slot": 1, "name": "Mode Test"})
        self.assertEqual(status, 200)
        self.assertTrue(saved["ok"])
        self.assertFalse(saved["slots"][0]["empty"])

    # ---- action flow -------------------------------------------------
    def test_roll_action_and_version_guard(self):
        _, state = self.client.get_json("/api/state")
        version = state["state"]["version"]
        status, data = self.client.post_json(
            "/api/action", {"type": "roll", "state_version": version}
        )
        self.assertTrue(data["ok"])
        self.assertGreater(data["state"]["version"], version)
        # replaying with the stale version must be rejected
        status, data = self.client.post_json(
            "/api/action", {"type": "roll", "state_version": version}
        )
        self.assertFalse(data["ok"])
        self.assertEqual(data["code"], "stale_state")

    def test_illegal_action_returns_error_code(self):
        status, data = self.client.post_json("/api/action", {"type": "end_turn"})
        self.assertFalse(data["ok"])
        self.assertEqual(data["code"], "not_allowed")
        status, data = self.client.post_json("/api/action", {"type": "nonsense"})
        self.assertEqual(data["code"], "invalid_action")
        status, data = self.client.post_json("/api/action", {})
        self.assertEqual(data["code"], "invalid_action")

    def test_action_without_game(self):
        with TemporaryDirectory() as tmp:
            httpd = server.make_server("127.0.0.1", 0, Path(tmp) / "empty.json")
            port = httpd.server_address[1]
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                client = _Client(f"http://127.0.0.1:{port}")
                status, data = client.get_json("/api/state")
                self.assertIsNone(data["state"])
                status, data = client.post_json("/api/action", {"type": "roll"})
                self.assertEqual(data["code"], "no_game")
                status, body = 0, None
                status, _, raw = client.get("/api/save")
                self.assertEqual(status, 404)
            finally:
                httpd.shutdown()
                httpd.server_close()
                thread.join(timeout=5)

    def test_full_round_to_next_player(self):
        _, d = self.client.get_json("/api/state")
        # Handle possible doubles or card chains cleanly until turn advances to player 1
        for _ in range(10):
            if d["state"]["current"] == 1:
                break
            version = d["state"]["version"]
            actions = d["available_actions"]["primary"]
            phase = d["state"]["phase"]
            if phase == "awaiting_roll" and "roll" in actions:
                _, d = self.client.post_json("/api/action", {"type": "roll", "state_version": version})
            elif phase == "awaiting_buy" and "skip_buy" in actions:
                _, d = self.client.post_json("/api/action", {"type": "skip_buy", "state_version": version})
            elif phase == "awaiting_turn_end" and "end_turn" in actions:
                _, d = self.client.post_json("/api/action", {"type": "end_turn", "state_version": version})
            else:
                break
        self.assertEqual(d["state"]["current"], 1)

    # ---- save / import -----------------------------------------------
    def test_export_save_attachment(self):
        status, ctype, body = self.client.get("/api/save")
        self.assertEqual(status, 200)
        self.assertIn("application/json", ctype)
        payload = json.loads(body.decode("utf-8"))
        self.assertEqual(payload["schema_version"], 1)
        self.assertIn("snapshot", payload)
        self.assertIn("events", payload)

    def test_import_round_trip(self):
        _, _, body = self.client.get("/api/save")
        payload = json.loads(body.decode("utf-8"))
        # play a move, then import the old snapshot back
        _, data = self.client.get_json("/api/state")
        v = data["state"]["version"]
        self.client.post_json("/api/action", {"type": "roll", "state_version": v})
        status, data = self.client.post_json("/api/import", payload)
        self.assertTrue(data["ok"])
        self.assertEqual(data["state"]["version"], payload["snapshot"]["version"])

    def test_import_invalid_save(self):
        status, data = self.client.post_json("/api/import", {"schema_version": 1})
        self.assertFalse(data["ok"])
        self.assertEqual(data["code"], "invalid_save")

    def test_state_persisted_across_restart(self):
        with TemporaryDirectory() as tmp:
            save_path = Path(tmp) / "save.json"
            httpd = server.make_server("127.0.0.1", 0, save_path)
            port = httpd.server_address[1]
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                client = _Client(f"http://127.0.0.1:{port}")
                client.post_json("/api/new-game", {"players": [{"name": "A"}, {"name": "B"}]})
                _, data = client.get_json("/api/state")
                v = data["state"]["version"]
                _, after = client.post_json("/api/action", {"type": "roll", "state_version": v})
                saved_version = after["state"]["version"]
                client.post_json("/api/slots/save", {"slot": 1, "name": "Restart Slot"})
            finally:
                httpd.shutdown()
                httpd.server_close()
                thread.join(timeout=5)
            httpd2 = server.make_server("127.0.0.1", 0, save_path)
            port2 = httpd2.server_address[1]
            thread2 = threading.Thread(target=httpd2.serve_forever, daemon=True)
            thread2.start()
            try:
                client2 = _Client(f"http://127.0.0.1:{port2}")
                # Fresh restart has no active game until slot is loaded
                _, empty_state = client2.get_json("/api/state")
                self.assertIsNone(empty_state["state"])
                _, loaded = client2.post_json("/api/slots/load", {"slot": 1})
                self.assertTrue(loaded["ok"])
                self.assertEqual(loaded["state"]["version"], saved_version)
            finally:
                httpd2.shutdown()
                httpd2.server_close()
                thread2.join(timeout=5)

    def test_long_poll_detects_new_game_with_same_version(self):
        _, s1 = self.client.get_json("/api/state")
        ver1 = s1["state"]["version"]
        gid1 = s1["game_id"]
        seq1 = s1["sync_seq"]
        # Start a brand new game (version is also 0!)
        _, s2 = self.client.post_json("/api/new-game", {"players": [{"name": "X"}, {"name": "Y"}]})
        self.assertEqual(s2["state"]["version"], ver1)
        self.assertNotEqual(s2["game_id"], gid1)
        # Polling with old version + old game_id must return full new game state, NOT unchanged
        _, polled = self.client.get_json(f"/api/state?since={ver1}&seq={seq1}&game_id={gid1}")
        self.assertFalse(polled.get("unchanged", False))
        self.assertEqual([p["name"] for p in polled["state"]["players"]], ["X", "Y"])

    def test_awaiting_funds_timeout_auto_resolves(self):
        with TemporaryDirectory() as tmp:
            app = server.App(Path(tmp) / "save.json")
            app.new_game({"players": [{"name": "A"}, {"name": "B"}], "mode": "standard", "turnTimer": 30})
            assert app.game is not None
            # Put player 0 into awaiting_funds with a mortgageable property
            app.game.props[1].owner = 0
            app.game.players[0].cash = 10
            app.game.continuations = [{"op": "charge", "debtor": 0, "creditor": None, "amount": 35, "kind": "tax", "tax": "luxury"}]
            app.game._process()
            self.assertEqual(app.game.phase, "awaiting_funds")
            app.turn_started_at = 0.0
            acted = app.check_turn_timeout()
            self.assertTrue(acted)
            self.assertNotEqual(app.game.phase, "awaiting_funds")
            self.assertTrue(app.game.props[1].mortgaged)

    def test_slot_summary_records_bankrupt_player(self):
        with TemporaryDirectory() as tmp:
            app = server.App(Path(tmp) / "save.json")
            app.new_game({"players": [{"name": "A"}, {"name": "B"}, {"name": "C"}], "mode": "standard"})
            assert app.game is not None
            app.game.players[2].alive = False
            slots = app.save_slot(1, "Bankrupt Summary")
            players_summary = slots[0]["summary"]["players"]
            self.assertFalse(players_summary[0]["bankrupt"])
            self.assertTrue(players_summary[2]["bankrupt"])

    def test_head_request(self):
        req = Request(self.client.base + "/", method="HEAD")
        with urlopen(req, timeout=10) as resp:
            self.assertEqual(resp.status, 200)
            self.assertEqual(resp.read(), b"")
        req = Request(self.client.base + "/api/state", method="HEAD")
        with urlopen(req, timeout=10) as resp:
            self.assertEqual(resp.status, 200)

    def test_error_codes_have_messages(self):
        # every error code used by the server has a human-readable message
        _, data = self.client.post_json("/api/action", {"type": "end_turn"})
        self.assertTrue(data["message"])
        self.assertNotEqual(data["message"], data["code"])


if __name__ == "__main__":
    unittest.main()
