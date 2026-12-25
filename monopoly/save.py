"""Single-slot atomic save file with schema validation (standard library only)."""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from .engine import Game, GameError

SCHEMA_VERSION = 1


class SaveError(Exception):
    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code


def _validate(snapshot: dict[str, Any], events: list[dict[str, Any]]) -> None:
    if not isinstance(snapshot, dict):
        raise SaveError("invalid_save")
    if snapshot.get("schema") != SCHEMA_VERSION:
        raise SaveError("invalid_save")
    for key in (
        "mode", "starting_cash", "round_limit", "players", "props", "bank_houses",
        "bank_hotels", "decks", "current", "phase", "round_number", "round_pending",
        "doubles_count", "version",
    ):
        if key not in snapshot:
            raise SaveError("invalid_save")
    if not isinstance(events, list):
        raise SaveError("invalid_save")
    for ev in events:
        if not isinstance(ev, dict) or "seq" not in ev or "type" not in ev or "params" not in ev:
            raise SaveError("invalid_save")
    try:
        Game.from_snapshot(snapshot, events)
    except (KeyError, TypeError, ValueError, GameError) as exc:
        raise SaveError("invalid_save") from exc


class SaveStore:
    def __init__(self, path: Path):
        self.path = Path(path)

    def exists(self) -> bool:
        return self.path.is_file()

    def save(self, game: Game) -> None:
        payload = {
            "schema_version": SCHEMA_VERSION,
            "snapshot": game.to_snapshot(),
            "events": game.events,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=str(self.path.parent), prefix=".save-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_name, self.path)
        except BaseException:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

    def load(self) -> Game:
        try:
            raw = self.path.read_text(encoding="utf-8")
            payload = json.loads(raw)
        except (OSError, ValueError) as exc:
            raise SaveError("invalid_save") from exc
        if not isinstance(payload, dict) or payload.get("schema_version") != SCHEMA_VERSION:
            raise SaveError("invalid_save")
        snapshot = payload.get("snapshot")
        events = payload.get("events")
        _validate(snapshot, events)
        assert isinstance(snapshot, dict) and isinstance(events, list)
        return Game.from_snapshot(snapshot, events)

    def import_payload(self, payload: Any) -> Game:
        """Validate an imported JSON document and return the resulting game."""
        if not isinstance(payload, dict) or payload.get("schema_version") != SCHEMA_VERSION:
            raise SaveError("invalid_save")
        snapshot = payload.get("snapshot")
        events = payload.get("events")
        _validate(snapshot, events)
        assert isinstance(snapshot, dict) and isinstance(events, list)
        return Game.from_snapshot(snapshot, events)

    def export_text(self, game: Game) -> str:
        return json.dumps(
            {"schema_version": SCHEMA_VERSION, "snapshot": game.to_snapshot(), "events": game.events},
            ensure_ascii=False,
            indent=1,
        )
