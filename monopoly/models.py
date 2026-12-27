"""Data models for the Monopoly engine."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Player:
    index: int
    name: str
    color: str
    cash: int
    position: int = 0
    in_jail: bool = False
    jail_turns: int = 0
    jail_cards: list[dict[str, str]] = field(default_factory=list)
    alive: bool = True
    is_ai: bool = False
    ai_level: str = "smart"
    rent_shield_until_round: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "name": self.name,
            "color": self.color,
            "cash": self.cash,
            "position": self.position,
            "in_jail": self.in_jail,
            "jail_turns": self.jail_turns,
            "jail_cards": [dict(c) for c in self.jail_cards],
            "alive": self.alive,
            "is_ai": self.is_ai,
            "ai_level": self.ai_level,
            "rent_shield_until_round": self.rent_shield_until_round,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Player":
        lvl = str(data.get("ai_level") or "smart")
        if lvl not in ("casual", "smart"):
            lvl = "smart"
        return cls(
            index=int(data["index"]),
            name=str(data["name"]),
            color=str(data["color"]),
            cash=int(data["cash"]),
            position=int(data["position"]),
            in_jail=bool(data["in_jail"]),
            jail_turns=int(data["jail_turns"]),
            jail_cards=[{"deck": str(c["deck"]), "id": str(c["id"])} for c in data.get("jail_cards", [])],
            alive=bool(data.get("alive", True)),
            is_ai=bool(data.get("is_ai", False)),
            ai_level=lvl,
            rent_shield_until_round=int(data.get("rent_shield_until_round", 0)),
        )


@dataclass
class PropertyState:
    owner: int | None = None
    houses: int = 0
    mortgaged: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {"owner": self.owner, "houses": self.houses, "mortgaged": self.mortgaged}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PropertyState":
        return cls(
            owner=None if data.get("owner") is None else int(data["owner"]),
            houses=int(data.get("houses", 0)),
            mortgaged=bool(data.get("mortgaged", False)),
        )
