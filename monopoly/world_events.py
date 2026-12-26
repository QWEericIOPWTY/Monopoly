"""World Special Events definitions and scheduling helpers (optional house rule).

Display text (titles, warning headlines, effect descriptions) lives in
``web/i18n.json`` under ``world_events.<id>``. This module stores only rule
metadata, frequency intervals, and board-side mappings.
"""
from __future__ import annotations

from typing import Any

VALID_WORLD_EVENTS = ("off", "gentle", "standard", "chaotic")

# (min_interval, max_interval, first_warning_min, first_warning_max, allow_destructive)
WORLD_EVENT_FREQUENCIES: dict[str, tuple[int, int, int, int, bool]] = {
    "gentle": (7, 9, 4, 6, False),
    "standard": (5, 7, 3, 5, True),
    "chaotic": (3, 5, 3, 3, True),
}

BOARD_SIDES: dict[str, tuple[int, ...]] = {
    "south": (1, 3, 6, 8, 9),
    "west": (11, 13, 14, 16, 18, 19),
    "north": (21, 23, 24, 26, 27, 29),
    "east": (31, 32, 34, 37, 39),
}

WORLD_EVENT_DEFS: tuple[dict[str, Any], ...] = (
    # ---- Universal: Macro / Anti-snowball ---------------------------------
    {
        "id": "financial_crisis",
        "icon": "📉",
        "category": "macro",
        "polarity": "negative",
        "duration": 2,
        "theme": None,
        "destructive": False,
        "requires_assets": False,
    },
    {
        "id": "antitrust_audit",
        "icon": "⚖️",
        "category": "macro",
        "polarity": "negative",
        "duration": 1,
        "theme": None,
        "destructive": False,
        "requires_assets": False,
    },
    {
        "id": "wealth_tax_stimulus",
        "icon": "💸",
        "category": "macro",
        "polarity": "mixed",
        "duration": 0,
        "theme": None,
        "destructive": False,
        "requires_assets": False,
    },
    {
        "id": "rent_cap",
        "icon": "🛡️",
        "category": "macro",
        "polarity": "mixed",
        "duration": 2,
        "theme": None,
        "destructive": False,
        "requires_assets": False,
    },
    # ---- Universal: Regional Disasters ------------------------------------
    {
        "id": "earthquake",
        "icon": "🌋",
        "category": "disaster",
        "polarity": "negative",
        "duration": 0,
        "theme": None,
        "destructive": True,
        "requires_assets": True,
    },
    {
        "id": "blizzard",
        "icon": "❄️",
        "category": "disaster",
        "polarity": "mixed",
        "duration": 1,
        "theme": None,
        "destructive": False,
        "requires_assets": False,
    },
    # ---- Universal: Comeback & Market Catalysts ---------------------------
    {
        "id": "world_expo",
        "icon": "🎪",
        "category": "opportunity",
        "polarity": "positive",
        "duration": 3,
        "theme": None,
        "destructive": False,
        "requires_assets": False,
    },
    {
        "id": "construction_boom",
        "icon": "🏗️",
        "category": "opportunity",
        "polarity": "positive",
        "duration": 1,
        "theme": None,
        "destructive": False,
        "requires_assets": True,
    },
    {
        "id": "bailout_grant",
        "icon": "🏦",
        "category": "opportunity",
        "polarity": "positive",
        "duration": 0,
        "theme": None,
        "destructive": False,
        "requires_assets": False,
    },
    {
        "id": "bank_foreclosure",
        "icon": "🔨",
        "category": "opportunity",
        "polarity": "positive",
        "duration": 0,
        "theme": None,
        "destructive": False,
        "requires_assets": False,
    },
    {
        "id": "ai_compute_boom",
        "icon": "🤖",
        "category": "opportunity",
        "polarity": "positive",
        "duration": 0,
        "theme": None,
        "destructive": False,
        "requires_assets": False,
    },
    # ---- Theme-specific: US -----------------------------------------------
    {
        "id": "wall_street_dividend",
        "icon": "📊",
        "category": "theme",
        "polarity": "mixed",
        "duration": 0,
        "theme": "us",
        "destructive": False,
        "requires_assets": False,
    },
    {
        "id": "silicon_valley_angel",
        "icon": "🚀",
        "category": "theme",
        "polarity": "positive",
        "duration": 0,
        "theme": "us",
        "destructive": False,
        "requires_assets": False,
    },
    # ---- Theme-specific: China --------------------------------------------
    {
        "id": "spring_festival_rush",
        "icon": "🚄",
        "category": "theme",
        "polarity": "positive",
        "duration": 2,
        "theme": "china",
        "destructive": False,
        "requires_assets": False,
    },
    {
        "id": "urban_renewal",
        "icon": "🏙️",
        "category": "theme",
        "polarity": "positive",
        "duration": 1,
        "theme": "china",
        "destructive": False,
        "requires_assets": True,
    },
    {
        "id": "tech_subsidy_china",
        "icon": "🧪",
        "category": "theme",
        "polarity": "positive",
        "duration": 0,
        "theme": "china",
        "destructive": False,
        "requires_assets": False,
    },
    # ---- Theme-specific: Europe -------------------------------------------
    {
        "id": "schengen_tax_free",
        "icon": "🇪🇺",
        "category": "theme",
        "polarity": "positive",
        "duration": 2,
        "theme": "europe",
        "destructive": False,
        "requires_assets": False,
    },
    {
        "id": "ecb_rate_cut",
        "icon": "💶",
        "category": "theme",
        "polarity": "positive",
        "duration": 2,
        "theme": "europe",
        "destructive": False,
        "requires_assets": True,
    },
    # ---- Ultra-rare Jackpot -----------------------------------------------
    {
        "id": "oil_strike",
        "icon": "🛢️",
        "category": "rare",
        "polarity": "positive",
        "duration": 0,
        "theme": None,
        "destructive": False,
        "requires_assets": False,
        "rare": True,
    },
)

WORLD_EVENT_BY_ID: dict[str, dict[str, Any]] = {e["id"]: e for e in WORLD_EVENT_DEFS}
