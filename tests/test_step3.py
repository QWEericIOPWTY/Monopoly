from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from monopoly import Game
from server import App, GameError


class TestStep3Features(unittest.TestCase):
    def test_theme_persistence_and_validation(self) -> None:
        g = Game(players=[{"name": "A"}, {"name": "B"}], theme="china")
        self.assertEqual(g.theme, "china")
        snap = g.to_snapshot()
        self.assertEqual(snap["theme"], "china")
        g2 = Game.from_snapshot(snap, g.events)
        self.assertEqual(g2.theme, "china")

        g_eur = Game(players=[{"name": "A"}, {"name": "B"}], theme="europe")
        self.assertEqual(g_eur.theme, "europe")

        # Unknown theme falls back cleanly to "us"
        g_bad = Game(players=[{"name": "A"}, {"name": "B"}], theme="mars")
        self.assertEqual(g_bad.theme, "us")

    def test_lan_seats_claim_enforce_and_release(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            app = App(Path(td) / "save.json")
            app.new_game({
                "players": [{"name": "Host"}, {"name": "Phone"}],
                "mode": "standard",
                "theme": "europe",
            })
            assert app.game is not None
            self.assertEqual(app.game.theme, "europe")

            res0 = app.claim_seat(0, label="HostPC")
            tok0 = res0["token"]
            res1 = app.claim_seat(1, label="iPhone")
            tok1 = res1["token"]

            # Another device cannot steal seat 1
            with self.assertRaises(GameError) as ctx:
                app.claim_seat(1, label="Intruder", existing_token="wrong")
            self.assertEqual(ctx.exception.code, "seat_taken")

            # Player 1 cannot roll on player 0's turn
            with self.assertRaises(GameError) as ctx2:
                app.action({"type": "roll"}, seat_token=tok1)
            self.assertEqual(ctx2.exception.code, "not_your_turn")

            # Player 0 can roll with their token
            payload = app.action({"type": "roll"}, seat_token=tok0)
            self.assertIn("seats", payload)

            # Release seat 0
            rel = app.release_seat(0, token=tok0)
            self.assertFalse(rel["seats"][0]["claimed"])
            self.assertTrue(rel["seats"][1]["claimed"])

    def test_themes_i18n_completeness(self) -> None:
        i18n = json.loads(Path("web/i18n.json").read_text(encoding="utf-8"))
        for theme in ("china", "europe"):
            self.assertIn(theme, i18n["themes"])
            tmap = i18n["themes"][theme]
            self.assertEqual(len(tmap), 28)
            for k, entry in tmap.items():
                for lang in ("zh", "en", "ru"):
                    self.assertTrue(entry.get(lang), f"Missing {theme}.{k}.{lang}")



    def test_claimed_seat_cannot_act_on_unclaimed_other_turn(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            app = App(Path(td) / "save.json")
            app.new_game({"players": [{"name": "A"}, {"name": "B"}], "mode": "standard"})
            assert app.game is not None
            # Only player 0 claims seat 0; seat 1 is unclaimed
            tok0 = app.claim_seat(0, label="PhoneA")["token"]
            app.game.current = 1
            app.game.phase = "awaiting_roll"
            # Player 0 must NOT be allowed to roll on Player 1's turn
            with self.assertRaises(GameError) as ctx:
                app.action({"type": "roll"}, seat_token=tok0)
            self.assertEqual(ctx.exception.code, "not_your_turn")

if __name__ == "__main__":
    unittest.main()
