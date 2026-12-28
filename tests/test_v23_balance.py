"""Unit tests for V2.3 anti-snowball & stock market balance rules."""
from __future__ import annotations

import random
import unittest

from support import Game, GameError, give, make_game, set_dice


class TestV23Balance(unittest.TestCase):
    def test_periodic_property_upkeep_every_5_rounds(self):
        g = make_game(nplayers=2, mode="standard", seed=101)
        give(g, 0, (1, 3))
        g.props[1].houses = 2  # $100 build cost
        g.props[3].houses = 5  # $250 build cost -> $350 total, 15% = $52.5 -> round_up_5 = $55
        g.players[0].cash = 1000
        g.round_number = 5
        g._collect_property_upkeep()
        self.assertEqual(g.players[0].cash, 945)
        self.assertTrue(
            any(
                ev["type"] == "property_upkeep_charged"
                and ev["params"]["player"] == 0
                and ev["params"]["amount"] == 55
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
        self.assertNotIn("cc_property_tax", g.decks["community"])
        self.assertIn("cc_street_repairs", g.decks["community"])

    def test_dynamic_card_scaling_positive_and_negative(self):
        g = make_game(nplayers=2, mode="standard", seed=404)
        # Push both players' net worth to $3000 -> board economy scale = 2.0x
        g.players[0].cash = 3000
        g.players[1].cash = 3000
        g.decks["chance"].insert(0, "ch_dividend")  # base $50 -> $100 at 2.0x
        g._exec_card({"deck": "chance", "player": 0})
        g._process()
        self.assertEqual(g.players[0].cash, 3100)
        drawn = [ev for ev in g.events if ev["type"] == "card_drawn"][-1]
        self.assertEqual(drawn["params"]["amount"], 100)

        # Negative card: cc_hospital = 5% of drawer net worth (min $60, max $300)
        g.players[0].cash = 4000  # 5% = $200
        g.decks["community"].insert(0, "cc_hospital")
        g._exec_card({"deck": "community", "player": 0})
        g._process()
        self.assertEqual(g.players[0].cash, 3800)
        drawn = [ev for ev in g.events if ev["type"] == "card_drawn"][-1]
        self.assertEqual(drawn["params"]["amount"], 200)

        # Floor check: low net worth drawer hits $60 minimum
        g.players[1].cash = 500  # 5% = $25 -> clamped to $60
        g.decks["community"].insert(0, "cc_hospital")
        g._exec_card({"deck": "community", "player": 1})
        g._process()
        self.assertEqual(g.players[1].cash, 440)
        drawn = [ev for ev in g.events if ev["type"] == "card_drawn"][-1]
        self.assertEqual(drawn["params"]["amount"], 60)

        # Player-transfer card: ch_chairman base $40 scales with board economy
        g.players[0].cash = 3000
        g.players[1].cash = 3000  # avg = 3000 -> 2.0x -> $80 each
        g.decks["chance"].insert(0, "ch_chairman")
        g._exec_card({"deck": "chance", "player": 0})
        g._process()
        self.assertEqual(g.players[0].cash, 2920)
        self.assertEqual(g.players[1].cash, 3080)
        drawn = [ev for ev in g.events if ev["type"] == "card_drawn"][-1]
        self.assertEqual(drawn["params"]["amount"], 80)

    def test_progressive_taxes_and_capped_free_parking_tilt(self):
        g = Game(
            players=[{"name": "A"}, {"name": "B"}],
            mode="standard",
            rng=random.Random(505),
            house_rules={"free_parking_jackpot": True},
        )
        # Income tax cap at $400 when net worth is very high ($8000)
        g.players[0].cash = 8000
        g.players[1].cash = 1000
        self.assertEqual(g._calc_space_tax(0, "income_tax"), 400)
        self.assertEqual(g._calc_space_tax(1, "income_tax"), 0)

        # Luxury tax exempt for trailing player with no buildings, charged for leader
        self.assertEqual(g._calc_space_tax(1, "luxury_tax"), 0)
        self.assertEqual(g._calc_space_tax(0, "luxury_tax"), 420)  # (8000 - 4500)*0.12 = 420

        # Pool caps at $350 even when $400 tax is paid
        g.players[0].position = 0
        set_dice(g, (1, 3))
        g.apply_action({"type": "roll"})
        self.assertEqual(g.free_parking_pool, 350)

        # Leader (P0) landing on Free Parking takes half ($180), leaving $170
        g.apply_action({"type": "end_turn"})
        set_dice(g, (1, 2))
        g.apply_action({"type": "roll"})  # P1 moves 0 -> 3 (unowned street)
        g.apply_action({"type": "skip_buy"})
        g.apply_action({"type": "end_turn"})
        g.players[0].position = 16
        pool_before = g.free_parking_pool
        cash_before = g.players[0].cash
        set_dice(g, (1, 3))
        g.apply_action({"type": "roll"})
        expected_half = int(round((pool_before / 2.0) / 10.0)) * 10
        self.assertEqual(g.players[0].cash, cash_before + expected_half)
        self.assertEqual(g.free_parking_pool, pool_before - expected_half)
        self.assertTrue(any(ev["type"] == "free_parking_jackpot_half" for ev in g.events))

    def test_turn_order_bonus_and_early_auction_mutual_exclusion(self):
        # With roll_for_order=True and early_auction=False, players get (0, +50, +120, +200)
        g = Game(
            players=[{"name": "A"}, {"name": "B"}, {"name": "C"}, {"name": "D"}],
            mode="standard",
            rng=random.Random(606),
            roll_for_order=True,
        )
        self.assertEqual([p.cash for p in g.players], [1500, 1550, 1620, 1700])
        self.assertEqual(sum(1 for ev in g.events if ev["type"] == "turn_order_bonus"), 3)

        # With early_auction=True, all players start with equal cash AND rounds 1-2 open auction immediately
        g2 = Game(
            players=[{"name": "A"}, {"name": "B"}, {"name": "C"}, {"name": "D"}],
            mode="standard",
            rng=random.Random(606),
            roll_for_order=True,
            house_rules={"early_auction": True},
        )
        self.assertEqual([p.cash for p in g2.players], [1500, 1500, 1500, 1500])
        set_dice(g2, (1, 2))  # land on space 3 (unowned street) in round 1
        g2.apply_action({"type": "roll"})
        self.assertEqual(g2.phase, "awaiting_auction")
        self.assertEqual(g2.auction["space"], 3)
        self.assertEqual(g2.auction["current_bidder"], 0)

    def test_high_rent_shield_grants_and_discounts_next_developed_hit(self):
        g = make_game(nplayers=2, mode="standard", seed=707)
        give(g, 1, (16, 18, 19), houses=3)  # Orange 3h = $420 (flattened from $550)
        g.players[0].cash = 2000
        g.players[0].position = 13
        set_dice(g, (1, 2))  # land on 16 -> pays $420 >= $300 -> gains shield until round 2
        g.apply_action({"type": "roll"})
        self.assertEqual(g.players[0].cash, 1580)
        self.assertEqual(g.players[0].rent_shield_until_round, 2)
        self.assertTrue(any(ev["type"] == "rent_shield_granted" for ev in g.events))

        # Next hit on developed property (space 18, 3h = $420) gets 40% off -> $250
        g.apply_action({"type": "end_turn"})
        set_dice(g, (1, 2))
        g.apply_action({"type": "roll"})  # P1 moves
        g.apply_action({"type": "skip_buy"})
        g.apply_action({"type": "end_turn"})
        self.assertEqual(g.round_number, 2)
        g.players[0].position = 15
        set_dice(g, (1, 2))  # land on 18 -> $420 * 0.6 = $252 -> $250
        g.apply_action({"type": "roll"})
        self.assertEqual(g.players[0].cash, 1580 - 250)
        self.assertEqual(g.players[0].rent_shield_until_round, 0)
        self.assertTrue(any(ev["type"] == "rent_shield_triggered" and ev["params"]["amount"] == 250 for ev in g.events))

    def test_utility_infra_commission_on_build(self):
        g = make_game(nplayers=2, mode="standard", seed=808)
        give(g, 0, (1, 3))       # P0 owns brown group to build
        give(g, 1, (12, 28))     # P1 owns both utilities
        p1_before = g.players[1].cash
        g.apply_action({"type": "build", "space": 1})
        # 2 unmortgaged utilities on $50 house build -> 20% = $10 each -> +$20 to P1
        self.assertEqual(g.players[1].cash, p1_before + 20)
        self.assertTrue(any(ev["type"] == "utility_infra_paid" and ev["params"]["amount"] == 20 for ev in g.events))

        # Hotel build on $50 brown pays 25% rounded up to $5 = $15 per utility -> +$30 for 2 utilities
        g.props[1].houses = 4
        g.props[3].houses = 4
        g.built_spaces_this_turn = []
        p1_before = g.players[1].cash
        g.apply_action({"type": "build", "space": 1})
        self.assertEqual(g.players[1].cash, p1_before + 30)

        # Self-building does NOT pay commission to the builder
        give(g, 1, (6, 8, 9))
        g.current = 1
        g.built_spaces_this_turn = []
        p1_before = g.players[1].cash
        g.apply_action({"type": "build", "space": 6})
        self.assertEqual(g.players[1].cash, p1_before - 50)

    def test_railroad_express_transfer(self):
        g = make_game(nplayers=2, mode="standard", seed=909)
        give(g, 0, (5, 25))  # P0 owns two railroads
        g.players[0].position = 2
        set_dice(g, (1, 2))  # land on own railroad space 5 -> awaiting_turn_end
        g.apply_action({"type": "roll"})
        self.assertEqual(g.phase, "awaiting_turn_end")
        acts = g.available_actions()
        self.assertEqual(acts["railroad_transfer_targets"], [25])
        cash_before = g.players[0].cash
        g.apply_action({"type": "railroad_transfer", "to": 25})
        self.assertEqual(g.players[0].position, 25)
        self.assertEqual(g.players[0].cash, cash_before - 50)
        self.assertEqual(g.available_actions()["railroad_transfer_targets"], [])
        self.assertTrue(any(ev["type"] == "railroad_transferred" and ev["params"]["to"] == 25 for ev in g.events))

    def test_trade_rent_free_passes_and_snapshot(self):
        g = make_game(nplayers=2, mode="standard", seed=1010)
        give(g, 0, (1,))
        give(g, 1, (3,))
        # P0 gives P1 space 1, requests 2 rent-free passes on P1's properties
        g.apply_action({
            "type": "propose_trade",
            "to": 1,
            "offer_props": [1],
            "request_rent_free": 2,
        })
        g.apply_action({"type": "accept_trade"})
        self.assertEqual(g.rent_free_passes.get("0:1"), 2)

        # Snapshot round-trip preserves passes
        g2 = Game.from_snapshot(g.to_snapshot())
        self.assertEqual(g2.rent_free_passes.get("0:1"), 2)

        # P0 lands on P1's space 3 -> rent waived, 1 pass remaining
        p0_cash = g2.players[0].cash
        p1_cash = g2.players[1].cash
        g2.players[0].position = 0
        set_dice(g2, (1, 2))
        g2.apply_action({"type": "roll"})
        self.assertEqual(g2.players[0].cash, p0_cash)
        self.assertEqual(g2.players[1].cash, p1_cash)
        self.assertEqual(g2.rent_free_passes.get("0:1"), 1)
        self.assertTrue(any(ev["type"] == "rent_free_pass_used" and ev["params"]["remaining"] == 1 for ev in g2.events))

    def test_asset_stock_dividend_synergy(self):
        g = Game(
            players=[{"name": "P1"}, {"name": "P2"}],
            mode="standard",
            house_rules={"stock_market": True},
            rng=random.Random(1111),
        )
        # P0 owns 2 unmortgaged railroads (5, 15) + 1 mortgaged railroad (25), and 1 unmortgaged utility (12)
        give(g, 0, (5, 15, 25, 12))
        g.props[25].mortgaged = True
        g.stock_holdings[0]["transit"] = 2
        g.stock_buy_rounds[0]["transit"] = [4, 4]  # short-term
        g.stock_holdings[0]["energy"] = 1
        g.stock_buy_rounds[0]["energy"] = [4]  # short-term
        g.round_number = 5
        cash_before = g.players[0].cash
        g._pay_quarterly_stock_dividends()
        # transit: (base 5 + 2*2) * 2 = 18; energy: (base 6 + 1*3) * 1 = 9 -> total 27, synergy = 8 + 3 = 11
        self.assertEqual(g.players[0].cash, cash_before + 27)
        div_ev = [ev for ev in g.events if ev["type"] == "stock_dividend_paid"][-1]
        self.assertEqual(div_ev["params"]["synergy_bonus"], 11)

    def test_card_direct_stock_impact(self):
        g = Game(
            players=[{"name": "P1"}, {"name": "P2"}],
            mode="standard",
            house_rules={"stock_market": True, "rank_balance": False},
            rng=random.Random(1212),
        )
        g.stocks["techfin"]["price"] = 100
        g.decks["chance"] = ["ch_dividend"]
        g._exec_card({"deck": "chance", "player": 0, "double": False, "depth": 0})
        self.assertEqual(g.stocks["techfin"]["price"], 105)
        self.assertTrue(any(
            ev["type"] == "card_stock_impact"
            and ev["params"]["stock"] == "techfin"
            and ev["params"]["change"] == "+5%"
            and ev["params"]["price"] == 105
            for ev in g.events
        ))

        # No-op when stock market is disabled
        g_off = Game(
            players=[{"name": "P1"}, {"name": "P2"}],
            mode="standard",
            house_rules={"stock_market": False, "rank_balance": False},
            rng=random.Random(1213),
        )
        g_off.decks["chance"] = ["ch_dividend"]
        g_off._exec_card({"deck": "chance", "player": 0, "double": False, "depth": 0})
        self.assertFalse(any(ev["type"] == "card_stock_impact" for ev in g_off.events))


    def test_v241_upkeep_emits_only_once_on_payment_and_no_money_paid_dup(self):
        g = make_game(nplayers=2, mode="standard", seed=1313)
        give(g, 0, (1, 3))
        g.props[1].houses = 2
        g.players[0].cash = 10
        g.round_number = 5
        g._collect_property_upkeep()
        self.assertEqual(g.phase, "awaiting_funds")
        self.assertFalse(any(ev["type"] == "property_upkeep_charged" for ev in g.events))
        g.apply_action({"type": "sell_building", "space": 1})
        upkeep_evs = [ev for ev in g.events if ev["type"] == "property_upkeep_charged"]
        money_paid_evs = [ev for ev in g.events if ev["type"] == "money_paid"]
        self.assertEqual(len(upkeep_evs), 1)
        self.assertEqual(len(money_paid_evs), 0)

    def test_v241_rent_free_pass_not_wasted_on_tiny_unimproved_lot(self):
        g = make_game(nplayers=2, mode="standard", seed=1414)
        give(g, 1, (16, 18, 19), houses=2)
        give(g, 1, (3,))
        g.rent_free_passes["0:1"] = 1
        p0_cash = g.players[0].cash
        g.players[0].position = 0
        set_dice(g, (1, 2))
        g.apply_action({"type": "roll"})
        self.assertEqual(g.players[0].cash, p0_cash - 4)
        self.assertEqual(g.rent_free_passes.get("0:1"), 1)


if __name__ == "__main__":
    unittest.main()
