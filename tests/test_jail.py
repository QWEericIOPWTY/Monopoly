"""Jail rules tests: bail, jail cards, doubles and forced payment."""
from __future__ import annotations

import unittest

from support import GameError, clear_decks, make_game, set_dice


class TestJail(unittest.TestCase):
    def _in_jail(self, g):
        g.players[0].position = 10
        g.players[0].in_jail = True
        g.players[0].jail_turns = 0
        g.phase = "awaiting_jail_choice"
        return g

    def test_jail_forces_choice_phase(self):
        g = make_game()
        g.players[0].position = 10
        g.players[0].in_jail = True
        g.phase = "awaiting_jail_choice"
        acts = g.available_actions()
        self.assertEqual(acts["primary"], ["roll_jail", "pay_bail"])

    def test_pay_bail_then_roll(self):
        g = make_game()
        self._in_jail(g)
        g.apply_action({"type": "pay_bail"})
        self.assertEqual(g.players[0].cash, 1450)
        self.assertFalse(g.players[0].in_jail)
        self.assertEqual(g.phase, "awaiting_roll")
        set_dice(g, (1, 2))
        g.players[0].position = 10
        g.apply_action({"type": "roll"})
        self.assertEqual(g.players[0].position, 13)

    def test_pay_bail_without_cash_enters_funds(self):
        g = make_game()
        self._in_jail(g)
        g.players[0].cash = 10
        g.apply_action({"type": "pay_bail"})
        self.assertEqual(g.phase, "awaiting_funds")
        g.apply_action({"type": "declare_bankruptcy"})
        self.assertFalse(g.players[0].alive)
        self.assertEqual(g.phase, "game_over")
        self.assertEqual(g.winner, 1)

    def test_use_jail_card_returns_to_deck(self):
        g = make_game()
        self._in_jail(g)
        g.players[0].jail_cards.append({"deck": "chance", "id": "ch_jail_free"})
        before = len(g.decks["chance"])
        g.apply_action({"type": "use_jail_card"})
        self.assertFalse(g.players[0].in_jail)
        self.assertEqual(g.phase, "awaiting_roll")
        self.assertEqual(len(g.decks["chance"]), before + 1)
        self.assertEqual(g.decks["chance"][-1], "ch_jail_free")

    def test_jail_card_unavailable_without_card(self):
        g = make_game()
        self._in_jail(g)
        self.assertNotIn("use_jail_card", g.available_actions()["primary"])
        with self.assertRaises(GameError):
            g.apply_action({"type": "use_jail_card"})

    def test_roll_jail_doubles_leaves_and_moves_no_extra_roll(self):
        g = make_game()
        self._in_jail(g)
        clear_decks(g)
        set_dice(g, (5, 5))  # 10 + 10 = 20 free parking, no buy decision
        g.apply_action({"type": "roll_jail"})
        self.assertFalse(g.players[0].in_jail)
        self.assertEqual(g.players[0].position, 20)
        self.assertEqual(g.phase, "awaiting_turn_end")

    def test_roll_jail_no_doubles_stays(self):
        g = make_game()
        self._in_jail(g)
        set_dice(g, (1, 2))
        g.apply_action({"type": "roll_jail"})
        self.assertTrue(g.players[0].in_jail)
        self.assertEqual(g.players[0].jail_turns, 1)
        self.assertEqual(g.current, 1)

    def test_third_failed_roll_forced_payment_and_move(self):
        g = make_game()
        self._in_jail(g)
        g.players[0].jail_turns = 2
        clear_decks(g)
        set_dice(g, (1, 6))  # 10 + 7 = 17 community; empty deck -> no-op
        g.apply_action({"type": "roll_jail"})
        self.assertFalse(g.players[0].in_jail)
        self.assertEqual(g.players[0].cash, 1450)
        self.assertEqual(g.players[0].position, 17)
        self.assertEqual(g.phase, "awaiting_turn_end")
        self.assertEqual(g.current, 0)

    def test_forced_payment_insufficient_cash_enters_funds(self):
        g = make_game()
        self._in_jail(g)
        g.players[0].jail_turns = 2
        g.players[0].cash = 10
        set_dice(g, (1, 2))
        g.apply_action({"type": "roll_jail"})
        self.assertEqual(g.phase, "awaiting_funds")
        self.assertEqual(g.public_state()["pending"]["amount"], 50)


if __name__ == "__main__":
    unittest.main()
