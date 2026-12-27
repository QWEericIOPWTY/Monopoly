"""Bankruptcy and end-of-game tests."""
from __future__ import annotations

import unittest

from support import GameError, clear_decks, give, make_game, set_dice

BANKRUPT_DICE = (1, 2)  # non-double roll: from 36 onto 39


def _land_on(g, space, d1, d2):
    g.players[g.current].position = (space - d1 - d2) % 40
    set_dice(g, (d1, d2))
    g.apply_action({"type": "roll"})


class TestBankruptcy(unittest.TestCase):
    def test_rent_bankruptcy_to_creditor_transfers_assets(self):
        g = make_game()
        give(g, 1, (39,))
        give(g, 0, (1,))  # Baltic Avenue
        g.players[0].cash = 10
        g.players[0].jail_cards.append({"deck": "chance", "id": "ch_jail_free"})
        _land_on(g, 39, *BANKRUPT_DICE)  # pays 50 rent, only 10 cash
        self.assertEqual(g.phase, "awaiting_funds")
        self.assertEqual(g.available_actions()["pending"]["amount"], 50)
        g.apply_action({"type": "declare_bankruptcy"})
        self.assertFalse(g.players[0].alive)
        self.assertEqual(g.players[0].cash, 0)
        self.assertEqual(g.props[1].owner, 1)
        self.assertEqual(g.players[1].jail_cards[0]["id"], "ch_jail_free")
        self.assertEqual(len(g.players[0].jail_cards), 0)
        self.assertEqual(g.winner, 1)
        self.assertEqual(g.phase, "game_over")
        self.assertEqual(g.players[1].cash, 1510)

    def test_bankruptcy_to_bank_returns_property_unmortgaged(self):
        g = make_game(nplayers=3)
        give(g, 0, (1, 39), mortgaged=True)
        g.players[0].cash = 10
        g.players[0].position = 4
        g.decks["chance"].insert(0, "ch_speeding")  # $40 fine to bank > $10 cash
        set_dice(g, (1, 2))  # 4 + 3 = 7 chance
        g.apply_action({"type": "roll"})
        self.assertEqual(g.phase, "awaiting_funds")
        g.apply_action({"type": "declare_bankruptcy"})
        self.assertFalse(g.players[0].alive)
        self.assertIsNone(g.props[1].owner)
        self.assertIsNone(g.props[39].owner)
        self.assertFalse(g.props[1].mortgaged)
        self.assertFalse(g.props[39].mortgaged)
        self.assertEqual(g.players[1].cash, 1500)
        self.assertEqual(g.players[2].cash, 1500)
        self.assertTrue(any(e["type"] == "bankrupt" and e["params"]["to_bank"] for e in g.events))

    def test_buildings_liquidated_at_half_price_before_transfer(self):
        g = make_game()
        give(g, 1, (39,))
        give(g, 0, (1, 3), houses=2)  # 4 houses * $25 = $100 liquidation
        g.players[0].cash = 10
        _land_on(g, 39, *BANKRUPT_DICE)
        g.apply_action({"type": "declare_bankruptcy"})
        # buildings liquidated: 10 + 100 cash handed to creditor
        self.assertEqual(g.players[1].cash, 1500 + 110)
        self.assertEqual(g.props[1].owner, 1)
        self.assertEqual(g.props[1].houses, 0)
        self.assertTrue(any(e["type"] == "asset_liquidated" for e in g.events))

    def test_raise_funds_by_mortgaging_then_pay(self):
        g = make_game()
        give(g, 1, (39,))
        give(g, 0, (1, 5))
        g.players[0].cash = 10
        _land_on(g, 39, *BANKRUPT_DICE)
        self.assertEqual(g.phase, "awaiting_funds")
        g.apply_action({"type": "mortgage", "space": 1})  # +30 -> 40
        self.assertEqual(g.phase, "awaiting_funds")
        g.apply_action({"type": "mortgage", "space": 5})  # +100 -> 140
        self.assertEqual(g.phase, "awaiting_turn_end")
        self.assertEqual(g.players[0].cash, 90)
        self.assertEqual(g.players[1].cash, 1550)
        self.assertTrue(g.players[0].alive)

    def test_raise_funds_by_selling_building(self):
        g = make_game()
        give(g, 1, (39,))
        give(g, 0, (1, 3), houses=2)
        g.players[0].cash = 10
        _land_on(g, 39, *BANKRUPT_DICE)
        self.assertEqual(g.phase, "awaiting_funds")
        g.apply_action({"type": "sell_building", "space": 1})  # +25 -> 35
        self.assertEqual(g.phase, "awaiting_funds")
        g.apply_action({"type": "sell_building", "space": 3})  # +25 -> 60
        self.assertEqual(g.phase, "awaiting_turn_end")
        self.assertEqual(g.players[0].cash, 10)

    def test_raise_funds_actions_limited_to_debtor(self):
        g = make_game()
        give(g, 1, (39,))
        give(g, 0, (1,))
        g.players[0].cash = 10
        _land_on(g, 39, *BANKRUPT_DICE)
        self.assertEqual(g.available_actions()["actor"], 0)
        with self.assertRaises(GameError) as ctx:
            g.apply_action({"type": "mortgage", "space": 39})
        self.assertEqual(ctx.exception.code, "not_owner")

    def test_declare_bankruptcy_not_allowed_otherwise(self):
        g = make_game()
        with self.assertRaises(GameError) as ctx:
            g.apply_action({"type": "declare_bankruptcy"})
        self.assertEqual(ctx.exception.code, "not_allowed")

    def test_three_player_game_continues_after_bankruptcy(self):
        g = make_game(nplayers=3)
        give(g, 2, (39,))
        g.current = 1
        g.phase = "awaiting_roll"
        g.players[1].cash = 10
        g.players[1].position = 36
        set_dice(g, BANKRUPT_DICE)
        g.apply_action({"type": "roll"})
        self.assertEqual(g.phase, "awaiting_funds")
        g.apply_action({"type": "declare_bankruptcy"})
        self.assertFalse(g.players[1].alive)
        self.assertEqual(g.current, 2)
        self.assertEqual(g.phase, "awaiting_roll")
        self.assertIsNone(g.winner)

    def test_round_limit_ends_game_and_ranks_by_net_worth(self):
        g = make_game(nplayers=2, round_limit=1)
        give(g, 1, (39,))  # +400 net worth
        clear_decks(g)
        for _ in range(2):
            set_dice(g, (1, 2))
            g.apply_action({"type": "roll"})
            if g.phase == "awaiting_buy":
                g.apply_action({"type": "skip_buy"})
            if g.phase == "awaiting_turn_end":
                g.apply_action({"type": "end_turn"})
        self.assertEqual(g.phase, "game_over")
        self.assertIsNone(g.winner)  # round-limit end is decided by ranking
        self.assertEqual(g.ranking[0]["player"], 1)
        self.assertEqual(g.ranking[0]["net_worth"], 1900)
        self.assertTrue(any(e["type"] == "game_over" and e["params"]["reason"] == "round_limit" for e in g.events))

    def test_round_limit_ranking_uses_net_worth(self):
        g = make_game(nplayers=2, round_limit=1)
        give(g, 0, (1,))  # 60 in property; landing on 3 charges nothing
        g.players[0].cash = 1450
        g.players[1].cash = 1500
        clear_decks(g)
        for _ in range(2):
            set_dice(g, (1, 2))
            g.apply_action({"type": "roll"})
            if g.phase == "awaiting_buy":
                g.apply_action({"type": "skip_buy"})
            if g.phase == "awaiting_turn_end":
                g.apply_action({"type": "end_turn"})
        # p0 net worth 1510 vs p1 1500 -> p0 ranks first on net worth (not cash)
        self.assertEqual(g.ranking[0]["player"], 0)
        self.assertEqual(g.ranking[0]["net_worth"], 1510)

    def test_multi_creditor_bankruptcy_distributes_cash_evenly(self):
        g = make_game(nplayers=3, mode="full")
        g.players[0].position = 5
        g.decks["chance"] = ["ch_chairman"]
        g.players[0].cash = 40  # owes 2 x 50 = 100
        set_dice(g, (1, 1))  # 5 + 2 = 7 chance (doubles)
        g.apply_action({"type": "roll"})
        self.assertEqual(g.phase, "awaiting_funds")
        g.apply_action({"type": "declare_bankruptcy"})
        self.assertFalse(g.players[0].alive)
        # 40 split evenly among 2 creditors -> 20 each
        self.assertEqual(g.players[1].cash, 1520)
        self.assertEqual(g.players[2].cash, 1520)

    def test_full_mode_transfer_fee_on_mortgaged_property(self):
        g = make_game(nplayers=3, mode="full")
        give(g, 1, (39,))
        give(g, 0, (1,), mortgaged=True)  # mortgage value 30 -> fee 10% = 3
        g.players[0].cash = 10
        _land_on(g, 39, *BANKRUPT_DICE)
        g.apply_action({"type": "declare_bankruptcy"})
        self.assertEqual(g.props[1].owner, 1)
        self.assertTrue(g.props[1].mortgaged)
        self.assertEqual(g.players[1].cash, 1500 + 10 - 3)
        self.assertTrue(any(e["type"] == "transfer_fee_paid" for e in g.events))
        self.assertEqual(g.phase, "awaiting_roll")
        self.assertEqual(g.current, 1)

    def test_full_mode_transfer_fee_unpayable_forfeits_property(self):
        g = make_game(nplayers=3, mode="full")
        give(g, 1, (3,))  # Baltic, mortgage value 30, rent $4
        give(g, 0, (37, 39), mortgaged=True)  # transfer fees 18 (Park Place) + 20 (Boardwalk)
        g.players[0].cash = 1
        g.players[1].cash = 0
        g.players[0].position = 0
        set_dice(g, (1, 2))  # 0 + 3 = 3 (Baltic, rent $4)
        g.apply_action({"type": "roll"})
        self.assertEqual(g.phase, "awaiting_funds")
        self.assertEqual(g.available_actions()["actor"], 0)
        g.apply_action({"type": "declare_bankruptcy"})
        # creditor got $1 and both mortgaged dark blues; first fee (18) is
        # coverable by mortgaging Baltic (30), the second one is not.
        self.assertEqual(g.phase, "awaiting_funds")
        self.assertEqual(g.available_actions()["actor"], 1)
        self.assertEqual(g.available_actions()["pending"]["amount"], 18)
        self.assertEqual(g.available_actions()["pending"]["space"], 37)
        g.apply_action({"type": "mortgage", "space": 3})
        self.assertEqual(g.props[37].owner, 1)
        self.assertTrue(g.props[37].mortgaged)
        self.assertIsNone(g.props[39].owner)
        self.assertFalse(g.props[39].mortgaged)
        self.assertEqual(g.players[1].cash, 1 + 30 - 18)
        self.assertEqual(g.phase, "awaiting_roll")
        self.assertEqual(g.current, 1)
        self.assertTrue(any(e["type"] == "property_to_bank" and e["params"]["reason"] == "transfer_fee" for e in g.events))

    def test_full_mode_transfer_fee_can_forfeit_part_of_properties(self):
        g = make_game(nplayers=3, mode="full")
        give(g, 1, (39,))
        give(g, 0, (1, 5), mortgaged=True)  # fees 3 (Baltic) and 10 (Reading RR)
        g.players[0].cash = 2
        g.players[1].cash = 4  # pays 3 for Baltic, cannot pay 10 for Reading RR
        _land_on(g, 39, *BANKRUPT_DICE)
        g.apply_action({"type": "declare_bankruptcy"})
        self.assertEqual(g.phase, "awaiting_funds")
        self.assertEqual(g.available_actions()["primary"], ["forfeit_property"])
        self.assertEqual(g.available_actions()["actor"], 1)
        self.assertEqual(g.continuations[0]["space"], 5)
        g.apply_action({"type": "forfeit_property"})
        self.assertIsNone(g.props[5].owner)
        self.assertEqual(g.props[1].owner, 1)
        self.assertEqual(g.phase, "awaiting_roll")
        self.assertEqual(g.players[1].cash, 4 + 2 - 3)

    def test_round_limit_game_over_reports_ranking(self):
        g = make_game(nplayers=3, round_limit=1)
        give(g, 2, (39,))
        clear_decks(g)
        for _ in range(3):
            set_dice(g, (1, 2))
            g.apply_action({"type": "roll"})
            if g.phase == "awaiting_buy":
                g.apply_action({"type": "skip_buy"})
            if g.phase == "awaiting_turn_end":
                g.apply_action({"type": "end_turn"})
        self.assertEqual(g.phase, "game_over")
        self.assertEqual([r["player"] for r in g.ranking], [2, 0, 1])
        self.assertTrue(all(r["alive"] for r in g.ranking))
        self.assertIsNone(g.winner)


if __name__ == "__main__":
    unittest.main()
