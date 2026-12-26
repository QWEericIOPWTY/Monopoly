"""Chance and Community Chest card definitions.

Display text lives in web/i18n.json under ``cards.<id>``; this module stores
only card ids and rule effects.
"""
from __future__ import annotations

from typing import Any

# Effects that are part of the simplified (basic) decks.
BASIC_EFFECTS = frozenset(
    {
        "advance",
        "move_back",
        "bank_money",
        "go_to_jail",
        "get_out_of_jail_free",
    }
)

CHANCE_CARDS: tuple[dict[str, Any], ...] = (
    {"id": "ch_go", "deck": "chance", "effect": "advance", "params": {"target": 0}},
    {"id": "ch_illinois", "deck": "chance", "effect": "advance", "params": {"target": 24}},
    {"id": "ch_stcharles", "deck": "chance", "effect": "advance", "params": {"target": 11}},
    {"id": "ch_utility", "deck": "chance", "effect": "nearest_utility", "params": {}},
    {"id": "ch_railroad", "deck": "chance", "effect": "nearest_railroad", "params": {}},
    {"id": "ch_railroad2", "deck": "chance", "effect": "nearest_railroad", "params": {}},
    {"id": "ch_dividend", "deck": "chance", "effect": "bank_money", "params": {"amount": 50}},
    {"id": "ch_jail_free", "deck": "chance", "effect": "get_out_of_jail_free", "params": {}},
    {"id": "ch_back3", "deck": "chance", "effect": "move_back", "params": {"steps": 3}},
    {"id": "ch_jail", "deck": "chance", "effect": "go_to_jail", "params": {}},
    {"id": "ch_repairs", "deck": "chance", "effect": "repairs", "params": {"house": 50, "hotel": 250}},
    {"id": "ch_property_tax", "deck": "chance", "effect": "repairs", "params": {"house": 50, "hotel": 250}},
    {"id": "ch_speeding", "deck": "chance", "effect": "bank_money", "params": {"amount": -40, "pct": 3, "min": 40, "max": 200}},
    {"id": "ch_reading", "deck": "chance", "effect": "advance", "params": {"target": 5}},
    {"id": "ch_chairman", "deck": "chance", "effect": "pay_each_player", "params": {"amount": 40}},
    {"id": "ch_loan", "deck": "chance", "effect": "bank_money", "params": {"amount": 150}},
    {"id": "ch_boardwalk", "deck": "chance", "effect": "advance", "params": {"target": 39}},
)

COMMUNITY_CARDS: tuple[dict[str, Any], ...] = (
    {"id": "cc_go", "deck": "community", "effect": "advance", "params": {"target": 0}},
    {"id": "cc_bank_error", "deck": "community", "effect": "bank_money", "params": {"amount": 200}},
    {"id": "cc_doctor", "deck": "community", "effect": "bank_money", "params": {"amount": -60, "pct": 5, "min": 60, "max": 350}},
    {"id": "cc_stock", "deck": "community", "effect": "bank_money", "params": {"amount": 50}},
    {"id": "cc_jail_free", "deck": "community", "effect": "get_out_of_jail_free", "params": {}},
    {"id": "cc_jail", "deck": "community", "effect": "go_to_jail", "params": {}},
    {"id": "cc_holiday", "deck": "community", "effect": "bank_money", "params": {"amount": 100}},
    {"id": "cc_tax_refund", "deck": "community", "effect": "bank_money", "params": {"amount": 50}},
    {"id": "cc_birthday", "deck": "community", "effect": "collect_from_each_player", "params": {"amount": 30}},
    {"id": "cc_life_insurance", "deck": "community", "effect": "bank_money", "params": {"amount": 100}},
    {"id": "cc_hospital", "deck": "community", "effect": "bank_money", "params": {"amount": -100, "pct": 8, "min": 100, "max": 500}},
    {"id": "cc_school", "deck": "community", "effect": "bank_money", "params": {"amount": -60, "pct": 5, "min": 60, "max": 350}},
    {"id": "cc_consultancy", "deck": "community", "effect": "bank_money", "params": {"amount": 50}},
    {"id": "cc_street_repairs", "deck": "community", "effect": "repairs", "params": {"house": 50, "hotel": 250}},
    {"id": "cc_property_tax", "deck": "community", "effect": "repairs", "params": {"house": 50, "hotel": 250}},
    {"id": "cc_beauty", "deck": "community", "effect": "bank_money", "params": {"amount": 50}},
    {"id": "cc_inherit", "deck": "community", "effect": "bank_money", "params": {"amount": 100}},
)

ALL_CARDS: tuple[dict[str, Any], ...] = CHANCE_CARDS + COMMUNITY_CARDS
CARD_BY_ID: dict[str, dict[str, Any]] = {c["id"]: c for c in ALL_CARDS}


def initial_deck(deck: str, basic_only: bool) -> list[str]:
    cards = CHANCE_CARDS if deck == "chance" else COMMUNITY_CARDS
    return [c["id"] for c in cards if (not basic_only or c["effect"] in BASIC_EFFECTS)]
