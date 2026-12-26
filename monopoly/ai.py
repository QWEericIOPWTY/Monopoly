"""Trained AI player decision engine for Monopoly (standard library only).

Supports two difficulty tiers:
- ``casual``: Accessible baseline AI for relaxed play.
- ``smart``: Evolutionary self-play trained AI optimized under the V2.1 rules
  (``bankruptcy_unowned``, ``rank_balance``, net-worth ``wealth_tax_stimulus``,
  ``$300`` exact GO, World Events, and the City Stock Market).
"""
from __future__ import annotations

from typing import Any

from .board import BOARD, GROUPS, PROPERTY_INDEXES, STREET_GROUPS
from .stocks import STOCK_EVENT_IMPACTS, STOCK_IDS, STOCK_MAX_SHARES

AI_LEVELS: tuple[str, ...] = ("casual", "smart")

# Empirically optimized via 8-generation evolutionary self-play under V2.1 +
# City Stock Market + World Events (68.3% win rate in 240 unseen 1v3 games vs
# Casual baseline; avg net worth $5,547 vs $2,939).
TRAINED_SMART_WEIGHTS: dict[str, float] = {
    "w_brown": 1.028,
    "w_lightblue": 1.256,
    "w_pink": 1.488,
    "w_orange": 1.327,
    "w_red": 1.335,
    "w_yellow": 0.934,
    "w_green": 0.552,
    "w_darkblue": 1.100,
    "w_railroad": 1.096,
    "w_utility": 0.538,
    "buy_reserve": 57.574,
    "build_reserve_base": 86.908,
    "build_danger_mult": 0.202,
    "auction_complete_mult": 1.764,
    "auction_block_mult": 1.297,
    "auction_base_mult": 0.911,
    "jail_danger_stay": 231.017,
    "stock_buy_max_price": 89.830,
    "stock_sell_min_price": 122.747,
    "stock_event_buy_boost": 26.449,
    "stock_max_cash_frac": 0.207,
    "trade_cash_premium": 1.681,
    "trade_accept_margin": 1.043,
}

CASUAL_WEIGHTS: dict[str, float] = {
    "w_brown": 1.00,
    "w_lightblue": 1.00,
    "w_pink": 1.00,
    "w_orange": 1.00,
    "w_red": 1.00,
    "w_yellow": 1.00,
    "w_green": 1.00,
    "w_darkblue": 1.00,
    "w_railroad": 1.00,
    "w_utility": 1.00,
    "buy_reserve": 220.0,
    "build_reserve_base": 280.0,
    "build_danger_mult": 0.05,
    "auction_complete_mult": 1.05,
    "auction_block_mult": 1.00,
    "auction_base_mult": 0.75,
    "jail_danger_stay": 9999.0,
    "stock_buy_max_price": 105.0,
    "stock_sell_min_price": 125.0,
    "stock_event_buy_boost": 0.0,
    "stock_max_cash_frac": 0.10,
    "trade_cash_premium": 1.10,
    "trade_accept_margin": 1.15,
}


def _weights_for(level: str) -> dict[str, float]:
    return TRAINED_SMART_WEIGHTS if level == "smart" else CASUAL_WEIGHTS


def _group_w(w: dict[str, float], group: str | None) -> float:
    if not group:
        return 1.0
    return float(w.get(f"w_{group}", 1.0))


def _has_monopoly(game: Any, pid: int, group: str) -> bool:
    return all(game.props[i].owner == pid for i in GROUPS[group])


def _max_opponent_rent(game: Any, pid: int) -> int:
    best = 0
    for idx in PROPERTY_INDEXES:
        prop = game.props[idx]
        if prop.owner is None or prop.owner == pid or prop.mortgaged:
            continue
        sp = BOARD[idx]
        if sp.kind == "street":
            h = prop.houses
            r = sp.rent[h]
            if h == 0 and _has_monopoly(game, prop.owner, sp.group or ""):
                r *= 2
            if r > best:
                best = r
        elif sp.kind == "railroad":
            cnt = sum(
                1
                for ri in GROUPS["railroad"]
                if game.props[ri].owner == prop.owner and not game.props[ri].mortgaged
            )
            r = 25 * (2 ** max(0, cnt - 1))
            if r > best:
                best = r
    return best


def _active_and_pending_events(game: Any) -> tuple[str | None, str | None]:
    awe = getattr(game, "active_world_event", None)
    pwe = getattr(game, "pending_world_event", None)
    active_id = awe.get("id") if isinstance(awe, dict) else None
    pending_id = pwe.get("id") if isinstance(pwe, dict) else None
    return active_id, pending_id


def _stock_event_bias(game: Any, sid: str) -> float:
    active_id, pending_id = _active_and_pending_events(game)
    bias = 0.0
    for we in (active_id, pending_id):
        if we and sid in STOCK_EVENT_IMPACTS.get(we, {}):
            lo, hi = STOCK_EVENT_IMPACTS[we][sid]
            bias += (lo + hi) * 0.5
    return bias


def _property_strategic_value(
    game: Any,
    pid: int,
    sp_idx: int,
    w: dict[str, float],
    is_smart: bool,
    extra_owned: set[int] | None = None,
) -> float:
    sp = BOARD[sp_idx]
    g = sp.group
    val = sp.price * _group_w(w, g)
    if game.props[sp_idx].mortgaged:
        val *= 0.55
    if sp.kind == "street" and g:
        members = GROUPS[g]
        own_cnt = sum(
            1 for i in members if game.props[i].owner == pid or (extra_owned and i in extra_owned)
        )
        if own_cnt >= len(members) - 1:
            val *= w["auction_complete_mult"]
        elif is_smart:
            for opp in game.players:
                if opp.index != pid and opp.alive:
                    opp_cnt = sum(1 for i in members if game.props[i].owner == opp.index)
                    if opp_cnt == len(members) - 1:
                        val *= w["auction_block_mult"]
                        break
    elif sp.kind == "railroad":
        own_cnt = sum(1 for i in GROUPS["railroad"] if game.props[i].owner == pid)
        if own_cnt >= 2:
            val *= 1.18
    return val


def _choose_unmortgage_or_build(
    game: Any,
    actor: int,
    acts: dict[str, Any],
    w: dict[str, float],
    is_smart: bool,
) -> dict[str, Any] | None:
    p = game.players[actor]
    active_id, _ = _active_and_pending_events(game)
    danger = _max_opponent_rent(game, actor)
    reserve = w["build_reserve_base"] + w["build_danger_mult"] * danger
    if is_smart and active_id == "construction_boom":
        reserve *= 0.55

    # 1) Unmortgage properties in completed monopolies first, then high-weight streets
    can_unmort: list[int] = acts.get("can_unmortgage") or []
    redeem_costs: dict[str, int] = acts.get("redeem_costs") or {}
    if can_unmort:
        best_um = None
        best_um_score = -1.0
        for idx in can_unmort:
            cost = int(redeem_costs.get(str(idx), BOARD[idx].mortgage_value))
            sp = BOARD[idx]
            in_mono = sp.kind == "street" and sp.group and _has_monopoly(game, actor, sp.group)
            req_reserve = reserve * (0.6 if in_mono else 1.2)
            if p.cash - cost < req_reserve:
                continue
            score = _group_w(w, sp.group) * (2.5 if in_mono else 1.0)
            if score > best_um_score:
                best_um_score = score
                best_um = idx
        if best_um is not None:
            return {"type": "unmortgage", "space": best_um}

    # 2) Build houses/hotels (skip during rent_cap for smart AI)
    can_build: list[int] = acts.get("can_build") or []
    build_costs: dict[str, int] = acts.get("build_costs") or {}
    if can_build and not (is_smart and active_id == "rent_cap"):
        best_b = None
        best_roi = -1.0
        for idx in can_build:
            cost = int(build_costs.get(str(idx), BOARD[idx].house_cost))
            if p.cash - cost < reserve:
                continue
            sp = BOARD[idx]
            h = game.props[idx].houses
            if h >= 5:
                continue
            delta_r = sp.rent[h + 1] - sp.rent[h]
            roi = (delta_r / max(1, cost)) * _group_w(w, sp.group)
            if roi > best_roi:
                best_roi = roi
                best_b = idx
        if best_b is not None:
            return {"type": "build", "space": best_b}
    return None


def _choose_stock_action(
    game: Any,
    actor: int,
    acts: dict[str, Any],
    w: dict[str, float],
    is_smart: bool,
) -> dict[str, Any] | None:
    if not acts.get("stock_market"):
        return None
    if int(acts.get("stock_trades_left", 0)) <= 0:
        return None
    stocks = getattr(game, "stocks", None) or {}
    holdings = (getattr(game, "stock_holdings", None) or {}).get(actor) or {}
    p = game.players[actor]

    # 1) Consider selling overvalued or bearish-event stocks
    if acts.get("can_sell_stock"):
        best_sell = None
        best_sell_score = 0.0
        for sid in STOCK_IDS:
            qty = int(holdings.get(sid, 0))
            if qty <= 0 or sid not in stocks:
                continue
            price = int(stocks[sid]["price"])
            ev_bias = _stock_event_bias(game, sid) if is_smart else 0.0
            eff_price = price - ev_bias * 0.7
            if eff_price >= w["stock_sell_min_price"] or (is_smart and ev_bias <= -12 and price >= 85):
                score = eff_price - w["stock_sell_min_price"] + max(0.0, -ev_bias)
                if score > best_sell_score:
                    best_sell_score = score
                    best_sell = (sid, qty)
        if best_sell is not None:
            return {"type": "sell_stock", "stock": best_sell[0], "shares": best_sell[1]}

    # 2) Consider buying undervalued or bullish-event stocks
    if acts.get("can_buy_stock"):
        buy_prices: dict[str, int] = acts.get("stock_buy_prices") or {}
        danger = _max_opponent_rent(game, actor)
        reserve = w["build_reserve_base"] + w["build_danger_mult"] * danger
        avail = p.cash - reserve
        if avail < 60:
            return None
        max_budget = min(int(avail), int(p.cash * w["stock_max_cash_frac"]))
        best_buy = None
        best_buy_score = 0.0
        for sid in STOCK_IDS:
            cur_q = int(holdings.get(sid, 0))
            if cur_q >= STOCK_MAX_SHARES or sid not in stocks:
                continue
            price = int(stocks[sid]["price"])
            buy_p = int(buy_prices.get(sid, price + 5))
            if buy_p <= 0 or buy_p > max_budget or buy_p > p.cash:
                continue
            ev_bias = _stock_event_bias(game, sid) if is_smart else 0.0
            threshold = w["stock_buy_max_price"] + (
                w["stock_event_buy_boost"] if ev_bias > 5 else (-22.0 if ev_bias < -5 else 0.0)
            )
            if price <= threshold:
                score = (threshold - price) + ev_bias * 0.6
                if score > best_buy_score:
                    best_buy_score = score
                    best_buy = (sid, buy_p, STOCK_MAX_SHARES - cur_q)
        if best_buy is not None:
            sid, buy_p, room = best_buy
            qty = min(room, max_budget // buy_p)
            if qty >= 1:
                return {"type": "buy_stock", "stock": sid, "shares": int(qty)}
    return None


def _evaluate_incoming_trade(game: Any, actor: int, trade: dict[str, Any], w: dict[str, float], is_smart: bool) -> dict[str, Any]:
    # Trade structure: from, to, offer_cash, request_cash, offer_props, request_props, offer_jail_cards, request_jail_cards
    sender = int(trade["from"])
    offer_cash = int(trade.get("offer_cash", 0) or 0)
    request_cash = int(trade.get("request_cash", 0) or 0)
    offer_props = [int(x) for x in (trade.get("offer_props") or [])]
    request_props = [int(x) for x in (trade.get("request_props") or [])]
    offer_jc = int(trade.get("offer_jail_cards", 0) or 0)
    request_jc = int(trade.get("request_jail_cards", 0) or 0)

    p = game.players[actor]
    if request_cash > p.cash:
        return {"type": "reject_trade"}

    # Value gained by AI
    gain = float(offer_cash) + offer_jc * 45.0
    offer_set = set(offer_props)
    for idx in offer_props:
        gain += _property_strategic_value(game, actor, idx, w, is_smart, extra_owned=offer_set)

    # Value lost by AI (including penalty if handing sender a monopoly!)
    loss = float(request_cash) + request_jc * 45.0
    req_set = set(request_props)
    sender_completes_monopoly = False
    for idx in request_props:
        sp = BOARD[idx]
        v = _property_strategic_value(game, actor, idx, w, is_smart)
        if sp.kind == "street" and sp.group:
            members = GROUPS[sp.group]
            # Breaking own monopoly is catastrophic
            if _has_monopoly(game, actor, sp.group):
                v *= 2.4
            # Check if this hands sender a monopoly
            sender_after = sum(1 for i in members if game.props[i].owner == sender or i in req_set)
            if sender_after == len(members):
                sender_completes_monopoly = True
                v *= 1.55 if is_smart else 1.15
        loss += v

    # Check if AI also completes a monopoly from this trade
    ai_completes_monopoly = False
    for idx in offer_props:
        sp = BOARD[idx]
        if sp.kind == "street" and sp.group:
            members = GROUPS[sp.group]
            if sum(1 for i in members if game.props[i].owner == actor or i in offer_set) == len(members):
                ai_completes_monopoly = True
                break

    # Smart AI refuses to hand an opponent a monopoly unless it also gets one or huge cash premium
    if is_smart and sender_completes_monopoly and not ai_completes_monopoly:
        if gain < loss * 1.35:
            return {"type": "reject_trade"}

    if gain >= loss * w["trade_accept_margin"] and (p.cash - request_cash >= 60 or ai_completes_monopoly):
        return {"type": "accept_trade"}
    return {"type": "reject_trade"}


def _choose_proactive_trade(
    game: Any,
    actor: int,
    w: dict[str, float],
    is_smart: bool,
    trade_cooldown: dict[tuple[int, int], int] | None,
) -> dict[str, Any] | None:
    if not is_smart or getattr(game, "pending_trade", None) is not None:
        return None
    p = game.players[actor]
    rnd = int(getattr(game, "round_number", 1) or 1)
    # Only propose starting round 4, and keep a 3-round cooldown per (actor, target)
    if rnd < 4:
        return None
    for g in sorted(STREET_GROUPS, key=lambda grp: _group_w(w, grp), reverse=True):
        members = GROUPS[g]
        missing = [i for i in members if game.props[i].owner != actor]
        if len(missing) != 1:
            continue
        target_sp = missing[0]
        opp = game.props[target_sp].owner
        if opp is None or not game.players[opp].alive:
            continue
        # Cannot trade if group has buildings
        if any(game.props[i].houses > 0 for i in members):
            continue
        if trade_cooldown is not None:
            last_r = trade_cooldown.get((actor, opp), -99)
            if rnd - last_r < 3:
                continue

        # 1) Check for mutual monopoly swap
        opp_wants = None
        for og in STREET_GROUPS:
            if og == g:
                continue
            om = GROUPS[og]
            if any(game.props[i].houses > 0 for i in om):
                continue
            o_miss = [i for i in om if game.props[i].owner != opp]
            if len(o_miss) == 1 and game.props[o_miss[0]].owner == actor:
                opp_wants = o_miss[0]
                break

        if opp_wants is not None:
            v_get = BOARD[target_sp].price * _group_w(w, g)
            v_give = BOARD[opp_wants].price * _group_w(w, BOARD[opp_wants].group)
            diff = int((v_get - v_give) * 0.4)
            offer_cash = max(0, min(diff, max(0, p.cash - 150)))
            req_cash = max(0, min(-diff, max(0, game.players[opp].cash - 150))) if diff < 0 else 0
            if trade_cooldown is not None:
                trade_cooldown[(actor, opp)] = rnd
            return {
                "type": "propose_trade",
                "to": opp,
                "offer_props": [opp_wants],
                "request_props": [target_sp],
                "offer_cash": offer_cash,
                "request_cash": req_cash,
                "offer_jail_cards": 0,
                "request_jail_cards": 0,
            }

        # 2) Cash buyout for a stray property
        offer_cash = int(BOARD[target_sp].price * w["trade_cash_premium"])
        reserve = w["build_reserve_base"] + w["build_danger_mult"] * _max_opponent_rent(game, actor)
        if p.cash - offer_cash >= reserve:
            if trade_cooldown is not None:
                trade_cooldown[(actor, opp)] = rnd
            return {
                "type": "propose_trade",
                "to": opp,
                "offer_props": [],
                "request_props": [target_sp],
                "offer_cash": offer_cash,
                "request_cash": 0,
                "offer_jail_cards": 0,
                "request_jail_cards": 0,
            }
    return None


def _choose_emergency_funds_action(
    game: Any,
    actor: int,
    acts: dict[str, Any],
    w: dict[str, float],
) -> dict[str, Any]:
    prim = acts.get("primary") or []
    pending = acts.get("pending") or {}
    # 1) If transfer_fee on a mortgaged property is not worth paying, forfeit it
    if "forfeit_property" in prim and pending.get("space") is not None:
        sp_idx = int(pending["space"])
        if int(pending.get("amount", 0)) > BOARD[sp_idx].price * 0.6:
            return {"type": "forfeit_property", "space": sp_idx}

    # 2) Emergency-sell stocks first (95% value, zero monopoly damage)
    if acts.get("can_sell_stock"):
        stocks = getattr(game, "stocks", None) or {}
        holdings = (getattr(game, "stock_holdings", None) or {}).get(actor) or {}
        held = [
            (sid, int(holdings[sid]), int(stocks[sid]["price"]))
            for sid in STOCK_IDS
            if int(holdings.get(sid, 0)) > 0 and sid in stocks
        ]
        if held:
            # Sell highest price (or most negative event bias) first
            held.sort(key=lambda x: (x[2] - _stock_event_bias(game, x[0])), reverse=True)
            sid, qty, _ = held[0]
            return {"type": "sell_stock", "stock": sid, "shares": 1}

    # 3) Mortgage non-monopoly properties first (lowest group weight first)
    can_mort: list[int] = acts.get("can_mortgage") or []
    if can_mort:
        non_mono = [
            i for i in can_mort
            if not (BOARD[i].kind == "street" and BOARD[i].group and _has_monopoly(game, actor, BOARD[i].group))
        ]
        pool = non_mono if non_mono else can_mort
        sp_idx = min(pool, key=lambda i: (_group_w(w, BOARD[i].group), BOARD[i].price))
        return {"type": "mortgage", "space": sp_idx}

    # 4) Sell buildings from lowest-priority monopoly
    can_sell: list[int] = acts.get("can_sell") or []
    if can_sell:
        sp_idx = min(can_sell, key=lambda i: (_group_w(w, BOARD[i].group), -game.props[i].houses))
        return {"type": "sell_building", "space": sp_idx}

    # 5) Forfeit or declare bankruptcy
    if "forfeit_property" in prim and pending.get("space") is not None:
        return {"type": "forfeit_property", "space": int(pending["space"])}
    return {"type": "declare_bankruptcy"}


def choose_ai_action(
    game: Any,
    actor: int | None = None,
    trade_cooldown: dict[tuple[int, int], int] | None = None,
) -> dict[str, Any] | None:
    """Return the next valid action dict for an AI actor, or ``None`` if not AI's turn."""
    if game is None or game.phase == "game_over":
        return None
    acts = game.available_actions()
    req_actor = acts.get("actor")
    if req_actor is None:
        return None
    if actor is not None and int(actor) != int(req_actor):
        return None
    pid = int(req_actor)
    if not (0 <= pid < len(game.players)):
        return None
    player = game.players[pid]
    if not getattr(player, "is_ai", False) or not player.alive:
        return None

    level = getattr(player, "ai_level", "smart") or "smart"
    is_smart = level == "smart"
    w = _weights_for(level)
    phase = game.phase
    prim: list[str] = acts.get("primary") or []

    # ---- Emergency funds liquidation ----
    if phase == "awaiting_funds":
        return _choose_emergency_funds_action(game, pid, acts, w)

    # ---- Incoming trade response ----
    if phase == "awaiting_trade_response" and game.pending_trade is not None:
        return _evaluate_incoming_trade(game, pid, game.pending_trade, w, is_smart)

    # ---- Auction bidding ----
    if phase == "awaiting_auction" and acts.get("auction"):
        auc = acts["auction"]
        sp_idx = int(auc["space"])
        min_bid = int(auc.get("min_bid", 1) or 1)
        if "bid" in prim:
            val = _property_strategic_value(game, pid, sp_idx, w, is_smart) * w["auction_base_mult"]
            max_spend = max(0, player.cash - int(w["buy_reserve"] * 0.5))
            bid_cap = min(int(val), max_spend)
            if min_bid <= bid_cap:
                # Bid slightly faster when far below cap so auctions finish crisply
                step = 10 if (bid_cap - min_bid) >= 40 else (5 if (bid_cap - min_bid) >= 15 else 0)
                amount = min(bid_cap, min_bid + step)
                return {"type": "bid", "amount": max(min_bid, amount)}
        return {"type": "pass_auction"}

    # ---- Buy decision ----
    if phase == "awaiting_buy":
        sp_idx = acts.get("buy_space")
        if "buy" in prim and sp_idx is not None:
            sp = BOARD[int(sp_idx)]
            val = _property_strategic_value(game, pid, int(sp_idx), w, is_smart)
            # Buy if we have reserve cushion OR property is strategically high value (completes/blocks monopoly)
            if player.cash - sp.price >= w["buy_reserve"] or val >= sp.price * 1.15:
                return {"type": "buy"}
        return {"type": "skip_buy"}

    # ---- Jail choice ----
    if phase == "awaiting_jail_choice":
        unowned = sum(1 for i in PROPERTY_INDEXES if game.props[i].owner is None)
        danger = _max_opponent_rent(game, pid)
        want_out = (danger < w["jail_danger_stay"]) and (unowned >= 4 or player.jail_turns >= 2)
        if want_out:
            if "use_jail_card" in prim:
                return {"type": "use_jail_card"}
            if "pay_bail" in prim and player.cash >= 120:
                return {"type": "pay_bail"}
        return {"type": "roll_jail"}

    # ---- Pre-roll or post-roll management ----
    if phase in ("awaiting_roll", "awaiting_turn_end"):
        # Unmortgage / build before rolling or ending turn
        mgmt = _choose_unmortgage_or_build(game, pid, acts, w, is_smart)
        if mgmt is not None:
            return mgmt

        # Stock market trading (1 trade/turn)
        st_act = _choose_stock_action(game, pid, acts, w, is_smart)
        if st_act is not None:
            return st_act

        # Proactive monopoly trade (only on awaiting_turn_end so roll happens first)
        if phase == "awaiting_turn_end" and acts.get("can_trade"):
            tr = _choose_proactive_trade(game, pid, w, is_smart, trade_cooldown)
            if tr is not None:
                return tr

        if phase == "awaiting_roll" and "roll" in prim:
            return {"type": "roll"}
        if phase == "awaiting_turn_end" and "end_turn" in prim:
            return {"type": "end_turn"}

    # Fallback: pick first safe primary action
    for fallback in ("end_turn", "roll", "roll_jail", "skip_buy", "pass_auction", "reject_trade"):
        if fallback in prim:
            return {"type": fallback}
    return None
