"""Unit tests for V2.3 anti-snowball & stock market balance rules."""
from __future__ import annotations

import random
import unittest

from support import Game, GameError, give, make_game, set_dice


class TestV23Balance(unittest.TestCase):
    def test_periodic_property_upkeep_every_5_rounds(self):
        g = make_game(nplayers=2, mode="standard", seed=101)
        give(g, 0, (1, 3))
        g.props[1].houses = 2  # 2 * $25 = $50
        g.props[3].houses = 5  # 1 * $100 = $100 -> total $150
        g.players[0].cash = 1000
        g.round_number = 5
        g._collect_property_upkeep()
        self.assertEqual(g.players[0].cash, 850)
        self.assertTrue(
            any(
                ev["type"] == "property_upkeep_charged"
                and ev["params"]["player"] == 0
                and ev["params"]["amount"] == 150
                for ev in g.events
            )
        )

    def test_bankruptcy_unowned_payout_capped_at_600(self):
        g = Game(
            players=[{"name": "A"}, {"name": "B"}, {"name": "C"}],
            mode="full",
            rng=random.Random(202),
            house_rules={"bankruptcy_unowned": True},
        )
        give(g, 1, (39,))
        # Give debtor many expensive properties so raw cash + 25% comp > $600
        give(g, 0, (31, 32, 34, 37, 26, 27, 29))
        g.players[0].cash = 400
        g.continuations = [{
            "op": "charge", "debtor": 0, "creditor": 1, "amount": 1100, "kind": "rent",
        }]
        g.phase = "awaiting_funds"
        cred_before = g.players[1].cash
        g.apply_action({"type": "declare_bankruptcy"})
        self.assertFalse(g.players[0].alive)
        self.assertEqual(g.players[1].cash, cred_before + 600)

    def test_ai_compute_boom_and_tech_subsidy_china(self):
        g = Game(
            players=[{"name": "A"}, {"name": "B"}],
            mode="standard",
            theme="china",
            world_events="standard",
            rng=random.Random(303),
            house_rules={"stock_market": True},
        )
        g.stock_holdings[0]["techfin"] = 3
        g.players[0].cash = 1000
        g.players[1].cash = 800
        g._activate_world_event({"id": "ai_compute_boom", "params": {}})
        # P0: +60 + 3*20 = +120; P1: +60
        self.assertEqual(g.players[0].cash, 1120)
        self.assertEqual(g.players[1].cash, 860)

        # Tech subsidy China awards $250 to lowest-cash player (P1)
        g._activate_world_event({"id": "tech_subsidy_china", "params": {}})
        self.assertEqual(g.players[1].cash, 1110)

    def test_property_tax_cards_present_in_full_decks(self):
        g = make_game(mode="full")
        self.assertIn("ch_property_tax", g.decks["chance"])
        self.assertIn("cc_property_tax", g.decks["community"])

    def test_dynamic_card_scaling_positive_and_negative(self):
        g = make_game(nplayers=2, mode="standard", seed=404)
        # Push both players' net worth to $3000 -> board economy scale = 2.0x
        g.players[0].cash = 3000
        g.players[1].cash = 3000
        g.decks["chance"].appendleft("ch_dividend")  # base $50 -> $100 at 2.0x
        g._exec_draw_card({"deck": "chance", "player": 0})
        self.assertEqual(g.players[0].cash, 3100)
        drawn = [ev for ev in g.events if ev["type"] == "card_drawn"][-1]
        self.assertEqual(drawn["params"]["amount"], 100)

        # Negative card: cc_hospital = 8% of drawer net worth (min $100, max $500)
        g.players[0].cash = 4000  # 8% = $320
        g.decks["community"].appendleft("cc_hospital")
        g._exec_draw_card({"deck": "community", "player": 0})
        self.assertEqual(g.players[0].cash, 3680)
        drawn = [ev for ev in g.events if ev["type"] == "card_drawn"][-1]
        self.assertEqual(drawn["params"]["amount"], 320)

        # Floor check: low net worth drawer hits $100 minimum
        g.players[1].cash = 500  # 8% = $40 -> clamped to $100
        g.decks["community"].appendleft("cc_hospital")
        g._exec_draw_card({"deck": "community", "player": 1})
        self.assertEqual(g.players[1].cash, 400)
        drawn = [ev for ev in g.events if ev["type"] == "card_drawn"][-1]
        self.assertEqual(drawn["params"]["amount"], 100)

        # Player-transfer card: ch_chairman base $40 scales with board economy
        g.players[0].cash = 3000
        g.players[1].cash = 3000  # avg = 3000 -> 2.0x -> $80 each
        g.decks["chance"].appendleft("ch_chairman")
        g._exec_draw_card({"deck": "chance", "player": 0})
        self.assertEqual(g.players[0].cash, 2920)
        self.assertEqual(g.players[1].cash, 3080)
        drawn = [ev for ev in g.events if ev["type"] == "card_drawn"][-1]
        self.assertEqual(drawn["params"]["amount"], 80)


if __name__ == "__main__":
    unittest.main()
