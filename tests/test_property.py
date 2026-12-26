"""Property, rent, building and mortgage rules tests."""
from __future__ import annotations

import unittest

from support import BOARD, GROUPS, GameError, clear_decks, give, make_game, roll, set_dice


class TestRent(unittest.TestCase):
    def _land_rent(self, g, space):
        """Put player 0 on space, give dice so that they land there from position."""
        g.players[0].position = (space - 4) % 40
        g.players[0].in_jail = False
        return g

    def test_street_base_rent(self):
        g = make_game()
        give(g, 1, (1,))
        g.players[0].position = 35
        set_dice(g, (2, 2))  # 35 + 4 = 39 (Boardwalk)
        give(g, 1, (39,))
        g.apply_action({"type": "roll"})
        self.assertEqual(g.players[0].cash, 1500 - 50)

    def test_monopoly_doubles_base_rent(self):
        g = make_game()
        give(g, 1, (1, 3))
        g.players[0].position = 35
        set_dice(g, (2, 2))  # lands on 1? no, 39. Use 39 for a different check
        g.players[0].position = 1 - 4
        # Use 1: position 37, 37+4=41 -> 1, passes GO (+200)
        g.players[0].position = 37
        set_dice(g, (2, 2))
        g.apply_action({"type": "roll"})
        # Brown monopoly, base rent 2 doubled to 4
        self.assertEqual(g.players[0].cash, 1500 + 200 - 4)

    def test_mortgage_in_group_removes_double_rent(self):
        g = make_game()
        give(g, 1, (1,))
        g.props[3].owner = 1
        g.props[3].mortgaged = True
        g.players[0].position = 37
        set_dice(g, (2, 2))
        g.apply_action({"type": "roll"})
        self.assertEqual(g.players[0].cash, 1500 + 200 - 2)

    def test_railroad_rent_by_count(self):
        for count, expected in ((1, 25), (2, 50), (3, 100), (4, 200)):
            g = make_game()
            give(g, 1, GROUPS["railroad"][:count])
            g.players[0].position = 2
            set_dice(g, (1, 2))  # 2 + 3 = 5 Reading Railroad
            g.apply_action({"type": "roll"})
            self.assertEqual(g.players[0].cash, 1500 - expected, f"count={count}")

    def test_utility_rent_4x_single_10x_both(self):
        for spaces, expected in (((12,), 4 * 5), ((12, 28), 10 * 5)):
            g = make_game()
            give(g, 1, spaces)
            g.players[0].position = 8
            set_dice(g, (2, 3))  # 8 + 5 = 13? no 13 is street. Set pos 7 => 12
            g.players[0].position = 7
            set_dice(g, (2, 3))
            g.apply_action({"type": "roll"})
            self.assertEqual(g.players[0].cash, 1500 - expected)

    def test_mortgaged_property_no_rent(self):
        g = make_game()
        give(g, 1, (39,), mortgaged=True)
        g.players[0].position = 35
        set_dice(g, (2, 2))
        g.apply_action({"type": "roll"})
        self.assertEqual(g.players[0].cash, 1500)
        self.assertTrue(any(e["type"] == "rent_mortgaged" for e in g.events))

    def test_property_owned_by_current_player_no_rent(self):
        g = make_game()
        give(g, 0, (39,))
        g.players[0].position = 35
        set_dice(g, (2, 2))
        g.apply_action({"type": "roll"})
        self.assertEqual(g.players[0].cash, 1500)
        self.assertEqual(g.phase, "awaiting_roll")


class TestPurchase(unittest.TestCase):
    def test_buy_and_rent_payment(self):
        g = make_game()
        g.players[0].position = 0
        set_dice(g, (1, 2))  # to 3
        g.apply_action({"type": "roll"})
        g.apply_action({"type": "buy"})
        self.assertEqual(g.props[3].owner, 0)
        self.assertEqual(g.players[0].cash, 1440)
        g.apply_action({"type": "end_turn"})
        g.players[1].position = 39
        set_dice(g, (2, 2))  # 39 + 4 = 43 -> 3
        g.apply_action({"type": "roll"})
        # passes GO (+200) and pays the base rent of Baltic Avenue (4)
        self.assertEqual(g.players[1].cash, 1500 + 200 - 4)

    def test_card_buy_decision_resumes_correctly(self):
        g = make_game()
        g.players[0].position = 32
        clear_decks(g)
        set_dice(g, (2, 2))  # 32 + 4 = 36 Chance, empty deck -> awaiting_roll
        g.apply_action({"type": "roll"})
        self.assertEqual(g.phase, "awaiting_roll")

    def test_buy_decision_followed_by_doubles_extra_roll(self):
        g = make_game()
        g.players[0].position = 0
        set_dice(g, (1, 1))  # to 2 community
        clear_decks(g)
        # land on 2 is community, no buy; use doubles landing on property: from 1 with 1+1 -> 3
        g = make_game()
        g.players[0].position = 1
        set_dice(g, (1, 1))
        g.apply_action({"type": "roll"})
        self.assertEqual(g.phase, "awaiting_buy")
        g.apply_action({"type": "buy"})
        self.assertEqual(g.phase, "awaiting_roll")
        self.assertEqual(g.props[3].owner, 0)


class TestBuildAndMortgage(unittest.TestCase):
    def test_mode_gating(self):
        g = make_game(mode="simple")
        give(g, 0, (1, 3))
        self.assertEqual(g.available_actions()["can_build"], [])
        self.assertEqual(g.available_actions()["can_mortgage"], [])
        with self.assertRaises(GameError) as ctx:
            g.apply_action({"type": "build", "space": 1})
        self.assertEqual(ctx.exception.code, "not_allowed_in_mode")
        with self.assertRaises(GameError) as ctx:
            g.apply_action({"type": "mortgage", "space": 1})
        self.assertEqual(ctx.exception.code, "not_allowed_in_mode")

    def test_build_requires_full_group(self):
        g = make_game()
        give(g, 0, (1,))
        with self.assertRaises(GameError) as ctx:
            g.apply_action({"type": "build", "space": 1})
        self.assertEqual(ctx.exception.code, "group_incomplete")

    def test_even_build(self):
        g = make_game()
        give(g, 0, (1, 3))
        g.apply_action({"type": "build", "space": 1})
        self.assertEqual(g.props[1].houses, 1)
        with self.assertRaises(GameError) as ctx:
            g.apply_action({"type": "build", "space": 1})
        self.assertEqual(ctx.exception.code, "even_build")
        g.apply_action({"type": "build", "space": 3})
        self.assertEqual(g.props[3].houses, 1)
        # V2.3: cannot upgrade the same street twice in one turn
        with self.assertRaises(GameError) as ctx:
            g.apply_action({"type": "build", "space": 1})
        self.assertEqual(ctx.exception.code, "build_turn_limit")
        # Next turn allows upgrading again
        g.built_spaces_this_turn = []
        g.apply_action({"type": "build", "space": 1})
        self.assertEqual(g.props[1].houses, 2)

    def test_build_hotel_and_sell(self):
        g = make_game()
        give(g, 0, (1, 3))
        for _ in range(4):
            g.built_spaces_this_turn = []
            g.apply_action({"type": "build", "space": 1})
            g.apply_action({"type": "build", "space": 3})
        self.assertEqual(g.props[1].houses, 4)
        g.built_spaces_this_turn = []
        g.apply_action({"type": "build", "space": 1})
        self.assertEqual(g.props[1].houses, 5)
        cash_before = g.players[0].cash
        g.apply_action({"type": "sell_building", "space": 1})
        self.assertEqual(g.props[1].houses, 4)
        self.assertEqual(g.players[0].cash, cash_before + 25)

    def test_mortgage_and_unmortgage_interest(self):
        g = make_game(mode="standard")
        give(g, 0, (39,))
        g.apply_action({"type": "mortgage", "space": 39})
        self.assertTrue(g.props[39].mortgaged)
        self.assertEqual(g.players[0].cash, 1500 + 200)
        g.apply_action({"type": "unmortgage", "space": 39})
        self.assertEqual(g.players[0].cash, 1500)

        g = make_game(mode="full")
        give(g, 0, (39,))
        g.apply_action({"type": "mortgage", "space": 39})
        g.apply_action({"type": "unmortgage", "space": 39})
        self.assertEqual(g.players[0].cash, 1500 - 20)

    def test_mortgage_blocked_with_buildings(self):
        g = make_game()
        give(g, 0, (1, 3), houses=1)
        with self.assertRaises(GameError) as ctx:
            g.apply_action({"type": "mortgage", "space": 1})
        self.assertEqual(ctx.exception.code, "has_buildings")

    def test_bank_limits_in_full_mode(self):
        g = make_game(mode="full")
        give(g, 0, GROUPS["brown"] + GROUPS["lightblue"] + GROUPS["pink"] + GROUPS["orange"])
        g.bank_houses = 0
        with self.assertRaises(GameError) as ctx:
            g.apply_action({"type": "build", "space": 1})
        self.assertEqual(ctx.exception.code, "no_houses_left")
        g.bank_houses = 32
        g.bank_hotels = 0
        for space in GROUPS["brown"]:
            g.props[space].houses = 4
        with self.assertRaises(GameError) as ctx:
            g.apply_action({"type": "build", "space": 1})
        self.assertEqual(ctx.exception.code, "no_hotels_left")

    def test_bank_limits_not_enforced_in_standard(self):
        g = make_game(mode="standard")
        give(g, 0, (1, 3))
        g.bank_houses = 0
        g.apply_action({"type": "build", "space": 1})
        self.assertEqual(g.props[1].houses, 1)

    def test_cannot_build_with_mortgaged_group_member(self):
        g = make_game()
        give(g, 0, (1, 3))
        g.props[3].mortgaged = True
        with self.assertRaises(GameError) as ctx:
            g.apply_action({"type": "build", "space": 1})
        self.assertEqual(ctx.exception.code, "group_mortgaged")

    def test_insufficient_cash_build(self):
        g = make_game()
        give(g, 0, (1, 3))
        g.players[0].cash = 10
        with self.assertRaises(GameError) as ctx:
            g.apply_action({"type": "build", "space": 1})
        self.assertEqual(ctx.exception.code, "insufficient_cash")

    def test_sell_requires_even_sell(self):
        g = make_game()
        give(g, 0, (1, 3))
        g.props[1].houses = 2
        g.props[3].houses = 1
        with self.assertRaises(GameError) as ctx:
            g.apply_action({"type": "sell_building", "space": 3})
        self.assertEqual(ctx.exception.code, "even_sell")
        # selling the taller stack (2 -> 1) evens the group out
        g.apply_action({"type": "sell_building", "space": 1})
        self.assertEqual(g.props[1].houses, 1)

    def test_negative_space_rejected(self):
        g = make_game()
        give(g, 0, (1, 3))
        for bad in (-1, None, "1", 2, True):
            with self.assertRaises(GameError) as ctx:
                g.apply_action({"type": "build", "space": bad})
            self.assertIn(ctx.exception.code, ("invalid_space", "not_owner"))

    def test_net_worth(self):
        g = make_game()
        give(g, 0, (1, 39))
        g.props[1].houses = 2
        g.props[39].mortgaged = True
        self.assertEqual(g._net_worth(0), 1500 + 60 + 2 * 50 + 400 - 200)
        self.assertEqual(g._net_worth(1), 1500)


if __name__ == "__main__":
    unittest.main()
