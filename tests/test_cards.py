"""Chance and Community Chest card tests."""
from __future__ import annotations

import unittest

from support import clear_decks, give, make_game, set_dice

CHANCE_SPACE = 7
COMMUNITY_SPACE = 2


class TestCards(unittest.TestCase):
    def _land_on_card(self, g, space, dice, card_id=None, *extra_dice):
        """Position the current player so a roll lands on a card space."""
        d1, d2 = dice
        g.players[g.current].position = (space - d1 - d2) % 40
        if card_id is not None:
            deck = "chance" if space == CHANCE_SPACE else "community"
            g.decks[deck] = [card_id]
        set_dice(g, dice, *extra_dice)
        g.apply_action({"type": "roll"})

    def test_chance_draw_rotates_deck(self):
        g = make_game(mode="full")
        before = list(g.decks["chance"])
        g.decks["chance"].remove("ch_dividend")
        g.decks["chance"].insert(0, "ch_dividend")
        self._land_on_card(g, CHANCE_SPACE, (1, 2))
        self.assertEqual(g.players[0].cash, 1550)
        self.assertEqual(g.decks["chance"][-1], "ch_dividend")
        self.assertEqual(len(g.decks["chance"]), len(before))
        self.assertNotEqual(g.decks["chance"][0], "ch_dividend")

    def test_community_draw_moves_card_to_back(self):
        g = make_game(mode="full")
        self._land_on_card(g, COMMUNITY_SPACE, (1, 1), "cc_bank_error")
        self.assertEqual(g.players[0].cash, 1700)
        self.assertEqual(g.decks["community"][-1], "cc_bank_error")

    def test_get_out_of_jail_card_kept_out_of_deck(self):
        g = make_game(mode="full")
        before_len = len(g.decks["chance"])
        g.decks["chance"].remove("ch_jail_free")
        g.decks["chance"].insert(0, "ch_jail_free")
        self._land_on_card(g, CHANCE_SPACE, (1, 2))
        self.assertEqual(len(g.players[0].jail_cards), 1)
        self.assertEqual(len(g.decks["chance"]), before_len - 1)
        self.assertNotIn("ch_jail_free", g.decks["chance"])

    def test_advance_to_go_collects_200(self):
        g = make_game(mode="full")
        self._land_on_card(g, CHANCE_SPACE, (1, 2), "ch_go")
        self.assertEqual(g.players[0].position, 0)
        self.assertEqual(g.players[0].cash, 1700)

    def test_move_back_three_triggers_new_space(self):
        g = make_game(mode="full")
        # From 36 (Chance) back 3 -> 33 (Community Chest): draw cc_holiday +100
        g.players[0].position = 34
        g.decks["chance"] = ["ch_back3"]
        g.decks["community"] = ["cc_holiday"]
        set_dice(g, (1, 1))  # 34 + 2 = 36 chance
        g.apply_action({"type": "roll"})
        self.assertEqual(g.players[0].position, 33)
        self.assertEqual(g.players[0].cash, 1500 + 100)

    def test_advance_to_illinois_collects_go_when_wrapping(self):
        g = make_game(mode="full")
        # From 36 Chance advancing to 24 wraps past GO
        g.players[0].position = 34
        g.decks["chance"] = ["ch_illinois"]
        set_dice(g, (1, 1))
        g.apply_action({"type": "roll"})
        self.assertEqual(g.players[0].position, 24)
        self.assertEqual(g.players[0].cash, 1500 + 200)

    def test_go_to_jail_card(self):
        g = make_game(mode="full")
        self._land_on_card(g, CHANCE_SPACE, (1, 2), "ch_jail")
        self.assertTrue(g.players[0].in_jail)
        self.assertEqual(g.players[0].position, 10)
        self.assertEqual(g.current, 1)

    def test_nearest_railroad_mortgaged_no_rent(self):
        g = make_game(mode="full")
        give(g, 1, (5, 15), mortgaged=True)
        self._land_on_card(g, CHANCE_SPACE, (1, 2), "ch_railroad")
        self.assertEqual(g.players[0].position, 15)
        self.assertEqual(g.players[0].cash, 1500)

    def test_nearest_railroad_charges_double_rent(self):
        g = make_game(mode="full")
        give(g, 1, (5, 15))
        self._land_on_card(g, CHANCE_SPACE, (1, 2), "ch_railroad")
        self.assertEqual(g.players[0].position, 15)
        # two railroads -> base rent 50, doubled by the card -> 100
        self.assertEqual(g.players[0].cash, 1400)
        self.assertEqual(g.players[1].cash, 1600)

    def test_nearest_railroad_unowned_offers_purchase(self):
        g = make_game(mode="full")
        self._land_on_card(g, CHANCE_SPACE, (1, 2), "ch_railroad")
        self.assertEqual(g.players[0].position, 15)
        self.assertEqual(g.phase, "awaiting_buy")
        g.apply_action({"type": "buy"})
        self.assertEqual(g.props[15].owner, 0)
        self.assertEqual(g.players[0].cash, 1300)

    def test_nearest_utility_moves_forward(self):
        g = make_game(mode="full")
        self._land_on_card(g, CHANCE_SPACE, (1, 2), "ch_utility")
        # From 7 nearest utility is 12
        self.assertEqual(g.players[0].position, 12)
        self.assertEqual(g.phase, "awaiting_buy")

    def test_utility_card_rent_times_ten(self):
        g = make_game(mode="full")
        give(g, 1, (12, 28))
        self._land_on_card(g, CHANCE_SPACE, (1, 2), "ch_utility", (2, 3))
        self.assertEqual(g.players[0].position, 12)
        # 10 * second dice total (5) = 50
        self.assertEqual(g.players[0].cash, 1450)
        self.assertEqual(g.players[1].cash, 1550)

    def test_bank_money_negative_charges(self):
        g = make_game(mode="full")
        self._land_on_card(g, CHANCE_SPACE, (1, 2), "ch_speeding")
        # 3% of $1500 NW = $45 -> rounds to $40 (floor $40)
        self.assertEqual(g.players[0].cash, 1500 - 40)

    def test_chairman_pays_each_player(self):
        g = make_game(nplayers=3, mode="full")
        self._land_on_card(g, CHANCE_SPACE, (1, 2), "ch_chairman")
        # 1.0x scale -> $40 per opponent
        self.assertEqual(g.players[0].cash, 1500 - 80)
        self.assertEqual(g.players[1].cash, 1540)
        self.assertEqual(g.players[2].cash, 1540)

    def test_chairman_payment_can_bankrupt(self):
        g = make_game(nplayers=3, mode="full")
        g.players[0].cash = 40
        self._land_on_card(g, CHANCE_SPACE, (1, 2), "ch_chairman")
        self.assertEqual(g.phase, "awaiting_funds")
        g.apply_action({"type": "declare_bankruptcy"})
        self.assertFalse(g.players[0].alive)
        self.assertEqual([p.cash for p in g.players[1:]], [1520, 1520])

    def test_collect_from_each_player(self):
        g = make_game(nplayers=3, mode="full")
        self._land_on_card(g, COMMUNITY_SPACE, (1, 1), "cc_birthday")
        # 1.0x scale -> $30 from each opponent
        self.assertEqual(g.players[0].cash, 1560)
        self.assertEqual(g.players[1].cash, 1470)
        self.assertEqual(g.players[2].cash, 1470)

    def test_repairs_charges_houses_and_hotels(self):
        g = make_game(mode="full")
        give(g, 0, (1,), houses=2)
        g.props[6].owner = 0
        g.props[6].houses = 5
        self._land_on_card(g, CHANCE_SPACE, (1, 2), "ch_repairs")
        # 2 houses ($100) + 1 hotel ($250) = $350 total build cost -> 30% = $105
        self.assertEqual(g.players[0].cash, 1500 - 105)

    def test_repairs_insufficient_cash_enters_funds(self):
        g = make_game(mode="full")
        give(g, 0, (1, 3), houses=4)
        g.players[0].cash = 10
        self._land_on_card(g, CHANCE_SPACE, (1, 2), "ch_repairs")
        # 8 houses ($400 total build cost) -> 30% = $120 > 10
        self.assertEqual(g.phase, "awaiting_funds")
        self.assertEqual(g.available_actions()["pending"]["amount"], 120)

    def test_simple_mode_deck_uses_only_basic_effects(self):
        from monopoly.cards import BASIC_EFFECTS, CARD_BY_ID

        g = make_game(mode="simple")
        all_ids = set(g.decks["chance"]) | set(g.decks["community"])
        self.assertTrue(all_ids)
        for card_id in all_ids:
            self.assertIn(CARD_BY_ID[card_id]["effect"], BASIC_EFFECTS)
        full = make_game(mode="full")
        total = len(full.decks["chance"]) + len(full.decks["community"])
        self.assertEqual(total, 33)

    def test_empty_deck_is_noop(self):
        g = make_game(mode="full")
        clear_decks(g)
        self._land_on_card(g, CHANCE_SPACE, (1, 2))
        self.assertEqual(g.phase, "awaiting_turn_end")

    def test_doubles_with_card_keeps_extra_roll(self):
        g = make_game(mode="full")
        g.decks["chance"] = ["ch_dividend"]
        g.players[0].position = 5
        set_dice(g, (1, 1))  # 5 + 2 = 7 chance
        g.apply_action({"type": "roll"})
        self.assertEqual(g.phase, "awaiting_roll")
        self.assertEqual(g.players[0].cash, 1550)


if __name__ == "__main__":
    unittest.main()
