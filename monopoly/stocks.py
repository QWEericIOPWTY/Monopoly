"""Lightweight City Stock Market definitions (optional house rule).

Display names per theme (us / china / europe) live in ``web/i18n.json`` under
``stocks.<id>.<theme>.<lang>``. This module stores only rule metadata, price
bounds, and world-event impact ranges.
"""
from __future__ import annotations

from typing import Any

STOCK_IDS: tuple[str, ...] = ("transit", "energy", "realestate", "techfin")

STOCK_INITIAL_PRICE = 100
STOCK_MIN_PRICE = 40
STOCK_MAX_PRICE = 250
STOCK_MAX_SHARES = 5
STOCK_BUY_SLIPPAGE = 5
STOCK_EMERGENCY_SELL_PCT = 95
STOCK_HISTORY_LIMIT = 8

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
    },
    {
        "id": "techfin",
        "icon": "💻",
        "initial_price": STOCK_INITIAL_PRICE,
        "min_price": STOCK_MIN_PRICE,
        "max_price": STOCK_MAX_PRICE,
        "max_shares": STOCK_MAX_SHARES,
        "base_min_pct": -12,
        "base_max_pct": 15,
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
    },
    "antitrust_audit": {
        "realestate": (-14, -8),
        "techfin": (-12, -5),
    },
    "wealth_tax_stimulus": {
        "techfin": (-14, -7),
        "energy": (2, 6),
    },
    "rent_cap": {
        "realestate": (-10, -4),
        "energy": (2, 6),
    },
    "earthquake": {
        "realestate": (-20, -12),
        "transit": (-10, -4),
        "energy": (-4, 4),
    },
    "blizzard": {
        "transit": (-20, -12),
        "energy": (4, 10),
    },
    "world_expo": {
        "transit": (14, 22),
        "realestate": (12, 18),
    },
    "construction_boom": {
        "transit": (14, 22),
        "realestate": (10, 16),
    },
    "bailout_grant": {
        "techfin": (6, 12),
        "realestate": (4, 8),
    },
    "bank_foreclosure": {
        "realestate": (-14, -8),
        "techfin": (-6, -2),
    },
    "wall_street_dividend": {
        "techfin": (16, 24),
        "energy": (4, 8),
    },
    "silicon_valley_angel": {
        "techfin": (18, 28),
    },
    "spring_festival_rush": {
        "transit": (18, 26),
        "energy": (5, 10),
    },
    "urban_renewal": {
        "realestate": (16, 24),
        "transit": (8, 14),
    },
    "schengen_tax_free": {
        "techfin": (14, 22),
        "transit": (8, 14),
    },
    "ecb_rate_cut": {
        "realestate": (12, 18),
        "energy": (4, 8),
    },
    "oil_strike": {
        "energy": (32, 38),
    },
}
