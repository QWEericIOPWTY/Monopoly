"""Tests for Step 4 features: SSE, emotes, turn timer, net worth history, seat persistence."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from monopoly.engine import Game
from server import App


class TestStep4Features(unittest.TestCase):
    def test_seat_persistence_across_restart(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            save_path = Path(td) / "save.json"
            app1 = App(save_path)
            app1.new_game({"players": [{"name": "Alice"}, {"name": "Bob"}], "mode": "standard"})
            claim = app1.claim_seat(0, label="iPhone")
            self.assertTrue(bool(claim["token"]))

            # Simulate server restart without manual save -> fresh start
            app2 = App(save_path)
            self.assertIsNone(app2.game)
            self.assertEqual(app2.public_seats(), [])

    def test_sse_broadcast_and_emote(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            app = App(Path(td) / "save.json")
            q = app.subscribe_sse()
            app.new_game({"players": [{"name": "Alice"}, {"name": "Bob"}], "mode": "standard"})
            state_msg = q.get_nowait()
            self.assertTrue(state_msg.startswith("event: state\n"))

            item = app.push_emote("😂", player_idx=0)
            self.assertEqual(item["emote"], "😂")
            self.assertEqual(item["name"], "Alice")
            emote_msg = q.get_nowait()
            self.assertTrue(emote_msg.startswith("event: emote\n"))
            payload = json.loads(emote_msg.split("data: ", 1)[1])
            self.assertEqual(payload["emote"], "😂")
            app.unsubscribe_sse(q)

    def test_turn_timer_and_deadline_payload(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            app = App(Path(td) / "save.json")
            snap = app.new_game({
                "players": [{"name": "Alice"}, {"name": "Bob"}],
                "mode": "standard",
                "turnTimer": 30,
            })
            self.assertEqual(snap["state"]["turn_timer"], 30)
            self.assertIsNotNone(snap["turn_deadline"])

            # Reload from snapshot preserves turn_timer
            g2 = Game.from_snapshot(app.game.to_snapshot(), app.game.events)
            self.assertEqual(g2.turn_timer, 30)

    def test_net_worth_history_recorded(self) -> None:
        g = Game(players=[{"name": "A"}, {"name": "B"}], mode="standard", round_limit=2)
        self.assertGreaterEqual(len(g.net_worth_history), 1)
        self.assertEqual(g.net_worth_history[0]["round"], 0)
        self.assertEqual(g.net_worth_history[0]["values"], [1500, 1500])

        # Play until game_over (round_limit=2)
        for _ in range(40):
            if g.phase == "game_over":
                break
            acts = g.available_actions()
            prim = acts["primary"]
            if "roll" in prim:
                g.apply_action({"type": "roll"})
            elif "roll_jail" in prim:
                g.apply_action({"type": "roll_jail"})
            elif "skip_buy" in prim:
                g.apply_action({"type": "skip_buy"})
            elif "end_turn" in prim:
                g.apply_action({"type": "end_turn"})
            elif "declare_bankruptcy" in prim:
                g.apply_action({"type": "declare_bankruptcy"})
            else:
                break
        self.assertEqual(g.phase, "game_over")
        self.assertGreaterEqual(len(g.net_worth_history), 2)


if __name__ == "__main__":
    unittest.main()
