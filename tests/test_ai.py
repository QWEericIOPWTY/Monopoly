"""Unit tests for the trained Monopoly AI engine and server integration."""
from __future__ import annotations

import random
import tempfile
import unittest
from pathlib import Path

from monopoly import Game, GameError, choose_ai_action
from server import App
from tests.support import give, set_dice


class TestMonopolyAI(unittest.TestCase):
    def _make_ai_game(
        self,
        players: list[dict] | None = None,
        seed: int = 1,
        round_limit: int = 12,
        stock_market: bool = True,
        world_events: str = "standard",
    ) -> Game:
        if players is None:
            players = [
                {"name": "Human", "color": "#ef4444", "is_ai": False},
                {"name": "SmartBot", "color": "#2563eb", "is_ai": True, "ai_level": "smart"},
                {"name": "CasualBot", "color": "#22c55e", "is_ai": True, "ai_level": "casual"},
            ]
        return Game(
            players=players,
            mode="full",
            starting_cash=1500,
            round_limit=round_limit,
            rng=random.Random(seed),
            house_rules={
                "auctions": True,
                "double_go": True,
                "bankruptcy_unowned": True,
                "rank_balance": True,
                "stock_market": stock_market,
            },
            world_events=world_events,
        )

    def test_player_ai_fields_snapshot_roundtrip_and_compat(self) -> None:
        g = self._make_ai_game(seed=5)
        self.assertFalse(g.players[0].is_ai)
        self.assertTrue(g.players[1].is_ai)
        self.assertEqual(g.players[1].ai_level, "smart")
        self.assertEqual(g.players[2].ai_level, "casual")

        snap = g.to_snapshot()
        g2 = Game.from_snapshot(snap)
        self.assertFalse(g2.players[0].is_ai)
        self.assertTrue(g2.players[1].is_ai)
        self.assertEqual(g2.players[1].ai_level, "smart")
        self.assertEqual(g2.players[2].ai_level, "casual")

        # Backwards compatibility: old saves without is_ai / ai_level
        for p in snap["players"]:
            p.pop("is_ai", None)
            p.pop("ai_level", None)
        g_old = Game.from_snapshot(snap)
        self.assertTrue(all(not p.is_ai for p in g_old.players))

    def test_returns_none_for_human_turn(self) -> None:
        g = self._make_ai_game(seed=2)
        self.assertEqual(g.current, 0)
        self.assertIsNone(choose_ai_action(g))

    def test_ai_emergency_liquidation_sells_stock_first(self) -> None:
        g = self._make_ai_game(
            players=[
                {"name": "AI1", "is_ai": True, "ai_level": "smart"},
                {"name": "AI2", "is_ai": True, "ai_level": "smart"},
            ],
            seed=9,
            stock_market=True,
            world_events="off",
        )
        # Give AI1 a property and 2 shares of transit stock, then force debt
        give(g, 0, (1, 3))
        g.stock_holdings[0]["transit"] = 2
        g.stocks["transit"]["price"] = 120
        g.players[0].cash = 10
        # Put AI2 hotel on space 6 so AI1 lands and owes $550
        give(g, 1, (6, 8, 9), houses=5)
        set_dice(g, (2, 4))
        g.apply_action({"type": "roll"})
        self.assertEqual(g.phase, "awaiting_funds")
        act = choose_ai_action(g)
        self.assertIsNotNone(act)
        assert act is not None
        self.assertEqual(act["type"], "sell_stock")
        self.assertEqual(act["stock"], "transit")

    def test_ai_jail_strategy_stays_when_board_is_dangerous(self) -> None:
        g = self._make_ai_game(
            players=[
                {"name": "SmartAI", "is_ai": True, "ai_level": "smart"},
                {"name": "Boss", "is_ai": False},
            ],
            seed=11,
            stock_market=False,
            world_events="off",
        )
        g.players[0].in_jail = True
        g.players[0].position = 10
        g.phase = "awaiting_jail_choice"
        # Opponent owns Orange hotels ($950-$1000 danger)
        give(g, 1, (16, 18, 19), houses=5)
        act = choose_ai_action(g)
        self.assertIsNotNone(act)
        assert act is not None
        self.assertEqual(act["type"], "roll_jail")

    def test_ai_rejects_unfair_monopoly_handout_trade(self) -> None:
        g = self._make_ai_game(
            players=[
                {"name": "Human", "is_ai": False},
                {"name": "SmartAI", "is_ai": True, "ai_level": "smart"},
            ],
            seed=14,
            stock_market=False,
            world_events="off",
        )
        # Human owns 16, 18; SmartAI owns 19 (Orange). Human offers $100 for 19.
        give(g, 0, (16, 18))
        give(g, 1, (19,))
        g.apply_action({
            "type": "propose_trade",
            "to": 1,
            "offer_cash": 100,
            "request_cash": 0,
            "offer_props": [],
            "request_props": [19],
            "offer_jail_cards": 0,
            "request_jail_cards": 0,
        })
        self.assertEqual(g.phase, "awaiting_trade_response")
        act = choose_ai_action(g)
        self.assertIsNotNone(act)
        assert act is not None
        self.assertEqual(act["type"], "reject_trade")

    def test_full_4_ai_headless_game_reaches_game_over(self) -> None:
        g = self._make_ai_game(
            players=[
                {"name": "Smart1", "is_ai": True, "ai_level": "smart"},
                {"name": "Smart2", "is_ai": True, "ai_level": "smart"},
                {"name": "Casual1", "is_ai": True, "ai_level": "casual"},
                {"name": "Casual2", "is_ai": True, "ai_level": "casual"},
            ],
            seed=42,
            round_limit=15,
            stock_market=True,
            world_events="chaotic",
        )
        cooldown: dict[tuple[int, int], int] = {}
        steps = 0
        while g.phase != "game_over" and steps < 2500:
            act = choose_ai_action(g, trade_cooldown=cooldown)
            self.assertIsNotNone(act, f"AI returned None in phase {g.phase}")
            assert act is not None
            g.apply_action(act)
            steps += 1
        self.assertEqual(g.phase, "game_over")
        self.assertGreater(steps, 20)

    def test_server_step_ai_and_seat_protection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            app = App(Path(td) / "save.json")
            app.new_game({
                "players": [
                    {"name": "SmartBot", "color": "#2563eb", "is_ai": True, "ai_level": "smart"},
                    {"name": "Human", "color": "#ef4444", "is_ai": False},
                ],
                "mode": "full",
                "startingCash": 1500,
                "roundLimit": 10,
                "houseRules": {"auctions": True, "stock_market": True},
            })
            # Humans cannot claim an AI seat
            with self.assertRaises(GameError) as ctx:
                app.claim_seat(0, label="Phone")
            self.assertEqual(ctx.exception.code, "seat_taken")

            # Humans cannot manually fire actions during an AI turn
            with self.assertRaises(GameError) as ctx2:
                app.action({"type": "roll"})
            self.assertEqual(ctx2.exception.code, "not_your_turn")

            # Server step_ai advances AI cleanly
            stepped = app.step_ai(min_interval=0.0)
            self.assertTrue(stepped)

    def test_v22_early_stock_cash_protection_and_pending_event_restraint(self) -> None:
        g = self._make_ai_game(
            players=[
                {"name": "SmartAI", "is_ai": True, "ai_level": "smart"},
                {"name": "Human", "is_ai": False},
            ],
            seed=21,
            stock_market=True,
            world_events="standard",
        )
        # Early game (28 unowned properties): techfin at $88 with no bullish event should NOT be bought
        g.stocks["techfin"]["price"] = 88
        act = choose_ai_action(g)
        self.assertIsNotNone(act)
        assert act is not None
        self.assertEqual(act["type"], "roll")

        # Pending rent_cap should pause building houses before next round
        give(g, 0, (37, 39))
        g.players[0].cash = 1000
        g.pending_world_event = {"id": "rent_cap", "round": 2}
        act2 = choose_ai_action(g)
        self.assertIsNotNone(act2)
        assert act2 is not None
        self.assertEqual(act2["type"], "roll")

    def test_v22_rejects_handing_leader_fourth_railroad(self) -> None:
        g = self._make_ai_game(
            players=[
                {"name": "Leader", "is_ai": False},
                {"name": "SmartAI", "is_ai": True, "ai_level": "smart"},
            ],
            seed=22,
            stock_market=False,
            world_events="off",
        )
        # Leader already has 3 railroads + high cash; SmartAI holds 4th railroad (space 5)
        give(g, 0, (15, 25, 35))
        g.players[0].cash = 2500
        give(g, 1, (5,))
        g.apply_action({
            "type": "propose_trade",
            "to": 1,
            "offer_cash": 260,
            "request_cash": 0,
            "offer_props": [],
            "request_props": [5],
            "offer_jail_cards": 0,
            "request_jail_cards": 0,
        })
        act = choose_ai_action(g)
        self.assertIsNotNone(act)
        assert act is not None
        self.assertEqual(act["type"], "reject_trade")

    def test_v24_railroad_express_transfer_escapes_danger_zone(self) -> None:
        g = self._make_ai_game(
            players=[
                {"name": "SmartAI", "is_ai": True, "ai_level": "smart"},
                {"name": "Boss", "is_ai": False},
            ],
            seed=24,
            stock_market=False,
            world_events="off",
        )
        give(g, 0, (5, 25))
        give(g, 1, (6, 8, 9), houses=5)  # Lethal hotels right ahead of space 5
        g.players[0].cash = 500
        g.players[0].position = 2
        set_dice(g, (1, 2))  # lands on own railroad space 5 -> awaiting_turn_end
        g.apply_action({"type": "roll"})
        self.assertEqual(g.phase, "awaiting_turn_end")
        act = choose_ai_action(g)
        self.assertIsNotNone(act)
        assert act is not None
        self.assertEqual(act["type"], "railroad_transfer")
        self.assertEqual(act["to"], 25)

    def test_v24_rejects_excessive_rent_free_pass_demand(self) -> None:
        g = self._make_ai_game(
            players=[
                {"name": "Human", "is_ai": False},
                {"name": "SmartAI", "is_ai": True, "ai_level": "smart"},
            ],
            seed=25,
            stock_market=False,
            world_events="off",
        )
        # SmartAI owns developed Orange monopoly + stray brown space 1
        give(g, 1, (16, 18, 19), houses=3)
        give(g, 1, (1,))
        # Human offers $120 for $60 brown space 1, but sneaks in 6 rent-free passes
        g.apply_action({
            "type": "propose_trade",
            "to": 1,
            "offer_cash": 120,
            "request_cash": 0,
            "offer_props": [],
            "request_props": [1],
            "offer_jail_cards": 0,
            "request_jail_cards": 0,
            "offer_rent_free": 0,
            "request_rent_free": 6,
        })
        act = choose_ai_action(g)
        self.assertIsNotNone(act)
        assert act is not None
        self.assertEqual(act["type"], "reject_trade")

    def test_v24_earthquake_side_avoidance_builds_only_safe_side(self) -> None:
        g = self._make_ai_game(
            players=[
                {"name": "SmartAI", "is_ai": True, "ai_level": "smart"},
                {"name": "Human", "is_ai": False},
            ],
            seed=26,
            stock_market=False,
            world_events="standard",
        )
        # SmartAI owns south-side brown (1, 3) and west-side orange (16, 18, 19)
        give(g, 0, (1, 3, 16, 18, 19))
        g.players[0].cash = 1000
        g.pending_world_event = {"id": "earthquake", "round": 2, "params": {"side": "west"}}
        act = choose_ai_action(g)
        self.assertIsNotNone(act)
        assert act is not None
        self.assertEqual(act["type"], "build")
        # Must build on safe south side (1 or 3), NOT endangered west side (16, 18, 19)
        self.assertIn(act["space"], (1, 3))

    def test_v24_holds_techfin_through_pending_ai_compute_boom(self) -> None:
        g = self._make_ai_game(
            players=[
                {"name": "SmartAI", "is_ai": True, "ai_level": "smart"},
                {"name": "Human", "is_ai": False},
            ],
            seed=27,
            stock_market=True,
            world_events="standard",
        )
        g.round_number = 6
        g.stock_holdings[0]["techfin"] = 2
        g.stock_buy_rounds[0]["techfin"] = [1, 1]
        g.stocks["techfin"]["price"] = 140
        g.pending_world_event = {"id": "ai_compute_boom", "round": 7, "params": {}}
        act = choose_ai_action(g)
        self.assertIsNotNone(act)
        assert act is not None
        # Should NOT sell techfin before ai_compute_boom (+$20/share cash + surge)
        self.assertNotEqual(act["type"], "sell_stock")


    def test_v241_rejects_rent_free_pass_cash_drain_exploit(self) -> None:
        g = self._make_ai_game(
            players=[
                {"name": "Human", "is_ai": False},
                {"name": "SmartAI", "is_ai": True, "ai_level": "smart"},
            ],
            seed=28,
            stock_market=False,
            world_events="off",
        )
        g.apply_action({
            "type": "propose_trade",
            "to": 1,
            "offer_cash": 0,
            "request_cash": 80,
            "offer_props": [],
            "request_props": [],
            "offer_jail_cards": 0,
            "request_jail_cards": 0,
            "offer_rent_free": 10,
            "request_rent_free": 0,
        })
        act = choose_ai_action(g)
        self.assertIsNotNone(act)
        assert act is not None
        self.assertEqual(act["type"], "reject_trade")

    def test_v241_sells_stock_to_buy_monopoly_completing_property(self) -> None:
        g = self._make_ai_game(
            players=[
                {"name": "SmartAI", "is_ai": True, "ai_level": "smart"},
                {"name": "Human", "is_ai": False},
            ],
            seed=29,
            stock_market=True,
            world_events="off",
        )
        give(g, 0, (16, 18))
        g.players[0].cash = 120
        g.players[0].position = 19
        g.stock_holdings[0]["transit"] = 2
        g.stock_buy_rounds[0]["transit"] = [1, 1]
        g.round_number = 5
        g.buy_space = 19
        g.phase = "awaiting_buy"
        act = choose_ai_action(g)
        self.assertIsNotNone(act)
        assert act is not None
        self.assertEqual(act["type"], "sell_stock")
        self.assertEqual(act["stock"], "transit")


if __name__ == "__main__":
    unittest.main()
