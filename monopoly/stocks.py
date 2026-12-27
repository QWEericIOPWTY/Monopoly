"""Lightweight City Stock Market definitions (optional house rule).

Display names per theme (us / china / europe) live in ``web/i18n.json`` under
``stocks.<id>.<theme>.<lang>``. This module stores only rule metadata, price
bounds, quarterly dividend rates, and world-event impact ranges.
"""
from __future__ import annotations

from typing import Any

STOCK_IDS: tuple[str, ...] = ("transit", "energy", "realestate", "techfin", "gold")

STOCK_INITIAL_PRICE = 100
STOCK_MIN_PRICE = 50
STOCK_MAX_PRICE = 180
STOCK_MAX_SHARES = 3
STOCK_MAX_TOTAL_SHARES = 8
STOCK_BUY_SLIPPAGE = 5
STOCK_EMERGENCY_SELL_PCT = 95
STOCK_HISTORY_LIMIT = 8
STOCK_DIVIDEND_INTERVAL = 5
STOCK_CROWDED_BUYERS = 2
STOCK_FORECAST_PREMIUM_PCT = 12
STOCK_SHORT_TERM_ROUNDS = 2
STOCK_SHORT_TERM_TAX_PCT = 12
STOCK_LONG_TERM_ROUNDS = 5
STOCK_LONG_TERM_DIV_MULT = 1.5
STOCK_RAILROAD_DIV_BONUS = 2
STOCK_UTILITY_DIV_BONUS = 3

STOCK_DEFS: tuple[dict[str, Any], ...] = (
    {
        "id": "transit",
        "icon": "🚄",
        "initial_price": STOCK_INITIAL_PRICE,
        "min_price": STOCK_MIN_PRICE,
        "max_price": STOCK_MAX_PRICE,
        "max_shares": STOCK_MAX_SHARES,
        "base_min_pct": -6,
        "base_max_pct": 6,
        "dividend": 5,
    },
    {
        "id": "energy",
        "icon": "⚡",
        "initial_price": STOCK_INITIAL_PRICE,
        "min_price": STOCK_MIN_PRICE,
        "max_price": STOCK_MAX_PRICE,
        "max_shares": STOCK_MAX_SHARES,
        "base_min_pct": -5,
        "base_max_pct": 5,
        "dividend": 6,
    },
    {
        "id": "realestate",
        "icon": "🏙️",
        "initial_price": STOCK_INITIAL_PRICE,
        "min_price": STOCK_MIN_PRICE,
        "max_price": STOCK_MAX_PRICE,
        "max_shares": STOCK_MAX_SHARES,
        "base_min_pct": -6,
        "base_max_pct": 7,
        "dividend": 4,
    },
    {
        "id": "techfin",
        "icon": "💻",
        "initial_price": STOCK_INITIAL_PRICE,
        "min_price": STOCK_MIN_PRICE,
        "max_price": STOCK_MAX_PRICE,
        "max_shares": STOCK_MAX_SHARES,
        "base_min_pct": -11,
        "base_max_pct": 12,
        "dividend": 4,
    },
    {
        "id": "gold",
        "icon": "🪙",
        "initial_price": STOCK_INITIAL_PRICE,
        "min_price": STOCK_MIN_PRICE,
        "max_price": STOCK_MAX_PRICE,
        "max_shares": STOCK_MAX_SHARES,
        "base_min_pct": -2,
        "base_max_pct": 3,
        "dividend": 5,
    },
)

STOCK_BY_ID: dict[str, dict[str, Any]] = {s["id"]: s for s in STOCK_DEFS}

# Mapping: world_event_id -> {stock_id: (min_pct, max_pct)}
STOCK_EVENT_IMPACTS: dict[str, dict[str, tuple[int, int]]] = {
    "financial_crisis": {
        "transit": (-12, -6),
        "energy": (-3, 2),
        "realestate": (-20, -12),
        "techfin": (-22, -14),
        "gold": (10, 16),
    },
    "antitrust_audit": {
        "realestate": (-14, -8),
        "techfin": (-12, -5),
        "gold": (5, 10),
    },
    "wealth_tax_stimulus": {
        "techfin": (-14, -7),
        "energy": (2, 6),
        "gold": (4, 8),
    },
    "rent_cap": {
        "realestate": (-10, -4),
        "energy": (2, 6),
    },
    "earthquake": {
        "realestate": (-18, -10),
        "transit": (-10, -4),
        "energy": (-4, 4),
        "gold": (10, 15),
    },
    "blizzard": {
        "transit": (-18, -10),
        "energy": (4, 9),
        "gold": (4, 9),
    },
    "world_expo": {
        "transit": (10, 15),
        "realestate": (8, 13),
        "gold": (-6, -2),
    },
    "construction_boom": {
        "transit": (10, 15),
        "realestate": (8, 13),
        "gold": (-5, -2),
    },
    "bailout_grant": {
        "techfin": (5, 10),
        "realestate": (4, 8),
    },
    "bank_foreclosure": {
        "realestate": (-14, -8),
        "techfin": (-6, -2),
        "gold": (6, 12),
    },
    "wall_street_dividend": {
        "techfin": (10, 16),
        "energy": (3, 6),
        "gold": (-5, -2),
    },
    "silicon_valley_angel": {
        "techfin": (10, 16),
        "gold": (-6, -2),
    },
    "spring_festival_rush": {
        "transit": (10, 16),
        "energy": (4, 8),
        "gold": (-5, -2),
    },
    "urban_renewal": {
        "realestate": (10, 15),
        "transit": (6, 10),
        "gold": (-5, -2),
    },
    "ai_compute_boom": {
        "techfin": (10, 16),
        "energy": (4, 8),
        "gold": (-5, -2),
    },
    "tech_subsidy_china": {
        "techfin": (10, 16),
        "gold": (-5, -2),
    },
    "schengen_tax_free": {
        "techfin": (10, 15),
        "transit": (6, 10),
    },
    "ecb_rate_cut": {
        "realestate": (9, 14),
        "energy": (3, 6),
        "gold": (3, 7),
    },
    "oil_strike": {
        "energy": (18, 24),
    },
}

# Direct stock-price nudges (%) when stock/industry-relevant Chance/Community cards are drawn.
STOCK_CARD_IMPACTS: dict[str, dict[str, int]] = {
    "ch_dividend": {"techfin": 5},
    "cc_stock": {"techfin": 4, "gold": 2},
    "ch_loan": {"realestate": 5},
    "cc_bank_error": {"techfin": -4, "gold": 3},
    "ch_repairs": {"realestate": -5},
    "ch_property_tax": {"realestate": -5},
    "cc_street_repairs": {"realestate": -5},
    "ch_railroad": {"transit": 4},
    "ch_railroad2": {"transit": 4},
    "ch_reading": {"transit": 4},
    "ch_utility": {"energy": 5},
}
