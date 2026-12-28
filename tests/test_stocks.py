"""Tests for the optional City Stock Market house rule."""
from __future__ import annotations

import random
import unittest

from support import Game, GameError, make_game

from monopoly.stocks import STOCK_IDS, STOCK_INITIAL_PRICE, STOCK_MAX_PRICE, STOCK_MIN_PRICE


class TestStockMarket(unittest.TestCase):
    def _make_stock_game(self, seed: int = 1, nplayers: int = 2, mode: str = "standard", house_rules: dict | None = None) -> Game:
        hr = dict(house_rules or {})
        hr["stock_market"] = True
        players = [{"name": f"P{i + 1}"} for i in range(nplayers)]
        return Game(players=players, mode=mode, rng=random.Random(seed), house_rules=hr)

    def _finish_round(self, game: Game) -> None:
        start_round = game.round_number
        guard = 0
        while game.round_number == start_round and game.phase != "game_over" and guard < 20:
            guard += 1
            if game.phase == "awaiting_roll":
                game.phase = "awaiting_turn_end"
            if game.phase == "awaiting_turn_end":
                game.apply_action({"type": "end_turn"})
            else:
                break

    def test_disabled_by_default(self):
        g = make_game(seed=1)
        self.assertFalse(g.house_rules["stock_market"])
        acts = g.available_actions()
        self.assertFalse(acts["stock_market"])
        self.assertFalse(acts["can_buy_stock"])
        with self.assertRaises(GameError) as ctx:
            g.apply_action({"type": "buy_stock", "stock": "transit", "shares": 1})
        self.assertEqual(ctx.exception.code, "stock_market_disabled")

    def test_buy_sell_limits_and_net_worth(self):
        g = self._make_stock_game(seed=2)
        for sid in STOCK_IDS:
            self.assertEqual(g.stocks[sid]["price"], STOCK_INITIAL_PRICE)

        # Buy 2 shares of transit at $100 each
        g.apply_action({"type": "buy_stock", "stock": "transit", "shares": 2})
        self.assertEqual(g.players[0].cash, 1300)
        self.assertEqual(g.stock_holdings[0]["transit"], 2)
        # Net worth stays 1500 (1300 cash + 200 stock)
        self.assertEqual(g._net_worth(0), 1500)

        # Second trade in same turn (different stock) is now allowed in V2.3
        g.apply_action({"type": "buy_stock", "stock": "energy", "shares": 1})
        self.assertEqual(g.stock_holdings[0]["energy"], 1)
        self.assertEqual(g.players[0].cash, 1200)

        # Same-turn sell of a newly bought stock is blocked (anti-flip guard)
        with self.assertRaises(GameError) as ctx:
            g.apply_action({"type": "sell_stock", "stock": "transit", "shares": 1})
        self.assertEqual(ctx.exception.code, "stock_same_turn_sell")

        # Next player sees +$5 slippage on transit in same round
        g.phase = "awaiting_turn_end"
        g.apply_action({"type": "end_turn"})
        acts = g.available_actions()
        self.assertEqual(acts["stock_buy_prices"]["transit"], 105)
        self.assertEqual(acts["stock_buy_prices"]["energy"], 105)
        g.apply_action({"type": "buy_stock", "stock": "transit", "shares": 1})
        self.assertEqual(g.players[1].cash, 1395)

        # Max shares limit (5)
        g.phase = "awaiting_turn_end"
        g.apply_action({"type": "end_turn"})  # advances to round 2, slippage resets
        self.assertEqual(g.round_number, 2)
        self.assertEqual(g.stocks["transit"]["round_buyers"], 0)
        with self.assertRaises(GameError) as ctx:
            g.apply_action({"type": "buy_stock", "stock": "transit", "shares": 4})
        self.assertEqual(ctx.exception.code, "stock_max_shares")

        # Sell 1 share of transit in round 2 (within 2 rounds -> 12% short-term sell tax)
        p2_price = g.stocks["transit"]["price"]
        expected_net = max(1, (p2_price * 88 + 50) // 100)
        cash_before = g.players[0].cash
        g.apply_action({"type": "sell_stock", "stock": "transit", "shares": 1})
        self.assertEqual(g.players[0].cash, cash_before + expected_net)
        self.assertEqual(g.stock_holdings[0]["transit"], 1)

    def test_round_update_clamps_and_building_boost(self):
        g = self._make_stock_game(seed=7)
        g._round_buildings_delta = 20
        g._round_oil_strike = True
        self._finish_round(g)
        self.assertEqual(g.round_number, 2)
        # Energy jumped strongly due to oil_strike (+20% on top of base)
        self.assertGreaterEqual(g.stocks["energy"]["price"], 115)
        # Realestate boosted by building activity
        self.assertGreater(g.stocks["realestate"]["price"], 110)
        for sid in STOCK_IDS:
            self.assertGreaterEqual(g.stocks[sid]["price"], STOCK_MIN_PRICE)
            self.assertLessEqual(g.stocks[sid]["price"], STOCK_MAX_PRICE)
            self.assertEqual(len(g.stocks[sid]["history"]), 2)
        self.assertTrue(any(ev["type"] == "stock_market_updated" for ev in g.events))

    def test_emergency_sell_in_awaiting_funds(self):
        g = self._make_stock_game(seed=11)
        g.stock_holdings[0]["energy"] = 3
        g.players[0].cash = 100
        g.stock_trades_this_turn = 1  # already traded this turn; emergency sell must still work
        g.continuations = [{
            "op": "charge", "debtor": 0, "creditor": 1, "amount": 280, "kind": "rent",
        }]
        g.phase = "awaiting_funds"
        acts = g.available_actions()
        self.assertTrue(acts["can_sell_stock"])
        self.assertEqual(acts["stock_sell_prices"]["energy"], 95)

        # Sell 1 share -> cash becomes 195, still awaiting_funds
        g.apply_action({"type": "sell_stock", "stock": "energy", "shares": 1})
        self.assertEqual(g.players[0].cash, 195)
        self.assertEqual(g.phase, "awaiting_funds")

        # Sell 1 more share -> cash becomes 290 >= 280, auto-pays debt
        g.apply_action({"type": "sell_stock", "stock": "energy", "shares": 1})
        self.assertEqual(g.players[0].cash, 10)
        self.assertEqual(g.stock_holdings[0]["energy"], 1)
        self.assertNotEqual(g.phase, "awaiting_funds")

    def test_bankruptcy_liquidates_stocks(self):
        g = self._make_stock_game(seed=13, house_rules={"bankruptcy_unowned": True})
        g.stock_holdings[0]["techfin"] = 2
        g.stocks["techfin"]["price"] = 120
        g.players[0].cash = 10
        cred_before = g.players[1].cash
        g.continuations = [{
            "op": "charge", "debtor": 0, "creditor": 1, "amount": 500, "kind": "rent",
        }]
        g.phase = "awaiting_funds"
        g.apply_action({"type": "declare_bankruptcy"})
        self.assertFalse(g.players[0].alive)
        self.assertEqual(g.stock_holdings[0]["techfin"], 0)
        # Creditor receives debtor cash (10) + liquidated stock value (240)
        self.assertEqual(g.players[1].cash, cred_before + 250)
        self.assertTrue(any(ev["type"] == "stock_liquidated" for ev in g.events))

    def test_snapshot_roundtrip(self):
        g = self._make_stock_game(seed=19)
        g.apply_action({"type": "buy_stock", "stock": "techfin", "shares": 3})
        snap = g.to_snapshot()
        restored = Game.from_snapshot(snap, g.events)
        self.assertTrue(restored.house_rules["stock_market"])
        self.assertEqual(restored.stock_holdings[0]["techfin"], 3)
        self.assertEqual(restored.stock_cost_basis[0]["techfin"], 300)
        self.assertEqual(restored.stocks["techfin"]["round_buyers"], 1)
        self.assertEqual(restored.stock_trades_this_turn, 1)

    def test_cost_basis_mean_reversion_and_driver(self):
        g = self._make_stock_game(seed=23)
        g.apply_action({"type": "buy_stock", "stock": "transit", "shares": 2})
        self.assertEqual(g.stock_cost_basis[0]["transit"], 200)
        # Round 2 at a higher price, buy 1 more (reaching 3-share per-stock cap)
        g.stocks["transit"]["price"] = 120
        g.stocks["transit"]["round_buyers"] = 0
        g.stock_trades_this_turn = 0
        g.apply_action({"type": "buy_stock", "stock": "transit", "shares": 1})
        self.assertEqual(g.stock_cost_basis[0]["transit"], 320)  # 200 + 120
        # Advance to next turn so same-turn flip lock clears
        g.stock_bought_this_turn = []
        # Sell 1 of 3 shares -> proportional cost basis becomes round(320 * 2 / 3) = 213
        g.apply_action({"type": "sell_stock", "stock": "transit", "shares": 1})
        self.assertEqual(g.stock_holdings[0]["transit"], 2)
        self.assertEqual(g.stock_cost_basis[0]["transit"], 213)
        # Sell remaining 2 -> cost basis resets to 0
        g.apply_action({"type": "sell_stock", "stock": "transit", "shares": 2})
        self.assertEqual(g.stock_cost_basis[0]["transit"], 0)

    def test_total_shares_cap_enforced(self):
        g = self._make_stock_game(seed=29)
        g.players[0].cash = 5000
        g.apply_action({"type": "buy_stock", "stock": "transit", "shares": 3})
        g.apply_action({"type": "buy_stock", "stock": "energy", "shares": 3})
        g.apply_action({"type": "buy_stock", "stock": "gold", "shares": 2})
        with self.assertRaises(GameError) as ctx:
            g.apply_action({"type": "buy_stock", "stock": "techfin", "shares": 1})
        self.assertEqual(ctx.exception.code, "stock_max_total_shares")

    def test_gold_counter_cyclical_and_crowded_trade_dampening(self):
        g = self._make_stock_game(seed=31, nplayers=4)
        self.assertIn("gold", g.stocks)
        # Simulate financial_crisis: gold surges counter-cyclically while techfin drops
        g._last_triggered_event_id = "financial_crisis"
        g._update_stock_prices()
        self.assertGreaterEqual(g.stocks["gold"]["price"], 114)
        self.assertLessEqual(g.stocks["techfin"]["price"], 90)

        # Simulate crowded bullish trade (>= 2 buyers on transit during spring_festival_rush)
        g.stocks["transit"]["price"] = 100
        g.stocks["transit"]["round_buyers"] = 2
        g._last_triggered_event_id = "spring_festival_rush"
        g._update_stock_prices()
        self.assertIn("transit", g.last_stock_driver.get("crowded_stocks", []))
        # Dampened gain stays modest compared to full +18~+26% uncrowded jump
        self.assertLessEqual(g.stocks["transit"]["price"], 114)

    def test_v23_forecast_premium_and_long_term_dividend(self):
        g = self._make_stock_game(seed=53)
        # Pending bullish event for gold adds +12% forecast buy premium
        g.pending_world_event = {"id": "financial_crisis", "trigger_round": 2}
        self.assertEqual(g._stock_buy_price("gold"), 112)
        self.assertEqual(g._stock_buy_price("transit"), 100)
        g.pending_world_event = None

        # Buy 2 shares of energy in round 1; at round 10 (held >= 5 rounds), dividend is x1.5 ($9/sh)
        g.apply_action({"type": "buy_stock", "stock": "energy", "shares": 2})
        g.round_number = 10  # held 9 rounds >= 5
        cash_before = g.players[0].cash
        g._pay_quarterly_stock_dividends()
        self.assertEqual(g.players[0].cash, cash_before + 18)  # 2 * 9

        # Selling after >= 3 rounds has 0% short-term tax
        g.stock_bought_this_turn = []
        price = g.stocks["energy"]["price"]
        cash_before = g.players[0].cash
        g.apply_action({"type": "sell_stock", "stock": "energy", "shares": 2})
        self.assertEqual(g.players[0].cash, cash_before + 2 * price)

    def test_quarterly_dividends_normal_suspended_and_doubled(self):
        g = self._make_stock_game(seed=41)
        g.stock_holdings[0]["energy"] = 2   # $6/sh -> $12
        g.stock_holdings[0]["gold"] = 3     # $5/sh -> $15 (total $27)
        g.players[0].cash = 1000
        g.round_number = 5
        g._pay_quarterly_stock_dividends()
        self.assertEqual(g.players[0].cash, 1027)
        self.assertTrue(any(ev["type"] == "stock_dividend_paid" and ev["params"]["amount"] == 27 for ev in g.events))

        # Financial crisis suspends dividends at round 10
        g.round_number = 10
        g._pay_quarterly_stock_dividends(driver_event_id="financial_crisis")
        self.assertEqual(g.players[0].cash, 1027)
        self.assertTrue(any(ev["type"] == "stock_dividend_suspended" and ev["params"]["round"] == 10 for ev in g.events))

        # Wall Street Dividend doubles payout at round 15, plus 1.5x long-term holding bonus (+$84)
        g.round_number = 15
        g._pay_quarterly_stock_dividends(driver_event_id="wall_street_dividend")
        self.assertEqual(g.players[0].cash, 1111)

        # Mean reversion keeps high prices from staying pinned at $180
        g.stocks["techfin"]["price"] = 175
        g._round_buildings_delta = 10
        self._finish_round(g)
        self.assertIsNotNone(g.last_stock_driver)
        self.assertEqual(g.last_stock_driver["buildings_delta"], 10)
        # Over 15 rounds from $175, bubble pullback pulls price below $175
        prices = []
        for _ in range(15):
            self._finish_round(g)
            prices.append(g.stocks["techfin"]["price"])
        self.assertLess(min(prices), 175)


    def test_v241_single_player_multi_buy_deduplicates_round_buyers(self):
        g = self._make_stock_game(seed=31)
        g.apply_action({"type": "buy_stock", "stock": "transit", "shares": 1})
        self.assertEqual(g.stocks["transit"]["round_buyers"], 1)
        g.apply_action({"type": "buy_stock", "stock": "transit", "shares": 1})
        self.assertEqual(g.stocks["transit"]["round_buyers"], 1)
        self.assertEqual(g.stocks["transit"]["round_buyer_ids"], [0])

    def test_v241_emergency_sell_honors_short_term_tax_and_can_ever_cover_stocks(self):
        g = self._make_stock_game(seed=32)
        g.apply_action({"type": "buy_stock", "stock": "energy", "shares": 2})
        g.players[0].cash = 50
        self.assertTrue(g._can_ever_cover(g.players[0], 200))
        g.continuations = [{"op": "charge", "debtor": 0, "creditor": 1, "amount": 200, "kind": "rent"}]
        g.phase = "awaiting_funds"
        acts = g.available_actions()
        self.assertEqual(acts["stock_sell_prices"]["energy"], 88)
        g.apply_action({"type": "sell_stock", "stock": "energy", "shares": 1})
        self.assertEqual(g.players[0].cash, 138)


if __name__ == "__main__":
    unittest.main()
