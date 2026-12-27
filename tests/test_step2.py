from __future__ import annotations

import random
import unittest

from monopoly import Game, GameError
from tests.support import make_game, roll


class TestStep2Features(unittest.TestCase):
    def test_trade_propose_and_accept(self) -> None:
        g = make_game(nplayers=2)
        g.props[1].owner = 0
        g.props[3].owner = 1
        g.players[0].jail_cards.append({"deck": "chance", "id": "c_jail_free"})

        g.apply_action({
            "type": "propose_trade",
            "to": 1,
            "offer_cash": 100,
            "request_cash": 50,
            "offer_props": [1],
            "request_props": [3],
            "offer_jail_cards": 1,
            "request_jail_cards": 0,
        })
        self.assertEqual(g.phase, "awaiting_trade_response")
        self.assertIsNotNone(g.pending_trade)

        # Snapshot round-trip mid-trade
        snap = g.to_snapshot()
        g2 = Game.from_snapshot(snap, g.events)
        self.assertEqual(g2.phase, "awaiting_trade_response")
        self.assertEqual(g2.pending_trade["offer_cash"], 100)

        g2.apply_action({"type": "accept_trade"})
        self.assertEqual(g2.phase, "awaiting_roll")
        self.assertIsNone(g2.pending_trade)
        self.assertEqual(g2.props[1].owner, 1)
        self.assertEqual(g2.props[3].owner, 0)
        self.assertEqual(g2.players[0].cash, 1450)
        self.assertEqual(g2.players[1].cash, 1550)
        self.assertEqual(len(g2.players[0].jail_cards), 0)
        self.assertEqual(len(g2.players[1].jail_cards), 1)

    def test_trade_reject_and_cancel_and_validations(self) -> None:
        g = make_game(nplayers=2)
        g.props[1].owner = 0
        g.props[3].owner = 0
        g.props[1].houses = 1  # brown group has buildings

        with self.assertRaises(GameError) as ctx:
            g.apply_action({"type": "propose_trade", "to": 1, "offer_props": [3], "request_cash": 50})
        self.assertEqual(ctx.exception.code, "trade_has_buildings")

        with self.assertRaises(GameError) as ctx2:
            g.apply_action({"type": "propose_trade", "to": 1})
        self.assertEqual(ctx2.exception.code, "invalid_trade")

        g.props[1].houses = 0
        g.apply_action({"type": "propose_trade", "to": 1, "offer_props": [1], "request_cash": 100})
        g.apply_action({"type": "reject_trade"})
        self.assertEqual(g.phase, "awaiting_roll")
        self.assertEqual(g.props[1].owner, 0)

        g.apply_action({"type": "propose_trade", "to": 1, "offer_props": [1], "request_cash": 100})
        g.apply_action({"type": "cancel_trade"})
        self.assertEqual(g.phase, "awaiting_roll")
        self.assertIsNone(g.pending_trade)

    def test_auction_bidding_and_settlement(self) -> None:
        g = Game(
            players=[{"name": "A"}, {"name": "B"}, {"name": "C"}],
            mode="standard",
            rng=random.Random(1),
            house_rules={"auctions": True},
        )
        roll(g, 1, 2)  # space 3 (Baltic)
        self.assertEqual(g.phase, "awaiting_buy")
        self.assertEqual(g.buy_space, 3)

        g.apply_action({"type": "skip_buy"})
        self.assertEqual(g.phase, "awaiting_auction")
        self.assertEqual(g.auction["space"], 3)
        self.assertEqual(g.auction["current_bidder"], 1)

        # Snapshot round-trip mid-auction
        g = Game.from_snapshot(g.to_snapshot(), g.events)
        self.assertEqual(g.phase, "awaiting_auction")

        g.apply_action({"type": "bid", "amount": 20})
        self.assertEqual(g.auction["highest_bidder"], 1)
        self.assertEqual(g.auction["current_bidder"], 2)

        with self.assertRaises(GameError) as ctx:
            g.apply_action({"type": "bid", "amount": 20})
        self.assertEqual(ctx.exception.code, "bid_too_low")

        g.apply_action({"type": "pass_auction"})  # player 2 passes
        self.assertEqual(g.auction["current_bidder"], 0)
        g.apply_action({"type": "pass_auction"})  # player 0 passes -> player 1 wins!

        self.assertEqual(g.phase, "awaiting_turn_end")
        self.assertIsNone(g.auction)
        self.assertEqual(g.props[3].owner, 1)
        self.assertEqual(g.players[1].cash, 1480)

    def test_auction_all_pass_unsold_preserves_doubles(self) -> None:
        g = Game(
            players=[{"name": "A"}, {"name": "B"}],
            mode="standard",
            rng=random.Random(1),
            house_rules={"auctions": True},
        )
        roll(g, 3, 3)  # doubles -> space 6 (Oriental)
        self.assertEqual(g.phase, "awaiting_buy")
        g.apply_action({"type": "skip_buy"})
        self.assertEqual(g.phase, "awaiting_auction")
        g.apply_action({"type": "pass_auction"})  # B passes
        self.assertEqual(g.phase, "awaiting_auction")
        g.apply_action({"type": "pass_auction"})  # A passes -> unsold, doubles gives extra roll!
        self.assertEqual(g.phase, "awaiting_roll")
        self.assertIsNone(g.props[6].owner)

    def test_free_parking_jackpot_and_double_go_and_quick_start(self) -> None:
        g = Game(
            players=[{"name": "A"}, {"name": "B"}],
            mode="standard",
            rng=random.Random(42),
            house_rules={
                "free_parking_jackpot": True,
                "double_go": True,
                "quick_start": True,
            },
        )
        owned_0 = [i for i, st in g.props.items() if st.owner == 0]
        owned_1 = [i for i, st in g.props.items() if st.owner == 1]
        self.assertEqual(len(owned_0), 2)
        self.assertEqual(len(owned_1), 2)

        # Ensure P0 is above starting_cash net worth so Income Tax charges $200
        g.players[0].cash += 2000 - (g._net_worth(0) - g.starting_cash)
        roll(g, 1, 3)  # land on Income Tax (space 4, $200)
        self.assertEqual(g.free_parking_pool, 200)
        g.apply_action({"type": "end_turn"})

        # Player 1 (trailing) lands on Free Parking (20) and takes the full $200 pool
        g.players[1].position = 16
        cash_before = g.players[1].cash
        roll(g, 2, 2)
        self.assertEqual(g.free_parking_pool, 0)
        self.assertEqual(g.players[1].cash, cash_before + 200)

        # Exact GO landing: player 1 at 36 rolls 1+3=4 -> lands exactly on 0 -> +$300
        g.players[1].position = 36
        cash_before = g.players[1].cash
        roll(g, 1, 3)
        self.assertEqual(g.players[1].position, 0)
        self.assertEqual(g.players[1].cash, cash_before + 300)


if __name__ == "__main__":
    unittest.main()
