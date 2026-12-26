#!/usr/bin/env python3
"""Local web server for the Monopoly game (Python standard library only).

Usage::

    python server.py            # serves http://127.0.0.1:8765
    python server.py --port 9000
    python server.py --save path/to/save.json
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import queue
import re
import secrets
import shutil
import socket
import subprocess
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from monopoly import (
    BOARD,
    CHANCE_CARDS,
    COMMUNITY_CARDS,
    MODE_FEATURES,
    PROPERTY_INDEXES,
    VALID_WORLD_EVENTS,
    WORLD_EVENT_DEFS,
    STOCK_DEFS,
    Game,
    GameError,
    choose_ai_action,
)
from monopoly.engine import DEFAULT_COLORS
from monopoly.save import SaveError, SaveStore

ROOT = Path(__file__).resolve().parent
WEB_DIR = ROOT / "web"
DEFAULT_SAVE = ROOT / "saves" / "save.json"
MAX_BODY = 5 * 1024 * 1024

GAME_ERROR_MESSAGES = {
    "invalid_mode": "Unknown rule mode",
    "invalid_players": "Number of players must be between 2 and 4",
    "invalid_cash": "Starting cash must be positive",
    "invalid_round_limit": "Round limit must be positive",
    "not_allowed": "This action is not allowed right now",
    "not_allowed_in_mode": "This action is not available in the selected rule mode",
    "insufficient_cash": "Not enough cash",
    "already_owned": "This property already has an owner",
    "invalid_space": "Unknown space",
    "not_owner": "You do not own this property",
    "not_buildable": "This space cannot have buildings",
    "group_mortgaged": "A property in this colour group is mortgaged",
    "group_incomplete": "You must own the whole colour group first",
    "max_houses": "This property already has a hotel",
    "even_build": "Buildings must be distributed evenly",
    "even_sell": "Buildings must be sold evenly",
    "no_houses_left": "The bank has no houses left",
    "build_limit_reached": "Build limit reached for this round",
    "room_not_found": "Room not found or expired",
    "room_limit": "Server room limit reached, please try again later",
    "no_hotels_left": "The bank has no hotels left",
    "no_buildings": "There are no buildings to sell here",
    "no_houses_in_bank": "The bank has fewer than 4 houses, so the hotel cannot be broken down",
    "has_buildings": "Sell all buildings before mortgaging",
    "already_mortgaged": "This property is already mortgaged",
    "not_mortgaged": "This property is not mortgaged",
    "invalid_action": "Unknown action",
    "stale_state": "The game state changed, please retry",
    "game_over": "The game is already over",
    "invalid_save": "The save file is invalid or corrupted",
    "no_game": "No game in progress",
    "bad_request": "Malformed request",
    "invalid_trade": "Invalid trade offer",
    "trade_has_buildings": "Sell all buildings in this colour group before trading",
    "invalid_bid": "Invalid bid amount",
    "bid_too_low": "Bid must be higher than the current bid",
    "seat_taken": "This seat is already claimed by another device",
    "not_your_turn": "It is another player's turn",
    "host_only": "Only the host can perform this action",
}


class App:
    """Holds a single game room instance and its save store."""

    MAX_SLOTS = 4

    def __init__(self, save_path: Path, room_code: str = "", host_token: str = ""):
        self.lock = threading.RLock()
        self.state_cond = threading.Condition(self.lock)
        self.state_seq: int = 0
        self.room_code: str = room_code
        self.host_token: str = host_token
        self.created_at: float = time.time()
        self.last_active_at: float = self.created_at
        self.store = SaveStore(save_path)
        self.slots_dir = Path(save_path).parent / "slots"
        self.game: Game | None = None
        self.seats: dict[int, dict[str, Any]] = {}  # player_idx -> {token, label, seen}
        self.public_url: str | None = None
        self.tunnel_status: str = "off"  # off | starting | ready | error
        self.sse_lock = threading.Lock()
        self.sse_clients: list[queue.Queue[str]] = []
        self.recent_emotes: list[dict[str, Any]] = []
        self.next_emote_id: int = 1
        self.chat_messages: list[dict[str, Any]] = []
        self.next_chat_id: int = 1
        self.game_id: str = secrets.token_hex(6)
        self.game_started_seq: int = 0
        self.turn_started_at: float = time.time()
        self.ai_last_step_at: float = 0.0
        self.ai_next_step_at: float = 0.0
        self.ai_trade_cooldown: dict[tuple[int, int], int] = {}

    def subscribe_sse(self) -> queue.Queue[str]:
        q: queue.Queue[str] = queue.Queue(maxsize=64)
        with self.sse_lock:
            self.sse_clients.append(q)
        return q

    def unsubscribe_sse(self, q: queue.Queue[str]) -> None:
        with self.sse_lock:
            try:
                self.sse_clients.remove(q)
            except ValueError:
                pass

    def notify_change(self) -> None:
        with self.state_cond:
            self.last_active_at = time.time()
            self.state_seq += 1
            self.state_cond.notify_all()

    def broadcast_sse(self, event_name: str, data: dict[str, Any]) -> None:
        self.notify_change()
        msg = f"event: {event_name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
        with self.sse_lock:
            dead: list[queue.Queue[str]] = []
            for q in self.sse_clients:
                try:
                    q.put_nowait(msg)
                except queue.Full:
                    dead.append(q)
            for q in dead:
                try:
                    self.sse_clients.remove(q)
                except ValueError:
                    pass

    def push_emote(self, emote: str, seat_token: str = "", player_idx: int | None = None) -> dict[str, Any]:
        allowed = {
            "😂", "💸", "😈", "🎉", "😱", "🔥", "🙏", "👍",
            "😎", "😭", "🤡", "💀", "🤝", "🤑", "👀", "❤️",
        }
        if emote not in allowed:
            raise GameError("bad_request")
        sender_idx: int | None = None
        if seat_token:
            for idx, info in self.seats.items():
                if info["token"] == seat_token:
                    sender_idx = idx
                    break
        if sender_idx is None and player_idx is not None and self.game and 0 <= player_idx < len(self.game.players):
            sender_idx = player_idx
        sender_name = ""
        sender_color = "#14B8A6"
        if self.game and sender_idx is not None and 0 <= sender_idx < len(self.game.players):
            pl = self.game.players[sender_idx]
            sender_name = pl.name
            sender_color = pl.color
        item = {
            "id": self.next_emote_id,
            "emote": emote,
            "player": sender_idx,
            "name": sender_name,
            "color": sender_color,
            "ts": int(time.time() * 1000),
        }
        self.next_emote_id += 1
        self.recent_emotes.append(item)
        if len(self.recent_emotes) > 12:
            self.recent_emotes = self.recent_emotes[-12:]
        self.broadcast_sse("emote", item)
        return item

    def push_chat(self, text: str, seat_token: str = "", player_idx: int | None = None, is_host: bool = False) -> dict[str, Any]:
        clean = str(text or "").strip()
        if not clean:
            raise GameError("bad_request")
        clean = clean[:160]
        sender_idx: int | None = None
        if seat_token:
            for idx, info in self.seats.items():
                if info["token"] == seat_token:
                    sender_idx = idx
                    break
        if sender_idx is None and player_idx is not None and self.game and 0 <= player_idx < len(self.game.players):
            sender_idx = player_idx
        sender_name = "Host" if is_host else "Guest"
        sender_color = "#0EA5E9" if is_host else "#64748B"
        if self.game and sender_idx is not None and 0 <= sender_idx < len(self.game.players):
            pl = self.game.players[sender_idx]
            sender_name = pl.name
            sender_color = pl.color
        item = {
            "id": self.next_chat_id,
            "text": clean,
            "player": sender_idx,
            "name": sender_name,
            "color": sender_color,
            "ts": int(time.time() * 1000),
        }
        self.next_chat_id += 1
        self.chat_messages.append(item)
        if len(self.chat_messages) > 60:
            self.chat_messages = self.chat_messages[-60:]
        self.broadcast_sse("chat", item)
        return item

    def snapshot_payload(self, events_since_seq: int | None = None) -> dict[str, Any]:
        assert self.game is not None
        timer = getattr(self.game, "turn_timer", 0) or 0
        deadline = None
        if timer > 0 and self.game.phase != "game_over":
            deadline = int((self.turn_started_at + timer) * 1000)
        if events_since_seq is not None:
            events_out = [e for e in self.game.events if e["seq"] > events_since_seq]
            is_delta = True
        else:
            events_out = list(self.game.events[-200:]) if len(self.game.events) > 200 else list(self.game.events)
            is_delta = False
        payload: dict[str, Any] = {
            "game_id": self.game_id,
            "sync_seq": self.state_seq,
            "state": self.game.public_state(),
            "events": events_out,
            "available_actions": self.game.available_actions(),
            "seats": self.public_seats(),
            "chat": list(self.chat_messages),
            "turn_deadline": deadline,
            "server_now": int(time.time() * 1000),
        }
        if is_delta:
            payload["events_delta"] = True
        return payload

    def seat_for_token(self, seat_token: str = "") -> int | None:
        if not seat_token or self.game is None:
            return None
        for idx, info in self.seats.items():
            if info.get("token") == seat_token and 0 <= idx < len(self.game.players):
                return idx
        return None

    def public_seats(self, seat_token: str | None = None) -> list[dict[str, Any]]:
        if self.game is None:
            return []
        now = time.time()
        out: list[dict[str, Any]] = []
        for p in self.game.players:
            info = self.seats.get(p.index)
            claimed = info is not None
            online = bool(info and (now - info["seen"] < 30))
            item: dict[str, Any] = {
                "player": p.index,
                "name": p.name,
                "color": p.color,
                "claimed": claimed,
                "label": info["label"] if info else "",
                "icon": info.get("icon", "") if info else "",
                "online": online,
                "is_ai": bool(getattr(p, "is_ai", False)),
                "ai_level": str(getattr(p, "ai_level", "smart")),
            }
            if seat_token is not None:
                item["is_mine"] = bool(claimed and seat_token and info.get("token") == seat_token)
            out.append(item)
        return out

    def claim_seat(
        self,
        player_idx: int,
        label: str = "",
        existing_token: str = "",
        custom_name: str = "",
        token_icon: str = "",
    ) -> dict[str, Any]:
        if self.game is None:
            raise GameError("no_game")
        if not 0 <= player_idx < len(self.game.players):
            raise GameError("bad_request")
        if getattr(self.game.players[player_idx], "is_ai", False):
            raise GameError("seat_taken")
        cur = self.seats.get(player_idx)
        if cur is not None and cur["token"] != existing_token:
            raise GameError("seat_taken")
        token = existing_token if existing_token else secrets.token_hex(12)
        for k in list(self.seats.keys()):
            if k != player_idx and self.seats[k]["token"] == token:
                del self.seats[k]
        clean_name = str(custom_name or "").strip()[:24]
        if clean_name:
            self.game.players[player_idx].name = clean_name
        allowed_icons = {"hat", "car", "cat", "duck", "crown", "rocket"}
        clean_icon = token_icon if token_icon in allowed_icons else (cur.get("icon", "") if cur else "")
        self.seats[player_idx] = {
            "token": token,
            "label": (label or "Device")[:24],
            "icon": clean_icon,
            "seen": time.time(),
        }
        if self.game is not None:
            p = self.snapshot_payload()
            p["ok"] = True
            self.broadcast_sse("state", p)
        return {"player": player_idx, "token": token, "my_seat": player_idx, "seats": self.public_seats(token)}

    def release_seat(self, player_idx: int, token: str = "", force: bool = False) -> dict[str, Any]:
        if self.game is None:
            raise GameError("no_game")
        cur = self.seats.get(player_idx)
        if cur is not None and (force or cur["token"] == token):
            del self.seats[player_idx]
            if self.game is not None:
                p = self.snapshot_payload()
                p["ok"] = True
                self.broadcast_sse("state", p)
        return {"my_seat": self.seat_for_token(token), "seats": self.public_seats(token)}

    def touch_token(self, token: str) -> None:
        if not token:
            return
        now = time.time()
        for info in self.seats.values():
            if info["token"] == token:
                info["seen"] = now

    def new_game(self, body: dict[str, Any]) -> dict[str, Any]:
        players = body.get("players")
        if not isinstance(players, list):
            raise GameError("invalid_players")
        clean: list[dict[str, Any]] = []
        for i, p in enumerate(players):
            if not isinstance(p, dict):
                raise GameError("invalid_players")
            name = str(p.get("name") or "").strip()[:24] or f"P{i + 1}"
            color = str(p.get("color") or "")
            if not _valid_color(color):
                color = DEFAULT_COLORS[i % len(DEFAULT_COLORS)]
            is_ai = bool(p.get("is_ai", False))
            ai_level = str(p.get("ai_level") or "smart")
            if ai_level not in ("casual", "smart"):
                ai_level = "smart"
            clean.append({"name": name, "color": color, "is_ai": is_ai, "ai_level": ai_level})
        mode = str(body.get("mode") or "standard")
        try:
            starting_cash = int(body.get("startingCash", 1500))
            round_limit = int(body.get("roundLimit", 50))
        except (TypeError, ValueError):
            raise GameError("bad_request")
        if not 100 <= starting_cash <= 100000:
            raise GameError("invalid_cash")
        if not 1 <= round_limit <= 999:
            raise GameError("invalid_round_limit")
        house_rules = body.get("houseRules")
        if house_rules is not None and not isinstance(house_rules, dict):
            raise GameError("bad_request")
        theme = str(body.get("theme") or "us")
        try:
            turn_timer = int(body.get("turnTimer", 0) or 0)
        except (TypeError, ValueError):
            turn_timer = 0
        world_events = str(body.get("worldEvents") or "off")
        game = Game(
            players=clean,
            mode=mode,
            starting_cash=starting_cash,
            round_limit=round_limit,
            house_rules=house_rules,
            theme=theme,
            turn_timer=turn_timer,
            world_events=world_events,
            roll_for_order=bool(body.get("rollForOrder", False)),
        )
        self.game = game
        self.game_id = secrets.token_hex(6)
        self.game_started_seq = self.state_seq + 1
        self.seats = {}
        self.turn_started_at = time.time()
        self.ai_last_step_at = self.turn_started_at
        self.ai_next_step_at = self.turn_started_at + 0.85
        self.ai_trade_cooldown = {}
        snap = self.snapshot_payload()
        self.broadcast_sse("state", {**snap, "ok": True})
        return snap

    def action(self, body: dict[str, Any], seat_token: str = "") -> dict[str, Any]:
        if self.game is None:
            raise GameError("no_game")
        if seat_token:
            self.touch_token(seat_token)
        # Enforce strict seat ownership in LAN mode:
        # 1) A device that has claimed a seat can ONLY act on its own seat's turn.
        # 2) Any claimed seat can ONLY be controlled by the device holding its token.
        acts = self.game.available_actions()
        actor = acts.get("actor")
        if body.get("type") == "cancel_trade" and self.game.pending_trade:
            actor = self.game.pending_trade.get("from")
        if actor is not None and 0 <= int(actor) < len(self.game.players):
            if getattr(self.game.players[int(actor)], "is_ai", False):
                raise GameError("not_your_turn")
        if self.seats:
            caller_seat = next(
                (idx for idx, info in self.seats.items() if seat_token and info["token"] == seat_token),
                None,
            )
            if caller_seat is not None and actor is not None and caller_seat != actor:
                raise GameError("not_your_turn")
            if actor is not None and actor in self.seats:
                if self.seats[actor]["token"] != seat_token:
                    raise GameError("not_your_turn")
        action = {k: v for k, v in body.items() if k != "ok"}
        prev_seq = self.game.next_event_seq - 1
        self.game.apply_action(action)
        now = time.time()
        self.turn_started_at = now
        self.ai_last_step_at = now
        self.ai_next_step_at = now + self._ai_delay_after(str(action.get("type") or ""))
        sse_snap = self.snapshot_payload(events_since_seq=prev_seq)
        self.broadcast_sse("state", {**sse_snap, "ok": True})
        return self.snapshot_payload()

    @staticmethod
    def _ai_delay_after(action_type: str) -> float:
        if action_type in ("roll", "roll_jail"):
            return 1.25
        if action_type in ("bid", "pass_auction", "build", "sell_building", "mortgage", "unmortgage", "buy_stock", "sell_stock"):
            return 0.42
        return 0.65

    def step_ai(self, min_interval: float | None = None) -> bool:
        """Execute one AI decision step if the current actor is an AI player."""
        with self.lock:
            if self.game is None or self.game.phase == "game_over":
                return False
            now = time.time()
            if min_interval is None:
                if now < self.ai_next_step_at:
                    return False
            elif min_interval > 0 and (now - self.ai_last_step_at) < min_interval:
                return False
            acts = self.game.available_actions()
            actor = acts.get("actor")
            if actor is None or not (0 <= int(actor) < len(self.game.players)):
                return False
            if not getattr(self.game.players[int(actor)], "is_ai", False):
                return False
            ai_act = choose_ai_action(self.game, actor=int(actor), trade_cooldown=self.ai_trade_cooldown)
            if ai_act is None:
                return False
            prev_seq = self.game.next_event_seq - 1
            executed_type = str(ai_act.get("type") or "")
            try:
                self.game.apply_action(ai_act)
            except GameError:
                prim = acts.get("primary") or []
                fallback = next(
                    (a for a in ("end_turn", "roll", "roll_jail", "skip_buy", "pass_auction", "reject_trade", "declare_bankruptcy") if a in prim),
                    None,
                )
                if fallback is None:
                    self.ai_last_step_at = now
                    self.ai_next_step_at = now + 0.65
                    return False
                try:
                    executed_type = fallback
                    self.game.apply_action({"type": fallback})
                except GameError:
                    self.ai_last_step_at = now
                    self.ai_next_step_at = now + 0.65
                    return False
            done_at = time.time()
            self.turn_started_at = done_at
            self.ai_last_step_at = done_at
            self.ai_next_step_at = done_at + self._ai_delay_after(executed_type)
            sse_snap = self.snapshot_payload(events_since_seq=prev_seq)
            self.broadcast_sse("state", {**sse_snap, "ok": True})
            return True

    def import_save(self, payload: Any) -> dict[str, Any]:
        game = self.store.import_payload(payload)
        self.game = game
        self.game_id = secrets.token_hex(6)
        self.game_started_seq = self.state_seq + 1
        self.seats = {}
        self.turn_started_at = time.time()
        self.ai_last_step_at = self.turn_started_at
        self.ai_next_step_at = self.turn_started_at + 0.85
        self.ai_trade_cooldown = {}
        snap = self.snapshot_payload()
        self.broadcast_sse("state", {**snap, "ok": True})
        return snap

    def check_turn_timeout(self) -> bool:
        with self.lock:
            if self.game is None or self.game.phase == "game_over":
                return False
            timer = getattr(self.game, "turn_timer", 0) or 0
            if timer <= 0 or time.time() < self.turn_started_at + timer:
                return False
            if self.game.phase == "awaiting_funds":
                acted_any = False
                for _ in range(64):
                    if self.game.phase != "awaiting_funds":
                        break
                    f_acts = self.game.available_actions()
                    f_prim = f_acts.get("primary") or []
                    pending = f_acts.get("pending") or {}
                    can_mort = f_acts.get("can_mortgage") or []
                    can_sell = f_acts.get("can_sell") or []
                    try:
                        if "forfeit_property" in f_prim and pending.get("space") is not None:
                            self.game.apply_action({"type": "forfeit_property", "space": pending["space"]})
                            acted_any = True
                        elif can_mort:
                            sp_idx = min(can_mort, key=lambda i: BOARD[i].price)
                            self.game.apply_action({"type": "mortgage", "space": sp_idx})
                            acted_any = True
                        elif can_sell:
                            sp_idx = min(can_sell, key=lambda i: BOARD[i].house_cost)
                            self.game.apply_action({"type": "sell_building", "space": sp_idx})
                            acted_any = True
                        else:
                            self.game.apply_action({"type": "declare_bankruptcy"})
                            acted_any = True
                            break
                    except GameError:
                        break
                self.turn_started_at = time.time()
                if acted_any:
                    snap = self.snapshot_payload()
                    self.broadcast_sse("state", {**snap, "ok": True})
                    return True
                return False
            acts = self.game.available_actions()
            prim = acts.get("primary") or []
            auto_act: dict[str, Any] | None = None
            if self.game.phase == "awaiting_auction":
                auto_act = {"type": "pass_auction"}
            elif self.game.phase == "awaiting_trade_response":
                auto_act = {"type": "reject_trade"}
            elif "end_turn" in prim:
                auto_act = {"type": "end_turn"}
            elif "skip_buy" in prim:
                auto_act = {"type": "skip_buy"}
            elif "roll" in prim:
                auto_act = {"type": "roll"}
            elif "roll_jail" in prim:
                auto_act = {"type": "roll_jail"}
            if auto_act is None:
                return False
            try:
                self.game.apply_action(auto_act)
                self.turn_started_at = time.time()
                snap = self.snapshot_payload()
                self.broadcast_sse("state", {**snap, "ok": True})
                return True
            except GameError:
                self.turn_started_at = time.time()
                return False



    def _slot_path(self, slot: int) -> Path:
        if not isinstance(slot, int) or not (1 <= slot <= self.MAX_SLOTS):
            raise GameError("bad_request")
        return self.slots_dir / f"slot_{slot}.json"

    def list_slots(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for idx in range(1, self.MAX_SLOTS + 1):
            sp = self.slots_dir / f"slot_{idx}.json"
            if not sp.is_file():
                out.append({"slot": idx, "empty": True})
                continue
            try:
                raw = json.loads(sp.read_text(encoding="utf-8"))
                out.append({
                    "slot": idx,
                    "empty": False,
                    "name": str(raw.get("name") or f"Slot {idx}"),
                    "saved_at": int(raw.get("saved_at") or 0),
                    "summary": raw.get("summary") or {},
                })
            except (OSError, ValueError, TypeError):
                out.append({"slot": idx, "empty": True})
        return out

    def save_slot(self, slot: int, name: str = "") -> list[dict[str, Any]]:
        if self.game is None:
            raise GameError("no_game")
        sp = self._slot_path(slot)
        self.slots_dir.mkdir(parents=True, exist_ok=True)
        clean_name = str(name or "").strip()[:32]
        if not clean_name:
            clean_name = f"Slot {slot}"
        summary = {
            "round": self.game.round_number,
            "mode": self.game.mode,
            "theme": getattr(self.game, "theme", "us"),
            "phase": self.game.phase,
            "players": [
                {"name": pl.name, "color": pl.color, "cash": pl.cash, "bankrupt": not bool(pl.alive)}
                for pl in self.game.players
            ],
        }
        record = {
            "slot": slot,
            "name": clean_name,
            "saved_at": int(time.time() * 1000),
            "summary": summary,
            "save": json.loads(self.store.export_text(self.game)),
        }
        tmp = sp.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
        tmp.replace(sp)
        return self.list_slots()

    def load_slot(self, slot: int) -> dict[str, Any]:
        sp = self._slot_path(slot)
        if not sp.is_file():
            raise GameError("no_game")
        try:
            raw = json.loads(sp.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            raise SaveError("invalid_save")
        save_data = raw.get("save") if isinstance(raw, dict) else None
        if not isinstance(save_data, dict):
            raise SaveError("invalid_save")
        game = self.store.import_payload(save_data)
        self.game = game
        self.game_id = secrets.token_hex(6)
        self.game_started_seq = self.state_seq + 1
        self.seats = {}
        self.turn_started_at = time.time()
        self.ai_last_step_at = self.turn_started_at
        self.ai_next_step_at = self.turn_started_at + 0.85
        self.ai_trade_cooldown = {}
        snap = self.snapshot_payload()
        self.broadcast_sse("state", {**snap, "ok": True})
        return snap

    def delete_slot(self, slot: int) -> list[dict[str, Any]]:
        sp = self._slot_path(slot)
        if sp.is_file():
            try:
                sp.unlink()
            except OSError:
                pass
        return self.list_slots()


class RoomManager:
    """Manages either a single local room or multiple 4-digit cloud rooms."""

    MAX_ROOMS = 100
    ROOM_IDLE_TTL = 7200.0  # 2 hours

    def __init__(self, save_path: Path, cloud_mode: bool = False):
        self.save_path = Path(save_path)
        self.cloud_mode = bool(cloud_mode)
        self.lock = threading.RLock()
        self.default_room = App(self.save_path)
        self.rooms: dict[str, App] = {}

    def create_room(self) -> App:
        with self.lock:
            self.prune_idle_rooms()
            if len(self.rooms) >= self.MAX_ROOMS:
                raise GameError("room_limit")
            code = ""
            for _ in range(250):
                cand = f"{secrets.randbelow(10000):04d}"
                if cand not in self.rooms:
                    code = cand
                    break
            if not code:
                raise GameError("room_limit")
            room = App(self.save_path, room_code=code, host_token=secrets.token_hex(16))
            self.rooms[code] = room
            return room

    def get_room(self, code: str | None) -> App | None:
        if not self.cloud_mode:
            return self.default_room
        clean = str(code or "").strip()
        if not clean:
            return None
        with self.lock:
            room = self.rooms.get(clean)
            if room is not None:
                room.last_active_at = time.time()
            return room

    def prune_idle_rooms(self, now: float | None = None) -> int:
        if not self.cloud_mode:
            return 0
        t_now = time.time() if now is None else now
        removed = 0
        with self.lock:
            for code in list(self.rooms.keys()):
                room = self.rooms[code]
                with room.sse_lock:
                    has_clients = len(room.sse_clients) > 0
                if not has_clients and (t_now - room.last_active_at) > self.ROOM_IDLE_TTL:
                    del self.rooms[code]
                    removed += 1
        return removed

    def check_all_timeouts(self) -> None:
        if not self.cloud_mode:
            self.default_room.step_ai()
            self.default_room.check_turn_timeout()
            return
        with self.lock:
            snapshot = list(self.rooms.values())
        for room in snapshot:
            try:
                room.step_ai()
                room.check_turn_timeout()
            except Exception:
                pass

def _detect_lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
    except OSError:
        pass
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    return "127.0.0.1"


def _valid_color(value: str) -> bool:
    if len(value) != 7 or not value.startswith("#"):
        return False
    try:
        int(value[1:], 16)
    except ValueError:
        return False
    return True


def _meta_payload() -> dict[str, Any]:
    spaces = []
    for s in BOARD:
        spaces.append({
            "index": s.index,
            "kind": s.kind,
            "group": s.group,
            "price": s.price,
            "house_cost": s.house_cost,
            "rent": list(s.rent),
            "tax": s.tax,
            "mortgage_value": s.mortgage_value,
            "is_property": s.is_property,
        })
    return {
        "spaces": spaces,
        "mode_features": MODE_FEATURES,
        "property_indexes": list(PROPERTY_INDEXES),
        "chance_cards": [c["id"] for c in CHANCE_CARDS],
        "community_cards": [c["id"] for c in COMMUNITY_CARDS],
        "world_events": list(WORLD_EVENT_DEFS),
        "world_event_modes": list(VALID_WORLD_EVENTS),
        "stocks": list(STOCK_DEFS),
        "default_colors": list(DEFAULT_COLORS),
        "constants": {"pass_go": 200, "jail_fine": 50, "start_houses": 32, "start_hotels": 12},
    }


META = _meta_payload()


class Handler(BaseHTTPRequestHandler):
    app: App  # default room (or resolved per-request in cloud mode)
    rooms: RoomManager  # assigned on the subclass created in make_server()
    server_version = "Monopoly/1.0"
    protocol_version = "HTTP/1.1"

    # -- helpers ---------------------------------------------------------
    def log_message(self, fmt: str, *args: Any) -> None:  # quieter console
        if getattr(self.server, "verbose", False):
            super().log_message(fmt, *args)

    def _send(self, status: int, content_type: str, body: bytes, extra: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if extra:
            for k, v in extra.items():
                self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(body)
            except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
                pass

    def handle_one_request(self) -> None:
        try:
            super().handle_one_request()
        except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
            self.close_connection = True

    def _json(self, payload: Any, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(status, "application/json; charset=utf-8", body)

    def _error(self, code: str, status: int = 200) -> None:
        self._json({"ok": False, "code": code, "message": GAME_ERROR_MESSAGES.get(code, code)}, status)

    def _read_json(self) -> Any:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise GameError("bad_request")
        if length <= 0 or length > MAX_BODY:
            raise GameError("bad_request")
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise GameError("bad_request")

    def _room_code(self) -> str:
        hdr = (self.headers.get("X-Room-Code") or "").strip()
        if hdr:
            return hdr
        qs = parse_qs(urlparse(self.path).query)
        return (qs.get("room", [""])[0] or "").strip()

    def _resolve_room(self) -> App | None:
        return self.rooms.get_room(self._room_code())

    def _is_host_request(self) -> bool:
        if getattr(self, "rooms", None) and self.rooms.cloud_mode:
            qs = parse_qs(urlparse(self.path).query)
            tok = (self.headers.get("X-Host-Token") or qs.get("host_token", [""])[0] or "").strip()
            expected = getattr(self.app, "host_token", "") or ""
            return bool(tok and expected and secrets.compare_digest(expected, tok))
        # Local / LAN / Cloudflare Tunnel mode: only loopback without proxy headers is host
        if self.headers.get("CF-Connecting-IP") or self.headers.get("X-Forwarded-For"):
            return False
        client_ip = self.client_address[0] if self.client_address else ""
        return client_ip in ("127.0.0.1", "::1", "localhost")

    # -- routes ----------------------------------------------------------
    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/" or path == "/index.html":
            return self._static("index.html")
        if path.startswith("/web/"):
            return self._static(unquote(path[len("/web/"):]))
        if path == "/healthz":
            return self._json({
                "ok": True,
                "cloud": self.rooms.cloud_mode,
                "rooms": len(self.rooms.rooms) if self.rooms.cloud_mode else 1,
            })
        if path == "/api/meta":
            return self._json({"ok": True, "meta": {**META, "cloud_mode": self.rooms.cloud_mode}})
        if path.startswith("/api/rooms/"):
            code = unquote(path[len("/api/rooms/"):]).strip()
            room = self.rooms.get_room(code)
            if room is None:
                return self._error("room_not_found", 404)
            with room.lock:
                has_game = room.game is not None
                players_count = len(room.game.players) if room.game else 0
                seats_claimed = len(room.seats)
                phase = room.game.phase if room.game else None
            return self._json({
                "ok": True,
                "exists": True,
                "room_code": room.room_code or code,
                "has_game": has_game,
                "phase": phase,
                "players_count": players_count,
                "seats_claimed": seats_claimed,
            })
        if path == "/favicon.ico":
            return self._send(204, "image/x-icon", b"")

        # Room-scoped GET endpoints
        if path in ("/api/state", "/api/lan-info", "/api/events", "/api/slots", "/api/save"):
            room = self._resolve_room()
            if room is None:
                return self._error("room_not_found", 404)
            self.app = room

        if path == "/api/state":
            qs = parse_qs(urlparse(self.path).query)
            seat_token = self.headers.get("X-Seat-Token") or ""
            since_raw = qs.get("since", [None])[0]
            seq_raw = qs.get("seq", [None])[0]
            gid_raw = qs.get("game_id", [None])[0]
            emote_raw = qs.get("emote_id", [None])[0]
            wait_raw = qs.get("wait", [None])[0]
            try:
                wait_sec = min(15.0, max(0.0, float(wait_raw))) if wait_raw is not None else 0.0
            except ValueError:
                wait_sec = 0.0
            try:
                since_ver = int(since_raw) if since_raw is not None else None
            except ValueError:
                since_ver = None
            try:
                client_seq = int(seq_raw) if seq_raw is not None else None
            except ValueError:
                client_seq = None
            client_gid = str(gid_raw).strip() if gid_raw else None
            try:
                last_emote_id = int(emote_raw) if emote_raw is not None else None
            except ValueError:
                last_emote_id = None

            with self.app.state_cond:
                if seat_token:
                    self.app.touch_token(seat_token)
                is_host = self._is_host_request()

                def _has_update() -> bool:
                    if client_seq is not None and self.app.state_seq != client_seq:
                        return True
                    if self.app.game is None:
                        return since_ver is not None and since_ver >= 0
                    if client_gid is not None and self.app.game_id != client_gid:
                        return True
                    if since_ver is not None and self.app.game.version != since_ver:
                        return True
                    if last_emote_id is not None and any(e["id"] > last_emote_id for e in self.app.recent_emotes):
                        return True
                    return False

                if wait_sec > 0 and (since_ver is not None or client_seq is not None) and not _has_update():
                    deadline = time.monotonic() + wait_sec
                    while not _has_update():
                        rem = deadline - time.monotonic()
                        if rem <= 0:
                            break
                        self.app.state_cond.wait(timeout=rem)
                    if seat_token:
                        self.app.touch_token(seat_token)

                new_emotes = (
                    [e for e in self.app.recent_emotes if e["id"] > last_emote_id]
                    if last_emote_id is not None
                    else []
                )
                if self.app.game is None:
                    return self._json({
                        "ok": True,
                        "is_host": is_host,
                        "my_seat": None,
                        "game_id": None,
                        "sync_seq": self.app.state_seq,
                        "state": None,
                        "events": [],
                        "available_actions": None,
                        "seats": [],
                        "chat": list(self.app.chat_messages),
                        "new_emotes": new_emotes,
                    })
                my_seat = self.app.seat_for_token(seat_token)
                same_game = (
                    (client_gid is None or client_gid == self.app.game_id)
                    and (client_seq is None or client_seq >= self.app.game_started_seq)
                )
                if same_game and since_ver is not None and since_ver == self.app.game.version:
                    return self._json({
                        "ok": True,
                        "unchanged": True,
                        "is_host": is_host,
                        "my_seat": my_seat,
                        "game_id": self.app.game_id,
                        "sync_seq": self.app.state_seq,
                        "version": self.app.game.version,
                        "seats": self.app.public_seats(seat_token),
                        "chat": list(self.app.chat_messages),
                        "new_emotes": new_emotes,
                    })
                payload = self.app.snapshot_payload()
                payload["ok"] = True
                payload["is_host"] = is_host
                payload["my_seat"] = my_seat
                payload["seats"] = self.app.public_seats(seat_token)
                payload["new_emotes"] = new_emotes
                return self._json(payload)
        if path == "/api/lan-info":
            port = self.server.server_address[1]
            host_bind = self.server.server_address[0]
            lan_ip = _detect_lan_ip()
            lan_enabled = host_bind in ("0.0.0.0", "::", "") or host_bind == lan_ip
            lan_url = f"http://{lan_ip}:{port}/?join=1"
            seat_token = self.headers.get("X-Seat-Token") or ""
            with self.app.lock:
                my_seat = self.app.seat_for_token(seat_token)
                seats = self.app.public_seats(seat_token)
                pub = self.app.public_url
                t_status = self.app.tunnel_status
            join_url = f"{pub}/?join=1" if pub else lan_url
            return self._json({
                "ok": True,
                "is_host": self._is_host_request(),
                "my_seat": my_seat,
                "lan_enabled": bool(lan_enabled or pub),
                "public_enabled": bool(pub),
                "tunnel_status": t_status,
                "public_url": f"{pub}/?join=1" if pub else None,
                "lan_ip": lan_ip,
                "port": port,
                "lan_url": join_url,
                "local_lan_url": lan_url,
                "seats": seats,
            })
        if path == "/api/events":
            qs = parse_qs(urlparse(self.path).query)
            sse_token = (qs.get("token", [""])[0] or self.headers.get("X-Seat-Token") or "").strip()
            if sse_token:
                with self.app.lock:
                    self.app.touch_token(sse_token)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache, no-transform")
            self.send_header("Connection", "keep-alive")
            self.send_header("Transfer-Encoding", "chunked")
            self.send_header("Content-Encoding", "identity")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()

            def _write_chunk(raw: bytes) -> None:
                if not raw:
                    return
                self.wfile.write(f"{len(raw):x}\r\n".encode("ascii") + raw + b"\r\n")
                self.wfile.flush()

            q = self.app.subscribe_sse()
            try:
                _write_chunk(b":" + (b" " * 2048) + b"\nretry: 2000\n: connected\n\n")
                while True:
                    try:
                        msg = q.get(timeout=15)
                        _write_chunk(msg.encode("utf-8"))
                    except queue.Empty:
                        if sse_token:
                            with self.app.lock:
                                self.app.touch_token(sse_token)
                        _write_chunk(b": keepalive\n\n")
            except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError, OSError):
                self.close_connection = True
            finally:
                self.app.unsubscribe_sse(q)
            return
        if path == "/api/slots":
            with self.app.lock:
                slots = self.app.list_slots()
            return self._json({"ok": True, "slots": slots})
        if path == "/api/save":
            with self.app.lock:
                if self.app.game is None:
                    return self._error("no_game", 404)
                text = self.app.store.export_text(self.app.game)
            body = text.encode("utf-8")
            return self._send(
                200,
                "application/json; charset=utf-8",
                body,
                {"Content-Disposition": 'attachment; filename="monopoly-save.json"'},
            )
        if path == "/favicon.ico":
            return self._send(204, "image/x-icon", b"")
        return self._send(404, "text/plain; charset=utf-8", b"Not Found")

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        try:
            if path == "/api/rooms":
                # Drain any request body so HTTP/1.1 keep-alive socket stays clean
                try:
                    cl = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    cl = 0
                if 0 < cl <= MAX_BODY:
                    self.rfile.read(cl)
                if not self.rooms.cloud_mode:
                    return self._json({
                        "ok": True,
                        "room_code": "",
                        "host_token": "",
                        "cloud_mode": False,
                    })
                room = self.rooms.create_room()
                return self._json({
                    "ok": True,
                    "room_code": room.room_code,
                    "host_token": room.host_token,
                    "cloud_mode": True,
                })
            # All other POST API routes are room-scoped
            if path.startswith("/api/"):
                room = self._resolve_room()
                if room is None:
                    return self._error("room_not_found", 404)
                self.app = room
            if path == "/api/new-game":
                if not self._is_host_request():
                    return self._error("host_only", 403)
                try:
                    body = self._read_json()
                except GameError:
                    return self._error("bad_request", 400)
                if not isinstance(body, dict):
                    return self._error("bad_request", 400)
                with self.app.lock:
                    payload = self.app.new_game(body)
                payload["ok"] = True
                return self._json(payload)
            if path == "/api/action":
                try:
                    body = self._read_json()
                except GameError:
                    return self._error("bad_request", 400)
                if not isinstance(body, dict):
                    return self._error("bad_request", 400)
                seat_token = self.headers.get("X-Seat-Token") or ""
                with self.app.lock:
                    payload = self.app.action(body, seat_token=seat_token)
                payload["ok"] = True
                return self._json(payload)
            if path == "/api/seat/claim":
                try:
                    body = self._read_json()
                except GameError:
                    return self._error("bad_request", 400)
                if not isinstance(body, dict) or "player" not in body:
                    return self._error("bad_request", 400)
                seat_token = self.headers.get("X-Seat-Token") or str(body.get("token") or "")
                with self.app.lock:
                    res = self.app.claim_seat(
                        int(body["player"]),
                        str(body.get("label") or ""),
                        seat_token,
                        custom_name=str(body.get("name") or ""),
                        token_icon=str(body.get("icon") or ""),
                    )
                res["ok"] = True
                return self._json(res)
            if path == "/api/seat/release":
                try:
                    body = self._read_json()
                except GameError:
                    return self._error("bad_request", 400)
                if not isinstance(body, dict) or "player" not in body:
                    return self._error("bad_request", 400)
                seat_token = self.headers.get("X-Seat-Token") or str(body.get("token") or "")
                want_force = bool(body.get("force"))
                if want_force and not self._is_host_request():
                    return self._error("host_only", 403)
                with self.app.lock:
                    res = self.app.release_seat(int(body["player"]), seat_token, force=want_force)
                res["ok"] = True
                return self._json(res)
            if path == "/api/emote":
                try:
                    body = self._read_json()
                except GameError:
                    return self._error("bad_request", 400)
                if not isinstance(body, dict) or not body.get("emote"):
                    return self._error("bad_request", 400)
                seat_token = self.headers.get("X-Seat-Token") or ""
                p_idx = body.get("player")
                if p_idx is not None:
                    try:
                        p_idx = int(p_idx)
                    except (TypeError, ValueError):
                        p_idx = None
                with self.app.lock:
                    item = self.app.push_emote(str(body["emote"]), seat_token=seat_token, player_idx=p_idx)
                return self._json({"ok": True, "emote": item})
            if path == "/api/chat":
                try:
                    body = self._read_json()
                except GameError:
                    return self._error("bad_request", 400)
                if not isinstance(body, dict) or not str(body.get("text") or "").strip():
                    return self._error("bad_request", 400)
                seat_token = self.headers.get("X-Seat-Token") or ""
                p_idx = body.get("player")
                if p_idx is not None:
                    try:
                        p_idx = int(p_idx)
                    except (TypeError, ValueError):
                        p_idx = None
                is_host = self._is_host_request()
                with self.app.lock:
                    item = self.app.push_chat(str(body["text"]), seat_token=seat_token, player_idx=p_idx, is_host=is_host)
                return self._json({"ok": True, "message": item})
            if path == "/api/slots/save":
                if not self._is_host_request():
                    return self._error("host_only", 403)
                try:
                    body = self._read_json()
                except GameError:
                    return self._error("bad_request", 400)
                if not isinstance(body, dict) or "slot" not in body:
                    return self._error("bad_request", 400)
                try:
                    slot = int(body["slot"])
                except (TypeError, ValueError):
                    return self._error("bad_request", 400)
                with self.app.lock:
                    slots = self.app.save_slot(slot, str(body.get("name") or ""))
                return self._json({"ok": True, "slots": slots})
            if path == "/api/slots/load":
                if not self._is_host_request():
                    return self._error("host_only", 403)
                try:
                    body = self._read_json()
                except GameError:
                    return self._error("bad_request", 400)
                if not isinstance(body, dict) or "slot" not in body:
                    return self._error("bad_request", 400)
                try:
                    slot = int(body["slot"])
                except (TypeError, ValueError):
                    return self._error("bad_request", 400)
                with self.app.lock:
                    payload = self.app.load_slot(slot)
                payload["ok"] = True
                return self._json(payload)
            if path == "/api/slots/delete":
                if not self._is_host_request():
                    return self._error("host_only", 403)
                try:
                    body = self._read_json()
                except GameError:
                    return self._error("bad_request", 400)
                if not isinstance(body, dict) or "slot" not in body:
                    return self._error("bad_request", 400)
                try:
                    slot = int(body["slot"])
                except (TypeError, ValueError):
                    return self._error("bad_request", 400)
                with self.app.lock:
                    slots = self.app.delete_slot(slot)
                return self._json({"ok": True, "slots": slots})
            if path == "/api/import":
                if not self._is_host_request():
                    return self._error("host_only", 403)
                try:
                    body = self._read_json()
                except GameError:
                    return self._error("bad_request", 400)
                with self.app.lock:
                    payload = self.app.import_save(body)
                payload["ok"] = True
                return self._json(payload)
        except GameError as exc:
            return self._error(exc.code)
        except SaveError as exc:
            return self._error(exc.code)
        return self._send(404, "text/plain; charset=utf-8", b"Not Found")

    # -- static ----------------------------------------------------------
    def _static(self, rel: str) -> None:
        rel = rel.replace("\\", "/")
        if not rel or rel.startswith("/") or ".." in rel.split("/"):
            return self._send(404, "text/plain; charset=utf-8", b"Not Found")
        target = (WEB_DIR / rel).resolve()
        try:
            target.relative_to(WEB_DIR)
        except ValueError:
            return self._send(404, "text/plain; charset=utf-8", b"Not Found")
        if not target.is_file():
            return self._send(404, "text/plain; charset=utf-8", b"Not Found")
        ctype, _ = mimetypes.guess_type(str(target))
        if target.suffix.lower() in (".js", ".mjs"):
            ctype = "application/javascript"
        elif target.suffix.lower() == ".css":
            ctype = "text/css"
        elif ctype is None:
            ctype = "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json", "image/svg+xml"):
            ctype += "; charset=utf-8"
        try:
            body = target.read_bytes()
        except OSError:
            return self._send(404, "text/plain; charset=utf-8", b"Not Found")
        return self._send(200, ctype, body)


def _find_cloudflared() -> str | None:
    local_candidates = [
        ROOT / "cloudflared.exe",
        ROOT / "cloudflared",
        Path(r"C:\Program Files (x86)\cloudflared\cloudflared.exe"),
        Path(r"C:\Program Files\cloudflared\cloudflared.exe"),
    ]
    for cand in local_candidates:
        if cand.is_file():
            return str(cand)
    return shutil.which("cloudflared")


def _start_cloudflare_tunnel(app: App, port: int) -> subprocess.Popen[str] | None:
    exe = _find_cloudflared()
    if not exe:
        app.tunnel_status = "error"
        print("[Public Tunnel] cloudflared not found. Place cloudflared.exe next to server.py or install cloudflared.")
        return None
    app.tunnel_status = "starting"
    print("[Public Tunnel] Starting Cloudflare Quick Tunnel...")
    proc = subprocess.Popen(
        [exe, "tunnel", "--url", f"http://127.0.0.1:{port}", "--protocol", "http2", "--no-autoupdate"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    url_re = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")

    def _reader() -> None:
        assert proc.stdout is not None
        tail: list[str] = []
        for line in proc.stdout:
            s = line.strip()
            if s:
                tail.append(s)
                if len(tail) > 8:
                    tail.pop(0)
            m = url_re.search(line)
            if m and not app.public_url:
                app.public_url = m.group(0)
                app.tunnel_status = "ready"
                print("")
                print("==========================================================")
                print("  公网联机链接 (手机/iPad 任意网络可打开):")
                print(f"  {app.public_url}/?join=1")
                print("==========================================================")
                print("")
        if not app.public_url:
            app.tunnel_status = "error"
            print("[Public Tunnel] Cloudflare Tunnel 未能生成公网链接（可能是网络或防火墙拦截）。")
            for t in tail[-4:]:
                print(f"  cloudflared: {t}")

    threading.Thread(target=_reader, daemon=True).start()
    return proc


class _MonopolyHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, server_address: tuple[str, int], handler_cls: type[BaseHTTPRequestHandler]):
        self._stop_event = threading.Event()
        super().__init__(server_address, handler_cls)

    def server_close(self) -> None:
        self._stop_event.set()
        super().server_close()


def make_server(
    host: str,
    port: int,
    save_path: Path,
    verbose: bool = False,
    cloud: bool = False,
) -> ThreadingHTTPServer:
    manager = RoomManager(save_path, cloud_mode=cloud)

    class BoundHandler(Handler):
        pass

    BoundHandler.rooms = manager
    BoundHandler.app = manager.default_room
    httpd = _MonopolyHTTPServer((host, port), BoundHandler)
    httpd.verbose = verbose
    httpd.rooms = manager  # type: ignore[attr-defined]
    httpd.app = manager.default_room  # type: ignore[attr-defined]

    def _timer_watchdog() -> None:
        tick = 0
        while not httpd._stop_event.wait(0.25):
            tick += 1
            try:
                manager.check_all_timeouts()
                if cloud and tick % 240 == 0:
                    manager.prune_idle_rooms()
            except Exception:
                pass

    threading.Thread(target=_timer_watchdog, daemon=True).start()
    return httpd


def main(argv: list[str] | None = None) -> int:
    env_cloud = (
        os.environ.get("MONOPOLY_CLOUD", "").lower() in ("1", "true", "yes")
        or bool(os.environ.get("SPACE_ID"))
    )
    default_port = int(os.environ.get("PORT", "7860" if env_cloud else "8765"))
    parser = argparse.ArgumentParser(description="Monopoly local / cloud web app")
    parser.add_argument("--host", default="127.0.0.1", help="bind address (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=default_port, help="port (default 8765, or $PORT / 7860 in cloud)")
    parser.add_argument("--save", default=str(DEFAULT_SAVE), help="path of the autosave file")
    parser.add_argument("--verbose", action="store_true", help="log HTTP requests")
    parser.add_argument("--no-browser", action="store_true", help="do not open the browser automatically")
    parser.add_argument("--lan", action="store_true", help="bind to 0.0.0.0 so phones/devices on the same Wi-Fi can join")
    parser.add_argument("--public", action="store_true", help="also start a Cloudflare Quick Tunnel for cross-network phone/iPad play")
    parser.add_argument("--cloud", action="store_true", default=env_cloud, help="enable multi-room cloud mode (4-digit room codes + host tokens)")
    args = parser.parse_args(argv)

    is_cloud = bool(args.cloud)
    bind_host = "0.0.0.0" if (args.lan or is_cloud) else args.host
    port = args.port
    httpd = None
    max_attempts = 1 if is_cloud else 20
    for candidate in range(port, port + max_attempts):
        try:
            httpd = make_server(bind_host, candidate, Path(args.save), args.verbose, cloud=is_cloud)
            port = candidate
            break
        except OSError:
            continue
    if httpd is None:
        raise OSError(f"Could not bind port {args.port}")
    local_url = f"http://127.0.0.1:{port}/"
    if is_cloud:
        print(f"Monopoly Cloud Multi-Room Server listening on 0.0.0.0:{port}")
    else:
        print(f"Monopoly is running at {local_url}")
    if (args.lan or bind_host == "0.0.0.0") and not is_cloud:
        lan_ip = _detect_lan_ip()
        print(f"LAN multiplayer URL (same Wi-Fi): http://{lan_ip}:{port}/?join=1")
    url = local_url
    print("Press Ctrl+C to stop.")
    if not args.no_browser and not is_cloud:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    tunnel_proc = None
    if args.public:
        tunnel_proc = _start_cloudflare_tunnel(httpd.app, port)  # type: ignore[attr-defined]
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping...")
    finally:
        if tunnel_proc is not None:
            try:
                tunnel_proc.terminate()
            except OSError:
                pass
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
