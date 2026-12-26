"""Tests for V2.1 playtest improvements: GO 300, net-worth tax, settlement card,
public property auctions, bankruptcy unowned reset, rank balance + oil strike,
16 emotes, and room chat API.
"""
from __future__ import annotations

import http.client
import json
import random
import tempfile
import threading
import unittest
from pathlib import Path

from support import GameError, give, make_game, set_dice

from monopoly.engine import EXACT_GO_BONUS, Game
import server


def _mk(n: int = 2, **kwargs) -> Game:
    players = [{"name": f"P{i+1}", "color": "#ef4444"} for i in range(n)]
    return Game(players=players, mode="standard", rng=random.Random(42), **kwargs)


class TestV21Rules(unittest.TestCase):
    def test_exact_go_bonus_is_300(self):
        self.assertEqual(EXACT_GO_BONUS, 300)
        g = _mk(2, house_rules={"double_go": True})
        g.players[0].position = 36
        g.players[0].cash = 1000
        set_dice(g, (1, 3))  # 36 + 4 = 40 -> lands exactly on 0
        g.apply_action({"type": "roll"})
        self.assertEqual(g.players[0].position, 0)
        self.assertEqual(g.players[0].cash, 1300)

    def test_wealth_tax_uses_net_worth_not_cash_and_has_settlement(self):
        g = _mk(3, world_events="standard")
        # Player 0 spends cash into expensive properties so cash is low ($200) but net worth is high ($2200)
        give(g, 0, (37, 39, 31, 32, 34))  # 350+400+300+300+320 = 1670
        g.players[0].cash = 530  # net worth = 2200 -> excess over 1500 = 700 -> 10% = $70 tax!
        g.players[1].cash = 1000  # net worth = 1000 -> no tax
        g.players[2].cash = 900   # net worth = 900 -> poorest, gets +$150 stimulus
        g._activate_world_event({"id": "wealth_tax_stimulus", "params": {}})
        self.assertEqual(g.players[0].cash, 530 - 70)
        self.assertEqual(g.players[2].cash, 900 + 150)
        sett = g.last_world_event_settlement
        self.assertIsNotNone(sett)
        self.assertEqual(sett["event_id"], "wealth_tax_stimulus")
        deltas = {it["player"]: it["cash_delta"] for it in sett["items"]}
        self.assertEqual(deltas[0], -70)
        self.assertEqual(deltas[2], 150)

    def test_wealth_tax_cap_at_350(self):
        g = _mk(2, world_events="standard")
        g.players[0].cash = 8000  # excess = 6500 -> 10% = 650, capped at 350
        g.players[1].cash = 500
        g._activate_world_event({"id": "wealth_tax_stimulus", "params": {}})
        self.assertEqual(g.players[0].cash, 8000 - 350)

    def test_bankruptcy_unowned_releases_properties_and_compensates_creditor(self):
        g = _mk(3, house_rules={"bankruptcy_unowned": True})
        give(g, 1, (39,))  # Boardwalk
        give(g, 0, (1, 3))  # Mediterranean ($60) + Baltic ($60) -> 40% comp = $48
        g.players[0].cash = 10
        g.players[0].position = 36
        set_dice(g, (1, 2))  # lands on 39 ($50 rent)
        g.apply_action({"type": "roll"})
        self.assertEqual(g.phase, "awaiting_funds")
        g.apply_action({"type": "declare_bankruptcy"})
        self.assertFalse(g.players[0].alive)
        # Properties returned unowned instead of transferred to creditor
        self.assertIsNone(g.props[1].owner)
        self.assertIsNone(g.props[3].owner)
        # Creditor gets debtor remaining cash ($10) + 25% of $120 ($30) = $40 (capped at $600)
        self.assertEqual(g.players[1].cash, 1500 + 40)
        self.assertTrue(any(e["type"] == "assets_released" for e in g.events))

    def test_public_property_auction_and_funds_recovery(self):
        g = make_game(nplayers=3)
        give(g, 1, (39,))  # Boardwalk
        give(g, 0, (24,))  # Illinois Ave ($240, mortgage $120)
        g.players[0].cash = 10
        g.players[0].position = 36
        set_dice(g, (1, 2))  # lands on 39 ($50 rent -> awaiting_funds)
        g.apply_action({"type": "roll"})
        self.assertEqual(g.phase, "awaiting_funds")
        acts = g.available_actions()
        self.assertIn(24, acts["can_auction"])

        # Player 0 puts space 24 up for public auction with min_bid $150
        g.apply_action({"type": "start_property_auction", "space": 24, "min_bid": 150})
        self.assertEqual(g.phase, "awaiting_auction")
        self.assertEqual(g.auction["seller"], 0)
        self.assertNotIn(0, g.auction["active_bidders"])

        # Below min_bid rejected
        with self.assertRaises(GameError):
            g.apply_action({"type": "bid", "amount": 100})

        # Player 1 bids 160, Player 2 passes -> Player 1 wins, pays Player 0 $160
        g.apply_action({"type": "bid", "amount": 160})
        g.apply_action({"type": "pass_auction"})
        self.assertEqual(g.props[24].owner, 1)
        # Player 0 had $10 + $160 = $170, automatically paid $50 rent to Player 1 -> $120 left
        self.assertEqual(g.players[0].cash, 120)
        self.assertEqual(g.players[1].cash, 1500 - 160 + 50)
        self.assertEqual(g.phase, "awaiting_turn_end")

        # Only 1 player-initiated auction per turn
        give(g, 0, (1,))
        with self.assertRaises(GameError):
            g.apply_action({"type": "start_property_auction", "space": 1, "min_bid": 30})

    def test_oil_strike_world_event_and_settlement(self):
        g = _mk(3, world_events="standard", house_rules={"rank_balance": True})
        g._activate_world_event({"id": "oil_strike", "params": {}})
        sett = g.last_world_event_settlement
        self.assertIsNotNone(sett)
        self.assertEqual(sett["event_id"], "oil_strike")
        self.assertEqual(len(sett["items"]), 1)
        lucky = sett["items"][0]["player"]
        bonus = sett["items"][0]["cash_delta"]
        self.assertIn(bonus, (350, 450, 500))
        self.assertEqual(g.players[lucky].cash, 1500 + bonus)

    def test_roll_for_order_with_tiebreaker(self):
        # Construct deterministic RNG that produces a tie between P1 and P2 in round 1:
        # P1: 4+4=8, P2: 3+5=8, P3: 1+2=3 -> tiebreaker between P1 (2+2=4) & P2 (5+6=11) -> order: P2, P1, P3
        class _SeqRng(random.Random):
            def __init__(self, vals):
                super().__init__(0)
                self._it = iter(vals)
            def randint(self, a, b):
                try:
                    return next(self._it)
                except StopIteration:
                    return super().randint(a, b)

        rng = _SeqRng([4, 4, 3, 5, 1, 2, 2, 2, 5, 6])
        players = [
            {"name": "P1", "color": "#ef4444"},
            {"name": "P2", "color": "#2563eb"},
            {"name": "P3", "color": "#22c55e"},
        ]
        g = Game(players=players, mode="standard", rng=rng, roll_for_order=True)
        self.assertEqual([p.name for p in g.players], ["P2", "P1", "P3"])
        self.assertEqual(len(g.order_rolls), 2)
        self.assertFalse(g.order_rolls[0]["is_tiebreak"])
        self.assertTrue(g.order_rolls[1]["is_tiebreak"])
        self.assertEqual([r["name"] for r in g.order_rolls[1]["rolls"]], ["P1", "P2"])
        self.assertTrue(any(e["type"] == "turn_order_rolled" for e in g.events))
        # Snapshot preserves order_rolls
        g2 = Game.from_snapshot(g.to_snapshot())
        self.assertEqual(g2.order_rolls, g.order_rolls)

    def test_no_duplicate_debt_started_and_empty_funds_self_heals(self):
        g = _mk(2, world_events="standard")
        # Player 1 needs $350 from financial crisis, raises via 3 mortgages
        give(g, 1, (21, 23, 24))
        g.players[1].cash = 83
        g.phase = "awaiting_roll"
        g.continuations = [{"op": "charge", "debtor": 1, "creditor": None, "amount": 350, "kind": "world_event", "event_id": "financial_crisis"}]
        g._process()
        self.assertEqual(g.phase, "awaiting_funds")
        initial_debts = sum(1 for e in g.events if e["type"] == "debt_started")
        self.assertEqual(initial_debts, 1)

        g.apply_action({"type": "mortgage", "space": 21})  # +110 -> 193
        g.apply_action({"type": "mortgage", "space": 23})  # +110 -> 303
        self.assertEqual(sum(1 for e in g.events if e["type"] == "debt_started"), 1)
        g.apply_action({"type": "mortgage", "space": 24})  # +120 -> 423 -> pays 350 -> 73
        self.assertEqual(g.players[1].cash, 73)
        self.assertEqual(g.phase, "awaiting_roll")
        self.assertEqual(g.continuations, [])

        # Simulate corrupted snapshot: phase=awaiting_funds, resume_phase=awaiting_funds, empty continuations
        snap = g.to_snapshot()
        snap["phase"] = "awaiting_funds"
        snap["resume_phase"] = "awaiting_funds"
        snap["continuations"] = []
        g_healed = Game.from_snapshot(snap)
        self.assertEqual(g_healed.phase, "awaiting_roll")
        self.assertIsNone(g_healed._resume_phase)
        self.assertIn("roll", g_healed.available_actions()["primary"])

        # Also check runtime self-heal via available_actions()
        g_healed.phase = "awaiting_funds"
        g_healed._resume_phase = "awaiting_funds"
        g_healed.continuations = []
        acts = g_healed.available_actions()
        self.assertEqual(g_healed.phase, "awaiting_roll")
        self.assertIn("roll", acts["primary"])


class TestV21ChatAndEmotes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.srv = server.make_server("127.0.0.1", 0, Path(self.tmp.name) / "save.json", cloud=False)
        self.port = self.srv.server_address[1]
        self.thread = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.thread.start()
        self._req("POST", "/api/new-game", {"players": [{"name": "Alice", "color": "#ef4444"}, {"name": "Bob", "color": "#2563eb"}], "rollForOrder": False})

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.tmp.cleanup()

    def _req(self, method: str, path: str, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        hdrs = dict(headers or {})
        raw = None
        if body is not None:
            raw = json.dumps(body).encode("utf-8")
            hdrs["Content-Type"] = "application/json"
            hdrs["Content-Length"] = str(len(raw))
        conn.request(method, path, body=raw, headers=hdrs)
        resp = conn.getresponse()
        data = json.loads(resp.read().decode("utf-8"))
        conn.close()
        return resp.status, data

    def test_expanded_emotes_and_room_chat(self):
        # New emoji accepted
        st, res = self._req("POST", "/api/emote", {"emote": "🤡", "player": 0})
        self.assertEqual(st, 200)
        self.assertTrue(res["ok"])

        # Send chat message
        st, res = self._req("POST", "/api/chat", {"text": "便宜点卖我呗", "player": 0})
        self.assertEqual(st, 200)
        self.assertTrue(res["ok"])
        self.assertEqual(res["message"]["text"], "便宜点卖我呗")
        self.assertEqual(res["message"]["name"], "Alice")

        # Empty chat rejected
        st, _ = self._req("POST", "/api/chat", {"text": "   "})
        self.assertEqual(st, 400)

        # State payload includes chat history
        st, state_res = self._req("GET", "/api/state")
        self.assertEqual(st, 200)
        self.assertEqual(len(state_res["chat"]), 1)
        self.assertEqual(state_res["chat"][0]["text"], "便宜点卖我呗")


if __name__ == "__main__":
    unittest.main()
