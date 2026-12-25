"""Board definition for standard US Monopoly (40 spaces).

All rule data lives here; display names live in ``web/i18n.json`` keyed by
space index.  Money values are integer dollars.
"""
from __future__ import annotations

from dataclasses import dataclass

GO = 0
JAIL = 10
FREE_PARKING = 20
GO_TO_JAIL = 30

GROUP_BROWN = "brown"
GROUP_LIGHTBLUE = "lightblue"
GROUP_PINK = "pink"
GROUP_ORANGE = "orange"
GROUP_RED = "red"
GROUP_YELLOW = "yellow"
GROUP_GREEN = "green"
GROUP_DARKBLUE = "darkblue"
GROUP_RAILROAD = "railroad"
GROUP_UTILITY = "utility"

STREET_GROUPS = (
    GROUP_BROWN,
    GROUP_LIGHTBLUE,
    GROUP_PINK,
    GROUP_ORANGE,
    GROUP_RED,
    GROUP_YELLOW,
    GROUP_GREEN,
    GROUP_DARKBLUE,
)


@dataclass(frozen=True)
class Space:
    index: int
    kind: str
    group: str | None = None
    price: int = 0
    house_cost: int = 0
    # (base, 1 house, 2 houses, 3 houses, 4 houses, hotel) for streets;
    # empty for other kinds.
    rent: tuple[int, ...] = ()
    tax: int = 0

    @property
    def is_property(self) -> bool:
        return self.kind in ("street", "railroad", "utility")

    @property
    def mortgage_value(self) -> int:
        return self.price // 2 if self.is_property else 0


def _space(
    index: int,
    kind: str,
    group: str | None = None,
    price: int = 0,
    house_cost: int = 0,
    rent: tuple[int, ...] = (),
    tax: int = 0,
) -> Space:
    return Space(index, kind, group, price, house_cost, tuple(rent), tax)


_RAW: list[Space] = [
    _space(0, "go"),
    _space(1, "street", GROUP_BROWN, 60, 50, (2, 10, 30, 90, 160, 250)),
    _space(2, "community"),
    _space(3, "street", GROUP_BROWN, 60, 50, (4, 20, 60, 180, 320, 450)),
    _space(4, "income_tax", tax=200),
    _space(5, "railroad", GROUP_RAILROAD, 200),
    _space(6, "street", GROUP_LIGHTBLUE, 100, 50, (6, 30, 90, 270, 400, 550)),
    _space(7, "chance"),
    _space(8, "street", GROUP_LIGHTBLUE, 100, 50, (6, 30, 90, 270, 400, 550)),
    _space(9, "street", GROUP_LIGHTBLUE, 120, 50, (8, 40, 100, 300, 450, 600)),
    _space(10, "jail"),
    _space(11, "street", GROUP_PINK, 140, 100, (10, 50, 150, 450, 625, 750)),
    _space(12, "utility", GROUP_UTILITY, 150),
    _space(13, "street", GROUP_PINK, 140, 100, (10, 50, 150, 450, 625, 750)),
    _space(14, "street", GROUP_PINK, 160, 100, (12, 60, 180, 500, 700, 900)),
    _space(15, "railroad", GROUP_RAILROAD, 200),
    _space(16, "street", GROUP_ORANGE, 180, 100, (14, 70, 200, 550, 750, 950)),
    _space(17, "community"),
    _space(18, "street", GROUP_ORANGE, 180, 100, (14, 70, 200, 550, 750, 950)),
    _space(19, "street", GROUP_ORANGE, 200, 100, (16, 80, 220, 600, 800, 1000)),
    _space(20, "free_parking"),
    _space(21, "street", GROUP_RED, 220, 150, (18, 90, 250, 700, 875, 1050)),
    _space(22, "chance"),
    _space(23, "street", GROUP_RED, 220, 150, (18, 90, 250, 700, 875, 1050)),
    _space(24, "street", GROUP_RED, 240, 150, (20, 100, 300, 750, 925, 1100)),
    _space(25, "railroad", GROUP_RAILROAD, 200),
    _space(26, "street", GROUP_YELLOW, 260, 150, (22, 110, 330, 800, 975, 1150)),
    _space(27, "street", GROUP_YELLOW, 260, 150, (22, 110, 330, 800, 975, 1150)),
    _space(28, "utility", GROUP_UTILITY, 150),
    _space(29, "street", GROUP_YELLOW, 280, 150, (24, 120, 360, 850, 1025, 1200)),
    _space(30, "go_to_jail"),
    _space(31, "street", GROUP_GREEN, 300, 200, (26, 130, 390, 900, 1100, 1275)),
    _space(32, "street", GROUP_GREEN, 300, 200, (26, 130, 390, 900, 1100, 1275)),
    _space(33, "community"),
    _space(34, "street", GROUP_GREEN, 320, 200, (28, 150, 450, 1000, 1200, 1400)),
    _space(35, "railroad", GROUP_RAILROAD, 200),
    _space(36, "chance"),
    _space(37, "street", GROUP_DARKBLUE, 350, 200, (35, 175, 500, 1100, 1300, 1500)),
    _space(38, "luxury_tax", tax=100),
    _space(39, "street", GROUP_DARKBLUE, 400, 200, (50, 200, 600, 1400, 1700, 2000)),
]

BOARD: tuple[Space, ...] = tuple(_RAW)
_spaces_by_index = {s.index: s for s in BOARD}

GROUPS: dict[str, tuple[int, ...]] = {
    GROUP_BROWN: (1, 3),
    GROUP_LIGHTBLUE: (6, 8, 9),
    GROUP_PINK: (11, 13, 14),
    GROUP_ORANGE: (16, 18, 19),
    GROUP_RED: (21, 23, 24),
    GROUP_YELLOW: (26, 27, 29),
    GROUP_GREEN: (31, 32, 34),
    GROUP_DARKBLUE: (37, 39),
    GROUP_RAILROAD: (5, 15, 25, 35),
    GROUP_UTILITY: (12, 28),
}

RAILROADS: tuple[int, ...] = GROUPS[GROUP_RAILROAD]
UTILITIES: tuple[int, ...] = GROUPS[GROUP_UTILITY]

PROPERTY_INDEXES: tuple[int, ...] = tuple(s.index for s in BOARD if s.is_property)

#: Group -> color used by the web UI (kept in sync with web/style.css).
GROUP_COLORS = {
    GROUP_BROWN: "#8b5a2b",
    GROUP_LIGHTBLUE: "#9fd5f5",
    GROUP_PINK: "#d93a96",
    GROUP_ORANGE: "#f7941d",
    GROUP_RED: "#ed1b24",
    GROUP_YELLOW: "#fef200",
    GROUP_GREEN: "#1fb25a",
    GROUP_DARKBLUE: "#0072bb",
    GROUP_RAILROAD: "#2d2d2d",
    GROUP_UTILITY: "#9aa0a6",
}


def get_space(index: int) -> Space:
    return BOARD[index]
