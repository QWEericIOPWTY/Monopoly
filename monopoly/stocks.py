"""Lightweight City Stock Market definitions (optional house rule).

Display names per theme (us / china / europe) live in ``web/i18n.json`` under
``stocks.<id>.<theme>.<lang>``. This module stores only rule metadata, price
bounds, quarterly dividend rates, and world-event impact ranges.
"""
from __future__ import annotations

from typing import Any

STOCK_IDS: tuple[str, ...] = ("transit", "energy", "realestate", "techfin", "gold")

STOCK_INITIAL_PRICE = 100
STOCK_MIN_PRICE = 40
STOCK_MAX_PRICE = 250
STOCK_MAX_SHARES = 5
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
STOCK_RAILROAD_DIV_BONUS = 3
STOCK_UTILITY_DIV_BONUS = 4

STOCK_DEFS: tuple[dict[str, Any], ...] = (
    {
        "id": "transit",
        "icon": "🚄",
        "initial_price": STOCK_INITIAL_PRICE,
        "min_price": STOCK_MIN_PRICE,
        "max_price": STOCK_MAX_PRICE,
        "max_shares": STOCK_MAX_SHARES,
        "base_min_pct": -6,
        "base_max_pct": 8,
        "dividend": 9,
    },
    {
        "id": "energy",
        "icon": "⚡",
        "initial_price": STOCK_INITIAL_PRICE,
        "min_price": STOCK_MIN_PRICE,
        "max_price": STOCK_MAX_PRICE,
        "max_shares": STOCK_MAX_SHARES,
        "base_min_pct": -4,
        "base_max_pct": 6,
        "dividend": 10,
    },
    {
        "id": "realestate",
        "icon": "🏙️",
        "initial_price": STOCK_INITIAL_PRICE,
        "min_price": STOCK_MIN_PRICE,
        "max_price": STOCK_MAX_PRICE,
        "max_shares": STOCK_MAX_SHARES,
        "base_min_pct": -6,
        "base_max_pct": 8,
        "dividend": 6,
    },
    {
        "id": "techfin",
        "icon": "💻",
        "initial_price": STOCK_INITIAL_PRICE,
        "min_price": STOCK_MIN_PRICE,
        "max_price": STOCK_MAX_PRICE,
        "max_shares": STOCK_MAX_SHARES,
        "base_min_pct": -10,
        "base_max_pct": 17,
        "dividend": 6,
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
        "dividend": 8,
    },
)

STOCK_BY_ID: dict[str, dict[str, Any]] = {s["id"]: s for s in STOCK_DEFS}

# Mapping: world_event_id -> {stock_id: (min_pct, max_pct)}
STOCK_EVENT_IMPACTS: dict[str, dict[str, tuple[int, int]]] = {
    "financial_crisis": {
        "transit": (-12, -6),
        "energy": (-3, 2),
        "realestate": (-22, -14),
        "techfin": (-26, -16),
        "gold": (16, 24),
    },
    "antitrust_audit": {
        "realestate": (-14, -8),
        "techfin": (-12, -5),
        "gold": (6, 12),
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
        "realestate": (-20, -12),
        "transit": (-10, -4),
        "energy": (-4, 4),
        "gold": (12, 20),
    },
    "blizzard": {
        "transit": (-20, -12),
        "energy": (4, 10),
        "gold": (5, 10),
    },
    "world_expo": {
        "transit": (14, 22),
        "realestate": (12, 18),
        "gold": (-8, -3),
    },
    "construction_boom": {
        "transit": (14, 22),
        "realestate": (10, 16),
        "gold": (-6, -2),
    },
    "bailout_grant": {
        "techfin": (6, 12),
        "realestate": (4, 8),
    },
    "bank_foreclosure": {
        "realestate": (-14, -8),
        "techfin": (-6, -2),
        "gold": (8, 14),
    },
    "wall_street_dividend": {
        "techfin": (16, 24),
        "energy": (4, 8),
        "gold": (-6, -2),
    },
    "silicon_valley_angel": {
        "techfin": (18, 28),
        "gold": (-8, -3),
    },
    "spring_festival_rush": {
        "transit": (18, 26),
        "energy": (5, 10),
        "gold": (-6, -2),
    },
    "urban_renewal": {
        "realestate": (16, 24),
        "transit": (8, 14),
        "gold": (-6, -2),
    },
    "ai_compute_boom": {
        "techfin": (18, 26),
        "energy": (6, 12),
        "gold": (-6, -2),
    },
    "tech_subsidy_china": {
        "techfin": (18, 26),
        "gold": (-6, -2),
    },
    "schengen_tax_free": {
        "techfin": (14, 22),
        "transit": (8, 14),
    },
    "ecb_rate_cut": {
        "realestate": (12, 18),
        "energy": (4, 8),
        "gold": (4, 10),
    },
    "oil_strike": {
        "energy": (32, 38),
    },
}

# Direct stock-price nudges (%) when stock/industry-relevant Chance/Community cards are drawn.
STOCK_CARD_IMPACTS: dict[str, dict[str, int]] = {
    "ch_dividend": {"techfin": 6},
    "cc_stock": {"techfin": 5, "gold": 3},
    "ch_loan": {"realestate": 6},
    "cc_bank_error": {"techfin": -5, "gold": 4},
    "ch_repairs": {"realestate": -6},
    "ch_property_tax": {"realestate": -6},
    "cc_street_repairs": {"realestate": -6},
    "cc_property_tax": {"realestate": -6},
    "ch_railroad": {"transit": 5},
    "ch_railroad2": {"transit": 5},
    "ch_reading": {"transit": 5},
    "ch_utility": {"energy": 6},
}
