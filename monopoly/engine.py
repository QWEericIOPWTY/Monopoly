"""Core Monopoly rules engine (standard library only).

The engine is a single state machine.  All game flow is driven through
``Game.apply_action``; display text lives in ``web/i18n.json`` and events are
stored as structured ``{type, params}`` records so the web client can render
them in the currently selected language.
"""
from __future__ import annotations

import copy
import math
import random
from typing import Any

from .board import (
    BOARD,
    GROUPS,
    GROUP_BROWN,
    GROUP_LIGHTBLUE,
    GROUP_RAILROAD,
    GROUP_UTILITY,
    PROPERTY_INDEXES,
    STREET_GROUPS,
    Space,
)
from .cards import CARD_BY_ID, initial_deck
from .models import Player, PropertyState
from .world_events import (
    BOARD_SIDES,
    VALID_WORLD_EVENTS,
    WORLD_EVENT_BY_ID,
    WORLD_EVENT_DEFS,
    WORLD_EVENT_FREQUENCIES,
)
from .stocks import (
    STOCK_BUY_SLIPPAGE,
    STOCK_BY_ID,
    STOCK_CARD_IMPACTS,
    STOCK_CROWDED_BUYERS,
    STOCK_DEFS,
    STOCK_DIVIDEND_INTERVAL,
    STOCK_EMERGENCY_SELL_PCT,
    STOCK_EVENT_IMPACTS,
    STOCK_FORECAST_PREMIUM_PCT,
    STOCK_HISTORY_LIMIT,
    STOCK_IDS,
    STOCK_INITIAL_PRICE,
    STOCK_LONG_TERM_DIV_MULT,
    STOCK_LONG_TERM_ROUNDS,
    STOCK_MAX_PRICE,
    STOCK_MAX_SHARES,
    STOCK_MAX_TOTAL_SHARES,
    STOCK_MIN_PRICE,
    STOCK_RAILROAD_DIV_BONUS,
    STOCK_SHORT_TERM_ROUNDS,
    STOCK_SHORT_TERM_TAX_PCT,
    STOCK_UTILITY_DIV_BONUS,
)

PASS_GO_BONUS = 200
EXACT_GO_BONUS = 300
JAIL_FINE = 50
START_HOUSES = 32
START_HOTELS = 12
MAX_CHAIN = 10
PROPERTY_UPKEEP_INTERVAL = 5
PROPERTY_UPKEEP_PCT = 15
BANKRUPTCY_UNOWNED_COMP_PCT = 25
BANKRUPTCY_UNOWNED_PAYOUT_CAP = 600

#: Feature flags per rule mode (see DESIGN.md section 3).
MODE_FEATURES: dict[str, dict[str, bool]] = {
    "simple": {
        "assets": False,          # build / sell / mortgage / unmortgage
        "even_build": False,
        "bank_limit": False,
        "full_decks": False,
        "unmortgage_interest": False,
    },
    "standard": {
        "assets": True,
        "even_build": True,
        "bank_limit": False,
        "full_decks": True,
        "unmortgage_interest": False,
    },
    "full": {
        "assets": True,
        "even_build": True,
        "bank_limit": True,
        "full_decks": True,
        "unmortgage_interest": True,
    },
}

VALID_THEMES = ("us", "china", "europe")

FREE_PARKING_POOL_CAP = 350
TURN_ORDER_CASH_BONUS = (0, 50, 120, 200)
HIGH_RENT_SHIELD_THRESHOLD = 300
UTILITY_BUILD_HOUSE_PCT = 20
UTILITY_BUILD_HOTEL_PCT = 25
RAILROAD_TRANSFER_FEE = 50
MAX_TRADE_RENT_FREE = 10

DEFAULT_HOUSE_RULES: dict[str, bool] = {
    "auctions": False,
    "early_auction": False,
    "free_parking_jackpot": False,
    "double_go": False,
    "quick_start": False,
    "bankruptcy_unowned": False,
    "rank_balance": False,
    "stock_market": False,
}

DECISION_PHASES = ("awaiting_roll", "awaiting_jail_choice", "awaiting_buy", "awaiting_turn_end")

ACTION_TYPES = (
    "roll",
    "roll_jail",
    "buy",
    "skip_buy",
    "pay_bail",
    "use_jail_card",
    "build",
    "sell_building",
    "mortgage",
    "unmortgage",
    "end_turn",
    "declare_bankruptcy",
    "forfeit_property",
    "propose_trade",
    "accept_trade",
    "reject_trade",
    "cancel_trade",
    "counter_trade",
    "bid",
    "pass_auction",
    "start_property_auction",
    "buy_stock",
    "sell_stock",
    "railroad_transfer",
)


def _normalize_house_rules(raw: dict[str, Any] | None) -> dict[str, bool]:
    rules = dict(DEFAULT_HOUSE_RULES)
    if isinstance(raw, dict):
        for k in DEFAULT_HOUSE_RULES:
            if k in raw:
                rules[k] = bool(raw[k])
    return rules


class GameError(Exception):
    """Raised when an action is not allowed; the state is left untouched."""

    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code


def round_10(value: int) -> int:
    """Round 10% of ``value`` half-up to an integer dollar amount."""
    return (value * 10 + 50) // 100


def round_up_5(value: int) -> int:
    """Round a positive integer dollar amount up to the nearest multiple of $5."""
    if value <= 0:
        return 0
    return ((value + 4) // 5) * 5


class Game:
    def __init__(
        self,
        players: list[dict[str, Any]],
        mode: str = "standard",
        starting_cash: int = 1500,
        round_limit: int = 50,
        rng: random.Random | None = None,
        house_rules: dict[str, Any] | None = None,
        theme: str = "us",
        turn_timer: int = 0,
        world_events: str = "off",
        roll_for_order: bool = False,
    ):
        if mode not in MODE_FEATURES:
            raise GameError("invalid_mode")
        if not 2 <= len(players) <= 4:
            raise GameError("invalid_players")
        if starting_cash <= 0:
            raise GameError("invalid_cash")
        if round_limit <= 0:
            raise GameError("invalid_round_limit")

        self.mode = mode
        self.features = MODE_FEATURES[mode]
        self.starting_cash = int(starting_cash)
        self.round_limit = int(round_limit)
        self.rng = rng if rng is not None else random.Random()

        normalized_players: list[dict[str, Any]] = []
        for i, p in enumerate(players):
            name = str(p.get("name") or f"P{i + 1}").strip()[:24] or f"P{i + 1}"
            color = str(p.get("color") or DEFAULT_COLORS[i % len(DEFAULT_COLORS)])
            is_ai = bool(p.get("is_ai", False))
            ai_level = str(p.get("ai_level") or "smart")
            if ai_level not in ("casual", "smart"):
                ai_level = "smart"
            normalized_players.append({
                "name": name,
                "color": color,
                "is_ai": is_ai,
                "ai_level": ai_level,
            })

        self.order_rolls: list[dict[str, Any]] = []
        if roll_for_order and len(normalized_players) >= 2:
            normalized_players, self.order_rolls = self._roll_turn_order(normalized_players)

        self.players: list[Player] = [
            Player(
                index=i,
                name=p["name"],
                color=p["color"],
                cash=self.starting_cash,
                is_ai=bool(p.get("is_ai", False)),
                ai_level=str(p.get("ai_level") or "smart"),
            )
            for i, p in enumerate(normalized_players)
        ]

        self.props: dict[int, PropertyState] = {i: PropertyState() for i in PROPERTY_INDEXES}
        self.bank_houses = START_HOUSES
        self.bank_hotels = START_HOTELS

        basic = not self.features["full_decks"]
        chance = initial_deck("chance", basic)
        community = initial_deck("community", basic)
        self.rng.shuffle(chance)
        self.rng.shuffle(community)
        self.decks: dict[str, list[str]] = {"chance": chance, "community": community}

        self.current = 0
        self.phase = "awaiting_roll"
        self.round_number = 1
        self.round_pending: list[int] = list(range(len(self.players)))
        self.doubles_count = 0
        self.last_roll: dict[str, Any] | None = None
        self.buy_space: int | None = None
        self.continuations: list[dict[str, Any]] = []
        self._resume_phase: str | None = None
        self.events: list[dict[str, Any]] = []
        self.next_event_seq = 1
        self.version = 0
        self.winner: int | None = None
        self.ranking: list[dict[str, Any]] = []
        self.theme: str = theme if theme in VALID_THEMES else "us"
        self.house_rules: dict[str, bool] = _normalize_house_rules(house_rules)
        self.turn_timer: int = int(turn_timer) if int(turn_timer or 0) in (0, 30, 60) else 0
        self.world_events: str = world_events if world_events in VALID_WORLD_EVENTS else "off"
        self.pending_world_event: dict[str, Any] | None = None
        self.active_world_event: dict[str, Any] | None = None
        self.last_world_event_settlement: dict[str, Any] | None = None
        self.world_event_history: list[str] = []
        self.world_event_neg_streak: int = 0
        self.next_world_event_round: int = 0
        if self.world_events in WORLD_EVENT_FREQUENCIES:
            _, _, first_min, first_max, _ = WORLD_EVENT_FREQUENCIES[self.world_events]
            self.next_world_event_round = self.rng.randint(first_min, first_max)
        self.free_parking_pool: int = 0
        self.pending_trade: dict[str, Any] | None = None
        self.auction: dict[str, Any] | None = None
        self.player_auctions_this_turn: int = 0
        self.stocks: dict[str, dict[str, Any]] = self._initial_stocks()
        self.stock_holdings: dict[int, dict[str, int]] = {
            i: {sid: 0 for sid in STOCK_IDS} for i in range(len(self.players))
        }
        self.stock_cost_basis: dict[int, dict[str, int]] = {
            i: {sid: 0 for sid in STOCK_IDS} for i in range(len(self.players))
        }
        self.stock_buy_rounds: dict[int, dict[str, list[int]]] = {
            i: {sid: [] for sid in STOCK_IDS} for i in range(len(self.players))
        }
        self.stock_bought_this_turn: list[str] = []
        self.built_spaces_this_turn: list[int] = []
        self.railroad_transferred_this_turn: bool = False
        self.rent_free_passes: dict[str, int] = {}
        self.stock_trades_this_turn: int = 0
        self._round_buildings_delta: int = 0
        self._round_oil_strike: bool = False
        self._last_triggered_event_id: str | None = None
        self.last_stock_driver: dict[str, Any] | None = None
        self.net_worth_history: list[dict[str, Any]] = []

        if self.house_rules["quick_start"]:
            streets = [i for i in PROPERTY_INDEXES if BOARD[i].kind == "street"]
            self.rng.shuffle(streets)
            for p in self.players:
                for _ in range(2):
                    if not streets:
                        break
                    idx = streets.pop(0)
                    self.props[idx].owner = p.index
                    self._emit("quick_start_dealt", {"player": p.index, "space": idx})

        turn_bonuses: list[tuple[int, int]] = []
        if roll_for_order and not self.house_rules["early_auction"]:
            for i, p in enumerate(self.players):
                bonus = TURN_ORDER_CASH_BONUS[i] if i < len(TURN_ORDER_CASH_BONUS) else TURN_ORDER_CASH_BONUS[-1]
                if bonus > 0:
                    p.cash += bonus
                    turn_bonuses.append((p.index, bonus))

        self._record_net_worth_snapshot(0)
        if self.order_rolls:
            self._emit("turn_order_rolled", {
                "order": " → ".join(p.name for p in self.players),
                "rounds": self.order_rolls,
            })
        for pidx, bonus in turn_bonuses:
            self._emit("turn_order_bonus", {"player": pidx, "amount": bonus})
        self._emit("round_start", {"round": 1})
        self._begin_turn()

    def _roll_turn_order(self, candidates: list[dict[str, str]]) -> tuple[list[dict[str, str]], list[dict[str, Any]]]:
        """Determine starting turn order via 2d6 roll-off; tied subsets re-roll among themselves."""
        rounds_log: list[dict[str, Any]] = []

        def _rank_group(group: list[dict[str, str]], is_tiebreak: bool, depth: int) -> list[dict[str, str]]:
            if len(group) <= 1:
                return list(group)
            if depth > 20:
                return list(group)
            entries: list[tuple[int, int, int, dict[str, str]]] = []
            roll_records: list[dict[str, Any]] = []
            for p in group:
                d1, d2 = self._roll_dice()
                tot = d1 + d2
                entries.append((tot, d1, d2, p))
                roll_records.append({"name": p["name"], "color": p["color"], "dice": [d1, d2], "total": tot})
            rounds_log.append({
                "round": len(rounds_log) + 1,
                "is_tiebreak": is_tiebreak,
                "rolls": roll_records,
            })
            # Bucket by total descending; only tied buckets re-roll
            buckets: dict[int, list[dict[str, str]]] = {}
            for tot, _, _, p in entries:
                buckets.setdefault(tot, []).append(p)
            ordered: list[dict[str, str]] = []
            for tot in sorted(buckets.keys(), reverse=True):
                sub = buckets[tot]
                if len(sub) > 1:
                    ordered.extend(_rank_group(sub, True, depth + 1))
                else:
                    ordered.extend(sub)
            return ordered

        final_order = _rank_group(candidates, False, 0)
        return final_order, rounds_log

    # ------------------------------------------------------------------
    # Events & helpers
    # ------------------------------------------------------------------
    def _emit(self, event_type: str, params: dict[str, Any]) -> None:
        self.events.append({"seq": self.next_event_seq, "type": event_type, "params": params})
        self.next_event_seq += 1

    def _roll_dice(self) -> tuple[int, int]:
        return self.rng.randint(1, 6), self.rng.randint(1, 6)

    def _alive_indexes(self) -> list[int]:
        return [p.index for p in self.players if p.alive]

    def _opponents_in_order(self, player_idx: int) -> list[int]:
        result = []
        for step in range(1, len(self.players)):
            cand = (player_idx + step) % len(self.players)
            if self.players[cand].alive:
                result.append(cand)
        return result

    def _next_alive_after(self, idx: int) -> int | None:
        for step in range(1, len(self.players) + 1):
            cand = (idx + step) % len(self.players)
            if self.players[cand].alive:
                return cand
        return None

    def _owns_group(self, owner: int | None, group: str) -> bool:
        if owner is None:
            return False
        return all(self.props[i].owner == owner for i in GROUPS[group])

    def _group_has_mortgage(self, group: str) -> bool:
        return any(self.props[i].mortgaged for i in GROUPS[group])

    def _active_event_id(self) -> str | None:
        return str(self.active_world_event["id"]) if self.active_world_event else None

    def _build_cost(self, space_idx: int) -> int:
        sp = BOARD[space_idx]
        cost = sp.house_cost
        ev_id = self._active_event_id()
        if ev_id == "construction_boom":
            return cost // 2
        if ev_id == "urban_renewal" and sp.group in (GROUP_BROWN, GROUP_LIGHTBLUE):
            return cost // 2
        return cost

    def _mortgage_payout(self, space_idx: int) -> int:
        sp = BOARD[space_idx]
        if self._active_event_id() == "ecb_rate_cut":
            return (sp.price * 60) // 100
        return sp.mortgage_value

    def _redeem_cost(self, space_idx: int) -> int:
        sp = BOARD[space_idx]
        base = sp.mortgage_value
        if self._active_event_id() == "ecb_rate_cut":
            return base
        if self.features["unmortgage_interest"]:
            return base + round_10(base)
        return base

    def _is_rent_waived_by_event(self, space_idx: int, owner: int) -> bool:
        ev = self.active_world_event
        if not ev:
            return False
        ev_id = ev["id"]
        params = ev.get("params") or {}
        sp = BOARD[space_idx]
        if ev_id == "antitrust_audit":
            return sp.group == params.get("group") and owner == params.get("target_player")
        if ev_id == "blizzard":
            return sp.kind in ("railroad", "utility") or (31 <= space_idx <= 39)
        return False

    def _compute_rent(
        self,
        space_idx: int,
        owner: int,
        mult: int = 1,
        utility_total: int | None = None,
        utility_x10: bool = False,
    ) -> int:
        sp = BOARD[space_idx]
        st = self.props[space_idx]
        if st.mortgaged or self._is_rent_waived_by_event(space_idx, owner):
            return 0
        rent = 0
        if sp.kind == "street":
            base = sp.rent[st.houses]
            if st.houses == 0 and self._owns_group(owner, sp.group) and not self._group_has_mortgage(sp.group):
                base *= 2
            rent = base * mult
        elif sp.kind == "railroad":
            count = sum(1 for i in GROUPS[GROUP_RAILROAD] if self.props[i].owner == owner)
            rent = 25 * (2 ** max(0, count - 1)) * mult
        elif sp.kind == "utility":
            if utility_x10:
                rent = 10 * (utility_total or 0)
            else:
                count = sum(1 for i in GROUPS[GROUP_UTILITY] if self.props[i].owner == owner)
                total = self.last_roll["total"] if self.last_roll else 7
                rent = (10 if count >= 2 else 4) * total * mult
        if rent <= 0:
            return 0
        ev = self.active_world_event
        if ev:
            ev_id = ev["id"]
            params = ev.get("params") or {}
            if ev_id == "spring_festival_rush" and sp.kind == "railroad":
                rent *= 2
            elif ev_id == "urban_renewal" and sp.group in (GROUP_BROWN, GROUP_LIGHTBLUE):
                rent *= 2
            elif ev_id == "world_expo" and space_idx == params.get("space"):
                rent *= 3
            elif ev_id == "financial_crisis":
                rent = max(1, (rent * 70 + 50) // 100)
            elif ev_id == "rent_cap":
                rent = min(rent, 180)
        return rent

    @staticmethod
    def _initial_stocks() -> dict[str, dict[str, Any]]:
        return {
            s["id"]: {
                "price": int(s["initial_price"]),
                "prev_price": int(s["initial_price"]),
                "history": [int(s["initial_price"])],
                "round_buyers": 0,
                "round_buyer_ids": [],
            }
            for s in STOCK_DEFS
        }

    def _stock_market_enabled(self) -> bool:
        return bool(self.house_rules.get("stock_market"))

    def _is_forecast_bullish(self, stock_id: str) -> bool:
        if not self.pending_world_event:
            return False
        pid = str(self.pending_world_event.get("id") or "")
        impacts = STOCK_EVENT_IMPACTS.get(pid)
        if not impacts or stock_id not in impacts:
            return False
        lo, hi = impacts[stock_id]
        return (lo + hi) > 0

    def _ensure_stock_lots(self, player_idx: int, stock_id: str) -> list[int]:
        holdings = self.stock_holdings.setdefault(player_idx, {sid: 0 for sid in STOCK_IDS})
        held = max(0, int(holdings.get(stock_id, 0)))
        p_lots = self.stock_buy_rounds.setdefault(player_idx, {sid: [] for sid in STOCK_IDS})
        lots = p_lots.setdefault(stock_id, [])
        if len(lots) < held:
            seasoned_round = self.round_number - STOCK_SHORT_TERM_ROUNDS - 1
            lots[:0] = [seasoned_round] * (held - len(lots))
        elif len(lots) > held:
            del lots[: len(lots) - held]
        return lots

    def _stock_buy_price(self, stock_id: str) -> int:
        st = self.stocks[stock_id]
        base = int(st["price"])
        if self._is_forecast_bullish(stock_id):
            base = int(round(base * (100 + STOCK_FORECAST_PREMIUM_PCT) / 100.0))
        return base + int(st.get("round_buyers", 0)) * STOCK_BUY_SLIPPAGE

    def _stock_sell_unit_price(self, stock_id: str, emergency: bool = False, short_term: bool = False) -> int:
        price = int(self.stocks[stock_id]["price"])
        if emergency and short_term:
            pct = min(STOCK_EMERGENCY_SELL_PCT, 100 - STOCK_SHORT_TERM_TAX_PCT)
            return max(1, (price * pct + 50) // 100)
        if emergency:
            return max(1, (price * STOCK_EMERGENCY_SELL_PCT + 50) // 100)
        if short_term:
            return max(1, (price * (100 - STOCK_SHORT_TERM_TAX_PCT) + 50) // 100)
        return price

    def _stock_sell_price(self, stock_id: str, emergency: bool = False, actor: int | None = None) -> int:
        is_st = False
        if actor is not None:
            lots = self._ensure_stock_lots(actor, stock_id)
            if lots and (self.round_number - lots[0]) <= STOCK_SHORT_TERM_ROUNDS:
                is_st = True
        return self._stock_sell_unit_price(stock_id, emergency=emergency, short_term=is_st)

    def _stock_value(self, player_idx: int) -> int:
        if not self._stock_market_enabled():
            return 0
        holdings = self.stock_holdings.get(player_idx) or {}
        return sum(int(qty) * int(self.stocks[sid]["price"]) for sid, qty in holdings.items() if qty > 0 and sid in self.stocks)

    def _net_worth(self, player_idx: int) -> int:
        p = self.players[player_idx]
        total = p.cash
        for i in PROPERTY_INDEXES:
            st = self.props[i]
            if st.owner != player_idx:
                continue
            sp = BOARD[i]
            total += sp.price
            total += st.houses * sp.house_cost
            if st.mortgaged:
                total -= self._redeem_cost(i)
        total += self._stock_value(player_idx)
        return total

    def _property_total(self, player_idx: int) -> int:
        return sum(BOARD[i].price for i in PROPERTY_INDEXES if self.props[i].owner == player_idx)

    def _building_total(self, player_idx: int) -> int:
        return sum(self.props[i].houses * BOARD[i].house_cost for i in PROPERTY_INDEXES if self.props[i].owner == player_idx)

    def _board_economy_scale(self) -> float:
        alive = self._alive_indexes()
        if not alive or self.starting_cash <= 0:
            return 1.0
        avg_nw = sum(self._net_worth(i) for i in alive) / len(alive)
        return max(1.0, min(3.0, avg_nw / float(self.starting_cash)))

    @staticmethod
    def _round_to_10(value: float) -> int:
        return max(10, int(round(value / 10.0)) * 10)

    def _resolve_card_amount(self, player_idx: int, effect: str, params: dict[str, Any]) -> int:
        if effect == "bank_money":
            base = int(params["amount"])
            if base >= 0:
                return self._round_to_10(base * self._board_economy_scale())
            pct = int(params.get("pct", 0) or 0)
            if pct > 0:
                nw = max(0, self._net_worth(player_idx))
                lo = int(params.get("min", abs(base)))
                hi = int(params.get("max", lo * 5))
                return -max(lo, min(hi, self._round_to_10(nw * pct / 100.0)))
            return -self._round_to_10(abs(base) * self._board_economy_scale())
        if effect in ("pay_each_player", "collect_from_each_player"):
            base = int(params["amount"])
            return self._round_to_10(base * self._board_economy_scale())
        return 0

    # ------------------------------------------------------------------
    # Turn flow
    # ------------------------------------------------------------------
    def _begin_turn(self) -> None:
        p = self.players[self.current]
        self.doubles_count = 0
        self.buy_space = None
        self.player_auctions_this_turn = 0
        self.stock_trades_this_turn = 0
        self.stock_bought_this_turn = []
        self.built_spaces_this_turn = []
        self.railroad_transferred_this_turn = False
        self._emit("turn_start", {"player": self.current})
        self.phase = "awaiting_jail_choice" if p.in_jail else "awaiting_roll"

    def _check_game_end(self) -> bool:
        if self.phase == "game_over":
            return True
        alive = self._alive_indexes()
        if len(alive) <= 1:
            self._game_over(alive[0] if alive else None, "last_alive")
            return True
        return False

    def _record_net_worth_snapshot(self, round_num: int) -> None:
        values = [self._net_worth(p.index) if p.alive else 0 for p in self.players]
        if self.net_worth_history and self.net_worth_history[-1].get("round") == round_num:
            self.net_worth_history[-1]["values"] = values
        else:
            self.net_worth_history.append({"round": round_num, "values": values})

    def _game_over(self, winner: int | None, reason: str) -> None:
        self._record_net_worth_snapshot(self.round_number)
        self.phase = "game_over"
        self.continuations = []
        self.buy_space = None
        self.auction = None
        self.pending_trade = None
        self.winner = winner
        self.ranking = self._final_ranking()
        self._emit("game_over", {"winner": winner, "reason": reason})

    def _final_ranking(self) -> list[dict[str, Any]]:
        rows = []
        for p in self.players:
            keys = (
                self._net_worth(p.index),
                p.cash,
                self._property_total(p.index),
                self._building_total(p.index),
            )
            rows.append((p, keys))
        alive_rows = sorted([r for r in rows if r[0].alive], key=lambda r: r[1], reverse=True)
        result: list[dict[str, Any]] = []
        for p, keys in alive_rows:
            rank = 1 + sum(1 for _, k in alive_rows if k > keys)
            result.append(
                {
                    "player": p.index,
                    "rank": rank,
                    "net_worth": keys[0],
                    "cash": keys[1],
                    "property_value": keys[2],
                    "building_value": keys[3],
                    "stock_value": self._stock_value(p.index),
                    "alive": True,
                }
            )
        for p, keys in rows:
            if not p.alive:
                result.append(
                    {
                        "player": p.index,
                        "rank": None,
                        "net_worth": 0,
                        "cash": 0,
                        "property_value": 0,
                        "building_value": 0,
                        "stock_value": 0,
                        "alive": False,
                    }
                )
        return result

    def _advance_turn(self) -> None:
        if self._check_game_end():
            return
        cur = self.current
        if cur in self.round_pending:
            self.round_pending.remove(cur)
        self.round_pending = [i for i in self.round_pending if self.players[i].alive]
        nxt = None
        for step in range(1, len(self.players) + 1):
            cand = (cur + step) % len(self.players)
            if self.players[cand].alive and cand in self.round_pending:
                nxt = cand
                break
        if nxt is None:
            self._record_net_worth_snapshot(self.round_number)
            self.round_number += 1
            if self.round_number > self.round_limit:
                self._game_over(None, "round_limit")
                return
            first = self._next_alive_after(cur)
            if first is None:
                self._game_over(None, "last_alive")
                return
            self.round_pending = []
            for step in range(len(self.players)):
                cand = (first + step) % len(self.players)
                if self.players[cand].alive:
                    self.round_pending.append(cand)
            self.current = first
            self._emit("round_start", {"round": self.round_number})
            self._begin_turn()
            self._on_round_start_world_events()
            self._update_stock_prices()
            self._collect_property_upkeep()
            return
        else:
            self.current = nxt
        self._begin_turn()

    # ------------------------------------------------------------------
    # World Special Events (1-round warning + 3 frequency tiers)
    # ------------------------------------------------------------------
    def _eligible_world_events(self) -> list[dict[str, Any]]:
        cfg = WORLD_EVENT_FREQUENCIES.get(self.world_events)
        if not cfg:
            return []
        allow_destructive = cfg[4]
        unowned_props = [i for i in PROPERTY_INDEXES if self.props[i].owner is None]
        has_buildings = any(self.props[i].houses > 0 for i in PROPERTY_INDEXES)
        recent = set(self.world_event_history[-3:])
        pool: list[dict[str, Any]] = []
        for ev in WORLD_EVENT_DEFS:
            if ev.get("rare"):
                continue
            if ev["theme"] is not None and ev["theme"] != self.theme:
                continue
            if ev["destructive"] and not allow_destructive:
                continue
            if ev["requires_assets"] and not self.features["assets"]:
                continue
            if ev["id"] == "earthquake" and not has_buildings:
                continue
            if ev["id"] == "bank_foreclosure" and not unowned_props:
                continue
            pool.append(ev)
        # Apply anti-repeat (last 3) if alternatives exist
        filtered = [e for e in pool if e["id"] not in recent]
        if filtered:
            pool = filtered
        # After 2 consecutive negative events, bias toward positive/mixed comeback events
        if self.world_event_neg_streak >= 2:
            relief = [e for e in pool if e["polarity"] != "negative"]
            if relief:
                pool = relief
        return pool

    def _schedule_next_world_event(self, duration: int) -> None:
        cfg = WORLD_EVENT_FREQUENCIES.get(self.world_events)
        if not cfg:
            self.next_world_event_round = 0
            return
        min_iv, max_iv = cfg[0], cfg[1]
        interval = self.rng.randint(min_iv, max_iv)
        # Ensure next warning doesn't activate before active event finishes
        self.next_world_event_round = max(self.round_number + max(1, duration), self.round_number + interval - 1)

    def _pick_earthquake_side(self) -> str:
        sides_with_bldg = [
            side for side, spaces in BOARD_SIDES.items()
            if any(self.props[i].houses > 0 for i in spaces)
        ]
        choices = sides_with_bldg or list(BOARD_SIDES.keys())
        return self.rng.choice(choices)

    def _on_round_start_world_events(self) -> None:
        if self.world_events == "off" or self.phase == "game_over":
            return
        # 1. Tick active ongoing event
        if self.active_world_event is not None:
            rem = int(self.active_world_event.get("remaining_rounds", 1)) - 1
            if rem <= 0:
                ended_id = str(self.active_world_event["id"])
                self.active_world_event = None
                self._emit("world_event_ended", {"event_id": ended_id})
            else:
                self.active_world_event["remaining_rounds"] = rem

        # 2. Activate pending warned event if due
        if self.pending_world_event is not None and int(self.pending_world_event.get("trigger_round", 0)) <= self.round_number:
            pending = self.pending_world_event
            self.pending_world_event = None
            self._activate_world_event(pending)
            return

        # 3. Issue new 1-round warning if scheduled and no event is pending
        if self.pending_world_event is None and self.next_world_event_round > 0 and self.round_number >= self.next_world_event_round:
            pool = self._eligible_world_events()
            if not pool:
                return
            chosen = self._pick_world_event(pool)
            params: dict[str, Any] = {}
            if chosen["id"] == "earthquake":
                params["side"] = self._pick_earthquake_side()
            trigger_round = self.round_number + 1
            self.pending_world_event = {
                "id": chosen["id"],
                "icon": chosen["icon"],
                "category": chosen["category"],
                "polarity": chosen["polarity"],
                "duration": int(chosen["duration"]),
                "trigger_round": trigger_round,
                "params": params,
            }
            self._emit("world_event_warning", {
                "event_id": chosen["id"],
                "round": trigger_round,
                "side": params.get("side", ""),
            })

    def _pick_world_event(self, pool: list[dict[str, Any]]) -> dict[str, Any]:
        # Ultra-rare jackpot (~5% chance when rank_balance enabled and round >= 4)
        oil_def = WORLD_EVENT_BY_ID.get("oil_strike")
        if (
            oil_def is not None
            and self.house_rules.get("rank_balance")
            and self.round_number >= 4
            and "oil_strike" not in self.world_event_history[-4:]
            and self.rng.random() < 0.05
        ):
            return oil_def
        alive = self._alive_indexes()
        if len(alive) < 2:
            return self.rng.choice(pool)
        worths = [self._net_worth(i) for i in alive]
        avg_w = sum(worths) / len(worths)
        leader_w = max(worths)
        has_hotel = any(self.props[s].houses == 5 for s in PROPERTY_INDEXES)
        rank_bal = bool(self.house_rules.get("rank_balance"))
        # Mid/late-game (round >= 25) boost tax & audit events when hotels exist or leader pulls ahead
        if self.round_number >= 25 and (has_hotel or (avg_w > 0 and leader_w > avg_w * 1.25)):
            tax_equalizers = {"wealth_tax_stimulus", "antitrust_audit", "financial_crisis", "rent_cap"}
            boost = 2.2 if rank_bal else 1.6
            weights = [boost if ev["id"] in tax_equalizers else 1.0 for ev in pool]
            return self.rng.choices(pool, weights=weights, k=1)[0]
        if not rank_bal:
            return self.rng.choice(pool)
        if avg_w <= 0 or leader_w <= avg_w * 1.35:
            return self.rng.choice(pool)
        # Mildly boost equalizer events when leader pulls far ahead
        equalizers = {"wealth_tax_stimulus", "antitrust_audit", "financial_crisis", "rent_cap", "bailout_grant", "silicon_valley_angel", "tech_subsidy_china"}
        weights = [1.5 if ev["id"] in equalizers else 1.0 for ev in pool]
        return self.rng.choices(pool, weights=weights, k=1)[0]

    def _activate_world_event(self, ev_spec: dict[str, Any]) -> None:
        ev_id = str(ev_spec["id"])
        defn = WORLD_EVENT_BY_ID.get(ev_id)
        if defn is None:
            return
        params: dict[str, Any] = dict(ev_spec.get("params") or {})
        duration = int(defn["duration"])
        alive = self._alive_indexes()
        if not alive:
            return

        self._last_triggered_event_id = ev_id
        if ev_id == "oil_strike":
            self._round_oil_strike = True
        self.world_event_history.append(ev_id)
        if len(self.world_event_history) > 12:
            self.world_event_history = self.world_event_history[-12:]
        if defn["polarity"] == "negative":
            self.world_event_neg_streak += 1
        else:
            self.world_event_neg_streak = 0

        charges: list[dict[str, Any]] = []
        activate_ongoing = duration > 0
        settlement_items: list[dict[str, Any]] = []
        settlement_rule_key: str = ev_id
        settlement_rule_params: dict[str, Any] = {}

        if ev_id == "financial_crisis":
            if self.features["assets"]:
                settlement_rule_key = "financial_crisis_assets"
            else:
                settlement_rule_key = "financial_crisis_networth"
            for idx in alive:
                nw = self._net_worth(idx)
                if self.features["assets"]:
                    houses = sum(self.props[s].houses for s in PROPERTY_INDEXES if self.props[s].owner == idx and 0 < self.props[s].houses < 5)
                    hotels = sum(1 for s in PROPERTY_INDEXES if self.props[s].owner == idx and self.props[s].houses == 5)
                    tax = houses * 25 + hotels * 100
                else:
                    excess = max(0, nw - 1500)
                    tax = min(350, (excess * 10) // 100)
                if tax > 0:
                    charges.append({
                        "op": "charge", "debtor": idx, "creditor": None,
                        "amount": tax, "kind": "world_event", "event_id": ev_id,
                    })
                    settlement_items.append({"player": idx, "cash_delta": -tax, "net_worth": nw})

        elif ev_id == "antitrust_audit":
            worths = [(idx, self._net_worth(idx)) for idx in alive]
            avg_w = sum(w for _, w in worths) / len(worths)
            leader_idx, leader_w = max(worths, key=lambda x: x[1])
            owned_monopolies = [
                g for g in STREET_GROUPS
                if self._owns_group(leader_idx, g)
            ]
            if leader_w > avg_w * 1.35 and owned_monopolies:
                best_group = max(owned_monopolies, key=lambda g: sum(BOARD[i].price for i in GROUPS[g]))
                params["target_player"] = leader_idx
                params["group"] = best_group
                settlement_items.append({"player": leader_idx, "group": best_group})
            else:
                # Balanced board fallback: $50 tax rebate to everyone
                activate_ongoing = False
                duration = 0
                params["fallback_rebate"] = True
                settlement_rule_key = "antitrust_fallback"
                for idx in alive:
                    self.players[idx].cash += 50
                    self._emit("world_event_payout", {"player": idx, "amount": 50, "event_id": ev_id})
                    settlement_items.append({"player": idx, "cash_delta": 50})

        elif ev_id == "wealth_tax_stimulus":
            deltas: dict[int, int] = {idx: 0 for idx in alive}
            nws: dict[int, int] = {idx: self._net_worth(idx) for idx in alive}
            for idx in alive:
                excess = max(0, nws[idx] - 1500)
                tax = min(350, (excess * 10) // 100)
                if tax > 0:
                    charges.append({
                        "op": "charge", "debtor": idx, "creditor": None,
                        "amount": tax, "kind": "world_event", "event_id": ev_id,
                        "free_parking_half": True,
                    })
                    deltas[idx] -= tax
            ranked = sorted(alive, key=lambda i: (nws[i], i))
            recipients = ranked[:2] if len(ranked) >= 4 else ranked[:1]
            for idx in recipients:
                self.players[idx].cash += 150
                self._emit("world_event_payout", {"player": idx, "amount": 150, "event_id": ev_id})
                deltas[idx] += 150
            for idx in alive:
                if deltas[idx] != 0:
                    settlement_items.append({"player": idx, "cash_delta": deltas[idx], "net_worth": nws[idx]})

        elif ev_id == "earthquake":
            side = str(params.get("side") or self._pick_earthquake_side())
            params["side"] = side
            settlement_rule_params["side"] = side
            damaged = 0
            dmg_by_player: dict[int, int] = {}
            for sp_idx in BOARD_SIDES.get(side, ()):
                st = self.props.get(sp_idx)
                if st and st.houses > 0:
                    owner_idx = st.owner
                    if st.houses == 5:
                        if self.features["bank_limit"]:
                            self.bank_hotels += 1
                            take = min(4, self.bank_houses)
                            self.bank_houses -= take
                            st.houses = take
                        else:
                            st.houses = 4
                    else:
                        st.houses -= 1
                        if self.features["bank_limit"]:
                            self.bank_houses += 1
                    damaged += 1
                    if owner_idx is not None:
                        dmg_by_player[owner_idx] = dmg_by_player.get(owner_idx, 0) + 1
            params["damaged"] = damaged
            for p_idx, cnt in dmg_by_player.items():
                settlement_items.append({"player": p_idx, "houses_delta": -cnt})
            self._emit("world_event_earthquake", {"side": side, "damaged": damaged})

        elif ev_id == "blizzard":
            for idx in alive:
                p = self.players[idx]
                if p.in_jail:
                    p.in_jail = False
                    p.jail_turns = 0
                    self._emit("left_jail", {"player": idx, "reason": "world_event"})
                    settlement_items.append({"player": idx, "freed": True})
            if not self.players[self.current].in_jail and self.phase == "awaiting_jail_choice":
                self.phase = "awaiting_roll"

        elif ev_id == "world_expo":
            ranked = sorted(alive, key=lambda i: (self._net_worth(i), i))
            bottom_half = set(ranked[: max(1, len(ranked) // 2)])
            cand_bottom = [
                i for i in PROPERTY_INDEXES
                if BOARD[i].kind == "street" and self.props[i].owner in bottom_half and self.props[i].houses == 0
            ]
            cand_owned = [
                i for i in PROPERTY_INDEXES
                if BOARD[i].kind == "street" and self.props[i].owner is not None and self.props[i].houses == 0
            ]
            cand_any = [i for i in PROPERTY_INDEXES if BOARD[i].kind == "street"]
            choices = cand_bottom or cand_owned or cand_any
            chosen_sp = self.rng.choice(choices)
            params["space"] = chosen_sp
            settlement_rule_params["space"] = chosen_sp
            owner_idx = self.props[chosen_sp].owner
            if owner_idx is not None:
                settlement_items.append({"player": owner_idx, "space": chosen_sp})

        elif ev_id == "construction_boom":
            params["builds_used"] = {}

        elif ev_id == "bailout_grant":
            poorest = min(alive, key=lambda i: (self._net_worth(i), i))
            mortgaged = [
                i for i in PROPERTY_INDEXES
                if self.props[i].owner == poorest and self.props[i].mortgaged
            ]
            if self.features["assets"] and mortgaged:
                best_sp = max(mortgaged, key=lambda i: BOARD[i].price)
                self.props[best_sp].mortgaged = False
                params["player"] = poorest
                params["space"] = best_sp
                settlement_items.append({"player": poorest, "space": best_sp, "unmortgaged": True})
                self._emit("world_event_unmortgaged", {"player": poorest, "space": best_sp})
            else:
                self.players[poorest].cash += 200
                params["player"] = poorest
                settlement_items.append({"player": poorest, "cash_delta": 200})
                self._emit("world_event_payout", {"player": poorest, "amount": 200, "event_id": ev_id})

        elif ev_id == "bank_foreclosure":
            unowned = [i for i in PROPERTY_INDEXES if self.props[i].owner is None]
            if unowned and len(alive) >= 2:
                unowned.sort(key=lambda i: BOARD[i].price, reverse=True)
                target_sp = self.rng.choice(unowned[: min(3, len(unowned))])
                params["space"] = target_sp
                settlement_rule_params["space"] = target_sp
                n = len(self.players)
                eligible = [
                    (self.current + step) % n
                    for step in range(n)
                    if self.players[(self.current + step) % n].alive
                ]
                self.auction = {
                    "space": target_sp,
                    "current_bid": 0,
                    "highest_bidder": None,
                    "active_bidders": eligible,
                    "current_bidder": eligible[0],
                    "resume_phase": self.phase,
                }
                self.phase = "awaiting_auction"
                settlement = {
                    "event_id": ev_id,
                    "icon": defn["icon"],
                    "round": self.round_number,
                    "rule_key": settlement_rule_key,
                    "rule_params": settlement_rule_params,
                    "items": settlement_items,
                }
                self.last_world_event_settlement = settlement
                self._emit("world_event_started", {"event_id": ev_id, "duration": 0, "settlement": settlement})
                self._emit("auction_started", {"space": target_sp})
                self._schedule_next_world_event(0)
                return

        elif ev_id == "wall_street_dividend":
            leader = max(alive, key=lambda i: self._net_worth(i))
            deltas = {idx: 0 for idx in alive}
            for idx in alive:
                cnt = sum(1 for s in PROPERTY_INDEXES if self.props[s].owner == idx)
                div = min(200, cnt * 25)
                if div > 0:
                    self.players[idx].cash += div
                    self._emit("world_event_payout", {"player": idx, "amount": div, "event_id": ev_id})
                    deltas[idx] += div
            if any(self.props[s].owner == leader for s in PROPERTY_INDEXES):
                charges.append({
                    "op": "charge", "debtor": leader, "creditor": None,
                    "amount": 100, "kind": "world_event", "event_id": ev_id,
                })
                deltas[leader] -= 100
            for idx in alive:
                if deltas[idx] != 0:
                    settlement_items.append({"player": idx, "cash_delta": deltas[idx]})

        elif ev_id in ("silicon_valley_angel", "tech_subsidy_china"):
            target = min(alive, key=lambda i: (self.players[i].cash, self._net_worth(i), i))
            self.players[target].cash += 250
            params["player"] = target
            settlement_items.append({"player": target, "cash_delta": 250})
            self._emit("world_event_payout", {"player": target, "amount": 250, "event_id": ev_id})

        elif ev_id == "ai_compute_boom":
            for idx in alive:
                bonus = 60
                if self._stock_market_enabled():
                    tf_shares = int((self.stock_holdings.get(idx) or {}).get("techfin", 0))
                    bonus += tf_shares * 20
                else:
                    bonus = 80
                self.players[idx].cash += bonus
                settlement_items.append({"player": idx, "cash_delta": bonus})
                self._emit("world_event_payout", {"player": idx, "amount": bonus, "event_id": ev_id})

        elif ev_id == "oil_strike":
            # Rank-weighted lucky winner: lower-ranked players have higher odds & slightly larger bonus
            ranked = sorted(alive, key=lambda i: (self._net_worth(i), i))
            n_alive = len(ranked)
            weights = [max(1.0, (n_alive - pos) * 1.4) for pos in range(n_alive)]
            lucky = self.rng.choices(ranked, weights=weights, k=1)[0]
            rank_pos = ranked.index(lucky)  # 0 = poorest, n_alive-1 = richest
            if n_alive >= 2 and rank_pos == n_alive - 1:
                bonus = 350
            elif rank_pos == 0:
                bonus = 500
            else:
                bonus = 450
            owned = [i for i in PROPERTY_INDEXES if self.props[i].owner == lucky]
            strike_sp = self.rng.choice(owned) if owned else None
            self.players[lucky].cash += bonus
            params["player"] = lucky
            params["amount"] = bonus
            if strike_sp is not None:
                params["space"] = strike_sp
            settlement_items.append({"player": lucky, "cash_delta": bonus, **({"space": strike_sp} if strike_sp is not None else {})})
            self._emit("world_event_payout", {"player": lucky, "amount": bonus, "event_id": ev_id})

        settlement = {
            "event_id": ev_id,
            "icon": defn["icon"],
            "round": self.round_number,
            "rule_key": settlement_rule_key,
            "rule_params": settlement_rule_params,
            "items": settlement_items,
        }
        self.last_world_event_settlement = settlement

        # Set ongoing active event if applicable
        if activate_ongoing and duration > 0:
            self.active_world_event = {
                "id": ev_id,
                "icon": defn["icon"],
                "category": defn["category"],
                "polarity": defn["polarity"],
                "remaining_rounds": duration,
                "duration": duration,
                "params": params,
                "settlement": settlement,
            }

        self._emit("world_event_started", {"event_id": ev_id, "duration": duration, "settlement": settlement})
        self._schedule_next_world_event(duration)

        if charges:
            self.continuations[0:0] = charges
            self._process()

    def _send_to_jail(self, player_idx: int, reason: str) -> None:
        p = self.players[player_idx]
        p.position = 10
        p.in_jail = True
        p.jail_turns = 0
        self._emit("jailed", {"player": player_idx, "reason": reason})
        self.continuations = []
        self.buy_space = None
        if player_idx == self.current:
            self._advance_turn()

    # ------------------------------------------------------------------
    # Continuation processing
    # ------------------------------------------------------------------
    def _recover_from_empty_funds(self) -> None:
        """Self-heal invariant: never stay in awaiting_funds with no debt token."""
        if self.phase == "awaiting_funds" and not self.continuations:
            rp = self._resume_phase
            if rp in DECISION_PHASES:
                self.phase = rp
            else:
                self.phase = "awaiting_jail_choice" if self.players[self.current].in_jail else "awaiting_roll"
            self._resume_phase = None

    def _process(self) -> None:
        guard = 0
        was_awaiting_funds = self.phase == "awaiting_funds"
        prev_debt_key = None
        if was_awaiting_funds:
            if self.continuations:
                t0 = self.continuations[0]
                if t0.get("op") == "charge":
                    prev_debt_key = (t0.get("debtor"), t0.get("amount"), t0.get("kind"), t0.get("space"))
            rp = self._resume_phase
            if rp in DECISION_PHASES:
                self.phase = rp
            else:
                self.phase = "awaiting_jail_choice" if self.players[self.current].in_jail else "awaiting_roll"
            self._resume_phase = None
        while self.continuations:
            guard += 1
            if guard > 10000:
                raise RuntimeError("continuation loop guard tripped")
            if self.phase in ("awaiting_buy", "awaiting_auction", "awaiting_trade_response", "game_over"):
                return
            tok = self.continuations[0]
            if tok["op"] == "charge":
                debtor = self.players[tok["debtor"]]
                if not debtor.alive:
                    self.continuations.pop(0)
                    continue
                if tok["amount"] <= 0:
                    self.continuations.pop(0)
                    continue
                if debtor.cash >= tok["amount"]:
                    self.continuations.pop(0)
                    self._execute_charge(tok)
                    continue
                if tok.get("kind") == "transfer_fee" and not self._can_ever_cover(debtor, tok["amount"]):
                    self.continuations.pop(0)
                    self._revert_property(tok["space"], "transfer_fee")
                    continue
                debt_key = (debtor.index, tok["amount"], tok.get("kind"), tok.get("space"))
                if debt_key != prev_debt_key:
                    self._emit("debt_started", {
                        "player": debtor.index,
                        "amount": tok["amount"],
                        "creditor": tok.get("creditor"),
                        "kind": tok["kind"],
                    })
                if self.phase in DECISION_PHASES:
                    self._resume_phase = self.phase
                elif self._resume_phase not in DECISION_PHASES:
                    self._resume_phase = "awaiting_jail_choice" if self.players[self.current].in_jail else "awaiting_roll"
                self.phase = "awaiting_funds"
                return
            self.continuations.pop(0)
            self._exec_token(tok)
        self._recover_from_empty_funds()

    def _can_ever_cover(self, player: Player, amount: int) -> bool:
        """Upper-bound liquidity check used for the full-mode transfer fee."""
        total = player.cash
        for i in PROPERTY_INDEXES:
            st = self.props[i]
            if st.owner != player.index:
                continue
            sp = BOARD[i]
            if st.houses > 0:
                total += st.houses * (sp.house_cost // 2) + sp.mortgage_value
            elif not st.mortgaged:
                total += sp.mortgage_value
        if self._stock_market_enabled():
            holdings = self.stock_holdings.get(player.index) or {}
            for sid, qty in holdings.items():
                if qty > 0 and sid in self.stocks:
                    lots = self._ensure_stock_lots(player.index, sid)
                    for buy_r in lots[: int(qty)]:
                        is_st = (self.round_number - buy_r) <= STOCK_SHORT_TERM_ROUNDS
                        total += self._stock_sell_unit_price(sid, emergency=True, short_term=is_st)
        return total >= amount

    def _revert_property(self, space_idx: int, reason: str) -> None:
        st = self.props[space_idx]
        st.owner = None
        st.houses = 0
        st.mortgaged = False
        self._emit("property_to_bank", {"space": space_idx, "reason": reason})

    def _exec_token(self, tok: dict[str, Any]) -> None:
        op = tok["op"]
        if op == "finish_landing":
            p = self.players[self.current]
            if tok.get("double") and not p.in_jail and self.phase != "game_over":
                self.phase = "awaiting_roll"
            elif self.phase != "game_over":
                self.phase = "awaiting_turn_end"
        elif op == "land":
            self._exec_land(tok)
        elif op == "card":
            self._exec_card(tok)
        elif op == "move_forward":
            self._exec_move_forward(tok)
        elif op == "leave_jail":
            p = self.players[self.current]
            p.in_jail = False
            p.jail_turns = 0
            self.phase = "awaiting_roll"
            self._emit("left_jail", {"player": self.current, "reason": tok.get("reason", "bail")})

    def _award_go(self, player_idx: int, landed_on_go: bool = False) -> None:
        amount = EXACT_GO_BONUS if (landed_on_go and self.house_rules["double_go"]) else PASS_GO_BONUS
        if self._active_event_id() == "spring_festival_rush":
            amount += 100
        self.players[player_idx].cash += amount
        self._emit("passed_go", {"player": player_idx, "amount": amount})

    def _exec_move_forward(self, tok: dict[str, Any]) -> None:
        p = self.players[self.current]
        if tok.get("leave_jail"):
            p.in_jail = False
            p.jail_turns = 0
            self._emit("left_jail", {"player": self.current, "reason": "forced_bail"})
        old = p.position
        total = tok["steps"]
        new_pos = (old + total) % 40
        if old + total >= 40:
            self._award_go(self.current, landed_on_go=(new_pos == 0))
        p.position = new_pos
        self._emit("move", {"player": self.current, "from": old, "to": p.position})
        self.continuations.insert(0, {"op": "land", "space": p.position, "double": tok.get("double", False), "depth": 0})

    def _calc_space_tax(self, player_idx: int, kind: str) -> int:
        """Progressive space tax: exempts early/trailing players and scales for leaders."""
        nw = self._net_worth(player_idx)
        if kind == "income_tax":
            exempt = self.starting_cash
            if self.round_number <= 2 and self.order_rolls and not self.house_rules.get("early_auction"):
                bonus = (
                    TURN_ORDER_CASH_BONUS[player_idx]
                    if player_idx < len(TURN_ORDER_CASH_BONUS)
                    else TURN_ORDER_CASH_BONUS[-1]
                )
                exempt += bonus
            if nw <= exempt:
                return 0
            raw = (nw - exempt) * 0.10
            return min(400, self._round_to_10(raw))
        # luxury_tax
        alive = [p.index for p in self.players if p.alive]
        avg_nw = sum(self._net_worth(i) for i in alive) / max(1, len(alive))
        houses = 0
        hotels = 0
        for st in self.props.values():
            if st.owner == player_idx and st.houses > 0:
                if st.houses == 5:
                    hotels += 1
                else:
                    houses += st.houses
        if nw <= avg_nw and houses == 0 and hotels == 0:
            return 0
        excess = max(0.0, nw - avg_nw)
        raw = excess * 0.12 + houses * 25 + hotels * 80
        return max(60, min(450, self._round_to_10(raw)))

    def _exec_land(self, tok: dict[str, Any]) -> None:
        space_idx = tok["space"]
        sp = BOARD[space_idx]
        double = bool(tok.get("double"))
        mult = int(tok.get("mult", 1))
        depth = int(tok.get("depth", 0))
        player_idx = self.current
        player = self.players[player_idx]
        tokens: list[dict[str, Any]] = []

        if sp.is_property:
            st = self.props[space_idx]
            if st.owner is None:
                tokens.append({"op": "finish_landing", "double": double})
                self.continuations[0:0] = tokens
                if self.house_rules["early_auction"] and self.round_number <= 2:
                    n = len(self.players)
                    eligible = [
                        (player_idx + step) % n
                        for step in range(n)
                        if self.players[(player_idx + step) % n].alive
                    ]
                    if len(eligible) >= 2:
                        self.auction = {
                            "space": space_idx,
                            "current_bid": 0,
                            "highest_bidder": None,
                            "active_bidders": eligible,
                            "current_bidder": eligible[0],
                        }
                        self.phase = "awaiting_auction"
                        self._emit("auction_started", {"space": space_idx})
                        return
                self.buy_space = space_idx
                self.phase = "awaiting_buy"
                return
            if st.owner != player_idx:
                pass_key = f"{player_idx}:{st.owner}"
                if st.mortgaged:
                    self._emit("rent_mortgaged", {"player": player_idx, "space": space_idx})
                elif self._is_rent_waived_by_event(space_idx, st.owner):
                    self._emit("rent_waived", {
                        "player": player_idx, "space": space_idx, "event_id": self._active_event_id() or "",
                    })
                elif (
                    int(self.rent_free_passes.get(pass_key, 0)) > 0
                    and (
                        st.houses > 0
                        or (sp.kind == "utility" and tok.get("utility_x10"))
                        or self._compute_rent(space_idx, st.owner, mult=mult) >= 50
                        or not any(
                            p_st.owner == st.owner and not p_st.mortgaged and p_st.houses > 0
                            for p_st in self.props.values()
                        )
                    )
                ):
                    rem = int(self.rent_free_passes[pass_key]) - 1
                    if rem > 0:
                        self.rent_free_passes[pass_key] = rem
                    else:
                        self.rent_free_passes.pop(pass_key, None)
                    self._emit("rent_free_pass_used", {
                        "player": player_idx, "owner": st.owner, "space": space_idx, "remaining": rem,
                    })
                elif sp.kind == "utility" and tok.get("utility_x10"):
                    d1, d2 = self._roll_dice()
                    total = d1 + d2
                    self._emit("utility_roll", {"player": player_idx, "dice": [d1, d2], "total": total})
                    amount = self._compute_rent(space_idx, st.owner, utility_x10=True, utility_total=total)
                    if amount > 0:
                        tokens.append({
                            "op": "charge", "debtor": player_idx, "creditor": st.owner,
                            "amount": amount, "kind": "rent", "space": space_idx,
                        })
                else:
                    amount = self._compute_rent(space_idx, st.owner, mult=mult)
                    if amount > 0:
                        shielded = False
                        if player.rent_shield_until_round >= self.round_number and st.houses > 0:
                            original = amount
                            amount = max(10, self._round_to_10(amount * 0.6))
                            player.rent_shield_until_round = 0
                            shielded = True
                            self._emit("rent_shield_triggered", {
                                "player": player_idx, "space": space_idx,
                                "original": original, "amount": amount,
                            })
                        tokens.append({
                            "op": "charge", "debtor": player_idx, "creditor": st.owner,
                            "amount": amount, "kind": "rent", "space": space_idx,
                            "shielded": shielded,
                        })
        elif sp.kind in ("income_tax", "luxury_tax"):
            if self._active_event_id() == "schengen_tax_free":
                player.cash += 80
                self._emit("world_event_payout", {"player": player_idx, "amount": 80, "event_id": "schengen_tax_free"})
            else:
                tax_kind = "income" if sp.kind == "income_tax" else "luxury"
                tax_amount = self._calc_space_tax(player_idx, sp.kind)
                if tax_amount <= 0:
                    self._emit("tax_exempt", {"player": player_idx, "tax": tax_kind})
                else:
                    tokens.append({
                        "op": "charge", "debtor": player_idx, "creditor": None,
                        "amount": tax_amount, "kind": "tax",
                        "tax": tax_kind,
                    })
        elif sp.kind == "go_to_jail":
            self._send_to_jail(player_idx, "space")
            return
        elif sp.kind in ("chance", "community"):
            if depth < MAX_CHAIN:
                tokens.append({
                    "op": "card", "deck": "chance" if sp.kind == "chance" else "community",
                    "player": player_idx, "double": double, "depth": depth + 1,
                })
        elif sp.kind == "free_parking":
            if self.house_rules["free_parking_jackpot"] and self.free_parking_pool > 0:
                alive_nws = [self._net_worth(p.index) for p in self.players if p.alive]
                my_nw = self._net_worth(player_idx)
                is_leader = bool(alive_nws) and my_nw >= max(alive_nws) and min(alive_nws) < max(alive_nws)
                if is_leader and self.free_parking_pool >= 20:
                    jackpot = min(self.free_parking_pool, max(10, self._round_to_10(self.free_parking_pool / 2.0)))
                    self.free_parking_pool -= jackpot
                    player.cash += jackpot
                    self._emit("free_parking_jackpot_half", {
                        "player": player_idx, "amount": jackpot, "remaining": self.free_parking_pool,
                    })
                else:
                    jackpot = self.free_parking_pool
                    self.free_parking_pool = 0
                    player.cash += jackpot
                    self._emit("free_parking_jackpot", {"player": player_idx, "amount": jackpot})
        # go / jail (visiting): nothing else happens

        tokens.append({"op": "finish_landing", "double": double})
        self.continuations[0:0] = tokens

    def _move_player_to(self, player_idx: int, target: int, collect_go: bool) -> None:
        p = self.players[player_idx]
        old = p.position
        if collect_go and (target < old or (target == 0 and old == 0)):
            self._award_go(player_idx, landed_on_go=(target == 0))
        p.position = target
        self._emit("move", {"player": player_idx, "from": old, "to": target})

    def _move_to_nearest(self, player_idx: int, group: str) -> int:
        p = self.players[player_idx]
        old = p.position
        best: int | None = None
        best_dist = 41
        for i in GROUPS[group]:
            dist = (i - old) % 40
            if dist == 0:
                dist = 40
            if dist < best_dist:
                best_dist = dist
                best = i
        assert best is not None
        if old + best_dist >= 40:
            self._award_go(player_idx, landed_on_go=(best == 0))
        p.position = best
        self._emit("move", {"player": player_idx, "from": old, "to": best})
        return best

    @staticmethod
    def _is_positive_card(card: dict[str, Any]) -> bool:
        eff = card["effect"]
        if eff in ("get_out_of_jail_free", "collect_from_each_player"):
            return True
        if eff == "bank_money":
            return int(card["params"].get("amount", 0)) > 0
        return False

    def _exec_card(self, tok: dict[str, Any]) -> None:
        deck_name = tok["deck"]
        player_idx = tok["player"]
        player = self.players[player_idx]
        deck = self.decks[deck_name]
        if not deck:
            return
        # Gentle rank-based balance + ultra-rare Oil Strike jackpot on Chance
        alive = self._alive_indexes()
        if self.house_rules.get("rank_balance") and len(alive) >= 2:
            ranked = sorted(alive, key=lambda i: (self._net_worth(i), i))
            rank_pos = ranked.index(player_idx)  # 0 = last place, -1 = leader
            if deck_name == "chance" and self.round_number >= 3:
                oil_prob = 0.025 if rank_pos == len(ranked) - 1 else (0.06 if rank_pos == 0 else 0.04)
                if self.rng.random() < oil_prob:
                    bonus = 300 if rank_pos == len(ranked) - 1 else (450 if rank_pos == 0 else 400)
                    player.cash += bonus
                    self._round_oil_strike = True
                    self._emit("rare_windfall", {"player": player_idx, "amount": bonus, "kind": "oil_strike"})
                    return
            # Mildly bias choice among top 3 cards in deck (leader 0.8x positive, last 1.3x positive)
            window = min(3, len(deck))
            if window >= 2 and (rank_pos == 0 or rank_pos == len(ranked) - 1):
                cands = deck[:window]
                weights = []
                for cid in cands:
                    pos_card = self._is_positive_card(CARD_BY_ID[cid])
                    if rank_pos == len(ranked) - 1:
                        weights.append(0.8 if pos_card else 1.0)
                    else:
                        weights.append(1.3 if pos_card else 1.0)
                chosen_id = self.rng.choices(cands, weights=weights, k=1)[0]
                deck.remove(chosen_id)
                card_id = chosen_id
            else:
                card_id = deck.pop(0)
        else:
            card_id = deck.pop(0)
        card = CARD_BY_ID[card_id]
        effect = card["effect"]
        params = card["params"]
        double = bool(tok.get("double"))
        depth = int(tok.get("depth", 0))
        resolved_amount = self._resolve_card_amount(player_idx, effect, params)
        drawn_params: dict[str, Any] = {"player": player_idx, "deck": deck_name, "card": card_id}
        if effect in ("bank_money", "pay_each_player", "collect_from_each_player"):
            drawn_params["amount"] = abs(resolved_amount)
        self._emit("card_drawn", drawn_params)
        self._apply_card_stock_impact(card_id)
        tokens: list[dict[str, Any]] = []
        keep = effect == "get_out_of_jail_free"
        if keep:
            player.jail_cards.append({"deck": deck_name, "id": card_id})
            self._emit("jail_card_received", {"player": player_idx, "card": card_id})
        else:
            deck.append(card_id)

        if effect == "advance":
            target = int(params["target"])
            self._move_player_to(player_idx, target, collect_go=True)
            tokens.append({"op": "land", "space": target, "double": double, "depth": depth})
        elif effect == "move_back":
            steps = int(params["steps"])
            old = player.position
            new = (old - steps) % 40
            player.position = new
            self._emit("move", {"player": player_idx, "from": old, "to": new})
            tokens.append({"op": "land", "space": new, "double": double, "depth": depth})
        elif effect == "bank_money":
            amount = resolved_amount
            if amount >= 0:
                player.cash += amount
                self._emit("money_received", {"player": player_idx, "amount": amount})
            else:
                tokens.append({"op": "charge", "debtor": player_idx, "creditor": None,
                               "amount": -amount, "kind": "card", "card": card_id})
        elif effect == "nearest_railroad":
            target = self._move_to_nearest(player_idx, GROUP_RAILROAD)
            tokens.append({"op": "land", "space": target, "double": double, "depth": depth, "mult": 2})
        elif effect == "nearest_utility":
            target = self._move_to_nearest(player_idx, GROUP_UTILITY)
            tokens.append({"op": "land", "space": target, "double": double, "depth": depth, "utility_x10": True})
        elif effect == "go_to_jail":
            self._send_to_jail(player_idx, "card")
            return
        elif effect == "repairs":
            houses, hotels, total_cost = self._player_building_summary(player_idx)
            if "pct" in params:
                amount = round_up_5(math.ceil(total_cost * int(params["pct"]) / 100.0)) if total_cost > 0 else 0
            else:
                amount = houses * int(params.get("house", 0)) + hotels * int(params.get("hotel", 0))
            self._emit("repairs_assessed", {"player": player_idx, "houses": houses, "hotels": hotels, "amount": amount})
            if amount > 0:
                tokens.append({"op": "charge", "debtor": player_idx, "creditor": None,
                               "amount": amount, "kind": "repairs", "houses": houses, "hotels": hotels})
        elif effect == "pay_each_player":
            others = self._opponents_in_order(player_idx)
            per = resolved_amount
            total = per * len(others)
            if others:
                tokens.append({
                    "op": "charge", "debtor": player_idx, "creditor": None, "amount": total,
                    "kind": "pay_each_player", "payees": others, "per": per,
                })
        elif effect == "collect_from_each_player":
            amount = resolved_amount
            for opp in self._opponents_in_order(player_idx):
                tokens.append({
                    "op": "charge", "debtor": opp, "creditor": player_idx,
                    "amount": amount, "kind": "collect",
                })
        self.continuations[0:0] = tokens

    def _execute_charge(self, tok: dict[str, Any]) -> None:
        debtor_idx = tok["debtor"]
        debtor = self.players[debtor_idx]
        amount = int(tok["amount"])
        kind = tok["kind"]
        creditor = tok.get("creditor")

        debtor.cash -= amount
        if kind == "pay_each_player":
            payees = [i for i in tok.get("payees", []) if self.players[i].alive and i != debtor_idx]
            per = int(tok.get("per", 0))
            for i in payees:
                self.players[i].cash += per
            self._emit("pay_each_player_paid", {
                "player": debtor_idx, "each": per, "count": len(payees), "amount": amount,
            })
        elif creditor is not None and creditor != debtor_idx:
            self.players[creditor].cash += amount
            if kind == "rent":
                self._emit("rent_paid", {
                    "from": debtor_idx, "to": creditor, "amount": amount, "space": tok.get("space"),
                })
                if not tok.get("shielded") and amount >= HIGH_RENT_SHIELD_THRESHOLD:
                    debtor.rent_shield_until_round = self.round_number + 1
                    self._emit("rent_shield_granted", {"player": debtor_idx, "amount": amount})
            elif kind == "collect":
                self._emit("collect_paid", {"from": debtor_idx, "to": creditor, "amount": amount})
            else:
                self._emit("money_paid", {"player": debtor_idx, "amount": amount})
        else:
            if self.house_rules["free_parking_jackpot"] and creditor is None:
                added = (amount // 2) if tok.get("free_parking_half") else amount
                self.free_parking_pool = min(FREE_PARKING_POOL_CAP, self.free_parking_pool + added)
            if kind == "tax":
                self._emit("tax_paid", {"player": debtor_idx, "amount": amount, "tax": tok.get("tax", "income")})
            elif kind == "bail":
                self._emit("bail_paid", {"player": debtor_idx, "amount": amount})
            elif kind == "repairs":
                self._emit("repairs_paid", {
                    "player": debtor_idx, "amount": amount,
                    "houses": tok.get("houses", 0), "hotels": tok.get("hotels", 0),
                })
            elif kind == "transfer_fee":
                self._emit("transfer_fee_paid", {"player": debtor_idx, "space": tok.get("space"), "amount": amount})
            elif kind == "world_event":
                self._emit("world_event_tax", {"player": debtor_idx, "amount": amount, "event_id": tok.get("event_id", "")})
            elif kind == "property_upkeep":
                self._emit("property_upkeep_charged", {
                    "player": debtor_idx,
                    "round": tok.get("round", self.round_number),
                    "houses": tok.get("houses", 0),
                    "hotels": tok.get("hotels", 0),
                    "amount": amount,
                })
            else:  # card
                self._emit("money_paid", {"player": debtor_idx, "amount": amount})

    # ------------------------------------------------------------------
    # Bankruptcy
    # ------------------------------------------------------------------
    def _bankrupt(self, debtor_idx: int, tok: dict[str, Any]) -> None:
        debtor = self.players[debtor_idx]
        # 1. forced liquidation of all buildings at half price
        for i in PROPERTY_INDEXES:
            st = self.props[i]
            if st.owner == debtor_idx and st.houses > 0:
                sp = BOARD[i]
                gain = st.houses * (sp.house_cost // 2)
                debtor.cash += gain
                if self.features["bank_limit"]:
                    if st.houses == 5:
                        self.bank_hotels += 1
                    else:
                        self.bank_houses += st.houses
                self._emit("asset_liquidated", {"player": debtor_idx, "space": i, "amount": gain})
                st.houses = 0
        # 1b. forced liquidation of all stock holdings at market price
        if self._stock_market_enabled():
            holdings = self.stock_holdings.get(debtor_idx)
            costs = self.stock_cost_basis.get(debtor_idx)
            p_lots = self.stock_buy_rounds.get(debtor_idx)
            if holdings:
                stock_gain = 0
                for sid in STOCK_IDS:
                    qty = int(holdings.get(sid, 0))
                    if qty > 0:
                        stock_gain += qty * int(self.stocks[sid]["price"])
                        holdings[sid] = 0
                    if costs is not None:
                        costs[sid] = 0
                    if p_lots is not None:
                        p_lots[sid] = []
                if stock_gain > 0:
                    debtor.cash += stock_gain
                    self._emit("stock_liquidated", {"player": debtor_idx, "amount": stock_gain})

        creditor = tok.get("creditor")
        payees = tok.get("payees")

        self.continuations.pop(0)

        fee_tokens: list[dict[str, Any]] = []
        if creditor is not None and creditor != debtor_idx and not payees:
            cred = self.players[creditor]
            if self.house_rules.get("bankruptcy_unowned"):
                # Release all properties back to unowned; creditor gets capped liquidation compensation
                released: list[int] = []
                comp = 0
                for i in PROPERTY_INDEXES:
                    st = self.props[i]
                    if st.owner == debtor_idx:
                        comp += (BOARD[i].price * BANKRUPTCY_UNOWNED_COMP_PCT) // 100
                        st.owner = None
                        st.houses = 0
                        st.mortgaged = False
                        released.append(i)
                payout = min(BANKRUPTCY_UNOWNED_PAYOUT_CAP, debtor.cash + comp)
                debtor.cash = 0
                cred.cash += payout
                for card in debtor.jail_cards:
                    deck = self.decks.get(card["deck"])
                    if deck is not None:
                        deck.append(card["id"])
                debtor.jail_cards = []
                debtor.alive = False
                self.round_pending = [i for i in self.round_pending if i != debtor_idx or self.players[i].alive]
                self._emit("bankrupt", {
                    "player": debtor_idx, "creditor": creditor, "to_bank": False, "creditors": [],
                })
                self._emit("assets_released", {
                    "player": debtor_idx, "creditor": creditor, "count": len(released), "compensation": payout,
                })
            else:
                debtor.cash, cred.cash = 0, cred.cash + debtor.cash
                transferred: list[int] = []
                for i in PROPERTY_INDEXES:
                    st = self.props[i]
                    if st.owner == debtor_idx:
                        st.owner = creditor
                        transferred.append(i)
                if debtor.jail_cards:
                    cred.jail_cards.extend(debtor.jail_cards)
                    debtor.jail_cards = []
                debtor.alive = False
                self.round_pending = [i for i in self.round_pending if i != debtor_idx or self.players[i].alive]
                self._emit("bankrupt", {
                    "player": debtor_idx, "creditor": creditor, "to_bank": False, "creditors": [],
                })
                self._emit("assets_transferred", {"from": debtor_idx, "to": creditor, "count": len(transferred)})
                # full-mode transfer fee on mortgaged properties received
                if self.features["unmortgage_interest"]:
                    for i in transferred:
                        st = self.props[i]
                        if st.mortgaged:
                            fee = round_10(BOARD[i].mortgage_value)
                            if fee > 0:
                                fee_tokens.append({
                                    "op": "charge", "debtor": creditor, "creditor": None,
                                    "amount": fee, "kind": "transfer_fee", "space": i,
                                })
        else:
            # to bank or split among multiple creditors (pay_each_player)
            alive_others = [i for i in self._alive_indexes() if i != debtor_idx]
            if payees:
                eligible = [i for i in alive_others if i in payees] or alive_others
            else:
                eligible = []
            if eligible and debtor.cash > 0:
                share = debtor.cash // len(eligible)
                for i in eligible:
                    self.players[i].cash += share
                debtor.cash = 0
            else:
                debtor.cash = 0
            for i in PROPERTY_INDEXES:
                st = self.props[i]
                if st.owner == debtor_idx:
                    st.owner = None
                    st.houses = 0
                    st.mortgaged = False
            for card in debtor.jail_cards:
                deck = self.decks.get(card["deck"])
                if deck is not None:
                    deck.append(card["id"])
            debtor.jail_cards = []
            debtor.alive = False
            self._emit("bankrupt", {
                "player": debtor_idx, "creditor": None, "to_bank": True, "creditors": eligible,
            })

        if self._check_game_end():
            return
        if debtor_idx == self.current:
            self.continuations = fee_tokens
            self.buy_space = None
            self._advance_turn()
            if fee_tokens and self.phase != "game_over":
                self._process()
        else:
            if fee_tokens:
                self.continuations[0:0] = fee_tokens
            self._process()

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def apply_action(self, action: dict[str, Any]) -> None:
        if not isinstance(action, dict):
            raise GameError("invalid_action")
        expected = action.get("state_version")
        if expected is not None:
            try:
                expected = int(expected)
            except (TypeError, ValueError):
                raise GameError("invalid_action")
            if expected != self.version:
                raise GameError("stale_state")
        kind = action.get("type")
        handler = {
            "roll": self._act_roll,
            "roll_jail": self._act_roll_jail,
            "buy": self._act_buy,
            "skip_buy": self._act_skip_buy,
            "pay_bail": self._act_pay_bail,
            "use_jail_card": self._act_use_jail_card,
            "build": self._act_build,
            "sell_building": self._act_sell_building,
            "mortgage": self._act_mortgage,
            "unmortgage": self._act_unmortgage,
            "end_turn": self._act_end_turn,
            "declare_bankruptcy": self._act_declare_bankruptcy,
            "forfeit_property": self._act_forfeit_property,
            "propose_trade": self._act_propose_trade,
            "accept_trade": self._act_accept_trade,
            "reject_trade": self._act_reject_trade,
            "cancel_trade": self._act_cancel_trade,
            "counter_trade": self._act_counter_trade,
            "bid": self._act_bid,
            "pass_auction": self._act_pass_auction,
            "start_property_auction": self._act_start_property_auction,
            "buy_stock": self._act_buy_stock,
            "sell_stock": self._act_sell_stock,
            "railroad_transfer": self._act_railroad_transfer,
        }.get(kind)
        if handler is None:
            raise GameError("invalid_action")
        if self.phase == "game_over":
            raise GameError("game_over")
        handler(action)
        self.version += 1

    # ---- dice ---------------------------------------------------------
    def _act_roll(self, action: dict[str, Any]) -> None:
        if self.phase != "awaiting_roll":
            raise GameError("not_allowed")
        p = self.players[self.current]
        d1, d2 = self._roll_dice()
        doubles = d1 == d2
        total = d1 + d2
        self.last_roll = {"dice": [d1, d2], "total": total, "doubles": doubles, "player": self.current}
        self._emit("roll", {
            "player": self.current, "dice": [d1, d2], "total": total, "doubles": doubles, "in_jail": False,
        })
        if doubles:
            self.doubles_count += 1
            if self.doubles_count >= 3:
                self._emit("three_doubles", {"player": self.current})
                self._send_to_jail(self.current, "doubles")
                return
        old = p.position
        new_pos = (old + total) % 40
        if old + total >= 40:
            self._award_go(self.current, landed_on_go=(new_pos == 0))
        p.position = new_pos
        self._emit("move", {"player": self.current, "from": old, "to": p.position})
        self.continuations = [{"op": "land", "space": p.position, "double": doubles, "depth": 0}]
        self._process()

    def _act_roll_jail(self, action: dict[str, Any]) -> None:
        if self.phase != "awaiting_jail_choice":
            raise GameError("not_allowed")
        p = self.players[self.current]
        if not p.in_jail:
            raise GameError("not_allowed")
        d1, d2 = self._roll_dice()
        doubles = d1 == d2
        total = d1 + d2
        self.last_roll = {"dice": [d1, d2], "total": total, "doubles": doubles, "player": self.current}
        self._emit("roll", {
            "player": self.current, "dice": [d1, d2], "total": total, "doubles": doubles, "in_jail": True,
        })
        if doubles:
            p.in_jail = False
            p.jail_turns = 0
            self._emit("left_jail", {"player": self.current, "reason": "doubles"})
            old = p.position
            new_pos = (old + total) % 40
            if old + total >= 40:
                self._award_go(self.current, landed_on_go=(new_pos == 0))
            p.position = new_pos
            self._emit("move", {"player": self.current, "from": old, "to": p.position})
            self.continuations.insert(0, {"op": "land", "space": p.position, "double": False, "depth": 0})
            self._process()
            return
        p.jail_turns += 1
        if p.jail_turns >= 3:
            self._emit("jail_forced_payment", {"player": self.current, "amount": JAIL_FINE})
            self.continuations.insert(0, {"op": "move_forward", "steps": total, "double": False, "leave_jail": True})
            self.continuations.insert(0, {
                "op": "charge", "debtor": self.current, "creditor": None,
                "amount": JAIL_FINE, "kind": "bail",
            })
            self._process()
            return
        self._emit("jail_stay", {"player": self.current, "attempt": p.jail_turns})
        self._advance_turn()

    # ---- decisions ----------------------------------------------------
    def _act_buy(self, action: dict[str, Any]) -> None:
        if self.phase != "awaiting_buy" or self.buy_space is None:
            raise GameError("not_allowed")
        sp = BOARD[self.buy_space]
        st = self.props[self.buy_space]
        if st.owner is not None:
            raise GameError("already_owned")
        p = self.players[self.current]
        if p.cash < sp.price:
            raise GameError("insufficient_cash")
        p.cash -= sp.price
        st.owner = self.current
        self._emit("property_bought", {"player": self.current, "space": self.buy_space, "price": sp.price})
        self.buy_space = None
        self.phase = "awaiting_turn_end"
        self._process()

    def _act_skip_buy(self, action: dict[str, Any]) -> None:
        if self.phase != "awaiting_buy" or self.buy_space is None:
            raise GameError("not_allowed")
        space_idx = self.buy_space
        self._emit("buy_skipped", {"player": self.current, "space": space_idx})
        self.buy_space = None
        if self.house_rules["auctions"]:
            n = len(self.players)
            eligible = [
                (self.current + step) % n
                for step in range(1, n + 1)
                if self.players[(self.current + step) % n].alive
            ]
            if len(eligible) >= 2:
                self.auction = {
                    "space": space_idx,
                    "current_bid": 0,
                    "highest_bidder": None,
                    "active_bidders": eligible,
                    "current_bidder": eligible[0],
                }
                self.phase = "awaiting_auction"
                self._emit("auction_started", {"space": space_idx})
                return
        self.phase = "awaiting_turn_end"
        self._process()

    def _act_pay_bail(self, action: dict[str, Any]) -> None:
        if self.phase != "awaiting_jail_choice":
            raise GameError("not_allowed")
        p = self.players[self.current]
        if not p.in_jail:
            raise GameError("not_allowed")
        self.continuations.insert(0, {"op": "leave_jail", "reason": "bail"})
        self.continuations.insert(0, {
            "op": "charge", "debtor": self.current, "creditor": None,
            "amount": JAIL_FINE, "kind": "bail",
        })
        self._process()

    def _act_use_jail_card(self, action: dict[str, Any]) -> None:
        if self.phase != "awaiting_jail_choice":
            raise GameError("not_allowed")
        p = self.players[self.current]
        if not p.in_jail or not p.jail_cards:
            raise GameError("not_allowed")
        card = p.jail_cards.pop(0)
        deck = self.decks.get(card["deck"])
        if deck is not None:
            deck.append(card["id"])
        self._emit("jail_card_used", {"player": self.current, "card": card["id"]})
        p.in_jail = False
        p.jail_turns = 0
        self.phase = "awaiting_roll"
        self._emit("left_jail", {"player": self.current, "reason": "card"})

    def _act_end_turn(self, action: dict[str, Any]) -> None:
        if self.phase != "awaiting_turn_end":
            raise GameError("not_allowed")
        self._emit("turn_end", {"player": self.current})
        self._advance_turn()

    # ---- asset management ---------------------------------------------
    def _decision_actor(self) -> int:
        if self.phase in DECISION_PHASES:
            return self.current
        raise GameError("not_allowed")

    def _asset_phase_ok(self) -> bool:
        return self.phase in DECISION_PHASES or self.phase == "awaiting_funds"

    def _resolve_asset_actor(self) -> int:
        if self.phase == "awaiting_funds":
            if not self.continuations:
                raise GameError("not_allowed")
            return int(self.continuations[0]["debtor"])
        return self._decision_actor()

    def _require_assets(self) -> None:
        if not self.features["assets"]:
            raise GameError("not_allowed_in_mode")

    def _can_sell_rules(self, owner: int, space_idx: int) -> bool:
        sp = BOARD[space_idx]
        st = self.props[space_idx]
        if not sp.is_property or st.owner != owner or st.houses < 1:
            return False
        if self.features["even_build"]:
            others = [self.props[i].houses for i in GROUPS[sp.group] if i != space_idx]
            max_other = max(others) if others else 0
            if st.houses == 5:
                pass  # 5 -> 4 (or direct shortage downgrade) is always even-compatible
            elif st.houses - 1 < max_other - 1:
                return False
        return True

    def _can_build_rules(self, owner: int, space_idx: int) -> bool:
        sp = BOARD[space_idx]
        st = self.props[space_idx]
        if sp.kind != "street" or st.owner != owner:
            return False
        if st.mortgaged or self._group_has_mortgage(sp.group):
            return False
        if st.houses >= 5:
            return False
        if not self._owns_group(owner, sp.group):
            return False
        if self.features["even_build"]:
            others = [self.props[i].houses for i in GROUPS[sp.group] if i != space_idx]
            if st.houses + 1 > (min(others) if others else 0) + 1:
                return False
        if self.features["bank_limit"]:
            if st.houses < 4 and self.bank_houses < 1:
                return False
            if st.houses == 4 and self.bank_hotels < 1:
                return False
        if space_idx in self.built_spaces_this_turn:
            return False
        if self._active_event_id() == "construction_boom":
            used = (self.active_world_event.get("params") or {}).get("builds_used", {})
            if int(used.get(str(owner), 0)) >= 2:
                return False
        return self.players[owner].cash >= self._build_cost(space_idx)

    def _can_mortgage_rules(self, owner: int, space_idx: int) -> bool:
        sp = BOARD[space_idx]
        st = self.props[space_idx]
        return (
            sp.is_property
            and st.owner == owner
            and not st.mortgaged
            and st.houses == 0
        )

    def _can_unmortgage_rules(self, owner: int, space_idx: int) -> bool:
        sp = BOARD[space_idx]
        st = self.props[space_idx]
        return (
            sp.is_property
            and st.owner == owner
            and st.mortgaged
            and self.players[owner].cash >= self._redeem_cost(space_idx)
        )

    def _require_owned_space(self, action: dict[str, Any], actor: int) -> int:
        raw = action.get("space")
        if isinstance(raw, bool) or not isinstance(raw, int) or raw not in self.props:
            raise GameError("invalid_space")
        st = self.props[raw]
        if st.owner != actor:
            raise GameError("not_owner")
        return raw

    def _act_build(self, action: dict[str, Any]) -> None:
        self._require_assets()
        if self.phase == "awaiting_funds":
            raise GameError("not_allowed")
        actor = self._resolve_asset_actor()
        space_idx = self._require_owned_space(action, actor)
        sp = BOARD[space_idx]
        st = self.props[space_idx]
        if sp.kind != "street":
            raise GameError("not_buildable")
        if st.mortgaged or self._group_has_mortgage(sp.group):
            raise GameError("group_mortgaged")
        if not self._owns_group(actor, sp.group):
            raise GameError("group_incomplete")
        if st.houses >= 5:
            raise GameError("max_houses")
        if self.features["even_build"]:
            others = [self.props[i].houses for i in GROUPS[sp.group] if i != space_idx]
            if st.houses + 1 > (min(others) if others else 0) + 1:
                raise GameError("even_build")
        if self.features["bank_limit"]:
            if st.houses < 4 and self.bank_houses < 1:
                raise GameError("no_houses_left")
            if st.houses == 4 and self.bank_hotels < 1:
                raise GameError("no_hotels_left")
        if self._active_event_id() == "construction_boom":
            used = self.active_world_event.setdefault("params", {}).setdefault("builds_used", {})
            if int(used.get(str(actor), 0)) >= 2:
                raise GameError("build_limit_reached")
        if space_idx in self.built_spaces_this_turn:
            raise GameError("build_turn_limit")
        cost = self._build_cost(space_idx)
        if self.players[actor].cash < cost:
            raise GameError("insufficient_cash")
        self.players[actor].cash -= cost
        self.built_spaces_this_turn.append(space_idx)
        if self._active_event_id() == "construction_boom":
            used = self.active_world_event.setdefault("params", {}).setdefault("builds_used", {})
            used[str(actor)] = int(used.get(str(actor), 0)) + 1
        if st.houses == 4:
            st.houses = 5
            if self.features["bank_limit"]:
                self.bank_hotels -= 1
                self.bank_houses += 4
            self._round_buildings_delta += 5
            self._emit("hotel_built", {"player": actor, "space": space_idx})
        else:
            st.houses += 1
            if self.features["bank_limit"]:
                self.bank_houses -= 1
            self._round_buildings_delta += 2
            self._emit("house_built", {"player": actor, "space": space_idx, "houses": st.houses})
        self._pay_utility_infra_commission(
            actor, is_hotel=(st.houses == 5), build_cost=BOARD[space_idx].house_cost
        )

    def _player_building_summary(self, player_idx: int) -> tuple[int, int, int]:
        """Return (houses, hotels, total_build_cost) across all owned streets."""
        houses = 0
        hotels = 0
        total_cost = 0
        for i in PROPERTY_INDEXES:
            st = self.props[i]
            if st.owner != player_idx or st.houses <= 0:
                continue
            unit_cost = BOARD[i].house_cost
            if st.houses == 5:
                hotels += 1
                total_cost += 5 * unit_cost
            else:
                houses += st.houses
                total_cost += st.houses * unit_cost
        return houses, hotels, total_cost

    def _pay_utility_infra_commission(self, builder: int, is_hotel: bool = False, build_cost: int = 100) -> None:
        pct = UTILITY_BUILD_HOTEL_PCT if is_hotel else UTILITY_BUILD_HOUSE_PCT
        per_utility = max(5, round_up_5(math.ceil(build_cost * pct / 100.0)))
        payouts: dict[int, int] = {}
        for idx in GROUPS[GROUP_UTILITY]:
            st = self.props[idx]
            if st.owner is not None and st.owner != builder and not st.mortgaged and self.players[st.owner].alive:
                payouts[st.owner] = payouts.get(st.owner, 0) + per_utility
        for owner, amt in payouts.items():
            self.players[owner].cash += amt
            self._emit("utility_infra_paid", {"player": owner, "builder": builder, "amount": amt})

    def _can_railroad_transfer_targets(self, actor: int) -> list[int]:
        if self.phase != "awaiting_turn_end" or self.railroad_transferred_this_turn:
            return []
        p = self.players[actor]
        if not p.alive or p.in_jail or p.cash < RAILROAD_TRANSFER_FEE:
            return []
        pos = p.position
        if BOARD[pos].kind != "railroad":
            return []
        cur_st = self.props[pos]
        if cur_st.owner != actor or cur_st.mortgaged:
            return []
        return [
            idx for idx in GROUPS[GROUP_RAILROAD]
            if idx != pos and self.props[idx].owner == actor and not self.props[idx].mortgaged
        ]

    def _act_railroad_transfer(self, action: dict[str, Any]) -> None:
        targets = self._can_railroad_transfer_targets(self.current)
        if not targets:
            raise GameError("not_allowed")
        raw_to = action.get("to")
        if isinstance(raw_to, bool) or raw_to is None:
            raise GameError("invalid_space")
        try:
            target = int(raw_to)
        except (TypeError, ValueError):
            raise GameError("invalid_space")
        if target not in targets:
            raise GameError("invalid_space")
        p = self.players[self.current]
        old_pos = p.position
        p.cash -= RAILROAD_TRANSFER_FEE
        if self.house_rules["free_parking_jackpot"]:
            self.free_parking_pool = min(FREE_PARKING_POOL_CAP, self.free_parking_pool + RAILROAD_TRANSFER_FEE)
        p.position = target
        self.railroad_transferred_this_turn = True
        self._emit("railroad_transferred", {
            "player": self.current, "from": old_pos, "to": target, "amount": RAILROAD_TRANSFER_FEE,
        })

    def _act_sell_building(self, action: dict[str, Any]) -> None:
        self._require_assets()
        if not self._asset_phase_ok():
            raise GameError("not_allowed")
        actor = self._resolve_asset_actor()
        space_idx = self._require_owned_space(action, actor)
        sp = BOARD[space_idx]
        st = self.props[space_idx]
        if st.houses < 1:
            raise GameError("no_buildings")
        if self.features["even_build"]:
            others = [self.props[i].houses for i in GROUPS[sp.group] if i != space_idx]
            max_other = max(others) if others else 0
            if st.houses != 5 and st.houses - 1 < max_other - 1:
                raise GameError("even_sell")
        if st.houses == 5:
            if self.features["bank_limit"] and self.bank_houses < 4:
                new_houses = self.bank_houses
                levels_sold = 5 - new_houses
                gain = levels_sold * (sp.house_cost // 2)
                self.players[actor].cash += gain
                st.houses = new_houses
                self.bank_hotels += 1
                self.bank_houses = 0
                self._emit("hotel_sold", {"player": actor, "space": space_idx, "houses": new_houses, "amount": gain})
            else:
                gain = sp.house_cost // 2
                self.players[actor].cash += gain
                st.houses = 4
                if self.features["bank_limit"]:
                    self.bank_hotels += 1
                    self.bank_houses -= 4
                self._emit("hotel_sold", {"player": actor, "space": space_idx, "houses": 4, "amount": gain})
        else:
            gain = sp.house_cost // 2
            self.players[actor].cash += gain
            st.houses -= 1
            if self.features["bank_limit"]:
                self.bank_houses += 1
            self._emit("house_sold", {"player": actor, "space": space_idx, "houses": st.houses, "amount": gain})
        self._after_funds_change()

    def _act_mortgage(self, action: dict[str, Any]) -> None:
        self._require_assets()
        if not self._asset_phase_ok():
            raise GameError("not_allowed")
        actor = self._resolve_asset_actor()
        space_idx = self._require_owned_space(action, actor)
        sp = BOARD[space_idx]
        st = self.props[space_idx]
        if st.houses > 0:
            raise GameError("has_buildings")
        if st.mortgaged:
            raise GameError("already_mortgaged")
        st.mortgaged = True
        payout = self._mortgage_payout(space_idx)
        self.players[actor].cash += payout
        self._emit("mortgaged", {"player": actor, "space": space_idx, "amount": payout})
        self._after_funds_change()

    def _act_unmortgage(self, action: dict[str, Any]) -> None:
        self._require_assets()
        if self.phase == "awaiting_funds":
            raise GameError("not_allowed")
        actor = self._resolve_asset_actor()
        space_idx = self._require_owned_space(action, actor)
        st = self.props[space_idx]
        if not st.mortgaged:
            raise GameError("not_mortgaged")
        cost = self._redeem_cost(space_idx)
        if self.players[actor].cash < cost:
            raise GameError("insufficient_cash")
        self.players[actor].cash -= cost
        st.mortgaged = False
        self._emit("unmortgaged", {"player": actor, "space": space_idx, "amount": cost})

    def _after_funds_change(self) -> None:
        if self.phase == "awaiting_funds":
            self._process()

    def _act_declare_bankruptcy(self, action: dict[str, Any]) -> None:
        if self.phase != "awaiting_funds" or not self.continuations:
            raise GameError("not_allowed")
        tok = self.continuations[0]
        if tok.get("kind") == "transfer_fee":
            raise GameError("not_allowed")
        self._bankrupt(int(tok["debtor"]), tok)

    def _act_forfeit_property(self, action: dict[str, Any]) -> None:
        if self.phase != "awaiting_funds" or not self.continuations:
            raise GameError("not_allowed")
        tok = self.continuations[0]
        if tok.get("kind") != "transfer_fee":
            raise GameError("not_allowed")
        space_idx = int(tok["space"])
        self.continuations.pop(0)
        self._revert_property(space_idx, "transfer_fee")
        self._process()

    # ---- auctions & trading -------------------------------------------
    def _can_auction_owned_rules(self, actor: int, space_idx: int) -> bool:
        if self.phase not in ("awaiting_roll", "awaiting_jail_choice", "awaiting_turn_end", "awaiting_funds"):
            return False
        if self.auction is not None or self.pending_trade is not None:
            return False
        if self.player_auctions_this_turn >= 1:
            return False
        if len(self._alive_indexes()) < 2:
            return False
        sp = BOARD[space_idx]
        st = self.props[space_idx]
        return (
            sp.is_property
            and st.owner == actor
            and not st.mortgaged
            and st.houses == 0
            and not self._group_has_buildings(space_idx)
        )

    def _act_start_property_auction(self, action: dict[str, Any]) -> None:
        if self.phase not in ("awaiting_roll", "awaiting_jail_choice", "awaiting_turn_end", "awaiting_funds"):
            raise GameError("not_allowed")
        if self.auction is not None or self.pending_trade is not None:
            raise GameError("not_allowed")
        if self.player_auctions_this_turn >= 1:
            raise GameError("not_allowed")
        actor = self._resolve_asset_actor()
        space_idx = self._require_owned_space(action, actor)
        sp = BOARD[space_idx]
        st = self.props[space_idx]
        if st.mortgaged:
            raise GameError("already_mortgaged")
        if st.houses > 0 or self._group_has_buildings(space_idx):
            raise GameError("has_buildings")
        eligible = self._opponents_in_order(actor)
        if not eligible:
            raise GameError("not_allowed")
        raw_min = action.get("min_bid")
        if raw_min is None:
            min_bid = max(1, sp.mortgage_value)
        else:
            if isinstance(raw_min, bool):
                raise GameError("invalid_bid")
            try:
                min_bid = int(raw_min)
            except (TypeError, ValueError):
                raise GameError("invalid_bid")
            max_start = max(sp.price, int(sp.price * 1.5))
            if min_bid < 1 or min_bid > max_start:
                raise GameError("invalid_bid")
        self.player_auctions_this_turn += 1
        self.auction = {
            "space": space_idx,
            "seller": actor,
            "min_bid": min_bid,
            "current_bid": 0,
            "highest_bidder": None,
            "active_bidders": eligible,
            "current_bidder": eligible[0],
            "resume_phase": self.phase,
        }
        self.phase = "awaiting_auction"
        self._emit("player_auction_started", {"player": actor, "space": space_idx, "min_bid": min_bid})

    def _settle_auction(self) -> None:
        assert self.auction is not None
        auc = self.auction
        space_idx = auc["space"]
        winner = auc["highest_bidder"]
        amount = auc["current_bid"]
        seller = auc.get("seller")
        self.auction = None
        if winner is not None and amount > 0:
            self.players[winner].cash -= amount
            if seller is not None:
                self.players[int(seller)].cash += amount
            self.props[space_idx].owner = winner
            self._emit("auction_won", {"player": winner, "space": space_idx, "amount": amount})
        else:
            self._emit("auction_unsold", {"space": space_idx})
        self.phase = str(auc.get("resume_phase") or "awaiting_turn_end")
        if self.phase == "awaiting_funds":
            self._after_funds_change()
        else:
            self._process()

    def _act_bid(self, action: dict[str, Any]) -> None:
        if self.phase != "awaiting_auction" or self.auction is None:
            raise GameError("not_allowed")
        auc = self.auction
        bidder = int(auc["current_bidder"])
        if action.get("player") is not None and int(action["player"]) != bidder:
            raise GameError("not_allowed")
        raw_amount = action.get("amount")
        if isinstance(raw_amount, bool) or raw_amount is None:
            raise GameError("invalid_bid")
        try:
            amount = int(raw_amount)
        except (TypeError, ValueError):
            raise GameError("invalid_bid")
        start_min = max(1, int(auc.get("min_bid", 1) or 1))
        min_bid = start_min if int(auc["current_bid"]) == 0 else int(auc["current_bid"]) + 1
        if amount < min_bid:
            raise GameError("bid_too_low")
        if self.players[bidder].cash < amount:
            raise GameError("insufficient_cash")
        auc["current_bid"] = amount
        auc["highest_bidder"] = bidder
        self._emit("auction_bid", {"player": bidder, "space": auc["space"], "amount": amount})
        active = auc["active_bidders"]
        if len(active) <= 1:
            self._settle_auction()
            return
        idx = active.index(bidder)
        auc["current_bidder"] = active[(idx + 1) % len(active)]

    def _act_pass_auction(self, action: dict[str, Any]) -> None:
        if self.phase != "awaiting_auction" or self.auction is None:
            raise GameError("not_allowed")
        auc = self.auction
        bidder = int(auc["current_bidder"])
        if action.get("player") is not None and int(action["player"]) != bidder:
            raise GameError("not_allowed")
        self._emit("auction_passed", {"player": bidder, "space": auc["space"]})
        active = list(auc["active_bidders"])
        idx = active.index(bidder)
        active.pop(idx)
        auc["active_bidders"] = active
        if not active:
            self._settle_auction()
            return
        if len(active) == 1 and auc["highest_bidder"] == active[0]:
            self._settle_auction()
            return
        auc["current_bidder"] = active[idx % len(active)]

    def _group_has_buildings(self, space_idx: int) -> bool:
        sp = BOARD[space_idx]
        if sp.kind != "street" or sp.group is None:
            return False
        return any(self.props[i].houses > 0 for i in GROUPS[sp.group])

    def _validate_trade_terms(self, proposer: int, target: int, action: dict[str, Any]) -> dict[str, Any]:
        try:
            offer_cash = int(action.get("offer_cash", 0))
            request_cash = int(action.get("request_cash", 0))
            offer_jail_cards = int(action.get("offer_jail_cards", 0))
            request_jail_cards = int(action.get("request_jail_cards", 0))
            offer_rent_free = int(action.get("offer_rent_free", 0))
            request_rent_free = int(action.get("request_rent_free", 0))
        except (TypeError, ValueError):
            raise GameError("invalid_trade")
        if target == proposer or not 0 <= target < len(self.players) or not self.players[target].alive:
            raise GameError("invalid_trade")
        if (
            offer_cash < 0 or request_cash < 0
            or offer_jail_cards < 0 or request_jail_cards < 0
            or not 0 <= offer_rent_free <= MAX_TRADE_RENT_FREE
            or not 0 <= request_rent_free <= MAX_TRADE_RENT_FREE
        ):
            raise GameError("invalid_trade")
        raw_offer_props = action.get("offer_props", [])
        raw_req_props = action.get("request_props", [])
        if not isinstance(raw_offer_props, list) or not isinstance(raw_req_props, list):
            raise GameError("invalid_trade")
        try:
            offer_props = list(dict.fromkeys(int(x) for x in raw_offer_props))
            request_props = list(dict.fromkeys(int(x) for x in raw_req_props))
        except (TypeError, ValueError):
            raise GameError("invalid_trade")
        if not (
            offer_cash or request_cash or offer_props or request_props
            or offer_jail_cards or request_jail_cards
            or offer_rent_free or request_rent_free
        ):
            raise GameError("invalid_trade")
        p_from = self.players[proposer]
        p_to = self.players[target]
        if offer_cash > p_from.cash or request_cash > p_to.cash:
            raise GameError("insufficient_cash")
        if offer_jail_cards > len(p_from.jail_cards) or request_jail_cards > len(p_to.jail_cards):
            raise GameError("invalid_trade")
        for idx in offer_props:
            if idx not in self.props:
                raise GameError("invalid_space")
            if self.props[idx].owner != proposer:
                raise GameError("not_owner")
            if self._group_has_buildings(idx):
                raise GameError("trade_has_buildings")
        for idx in request_props:
            if idx not in self.props:
                raise GameError("invalid_space")
            if self.props[idx].owner != target:
                raise GameError("not_owner")
            if self._group_has_buildings(idx):
                raise GameError("trade_has_buildings")
        return {
            "from": proposer,
            "to": target,
            "offer_cash": offer_cash,
            "request_cash": request_cash,
            "offer_props": offer_props,
            "request_props": request_props,
            "offer_jail_cards": offer_jail_cards,
            "request_jail_cards": request_jail_cards,
            "offer_rent_free": offer_rent_free,
            "request_rent_free": request_rent_free,
        }

    def _act_propose_trade(self, action: dict[str, Any]) -> None:
        if self.phase not in ("awaiting_roll", "awaiting_jail_choice", "awaiting_turn_end", "awaiting_funds"):
            raise GameError("not_allowed")
        if self.pending_trade is not None:
            raise GameError("not_allowed")
        proposer = self._resolve_asset_actor()
        raw_to = action.get("to")
        if isinstance(raw_to, bool) or raw_to is None:
            raise GameError("invalid_trade")
        try:
            target = int(raw_to)
        except (TypeError, ValueError):
            raise GameError("invalid_trade")
        terms = self._validate_trade_terms(proposer, target, action)
        terms["resume_phase"] = self.phase
        self.pending_trade = terms
        self.phase = "awaiting_trade_response"
        self._emit("trade_proposed", {"player": proposer, "to": target})

    def _act_counter_trade(self, action: dict[str, Any]) -> None:
        if self.phase != "awaiting_trade_response" or self.pending_trade is None:
            raise GameError("not_allowed")
        orig = self.pending_trade
        proposer = int(orig["to"])
        target = int(orig["from"])
        terms = self._validate_trade_terms(proposer, target, action)
        terms["resume_phase"] = orig["resume_phase"]
        self.pending_trade = terms
        self.phase = "awaiting_trade_response"
        self._emit("trade_countered", {"player": proposer, "to": target})

    def _act_accept_trade(self, action: dict[str, Any]) -> None:
        if self.phase != "awaiting_trade_response" or self.pending_trade is None:
            raise GameError("not_allowed")
        tr = self.pending_trade
        p_from = self.players[tr["from"]]
        p_to = self.players[tr["to"]]
        if tr["offer_cash"] > p_from.cash or tr["request_cash"] > p_to.cash:
            raise GameError("insufficient_cash")
        p_from.cash += tr["request_cash"] - tr["offer_cash"]
        p_to.cash += tr["offer_cash"] - tr["request_cash"]
        for idx in tr["offer_props"]:
            self.props[idx].owner = tr["to"]
        for idx in tr["request_props"]:
            self.props[idx].owner = tr["from"]
        for _ in range(tr["offer_jail_cards"]):
            p_to.jail_cards.append(p_from.jail_cards.pop(0))
        for _ in range(tr["request_jail_cards"]):
            p_from.jail_cards.append(p_to.jail_cards.pop(0))
        offer_rf = int(tr.get("offer_rent_free", 0) or 0)
        request_rf = int(tr.get("request_rent_free", 0) or 0)
        if offer_rf > 0:
            k = f"{tr['to']}:{tr['from']}"
            self.rent_free_passes[k] = int(self.rent_free_passes.get(k, 0)) + offer_rf
        if request_rf > 0:
            k = f"{tr['from']}:{tr['to']}"
            self.rent_free_passes[k] = int(self.rent_free_passes.get(k, 0)) + request_rf
        resume = tr["resume_phase"]
        self.pending_trade = None
        self.phase = resume
        self._emit("trade_accepted", {"player": tr["to"], "from_player": tr["from"]})
        fee_tokens: list[dict[str, Any]] = []
        if self.features["unmortgage_interest"]:
            for idx in tr["offer_props"]:
                if self.props[idx].mortgaged:
                    fee = round_10(BOARD[idx].mortgage_value)
                    if fee > 0:
                        fee_tokens.append({
                            "op": "charge", "debtor": tr["to"], "creditor": None,
                            "amount": fee, "kind": "transfer_fee", "space": idx,
                        })
            for idx in tr["request_props"]:
                if self.props[idx].mortgaged:
                    fee = round_10(BOARD[idx].mortgage_value)
                    if fee > 0:
                        fee_tokens.append({
                            "op": "charge", "debtor": tr["from"], "creditor": None,
                            "amount": fee, "kind": "transfer_fee", "space": idx,
                        })
        if fee_tokens:
            self.continuations[0:0] = fee_tokens
            self._process()
        elif self.phase == "awaiting_funds":
            self._after_funds_change()

    def _act_reject_trade(self, action: dict[str, Any]) -> None:
        if self.phase != "awaiting_trade_response" or self.pending_trade is None:
            raise GameError("not_allowed")
        tr = self.pending_trade
        resume = tr["resume_phase"]
        self.pending_trade = None
        self.phase = resume
        self._emit("trade_rejected", {"player": tr["to"], "from_player": tr["from"]})

    def _act_cancel_trade(self, action: dict[str, Any]) -> None:
        if self.phase != "awaiting_trade_response" or self.pending_trade is None:
            raise GameError("not_allowed")
        tr = self.pending_trade
        resume = tr["resume_phase"]
        self.pending_trade = None
        self.phase = resume
        self._emit("trade_cancelled", {"player": tr["from"], "to": tr["to"]})

    # ------------------------------------------------------------------
    # City Stock Market (optional house rule)
    # ------------------------------------------------------------------
    def _update_stock_prices(self) -> None:
        if not self._stock_market_enabled() or self.phase == "game_over":
            self._round_buildings_delta = 0
            self._round_oil_strike = False
            self._last_triggered_event_id = None
            return
        # Determine active event impact: freshly triggered event gets full weight,
        # ongoing multi-round event gets half weight on subsequent rounds.
        ev_impacts: dict[str, tuple[int, int]] = {}
        ev_scale = 1.0
        driver_event_id = ""
        if self._last_triggered_event_id and self._last_triggered_event_id in STOCK_EVENT_IMPACTS:
            ev_impacts = STOCK_EVENT_IMPACTS[self._last_triggered_event_id]
            ev_scale = 1.0
            driver_event_id = self._last_triggered_event_id
        elif self.active_world_event is not None:
            aid = str(self.active_world_event.get("id") or "")
            if aid in STOCK_EVENT_IMPACTS:
                ev_impacts = STOCK_EVENT_IMPACTS[aid]
                ev_scale = 0.5
                driver_event_id = aid

        changes: dict[str, dict[str, int]] = {}
        crowded_stocks: list[str] = []
        for sdef in STOCK_DEFS:
            sid = sdef["id"]
            st = self.stocks[sid]
            old_price = int(st["price"])
            buyers = int(st.get("round_buyers", 0))
            pct = self.rng.randint(int(sdef["base_min_pct"]), int(sdef["base_max_pct"]))
            # Mean reversion & bubble pullback so prices oscillate inside $50-$180
            if old_price >= 165:
                pct -= 10
            elif old_price >= 145:
                pct -= 6
            elif old_price <= 62:
                pct += 7
            elif old_price <= 75:
                pct += 4
            if sid in ev_impacts:
                lo, hi = ev_impacts[sid]
                ev_pct = self.rng.randint(lo, hi)
                scaled = int(round(ev_pct * ev_scale))
                # Anti-arbitrage: when >= 3 players pile into a bullish forecast,
                # trigger 'buy the rumor, sell the news' pullback dampening.
                if scaled > 0 and buyers >= STOCK_CROWDED_BUYERS:
                    scaled = int(round(scaled * 0.35)) - 4
                    crowded_stocks.append(sid)
                pct += scaled
            if sid == "energy" and self._round_oil_strike and self._last_triggered_event_id != "oil_strike":
                pct += 20
            new_price = int(round(old_price * (100 + pct) / 100.0))
            if sid == "realestate" and self._round_buildings_delta:
                new_price += int(self._round_buildings_delta)
            new_price = max(int(sdef["min_price"]), min(int(sdef["max_price"]), new_price))
            st["prev_price"] = old_price
            st["price"] = new_price
            hist = list(st.get("history") or [old_price])
            hist.append(new_price)
            if len(hist) > STOCK_HISTORY_LIMIT:
                hist = hist[-STOCK_HISTORY_LIMIT:]
            st["history"] = hist
            st["round_buyers"] = 0
            st["round_buyer_ids"] = []
            delta_pct = int(round((new_price - old_price) * 100.0 / max(1, old_price)))
            changes[sid] = {"price": new_price, "prev": old_price, "delta": new_price - old_price, "pct": delta_pct}

        self.last_stock_driver = {
            "round": self.round_number,
            "event_id": driver_event_id,
            "oil_strike": bool(self._round_oil_strike and driver_event_id != "oil_strike"),
            "buildings_delta": int(self._round_buildings_delta),
            "crowded_stocks": crowded_stocks,
        }
        self._round_buildings_delta = 0
        self._round_oil_strike = False
        self._last_triggered_event_id = None
        self._emit("stock_market_updated", {"round": self.round_number, "changes": changes})
        self._pay_quarterly_stock_dividends(driver_event_id)

    def _apply_card_stock_impact(self, card_id: str) -> None:
        if not self._stock_market_enabled() or self.phase == "game_over":
            return
        impacts = STOCK_CARD_IMPACTS.get(card_id)
        if not impacts:
            return
        for sid, pct in impacts.items():
            st = self.stocks.get(sid)
            sdef = STOCK_BY_ID.get(sid)
            if not st or not sdef:
                continue
            old_price = int(st.get("price", sdef["initial_price"]))
            new_price = int(round(old_price * (100 + pct) / 100.0))
            new_price = max(int(sdef["min_price"]), min(int(sdef["max_price"]), new_price))
            if new_price == old_price:
                continue
            st["prev_price"] = old_price
            st["price"] = new_price
            hist = list(st.get("history") or [old_price])
            hist.append(new_price)
            if len(hist) > STOCK_HISTORY_LIMIT:
                hist = hist[-STOCK_HISTORY_LIMIT:]
            st["history"] = hist
            delta_pct = int(round((new_price - old_price) * 100.0 / max(1, old_price)))
            change_str = f"+{delta_pct}%" if delta_pct >= 0 else f"{delta_pct}%"
            self._emit("card_stock_impact", {
                "card": card_id,
                "stock": sid,
                "pct": delta_pct,
                "change": change_str,
                "price": new_price,
                "prev": old_price,
            })

    def _pay_quarterly_stock_dividends(self, driver_event_id: str = "") -> None:
        if not self._stock_market_enabled() or self.phase == "game_over":
            return
        if self.round_number <= 1 or (self.round_number % STOCK_DIVIDEND_INTERVAL) != 0:
            return
        active_id = str((self.active_world_event or {}).get("id") or "")
        if driver_event_id == "financial_crisis" or active_id == "financial_crisis":
            self._emit("stock_dividend_suspended", {"round": self.round_number})
            return
        mult = 2 if (driver_event_id == "wall_street_dividend" or active_id == "wall_street_dividend") else 1
        for p in self.players:
            if not p.alive:
                continue
            holdings = self.stock_holdings.get(p.index) or {}
            railroad_count = sum(
                1 for s in GROUPS[GROUP_RAILROAD]
                if self.props[s].owner == p.index and not self.props[s].mortgaged
            )
            utility_count = sum(
                1 for s in GROUPS[GROUP_UTILITY]
                if self.props[s].owner == p.index and not self.props[s].mortgaged
            )
            payout = 0
            long_term_bonus = 0
            synergy_bonus = 0
            for sid, qty in holdings.items():
                n = int(qty or 0)
                if n > 0 and sid in STOCK_BY_ID:
                    base_div = int(STOCK_BY_ID[sid].get("dividend", 0))
                    synergy_div = 0
                    if sid == "transit" and railroad_count > 0:
                        synergy_div = railroad_count * STOCK_RAILROAD_DIV_BONUS
                    elif sid == "energy" and utility_count > 0:
                        synergy_div = utility_count * STOCK_UTILITY_DIV_BONUS
                    eff_div = base_div + synergy_div
                    lt_div = int(round(eff_div * STOCK_LONG_TERM_DIV_MULT))
                    lots = self._ensure_stock_lots(p.index, sid)
                    for buy_r in lots:
                        if (self.round_number - buy_r) >= STOCK_LONG_TERM_ROUNDS:
                            payout += lt_div * mult
                            long_term_bonus += (lt_div - eff_div) * mult
                        else:
                            payout += eff_div * mult
                        synergy_bonus += synergy_div * mult
            if payout > 0:
                p.cash += payout
                self._emit("stock_dividend_paid", {
                    "player": p.index,
                    "round": self.round_number,
                    "amount": payout,
                    "multiplier": mult,
                    "long_term_bonus": long_term_bonus,
                    "synergy_bonus": synergy_bonus,
                })

    def _collect_property_upkeep(self) -> None:
        if not self.features["assets"] or self.phase == "game_over":
            return
        if self.round_number <= 1 or (self.round_number % PROPERTY_UPKEEP_INTERVAL) != 0:
            return
        charges: list[dict[str, Any]] = []
        for idx in self._alive_indexes():
            houses, hotels, total_cost = self._player_building_summary(idx)
            fee = round_up_5(math.ceil(total_cost * PROPERTY_UPKEEP_PCT / 100.0)) if total_cost > 0 else 0
            if fee > 0:
                charges.append({
                    "op": "charge",
                    "debtor": idx,
                    "creditor": None,
                    "amount": fee,
                    "kind": "property_upkeep",
                    "round": self.round_number,
                    "houses": houses,
                    "hotels": hotels,
                })
        if charges:
            self.continuations.extend(charges)
            if self.phase not in ("awaiting_funds", "awaiting_auction", "game_over"):
                self._process()

    def _act_buy_stock(self, action: dict[str, Any]) -> None:
        if not self._stock_market_enabled():
            raise GameError("stock_market_disabled")
        if self.phase not in DECISION_PHASES:
            raise GameError("not_allowed")
        stock_id = str(action.get("stock") or "")
        if stock_id not in STOCK_BY_ID:
            raise GameError("invalid_action")
        raw_shares = action.get("shares", 1)
        if isinstance(raw_shares, bool) or not isinstance(raw_shares, int) or raw_shares < 1:
            raise GameError("invalid_action")
        actor = self.current
        holdings = self.stock_holdings.setdefault(actor, {sid: 0 for sid in STOCK_IDS})
        held = int(holdings.get(stock_id, 0))
        max_shares = int(STOCK_BY_ID[stock_id]["max_shares"])
        if held + raw_shares > max_shares:
            raise GameError("stock_max_shares")
        total_held = sum(int(holdings.get(sid, 0)) for sid in STOCK_IDS)
        if total_held + raw_shares > STOCK_MAX_TOTAL_SHARES:
            raise GameError("stock_max_total_shares")
        unit_price = self._stock_buy_price(stock_id)
        total = unit_price * raw_shares
        p = self.players[actor]
        if p.cash < total:
            raise GameError("insufficient_cash")
        lots = self._ensure_stock_lots(actor, stock_id)
        p.cash -= total
        holdings[stock_id] = held + raw_shares
        lots.extend([self.round_number] * raw_shares)
        costs = self.stock_cost_basis.setdefault(actor, {sid: 0 for sid in STOCK_IDS})
        costs[stock_id] = int(costs.get(stock_id, 0)) + total
        buyer_ids = self.stocks[stock_id].setdefault("round_buyer_ids", [])
        if actor not in buyer_ids:
            buyer_ids.append(actor)
            self.stocks[stock_id]["round_buyers"] = max(
                int(self.stocks[stock_id].get("round_buyers", 0)) + 1,
                len(buyer_ids),
            )
        self.stock_trades_this_turn += 1
        if stock_id not in self.stock_bought_this_turn:
            self.stock_bought_this_turn.append(stock_id)
        self._emit("stock_bought", {
            "player": actor,
            "stock": stock_id,
            "shares": raw_shares,
            "price": unit_price,
            "total": total,
        })

    def _act_sell_stock(self, action: dict[str, Any]) -> None:
        if not self._stock_market_enabled():
            raise GameError("stock_market_disabled")
        if not self._asset_phase_ok():
            raise GameError("not_allowed")
        emergency = self.phase == "awaiting_funds"
        stock_id = str(action.get("stock") or "")
        if stock_id not in STOCK_BY_ID:
            raise GameError("invalid_action")
        if not emergency and stock_id in self.stock_bought_this_turn:
            raise GameError("stock_same_turn_sell")
        raw_shares = action.get("shares", 1)
        if isinstance(raw_shares, bool) or not isinstance(raw_shares, int) or raw_shares < 1:
            raise GameError("invalid_action")
        actor = self._resolve_asset_actor()
        holdings = self.stock_holdings.setdefault(actor, {sid: 0 for sid in STOCK_IDS})
        held = int(holdings.get(stock_id, 0))
        if held < raw_shares:
            raise GameError("insufficient_shares")
        lots = self._ensure_stock_lots(actor, stock_id)
        sold_lots = lots[:raw_shares]
        del lots[:raw_shares]
        market_price = int(self.stocks[stock_id]["price"])
        total = 0
        total_tax = 0
        unit_emerg = self._stock_sell_unit_price(stock_id, emergency=True)
        unit_emerg_st = self._stock_sell_unit_price(stock_id, emergency=True, short_term=True)
        unit_st = self._stock_sell_unit_price(stock_id, short_term=True)
        for buy_r in sold_lots:
            is_st = (self.round_number - buy_r) <= STOCK_SHORT_TERM_ROUNDS
            if emergency:
                if is_st:
                    total += unit_emerg_st
                    total_tax += max(0, unit_emerg - unit_emerg_st)
                else:
                    total += unit_emerg
            else:
                if is_st:
                    total += unit_st
                    total_tax += max(0, market_price - unit_st)
                else:
                    total += market_price
        avg_unit = int(round(total / raw_shares)) if raw_shares > 0 else market_price
        self.players[actor].cash += total
        new_held = held - raw_shares
        holdings[stock_id] = new_held
        costs = self.stock_cost_basis.setdefault(actor, {sid: 0 for sid in STOCK_IDS})
        prev_cost = int(costs.get(stock_id, 0))
        if new_held <= 0:
            costs[stock_id] = 0
        elif prev_cost > 0 and held > 0:
            costs[stock_id] = int(round(prev_cost * new_held / held))
        if not emergency:
            self.stock_trades_this_turn += 1
        self._emit("stock_sold", {
            "player": actor,
            "stock": stock_id,
            "shares": raw_shares,
            "price": avg_unit,
            "total": total,
            "tax": total_tax,
            "emergency": emergency,
        })
        if emergency:
            self._after_funds_change()

    # ------------------------------------------------------------------
    # Available actions & public state
    # ------------------------------------------------------------------
    def available_actions(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "phase": self.phase,
            "actor": None,
            "primary": [],
            "can_build": [],
            "can_sell": [],
            "can_mortgage": [],
            "can_unmortgage": [],
            "can_auction": [],
            "buy_space": self.buy_space,
            "can_trade": self.phase in ("awaiting_roll", "awaiting_jail_choice", "awaiting_turn_end", "awaiting_funds") and len(self._alive_indexes()) >= 2,
        }
        if self.phase == "game_over":
            return result
        if self.phase == "awaiting_auction" and self.auction is not None:
            bidder = int(self.auction["current_bidder"])
            start_min = max(1, int(self.auction.get("min_bid", 1) or 1))
            min_bid = start_min if int(self.auction["current_bid"]) == 0 else int(self.auction["current_bid"]) + 1
            result["actor"] = bidder
            result["primary"] = ["bid", "pass_auction"] if self.players[bidder].cash >= min_bid else ["pass_auction"]
            result["auction"] = {**self.auction, "min_bid": min_bid}
            return result
        if self.phase == "awaiting_trade_response" and self.pending_trade is not None:
            result["actor"] = int(self.pending_trade["to"])
            result["primary"] = ["accept_trade", "reject_trade", "counter_trade", "cancel_trade"]
            result["pending_trade"] = dict(self.pending_trade)
            return result
        if self.phase == "awaiting_funds":
            if not self.continuations:
                self._recover_from_empty_funds()
            else:
                tok = self.continuations[0]
                actor = int(tok["debtor"])
                result["actor"] = actor
                result["primary"] = ["forfeit_property" if tok.get("kind") == "transfer_fee" else "declare_bankruptcy"]
                result["pending"] = {
                    "debtor": actor,
                    "amount": int(tok["amount"]),
                    "creditor": tok.get("creditor"),
                    "kind": tok["kind"],
                    "space": tok.get("space"),
                    "payees": list(tok.get("payees", [])),
                    "per": tok.get("per"),
                }
        if self.phase != "awaiting_funds":
            actor = self.current
            result["actor"] = actor
            if self.phase == "awaiting_roll":
                result["primary"] = ["roll"]
            elif self.phase == "awaiting_jail_choice":
                p = self.players[actor]
                result["primary"] = ["roll_jail", "pay_bail"]
                if p.jail_cards:
                    result["primary"].append("use_jail_card")
            elif self.phase == "awaiting_buy":
                p = self.players[actor]
                price = BOARD[self.buy_space].price if self.buy_space is not None else 0
                result["primary"] = ["buy", "skip_buy"] if p.cash >= price else ["skip_buy"]
            elif self.phase == "awaiting_turn_end":
                result["primary"] = ["end_turn"]
            result["phase"] = self.phase

        if self.features["assets"]:
            if self.phase == "awaiting_funds":
                actor = result["actor"]
                result["can_sell"] = [i for i in PROPERTY_INDEXES if self._can_sell_rules(actor, i)]
                result["can_mortgage"] = [i for i in PROPERTY_INDEXES if self._can_mortgage_rules(actor, i)]
            elif self.phase in DECISION_PHASES:
                actor = self.current
                result["can_build"] = [i for i in PROPERTY_INDEXES if self._can_build_rules(actor, i)]
                result["can_sell"] = [i for i in PROPERTY_INDEXES if self._can_sell_rules(actor, i)]
                result["can_mortgage"] = [i for i in PROPERTY_INDEXES if self._can_mortgage_rules(actor, i)]
                result["can_unmortgage"] = [i for i in PROPERTY_INDEXES if self._can_unmortgage_rules(actor, i)]
            result["build_costs"] = {str(i): self._build_cost(i) for i in result["can_build"]}
            result["mortgage_values"] = {str(i): self._mortgage_payout(i) for i in result["can_mortgage"]}
            result["redeem_costs"] = {str(i): self._redeem_cost(i) for i in result["can_unmortgage"]}
        if result["actor"] is not None:
            result["can_auction"] = [i for i in PROPERTY_INDEXES if self._can_auction_owned_rules(result["actor"], i)]
            result["railroad_transfer_targets"] = self._can_railroad_transfer_targets(int(result["actor"]))
            result["railroad_transfer_fee"] = RAILROAD_TRANSFER_FEE
        else:
            result["railroad_transfer_targets"] = []
            result["railroad_transfer_fee"] = RAILROAD_TRANSFER_FEE
        stock_on = self._stock_market_enabled()
        result["stock_market"] = stock_on
        if stock_on and result["actor"] is not None:
            actor = int(result["actor"])
            emergency = self.phase == "awaiting_funds"
            holdings = self.stock_holdings.get(actor) or {}
            has_sellable = any(
                int(holdings.get(sid, 0)) > 0 and (emergency or sid not in self.stock_bought_this_turn)
                for sid in STOCK_IDS
            )
            result["stock_trades_left"] = 99 if (emergency or self.phase in DECISION_PHASES) else 0
            result["stock_max_shares"] = STOCK_MAX_SHARES
            result["stock_max_total_shares"] = STOCK_MAX_TOTAL_SHARES
            result["stock_buy_prices"] = {sid: self._stock_buy_price(sid) for sid in STOCK_IDS}
            result["stock_sell_prices"] = {sid: self._stock_sell_price(sid, emergency=emergency, actor=actor) for sid in STOCK_IDS}
            result["stock_bought_this_turn"] = list(self.stock_bought_this_turn)
            result["stock_forecast_bullish"] = [sid for sid in STOCK_IDS if self._is_forecast_bullish(sid)]
            result["stock_short_term_shares"] = {
                sid: sum(1 for r in self._ensure_stock_lots(actor, sid) if (self.round_number - r) <= STOCK_SHORT_TERM_ROUNDS)
                for sid in STOCK_IDS
            }
            result["stock_long_term_shares"] = {
                sid: sum(1 for r in self._ensure_stock_lots(actor, sid) if (self.round_number - r) >= STOCK_LONG_TERM_ROUNDS)
                for sid in STOCK_IDS
            }
            result["can_buy_stock"] = (self.phase in DECISION_PHASES)
            result["can_sell_stock"] = has_sellable and (emergency or (self.phase in DECISION_PHASES))
        else:
            result["stock_trades_left"] = 0
            result["stock_max_shares"] = STOCK_MAX_SHARES
            result["stock_max_total_shares"] = STOCK_MAX_TOTAL_SHARES
            result["stock_buy_prices"] = {}
            result["stock_sell_prices"] = {}
            result["stock_bought_this_turn"] = []
            result["stock_forecast_bullish"] = []
            result["stock_short_term_shares"] = {}
            result["stock_long_term_shares"] = {}
            result["can_buy_stock"] = False
            result["can_sell_stock"] = False
        return result

    def public_state(self) -> dict[str, Any]:
        snap = self.to_snapshot()
        snap.pop("rng", None)
        snap.pop("continuations", None)
        snap.pop("resume_phase", None)
        pending = None
        if self.phase == "awaiting_funds" and self.continuations:
            tok = self.continuations[0]
            pending = {
                "debtor": int(tok["debtor"]),
                "amount": int(tok["amount"]),
                "creditor": tok.get("creditor"),
                "kind": tok["kind"],
                "space": tok.get("space"),
                "payees": list(tok.get("payees", [])),
                "per": tok.get("per"),
            }
        snap["pending"] = pending
        return snap

    # ------------------------------------------------------------------
    # Serialization
    # ------------------------------------------------------------------
    def _rng_state_json(self) -> list[Any]:
        st = self.rng.getstate()
        return [st[0], list(st[1]), st[2]]

    def to_snapshot(self) -> dict[str, Any]:
        return {
            "schema": 1,
            "mode": self.mode,
            "starting_cash": self.starting_cash,
            "round_limit": self.round_limit,
            "players": [p.to_dict() for p in self.players],
            "props": {str(i): self.props[i].to_dict() for i in PROPERTY_INDEXES},
            "bank_houses": self.bank_houses,
            "bank_hotels": self.bank_hotels,
            "decks": {"chance": list(self.decks["chance"]), "community": list(self.decks["community"])},
            "current": self.current,
            "phase": self.phase,
            "round_number": self.round_number,
            "round_pending": list(self.round_pending),
            "doubles_count": self.doubles_count,
            "last_roll": self.last_roll,
            "buy_space": self.buy_space,
            "continuations": [dict(t) for t in self.continuations],
            "resume_phase": self._resume_phase,
            "version": self.version,
            "winner": self.winner,
            "ranking": self.ranking,
            "next_event_seq": self.next_event_seq,
            "theme": self.theme,
            "house_rules": dict(self.house_rules),
            "turn_timer": self.turn_timer,
            "world_events": self.world_events,
            "pending_world_event": copy.deepcopy(self.pending_world_event),
            "active_world_event": copy.deepcopy(self.active_world_event),
            "last_world_event_settlement": copy.deepcopy(self.last_world_event_settlement),
            "world_event_history": list(self.world_event_history),
            "world_event_neg_streak": self.world_event_neg_streak,
            "next_world_event_round": self.next_world_event_round,
            "net_worth_history": list(self.net_worth_history),
            "free_parking_pool": self.free_parking_pool,
            "pending_trade": dict(self.pending_trade) if self.pending_trade is not None else None,
            "auction": dict(self.auction) if self.auction is not None else None,
            "player_auctions_this_turn": self.player_auctions_this_turn,
            "stocks": copy.deepcopy(self.stocks),
            "stock_holdings": {str(k): dict(v) for k, v in self.stock_holdings.items()},
            "stock_cost_basis": {str(k): dict(v) for k, v in self.stock_cost_basis.items()},
            "stock_buy_rounds": {str(k): {sid: list(v.get(sid, [])) for sid in STOCK_IDS} for k, v in self.stock_buy_rounds.items()},
            "stock_bought_this_turn": list(self.stock_bought_this_turn),
            "built_spaces_this_turn": list(self.built_spaces_this_turn),
            "railroad_transferred_this_turn": self.railroad_transferred_this_turn,
            "rent_free_passes": dict(self.rent_free_passes),
            "stock_trades_this_turn": self.stock_trades_this_turn,
            "round_buildings_delta": self._round_buildings_delta,
            "round_oil_strike": self._round_oil_strike,
            "last_stock_driver": copy.deepcopy(self.last_stock_driver),
            "order_rolls": copy.deepcopy(self.order_rolls),
            "rng": self._rng_state_json(),
        }

    @classmethod
    def from_snapshot(cls, snapshot: dict[str, Any], events: list[dict[str, Any]] | None = None) -> "Game":
        game = cls.__new__(cls)
        game.mode = snapshot["mode"]
        if game.mode not in MODE_FEATURES:
            raise GameError("invalid_save")
        game.features = MODE_FEATURES[game.mode]
        game.starting_cash = int(snapshot["starting_cash"])
        game.round_limit = int(snapshot["round_limit"])
        game.players = [Player.from_dict(p) for p in snapshot["players"]]
        game.props = {i: PropertyState() for i in PROPERTY_INDEXES}
        for key, val in snapshot["props"].items():
            idx = int(key)
            if idx in game.props:
                game.props[idx] = PropertyState.from_dict(val)
        game.bank_houses = int(snapshot["bank_houses"])
        game.bank_hotels = int(snapshot["bank_hotels"])
        game.decks = {
            "chance": list(snapshot["decks"]["chance"]),
            "community": list(snapshot["decks"]["community"]),
        }
        game.current = int(snapshot["current"])
        game.phase = snapshot["phase"]
        game.round_number = int(snapshot["round_number"])
        game.round_pending = [int(x) for x in snapshot["round_pending"]]
        game.doubles_count = int(snapshot["doubles_count"])
        game.last_roll = snapshot.get("last_roll")
        game.buy_space = snapshot.get("buy_space")
        game.continuations = [dict(t) for t in snapshot.get("continuations", [])]
        raw_rp = snapshot.get("resume_phase")
        game._resume_phase = raw_rp if raw_rp in DECISION_PHASES else None
        if game.phase == "awaiting_funds" and not game.continuations:
            game._recover_from_empty_funds()
        game.version = int(snapshot.get("version", 0))
        game.winner = snapshot.get("winner")
        game.ranking = list(snapshot.get("ranking", []))
        game.next_event_seq = int(snapshot.get("next_event_seq", 1))
        raw_theme = snapshot.get("theme", "us")
        game.theme = raw_theme if raw_theme in VALID_THEMES else "us"
        game.house_rules = _normalize_house_rules(snapshot.get("house_rules"))
        raw_timer = int(snapshot.get("turn_timer", 0) or 0)
        game.turn_timer = raw_timer if raw_timer in (0, 30, 60) else 0
        raw_we = str(snapshot.get("world_events") or "off")
        game.world_events = raw_we if raw_we in VALID_WORLD_EVENTS else "off"
        raw_pwe = snapshot.get("pending_world_event")
        game.pending_world_event = copy.deepcopy(raw_pwe) if isinstance(raw_pwe, dict) else None
        raw_awe = snapshot.get("active_world_event")
        game.active_world_event = copy.deepcopy(raw_awe) if isinstance(raw_awe, dict) else None
        raw_lws = snapshot.get("last_world_event_settlement")
        game.last_world_event_settlement = copy.deepcopy(raw_lws) if isinstance(raw_lws, dict) else None
        raw_weh = snapshot.get("world_event_history")
        game.world_event_history = [str(x) for x in raw_weh] if isinstance(raw_weh, list) else []
        game.world_event_neg_streak = int(snapshot.get("world_event_neg_streak", 0) or 0)
        game.next_world_event_round = int(snapshot.get("next_world_event_round", 0) or 0)
        raw_hist = snapshot.get("net_worth_history")
        game.net_worth_history = list(raw_hist) if isinstance(raw_hist, list) else []
        raw_stocks = snapshot.get("stocks")
        if isinstance(raw_stocks, dict) and all(sid in raw_stocks for sid in STOCK_IDS):
            game.stocks = copy.deepcopy(raw_stocks)
            for sid in STOCK_IDS:
                raw_ids = game.stocks[sid].get("round_buyer_ids")
                if not isinstance(raw_ids, list):
                    game.stocks[sid]["round_buyer_ids"] = []
        else:
            game.stocks = cls._initial_stocks()
        raw_holdings = snapshot.get("stock_holdings")
        game.stock_holdings = {i: {sid: 0 for sid in STOCK_IDS} for i in range(len(game.players))}
        if isinstance(raw_holdings, dict):
            for k, v in raw_holdings.items():
                try:
                    pi = int(k)
                except (TypeError, ValueError):
                    continue
                if pi in game.stock_holdings and isinstance(v, dict):
                    for sid in STOCK_IDS:
                        game.stock_holdings[pi][sid] = max(0, int(v.get(sid, 0) or 0))
        raw_costs = snapshot.get("stock_cost_basis")
        game.stock_cost_basis = {i: {sid: 0 for sid in STOCK_IDS} for i in range(len(game.players))}
        if isinstance(raw_costs, dict):
            for k, v in raw_costs.items():
                try:
                    pi = int(k)
                except (TypeError, ValueError):
                    continue
                if pi in game.stock_cost_basis and isinstance(v, dict):
                    for sid in STOCK_IDS:
                        game.stock_cost_basis[pi][sid] = max(0, int(v.get(sid, 0) or 0))
        raw_buy_rounds = snapshot.get("stock_buy_rounds")
        game.stock_buy_rounds = {i: {sid: [] for sid in STOCK_IDS} for i in range(len(game.players))}
        if isinstance(raw_buy_rounds, dict):
            for k, v in raw_buy_rounds.items():
                try:
                    pi = int(k)
                except (TypeError, ValueError):
                    continue
                if pi in game.stock_buy_rounds and isinstance(v, dict):
                    for sid in STOCK_IDS:
                        arr = v.get(sid)
                        if isinstance(arr, list):
                            game.stock_buy_rounds[pi][sid] = [max(1, int(x)) for x in arr]
        for pi in range(len(game.players)):
            for sid in STOCK_IDS:
                game._ensure_stock_lots(pi, sid)
        raw_sbt = snapshot.get("stock_bought_this_turn")
        game.stock_bought_this_turn = [str(s) for s in raw_sbt if str(s) in STOCK_BY_ID] if isinstance(raw_sbt, list) else []
        raw_bst = snapshot.get("built_spaces_this_turn")
        game.built_spaces_this_turn = [int(s) for s in raw_bst if int(s) in game.props] if isinstance(raw_bst, list) else []
        game.railroad_transferred_this_turn = bool(snapshot.get("railroad_transferred_this_turn", False))
        raw_rfp = snapshot.get("rent_free_passes")
        game.rent_free_passes = {}
        if isinstance(raw_rfp, dict):
            for k, v in raw_rfp.items():
                cnt = int(v or 0)
                if cnt > 0:
                    game.rent_free_passes[str(k)] = cnt
        game.stock_trades_this_turn = int(snapshot.get("stock_trades_this_turn", 0) or 0)
        game._round_buildings_delta = int(snapshot.get("round_buildings_delta", 0) or 0)
        game._round_oil_strike = bool(snapshot.get("round_oil_strike", False))
        game._last_triggered_event_id = None
        raw_lsd = snapshot.get("last_stock_driver")
        game.last_stock_driver = copy.deepcopy(raw_lsd) if isinstance(raw_lsd, dict) else None
        game.free_parking_pool = int(snapshot.get("free_parking_pool", 0))
        raw_trade = snapshot.get("pending_trade")
        game.pending_trade = dict(raw_trade) if isinstance(raw_trade, dict) else None
        raw_auction = snapshot.get("auction")
        game.auction = dict(raw_auction) if isinstance(raw_auction, dict) else None
        game.player_auctions_this_turn = int(snapshot.get("player_auctions_this_turn", 0) or 0)
        raw_or = snapshot.get("order_rolls")
        game.order_rolls = copy.deepcopy(raw_or) if isinstance(raw_or, list) else []
        game.events = list(events or [])
        rng = random.Random()
        rng_state = snapshot.get("rng")
        if isinstance(rng_state, list) and len(rng_state) == 3:
            rng.setstate((int(rng_state[0]), tuple(int(x) for x in rng_state[1]), rng_state[2]))
        game.rng = rng
        # validation
        if not 2 <= len(game.players) <= 4:
            raise GameError("invalid_save")
        if any(p.index != i for i, p in enumerate(game.players)):
            raise GameError("invalid_save")
        if not 0 <= game.current < len(game.players):
            raise GameError("invalid_save")
        if game.players[game.current].alive is False and game.phase != "game_over":
            raise GameError("invalid_save")
        if game.phase not in (
            "awaiting_roll", "awaiting_jail_choice", "awaiting_buy",
            "awaiting_auction", "awaiting_trade_response",
            "awaiting_turn_end", "awaiting_funds", "game_over",
        ):
            raise GameError("invalid_save")
        return game


DEFAULT_COLORS = (
    "#e4572e",
    "#2e86de",
    "#2fa84f",
    "#d4a017",
    "#8e44ad",
    "#16a085",
    "#c0392b",
    "#34495e",
)
