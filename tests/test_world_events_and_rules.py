"""Tests for enhanced trade/full-mode rules and World Special Events."""
from __future__ import annotations

import random
import unittest

from monopoly.board import BOARD, GROUPS
from monopoly.engine import Game, GameError


def _advance_to_round(game: Game, target_round: int) -> None:
    """Quickly advance rounds by ending turns cleanly without random chaos."""
    guard = 0
    while game.round_number < target_round and game.phase != "game_over":
        guard += 1
        if guard > 500:
            raise RuntimeError("stuck advancing rounds")
        if game.phase == "awaiting_auction":
            game.apply_action({"type": "pass_auction"})
        elif game.phase == "awaiting_funds":
            acts = game.available_actions()
            if "forfeit_property" in acts["primary"]:
                game.apply_action({"type": "forfeit_property"})
            elif acts["can_mortgage"]:
                game.apply_action({"type": "mortgage", "space": acts["can_mortgage"][0]})
            elif acts["can_sell"]:
                game.apply_action({"type": "sell_building", "space": acts["can_sell"][0]})
            else:
                game.apply_action({"type": "declare_bankruptcy"})
        elif game.phase == "awaiting_jail_choice":
            game.apply_action({"type": "pay_bail"})
        elif game.phase == "awaiting_roll":
            # Force end of turn cleanly
            game.phase = "awaiting_turn_end"
            game.apply_action({"type": "end_turn"})
        elif game.phase == "awaiting_buy":
            game.apply_action({"type": "skip_buy"})
        elif game.phase == "awaiting_turn_end":
            game.apply_action({"type": "end_turn"})


class TestTradeAndFullModeEnhancements(unittest.TestCase):
    def test_trade_during_awaiting_funds_saves_debtor(self) -> None:
        g = Game(players=[{"name": "A"}, {"name": "B"}], mode="standard")
        g.props[1].owner = 0
        g.players[0].cash = 50
        g.continuations = [{"op": "charge", "debtor": 0, "creditor": None, "amount": 200, "kind": "tax", "tax": "income"}]
        g._process()
        self.assertEqual(g.phase, "awaiting_funds")
        self.assertTrue(g.available_actions()["can_trade"])

        # Debtor proposes emergency sale of space 1 for $200 cash
        g.apply_action({"type": "propose_trade", "to": 1, "offer_props": [1], "request_cash": 200})
        self.assertEqual(g.phase, "awaiting_trade_response")
        g.apply_action({"type": "accept_trade"})
        # Debt of $200 should auto-settle immediately!
        self.assertNotEqual(g.phase, "awaiting_funds")
        self.assertEqual(g.props[1].owner, 1)
        self.assertEqual(g.players[0].cash, 50)  # 50 + 200 - 200

    def test_counter_trade_swaps_parties_and_preserves_resume(self) -> None:
        g = Game(players=[{"name": "A"}, {"name": "B"}], mode="standard")
        g.props[1].owner = 0
        g.props[3].owner = 1
        g.phase = "awaiting_turn_end"
        g.apply_action({"type": "propose_trade", "to": 1, "offer_props": [1], "request_props": [3]})
        self.assertEqual(g.phase, "awaiting_trade_response")
        self.assertEqual(g.pending_trade["from"], 0)
        self.assertEqual(g.pending_trade["to"], 1)
        self.assertIn("counter_trade", g.available_actions()["primary"])

        # Player 1 counters: offers prop 3, asks for prop 1 + $100
        g.apply_action({"type": "counter_trade", "offer_props": [3], "request_props": [1], "request_cash": 100})
        self.assertEqual(g.phase, "awaiting_trade_response")
        self.assertEqual(g.pending_trade["from"], 1)
        self.assertEqual(g.pending_trade["to"], 0)
        self.assertEqual(g.pending_trade["resume_phase"], "awaiting_turn_end")

        # Player 0 accepts counter-offer
        g.apply_action({"type": "accept_trade"})
        self.assertEqual(g.phase, "awaiting_turn_end")
        self.assertEqual(g.props[1].owner, 1)
        self.assertEqual(g.props[3].owner, 0)
        self.assertEqual(g.players[0].cash, 1400)
        self.assertEqual(g.players[1].cash, 1600)

    def test_full_mode_trade_mortgaged_property_charges_10pct_fee(self) -> None:
        g = Game(players=[{"name": "A"}, {"name": "B"}], mode="full")
        g.props[39].owner = 0
        g.props[39].mortgaged = True  # price 400 -> mortgage 200 -> 10% fee = 20
        g.apply_action({"type": "propose_trade", "to": 1, "offer_props": [39], "request_cash": 100})
        g.apply_action({"type": "accept_trade"})
        self.assertEqual(g.props[39].owner, 1)
        # Player 1 paid $100 trade cash + $20 transfer fee = $120
        self.assertEqual(g.players[1].cash, 1500 - 100 - 20)
        self.assertTrue(any(e["type"] == "transfer_fee_paid" and e["params"]["amount"] == 20 for e in g.events))

    def test_full_mode_hotel_sell_during_house_shortage(self) -> None:
        g = Game(players=[{"name": "A"}, {"name": "B"}], mode="full")
        for idx in GROUPS["brown"]:
            g.props[idx].owner = 0
            g.props[idx].houses = 5
        g.bank_houses = 2  # fewer than 4 houses available in bank
        g.bank_hotels = 10
        cash_before = g.players[0].cash
        # Selling hotel should NOT raise no_houses_in_bank; downgrades 5 -> 2 houses
        self.assertIn(1, g.available_actions()["can_sell"])
        g.apply_action({"type": "sell_building", "space": 1})
        self.assertEqual(g.props[1].houses, 2)
        self.assertEqual(g.bank_houses, 0)
        self.assertEqual(g.bank_hotels, 11)
        # Sold 3 levels (5->2) at half house_cost (50 // 2 = 25) => +75
        self.assertEqual(g.players[0].cash, cash_before + 75)


class TestWorldEvents(unittest.TestCase):
    def test_world_events_off_never_triggers(self) -> None:
        g = Game(players=[{"name": "A"}, {"name": "B"}], world_events="off")
        _advance_to_round(g, 10)
        self.assertIsNone(g.pending_world_event)
        self.assertIsNone(g.active_world_event)
        self.assertFalse(any(e["type"].startswith("world_event") for e in g.events))

    def test_warning_then_activation_respects_protection_period(self) -> None:
        g = Game(players=[{"name": "A"}, {"name": "B"}], world_events="chaotic", rng=random.Random(7))
        # Rounds 1 & 2: no warning, no active event
        _advance_to_round(g, 2)
        self.assertIsNone(g.pending_world_event)
        self.assertIsNone(g.active_world_event)
        # Round 3: chaotic issues first warning for Round 4
        _advance_to_round(g, 3)
        self.assertIsNotNone(g.pending_world_event)
        self.assertEqual(g.pending_world_event["trigger_round"], 4)
        warned_id = g.pending_world_event["id"]
        # Round 4: warned event activates!
        _advance_to_round(g, 4)
        self.assertIsNone(g.pending_world_event)
        started = [e for e in g.events if e["type"] == "world_event_started"]
        self.assertTrue(any(e["params"]["event_id"] == warned_id for e in started))

    def test_gentle_excludes_destructive_earthquake(self) -> None:
        g = Game(players=[{"name": "A"}, {"name": "B"}], world_events="gentle")
        g.props[1].owner = 0
        g.props[1].houses = 3
        eligible_ids = {e["id"] for e in g._eligible_world_events()}
        self.assertNotIn("earthquake", eligible_ids)
        self.assertIn("financial_crisis", eligible_ids)

    def test_simple_mode_excludes_building_and_mortgage_events(self) -> None:
        g = Game(players=[{"name": "A"}, {"name": "B"}], mode="simple", theme="europe", world_events="chaotic")
        eligible_ids = {e["id"] for e in g._eligible_world_events()}
        self.assertNotIn("earthquake", eligible_ids)
        self.assertNotIn("construction_boom", eligible_ids)
        self.assertNotIn("ecb_rate_cut", eligible_ids)
        self.assertIn("schengen_tax_free", eligible_ids)

    def test_financial_crisis_rent_discount_and_building_tax(self) -> None:
        g = Game(players=[{"name": "A"}, {"name": "B"}], mode="standard", world_events="standard")
        for idx in GROUPS["orange"]:
            g.props[idx].owner = 0
            g.props[idx].houses = 2  # 3 * 2 = 6 houses -> tax 6 * 25 = 150
        g._activate_world_event({"id": "financial_crisis", "params": {}})
        self.assertEqual(g.players[0].cash, 1500 - 150)
        self.assertEqual(g.players[1].cash, 1500)  # no buildings -> $0 tax
        # Rent on space 16 with 2 houses: base 200 -> 70% = 140
        self.assertEqual(g._compute_rent(16, 0), 140)

    def test_antitrust_audit_suspends_leader_monopoly_or_rebates(self) -> None:
        # Case 1: balanced -> $50 rebate to each
        g = Game(players=[{"name": "A"}, {"name": "B"}], world_events="standard")
        g._activate_world_event({"id": "antitrust_audit", "params": {}})
        self.assertIsNone(g.active_world_event)
        self.assertEqual(g.players[0].cash, 1550)
        self.assertEqual(g.players[1].cash, 1550)

        # Case 2: dominant leader with darkblue monopoly -> rent waived
        g2 = Game(players=[{"name": "A"}, {"name": "B"}], world_events="standard")
        g2.players[0].cash = 3000
        g2.players[1].cash = 500
        for idx in GROUPS["darkblue"]:
            g2.props[idx].owner = 0
        g2._activate_world_event({"id": "antitrust_audit", "params": {}})
        self.assertIsNotNone(g2.active_world_event)
        self.assertEqual(g2.active_world_event["params"]["group"], "darkblue")
        self.assertEqual(g2._compute_rent(39, 0), 0)

    def test_earthquake_only_damages_warned_side(self) -> None:
        g = Game(players=[{"name": "A"}, {"name": "B"}], mode="full", world_events="chaotic")
        # South side: brown group (1, 3) with hotel & 2 houses
        g.props[1].owner = 0
        g.props[3].owner = 0
        g.props[1].houses = 5
        g.props[3].houses = 2
        g.bank_hotels = 11
        g.bank_houses = 30
        # East side: darkblue (37, 39) untouched
        g.props[37].owner = 1
        g.props[39].owner = 1
        g.props[37].houses = 3
        g._activate_world_event({"id": "earthquake", "params": {"side": "south"}})
        self.assertEqual(g.props[1].houses, 4)
        self.assertEqual(g.props[3].houses, 1)
        self.assertEqual(g.props[37].houses, 3)
        self.assertEqual(g.bank_hotels, 12)
        self.assertEqual(g.bank_houses, 27)  # 30 - 4 (from hotel) + 1 (from space 3)

    def test_world_expo_triples_rent_and_rent_cap_caps(self) -> None:
        g = Game(players=[{"name": "A"}, {"name": "B"}], world_events="standard", rng=random.Random(1))
        g.props[1].owner = 1  # base rent $2
        g.players[1].cash = 800
        g._activate_world_event({"id": "world_expo", "params": {}})
        self.assertEqual(g.active_world_event["params"]["space"], 1)
        self.assertEqual(g._compute_rent(1, 1), 6)

        g._activate_world_event({"id": "rent_cap", "params": {}})
        for idx in GROUPS["darkblue"]:
            g.props[idx].owner = 0
            g.props[idx].houses = 5
        self.assertEqual(g._compute_rent(39, 0), 180)

    def test_construction_boom_half_price_and_two_build_cap(self) -> None:
        g = Game(players=[{"name": "A"}, {"name": "B"}], world_events="standard")
        for idx in GROUPS["brown"]:
            g.props[idx].owner = 0
        g._activate_world_event({"id": "construction_boom", "params": {}})
        # Brown house_cost = 50 -> half = 25
        self.assertEqual(g.available_actions()["build_costs"]["1"], 25)
        g.apply_action({"type": "build", "space": 1})
        g.apply_action({"type": "build", "space": 3})
        self.assertEqual(g.players[0].cash, 1500 - 50)
        self.assertEqual(g.available_actions()["can_build"], [])
        with self.assertRaises(GameError) as ctx:
            g.apply_action({"type": "build", "space": 1})
        self.assertEqual(ctx.exception.code, "build_limit_reached")

    def test_bailout_grant_unmortgages_or_pays_cash(self) -> None:
        g = Game(players=[{"name": "A"}, {"name": "B"}], world_events="standard")
        g.players[1].cash = 500
        g.props[39].owner = 1
        g.props[39].mortgaged = True
        g._activate_world_event({"id": "bailout_grant", "params": {}})
        self.assertFalse(g.props[39].mortgaged)

        # Without mortgaged property -> +$200 cash
        g.players[1].cash = 400
        g._activate_world_event({"id": "bailout_grant", "params": {}})
        self.assertEqual(g.players[1].cash, 600)

    def test_bank_foreclosure_auction_resumes_to_roll(self) -> None:
        g = Game(players=[{"name": "A"}, {"name": "B"}], world_events="standard", rng=random.Random(3))
        self.assertEqual(g.phase, "awaiting_roll")
        g._activate_world_event({"id": "bank_foreclosure", "params": {}})
        self.assertEqual(g.phase, "awaiting_auction")
        sp = g.auction["space"]
        g.apply_action({"type": "bid", "amount": 50})
        g.apply_action({"type": "pass_auction"})
        self.assertEqual(g.props[sp].owner, 0)
        self.assertEqual(g.phase, "awaiting_roll")

    def test_theme_events_china_europe_us(self) -> None:
        # China: spring_festival_rush doubles railroad rent + $100 GO bonus
        gc = Game(players=[{"name": "A"}, {"name": "B"}], theme="china", world_events="standard")
        gc.props[5].owner = 0
        gc._activate_world_event({"id": "spring_festival_rush", "params": {}})
        self.assertEqual(gc._compute_rent(5, 0), 50)  # 25 * 2
        gc._award_go(0)
        self.assertEqual(gc.players[0].cash, 1800)  # +200 + 100

        # Europe: ecb_rate_cut gives 60% mortgage & 0% redeem interest even in full mode
        ge = Game(players=[{"name": "A"}, {"name": "B"}], mode="full", theme="europe", world_events="standard")
        ge.props[6].owner = 0  # price 100 -> 60% = 60, redeem = 50
        ge._activate_world_event({"id": "ecb_rate_cut", "params": {}})
        ge.apply_action({"type": "mortgage", "space": 6})
        self.assertEqual(ge.players[0].cash, 1560)
        ge.apply_action({"type": "unmortgage", "space": 6})
        self.assertEqual(ge.players[0].cash, 1510)

        # Europe: schengen_tax_free turns tax space into +$80 refund
        ge._activate_world_event({"id": "schengen_tax_free", "params": {}})
        cash_before = ge.players[0].cash
        ge.continuations = [{"op": "land", "space": 4, "double": False, "depth": 0}]
        ge._process()
        self.assertEqual(ge.players[0].cash, cash_before + 80)

    def test_world_event_snapshot_round_trip(self) -> None:
        g = Game(players=[{"name": "A"}, {"name": "B"}], world_events="chaotic", rng=random.Random(11))
        _advance_to_round(g, 3)
        self.assertIsNotNone(g.pending_world_event)
        snap = g.to_snapshot()
        g2 = Game.from_snapshot(snap, g.events)
        self.assertEqual(g2.world_events, "chaotic")
        self.assertEqual(g2.pending_world_event, g.pending_world_event)
        self.assertEqual(g2.next_world_event_round, g.next_world_event_round)


if __name__ == "__main__":
    unittest.main()
