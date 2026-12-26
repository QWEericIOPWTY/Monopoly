"""Monopoly rules engine package (Python standard library only)."""
from .board import BOARD, GROUPS, PROPERTY_INDEXES
from .cards import CHANCE_CARDS, COMMUNITY_CARDS
from .engine import MODE_FEATURES, Game, GameError
from .world_events import VALID_WORLD_EVENTS, WORLD_EVENT_DEFS
from .stocks import STOCK_DEFS, STOCK_IDS
from .ai import AI_LEVELS, TRAINED_SMART_WEIGHTS, choose_ai_action

__all__ = [
    "BOARD",
    "GROUPS",
    "PROPERTY_INDEXES",
    "CHANCE_CARDS",
    "COMMUNITY_CARDS",
    "MODE_FEATURES",
    "VALID_WORLD_EVENTS",
    "WORLD_EVENT_DEFS",
    "STOCK_DEFS",
    "STOCK_IDS",
    "AI_LEVELS",
    "TRAINED_SMART_WEIGHTS",
    "choose_ai_action",
    "Game",
    "GameError",
]
