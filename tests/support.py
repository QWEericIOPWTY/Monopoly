"""Shared helpers for the unittest suite (not a test module)."""
from __future__ import annotations

import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from monopoly import BOARD, Game, GameError  # noqa: E402
from monopoly.board import GROUPS, PROPERTY_INDEXES  # noqa: E402
from monopoly.engine import round_10  # noqa: E402

__all__ = [
    "BOARD",
    "Game",
    "GameError",
    "GROUPS",
    "PROPERTY_INDEXES",
    "round_10",
    "ROOT",
    "make_game",
    "set_dice",
    "roll",
    "give",
    "clear_decks",
]


def make_game(
    nplayers: int = 2,
    mode: str = "standard",
    seed: int = 1,
    cash: int = 1500,
    round_limit: int = 50,
) -> Game:
    """Create a deterministic game with simple default player definitions."""
    players = [{"name": f"P{i + 1}"} for i in range(nplayers)]
    return Game(
        players=players,
        mode=mode,
        starting_cash=cash,
        round_limit=round_limit,
        rng=random.Random(seed),
    )


def set_dice(game: Game, *pairs: tuple[int, int]) -> Game:
    """Replace the RNG's ``randint`` with a deterministic queue of dice values."""
    seq: list[int] = []
    for d1, d2 in pairs:
        seq.extend((d1, d2))

    def randint(a: int, b: int) -> int:  # noqa: ARG001 - matches Random.randint signature
        if not seq:
            raise AssertionError("dice queue exhausted")
        value = seq.pop(0)
        if not a <= value <= b:
            raise AssertionError(f"dice value {value} outside {a}..{b}")
        return value

    game.rng.randint = randint  # type: ignore[method-assign]
    return game


def roll(game: Game, d1: int, d2: int) -> Game:
    set_dice(game, (d1, d2))
    game.apply_action({"type": "roll"})
    return game


def give(
    game: Game,
    player: int,
    spaces: tuple[int, ...],
    houses: int = 0,
    mortgaged: bool = False,
) -> None:
    """Assign properties to a player (test setup helper)."""
    for space in spaces:
        state = game.props[space]
        state.owner = player
        state.houses = houses
        state.mortgaged = mortgaged


def clear_decks(game: Game) -> None:
    """Empty both decks so card spaces become no-ops."""
    game.decks["chance"] = []
    game.decks["community"] = []
