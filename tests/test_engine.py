"""Core turn-flow and board rules tests."""
from __future__ import annotations

import unittest

from support import BOARD, GROUPS, Game, GameError, clear_decks, give, make_game, roll, set_dice


class TestBasicTurn(unittest.TestCase):
    def test_new_game_initial_state(self):
        g = make_game()
        self.assertEqual(g.phase, "awaiting_roll")
        self.assertEqual(g.current, 0)
        self.assertEqual(g.round_number, 1)
        self.assertEqual([p.cash for p in g.players], [1500, 1500])
        self.assertEqual(len(g.players), 2)
        self.assertEqual(g.features["assets"], True)
        self.assertEqual(g.version, 0)

    def test_player_count_validation(self):
        for n in (0, 1, 5):
            with self.assertRaises(GameError) as ctx:
                make_game(nplayers=n)
            self.assertEqual(ctx.exception.code, "invalid_players")

    def test_invalid_mode(self):
        with self.assertRaises(GameError) as ctx:
            make_game(mode="unknown")
        self.assertEqual(ctx.exception.code, "invalid_mode")

    def test_invalid_cash_and_round_limit(self):
        with self.assertRaises(GameError) as ctx:
            make_game(cash=0)
        self.assertEqual(ctx.exception.code, "invalid_cash")
        with self.assertRaises(GameError) as ctx:
            make_game(round_limit=0)
        self.assertEqual(ctx.exception.code, "invalid_round_limit")

    def test_roll_moves_and_passes_go(self):
        g = make_game()
        g.players[0].position = 38
        clear_decks(g)
        roll(g, 2, 3)  # 38 + 5 wraps to 3 (Baltic Avenue), passes GO
        self.assertEqual(g.players[0].position, 3)
        self.assertEqual(g.players[0].cash, 1700)
        self.assertEqual(g.phase, "awaiting_buy")
        self.assertEqual(g.buy_space, 3)

    def test_landing_on_go_collects_bonus(self):
        g = make_game()
        g.players[0].position = 36
        roll(g, 2, 2)  # 36 + 4 = 0 (GO), doubles so awaiting_roll
        self.assertEqual(g.players[0].position, 0)
        self.assertEqual(g.players[0].cash, 1700)
        self.assertEqual(g.phase, "awaiting_roll")

    def test_income_tax(self):
        g = make_game()
        # At starting net worth ($1500), income tax is exempt
        g.players[0].position = 0
        set_dice(g, (2, 2))
        g.apply_action({"type": "roll"})
        self.assertEqual(g.players[0].cash, 1500)
        self.assertEqual(g.phase, "awaiting_roll")
        self.assertTrue(any(e["type"] == "tax_exempt" for e in g.events))

        # Above $1500 net worth ($3500 -> excess $2000 -> 10% = $200)
        g.players[0].position = 0
        g.players[0].cash = 3500
        set_dice(g, (1, 3))
        g.apply_action({"type": "roll"})
        self.assertEqual(g.players[0].cash, 3300)
        self.assertTrue(any(e["type"] == "tax_paid" and e["params"]["amount"] == 200 for e in g.events))

    def test_luxury_tax_and_free_parking_and_jail_visiting(self):
        g = make_game(mode="full")
        g.players[0].position = 33
        g.players[0].cash = 2500  # above avg ($2000), excess $500 * 12% = $60
        set_dice(g, (2, 3))
        g.apply_action({"type": "roll"})
        # 33 + 5 = 38 luxury tax $60
        self.assertEqual(g.players[0].cash, 2440)
        self.assertEqual(g.phase, "awaiting_turn_end")
        # End the turn and send player 1 to free parking (20) and jail visiting (10)
        g.apply_action({"type": "end_turn"})
        self.assertEqual(g.current, 1)
        g.players[1].position = 16
        clear_decks(g)
        roll(g, 2, 2)  # to 20 free parking (doubles => extra roll allowed)
        self.assertEqual(g.players[1].position, 20)
        self.assertEqual(g.players[1].cash, 1500)
        set_dice(g, (1, 2))
        g.apply_action({"type": "roll"})  # 20 + 3 = 23 unowned street
        g.apply_action({"type": "skip_buy"})
        g.apply_action({"type": "end_turn"})
        self.assertEqual(g.current, 0)
        g.players[0].position = 6
        clear_decks(g)
        roll(g, 2, 2)  # to 10 jail visiting
        self.assertEqual(g.players[0].position, 10)
        self.assertFalse(g.players[0].in_jail)

    def test_doubles_grants_extra_roll(self):
        g = make_game()
        g.players[0].position = 0
        clear_decks(g)
        roll(g, 1, 1)  # to 2 community
        self.assertEqual(g.phase, "awaiting_roll")
        self.assertEqual(g.doubles_count, 1)

    def test_three_doubles_go_to_jail(self):
        g = make_game()
        g.players[0].position = 0
        clear_decks(g)
        set_dice(g, (1, 1), (1, 1), (1, 1))
        g.apply_action({"type": "roll"})
        g.apply_action({"type": "roll"})
        self.assertEqual(g.phase, "awaiting_roll")
        g.apply_action({"type": "roll"})
        self.assertTrue(g.players[0].in_jail)
        self.assertEqual(g.players[0].position, 10)
        # jail ends the turn immediately
        self.assertEqual(g.current, 1)
        self.assertTrue(any(e["type"] == "jailed" and e["params"]["reason"] == "doubles" for e in g.events))

    def test_go_to_jail_space_ends_turn(self):
        g = make_game()
        g.players[0].position = 26
        g.apply_action({"type": "roll"})  # deterministic dice not set => just use position
        # Instead set position precisely:
        g = make_game()
        g.players[0].position = 28
        set_dice(g, (1, 1))
        g.apply_action({"type": "roll"})  # 28 + 2 = 30 go_to_jail
        self.assertTrue(g.players[0].in_jail)
        self.assertEqual(g.players[0].position, 10)
        self.assertEqual(g.current, 1)

    def test_end_turn_advances_player_and_rounds(self):
        g = make_game()
        for _ in range(2):
            set_dice(g, (1, 2))
            g.apply_action({"type": "roll"})
            if g.phase == "awaiting_buy":
                g.apply_action({"type": "skip_buy"})
            g.apply_action({"type": "end_turn"})
        self.assertEqual(g.current, 0)
        self.assertEqual(g.round_number, 2)
        self.assertEqual(g.round_pending, [0, 1])

    def test_wrong_phase_action_rejected(self):
        g = make_game()
        with self.assertRaises(GameError) as ctx:
            g.apply_action({"type": "end_turn"})
        self.assertEqual(ctx.exception.code, "not_allowed")
        self.assertEqual(g.version, 0)

    def test_stale_version_rejected_and_version_increments(self):
        g = make_game()
        set_dice(g, (1, 2))
        g.apply_action({"type": "roll", "state_version": 0})
        self.assertEqual(g.version, 1)
        with self.assertRaises(GameError) as ctx:
            g.apply_action({"type": "skip_buy", "state_version": 0})
        self.assertEqual(ctx.exception.code, "stale_state")

    def test_skipping_buy_leaves_property_unowned(self):
        g = make_game()
        g.players[0].position = 0
        set_dice(g, (1, 2))
        g.apply_action({"type": "roll"})  # to Baltic Avenue 3 is 3 => 1+2=3
        self.assertEqual(g.phase, "awaiting_buy")
        g.apply_action({"type": "skip_buy"})
        self.assertEqual(g.phase, "awaiting_turn_end")
        self.assertIsNone(g.props[3].owner)

    def test_buying_property_deducts_cash(self):
        g = make_game()
        g.players[0].position = 0
        set_dice(g, (1, 2))
        g.apply_action({"type": "roll"})
        g.apply_action({"type": "buy"})
        self.assertEqual(g.props[3].owner, 0)
        self.assertEqual(g.players[0].cash, 1440)

    def test_cannot_buy_without_enough_cash(self):
        g = make_game(cash=1500)
        g.players[0].position = 0
        g.players[0].cash = 10
        set_dice(g, (1, 2))
        g.apply_action({"type": "roll"})
        self.assertEqual(g.phase, "awaiting_buy")
        self.assertEqual(g.available_actions()["primary"], ["skip_buy"])
        with self.assertRaises(GameError) as ctx:
            g.apply_action({"type": "buy"})
        self.assertEqual(ctx.exception.code, "insufficient_cash")

    def test_board_data_integrity(self):
        self.assertEqual(len(BOARD), 40)
        self.assertEqual(BOARD[0].kind, "go")
        self.assertEqual(BOARD[10].kind, "jail")
        self.assertEqual(BOARD[20].kind, "free_parking")
        self.assertEqual(BOARD[30].kind, "go_to_jail")
        self.assertEqual(BOARD[1].rent, (2, 10, 30, 70, 120, 190))
        self.assertEqual(BOARD[39].price, 400)
        self.assertEqual(BOARD[39].mortgage_value, 200)
        self.assertEqual(BOARD[4].tax, 200)
        self.assertEqual(BOARD[38].tax, 100)
        self.assertEqual(sum(len(v) for g, v in GROUPS.items() if g not in ("railroad", "utility")), 22)


if __name__ == "__main__":
    unittest.main()
