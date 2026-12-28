"""Rule-inspired & trained AI player decision engine for Monopoly (standard library only).

Supports two difficulty tiers:
- ``casual``: Accessible baseline AI for relaxed play.
- ``smart``: Rule-aware & evolutionary self-play trained AI optimized under the
  V2.3–V2.4 rules:
  - 2d6 lookahead danger & expected-value engine (used for Railroad Express
    Transfer, Jail stay/exit timing, and dynamic cash reserves)
  - High-Rent Shield (``rent_shield_until_round``, 40% off next developed hit)
    and Trade Rent-Free Passes (``rent_free_passes``) valuation & negotiation
  - Utility infrastructure build-commission & Railroad/Utility asset-stock
    dividend synergy (``transit`` +$2/RR, ``energy`` +$3/utility)
  - Long-term stock dividend protection (5-round 1.5x), 12% short-term sell tax
    avoidance, 12% forecast-premium discipline, and ``ai_compute_boom`` /
    ``wall_street_dividend`` event awareness
  - Exact 15% build-cost periodic property upkeep reservation (every 5 rounds)
  - Full 19-event World Event tactics (``earthquake`` targeted side avoidance,
    ``urban_renewal``, ``ecb_rate_cut``, ``world_expo``, ``spring_festival_rush``,
    ``blizzard``, ``antitrust_audit``, ``rent_cap``, ``construction_boom``, etc.)
"""
from __future__ import annotations

import math
from typing import Any

from .board import BOARD, GROUPS, PROPERTY_INDEXES, STREET_GROUPS
from .stocks import (
    STOCK_BY_ID,
    STOCK_DIVIDEND_INTERVAL,
    STOCK_EVENT_IMPACTS,
    STOCK_IDS,
    STOCK_LONG_TERM_DIV_MULT,
    STOCK_MAX_SHARES,
    STOCK_MAX_TOTAL_SHARES,
    STOCK_RAILROAD_DIV_BONUS,
    STOCK_UTILITY_DIV_BONUS,
)
from .world_events import BOARD_SIDES

AI_LEVELS: tuple[str, ...] = ("casual", "smart")

# Exact 2d6 roll probabilities (sum -> prob = weight / 36)
_DICE_2D6: tuple[tuple[int, float], ...] = (
    (2, 1.0 / 36.0),
    (3, 2.0 / 36.0),
    (4, 3.0 / 36.0),
    (5, 4.0 / 36.0),
    (6, 5.0 / 36.0),
    (7, 6.0 / 36.0),
    (8, 5.0 / 36.0),
    (9, 4.0 / 36.0),
    (10, 3.0 / 36.0),
    (11, 2.0 / 36.0),
    (12, 1.0 / 36.0),
)

# Empirically optimized via evolutionary self-play and calibrated for V2.3–V2.4 rules.
TRAINED_SMART_WEIGHTS: dict[str, float] = {
    "w_brown": 1.002,
    "w_lightblue": 1.237,
    "w_pink": 1.322,
    "w_orange": 1.327,
    "w_red": 1.335,
    "w_yellow": 0.893,
    "w_green": 0.560,
    "w_darkblue": 1.105,
    "w_railroad": 1.140,
    "w_utility": 0.780,
    "buy_reserve": 57.574,
    "build_reserve_base": 59.569,
    "build_danger_mult": 0.202,
    "auction_complete_mult": 1.764,
    "auction_block_mult": 1.473,
    "auction_base_mult": 0.869,
    "jail_danger_stay": 316.722,
    "stock_buy_max_price": 91.532,
    "stock_sell_min_price": 117.733,
    "stock_event_buy_boost": 25.802,
    "stock_max_cash_frac": 0.158,
    "trade_cash_premium": 1.691,
    "trade_accept_margin": 1.043,
    "stock_early_unowned_gate": 15.980,
    "stock_div_weight": 1.907,
    "build_3house_bonus": 1.424,
    "pending_tax_reserve": 178.698,
    "rr_34_block_mult": 1.665,
    "leader_trade_penalty": 1.271,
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
    "stock_early_unowned_gate": 0.0,
    "stock_div_weight": 0.0,
    "build_3house_bonus": 1.0,
    "pending_tax_reserve": 0.0,
    "rr_34_block_mult": 1.0,
    "leader_trade_penalty": 1.0,
}


def _weights_for(level: str) -> dict[str, float]:
    return TRAINED_SMART_WEIGHTS if level == "smart" else CASUAL_WEIGHTS


def _group_w(w: dict[str, float], group: str | None) -> float:
    if not group:
        return 1.0
    return float(w.get(f"w_{group}", 1.0))


def _has_monopoly(game: Any, pid: int, group: str) -> bool:
    return all(game.props[i].owner == pid for i in GROUPS[group])


def _active_and_pending_events(game: Any) -> tuple[str | None, str | None]:
    awe = getattr(game, "active_world_event", None)
    pwe = getattr(game, "pending_world_event", None)
    active_id = awe.get("id") if isinstance(awe, dict) else None
    pending_id = pwe.get("id") if isinstance(pwe, dict) else None
    return active_id, pending_id


def _event_params(ev: Any) -> dict[str, Any]:
    if isinstance(ev, dict):
        return ev.get("params") or {}
    return {}


def _player_net_worth(game: Any, pid: int) -> int:
    p = game.players[pid]
    if not p.alive:
        return 0
    tot = int(p.cash)
    for idx in PROPERTY_INDEXES:
        prop = game.props[idx]
        if prop.owner == pid:
            sp = BOARD[idx]
            tot += (sp.price // 2) if prop.mortgaged else sp.price
            tot += prop.houses * sp.house_cost
    stocks = getattr(game, "stocks", None) or {}
    holdings = (getattr(game, "stock_holdings", None) or {}).get(pid) or {}
    for sid in STOCK_IDS:
        qty = int(holdings.get(sid, 0))
        if qty > 0 and sid in stocks:
            tot += qty * int(stocks[sid]["price"])
    return tot


def _leader_id(game: Any) -> int | None:
    alive_ids = [p.index for p in game.players if p.alive]
    if not alive_ids:
        return None
    return max(alive_ids, key=lambda pid: _player_net_worth(game, pid))


def _has_rent_shield(game: Any, pid: int) -> bool:
    p = game.players[pid]
    rnd = int(getattr(game, "round_number", 1) or 1)
    return int(getattr(p, "rent_shield_until_round", 0) or 0) >= rnd


def _rent_free_count(game: Any, tenant: int, landlord: int) -> int:
    rfp = getattr(game, "rent_free_passes", None) or {}
    return int(rfp.get(f"{tenant}:{landlord}", 0) or 0)


def _estimated_property_upkeep(game: Any, pid: int) -> int:
    """Exact V2.4 upkeep: 15% of total building cost, rounded up to $5."""
    total_cost = 0
    for idx in PROPERTY_INDEXES:
        prop = game.props[idx]
        if prop.owner == pid and prop.houses > 0:
            total_cost += prop.houses * BOARD[idx].house_cost
    if total_cost <= 0:
        return 0
    raw = math.ceil(total_cost * 15 / 100.0)
    return ((raw + 4) // 5) * 5


def _unmortgaged_count(game: Any, pid: int, group: str) -> int:
    return sum(
        1 for i in GROUPS[group]
        if game.props[i].owner == pid and not game.props[i].mortgaged
    )


def _estimated_space_rent(game: Any, tenant: int, space_idx: int) -> int:
    """Estimate actual rent ``tenant`` would pay if landing on ``space_idx``."""
    sp = BOARD[space_idx]
    if not sp.is_property:
        return 0
    prop = game.props[space_idx]
    owner = prop.owner
    if owner is None or owner == tenant or prop.mortgaged:
        return 0
    if _rent_free_count(game, tenant, owner) > 0:
        return 0

    awe = getattr(game, "active_world_event", None)
    ev_id = awe.get("id") if isinstance(awe, dict) else None
    ev_params = _event_params(awe)

    if ev_id == "antitrust_audit":
        if sp.group == ev_params.get("group") and owner == ev_params.get("target_player"):
            return 0
    if ev_id == "blizzard":
        if sp.kind in ("railroad", "utility") or (31 <= space_idx <= 39):
            return 0

    rent = 0
    if sp.kind == "street":
        h = prop.houses
        rent = sp.rent[h]
        if h == 0 and sp.group and _has_monopoly(game, owner, sp.group):
            if not any(game.props[mi].mortgaged for mi in GROUPS[sp.group]):
                rent *= 2
    elif sp.kind == "railroad":
        cnt = sum(1 for ri in GROUPS["railroad"] if game.props[ri].owner == owner)
        rent = 25 * (2 ** max(0, cnt - 1))
    elif sp.kind == "utility":
        cnt = sum(1 for ui in GROUPS["utility"] if game.props[ui].owner == owner)
        rent = (10 if cnt >= 2 else 4) * 7

    if rent <= 0:
        return 0

    if ev_id == "spring_festival_rush" and sp.kind == "railroad":
        rent *= 2
    elif ev_id == "urban_renewal" and sp.group in ("brown", "lightblue"):
        rent *= 2
    elif ev_id == "world_expo" and space_idx == ev_params.get("space"):
        rent *= 3
    elif ev_id == "financial_crisis":
        rent = max(1, (rent * 70 + 50) // 100)
    elif ev_id == "rent_cap":
        rent = min(rent, 180)

    # V2.3.2 High-Rent Shield: 40% off next developed street hit
    if sp.kind == "street" and prop.houses > 0 and _has_rent_shield(game, tenant):
        rent = int(round((rent * 0.6) / 10.0)) * 10

    return rent


def _max_opponent_rent(game: Any, pid: int) -> int:
    best = 0
    for idx in PROPERTY_INDEXES:
        r = _estimated_space_rent(game, pid, idx)
        if r > best:
            best = r
    return best


def _ahead_danger_from(game: Any, pid: int, pos: int) -> tuple[float, int]:
    """Return ``(expected_rent, max_rent)`` over 2d6 steps ahead of ``pos``."""
    exp_rent = 0.0
    max_rent = 0
    for step, prob in _DICE_2D6:
        dest = (pos + step) % 40
        r = _estimated_space_rent(game, pid, dest)
        exp_rent += prob * r
        if r > max_rent:
            max_rent = r
    return exp_rent, max_rent


def _estimated_space_tax(game: Any, pid: int, kind: str) -> int:
    """Approximate V2.3 progressive income/luxury tax without mutating engine."""
    calc = getattr(game, "_calc_space_tax", None)
    if callable(calc):
        try:
            return int(calc(pid, kind))
        except Exception:
            pass
    return 200 if kind == "income_tax" else 100


def _stock_event_bias(game: Any, sid: str) -> float:
    active_id, pending_id = _active_and_pending_events(game)
    bias = 0.0
    for we in (active_id, pending_id):
        if we and sid in STOCK_EVENT_IMPACTS.get(we, {}):
            lo, hi = STOCK_EVENT_IMPACTS[we][sid]
            bias += (lo + hi) * 0.5
    return bias


def _effective_stock_dividend(game: Any, pid: int, sid: str, long_term: bool = False) -> float:
    """True per-share quarterly dividend including V2.4 railroad/utility synergy."""
    base = float(STOCK_BY_ID.get(sid, {}).get("dividend", 0))
    synergy = 0.0
    if sid == "transit":
        synergy = _unmortgaged_count(game, pid, "railroad") * STOCK_RAILROAD_DIV_BONUS
    elif sid == "energy":
        synergy = _unmortgaged_count(game, pid, "utility") * STOCK_UTILITY_DIV_BONUS
    eff = base + synergy
    if long_term:
        eff *= STOCK_LONG_TERM_DIV_MULT
    active_id, pending_id = _active_and_pending_events(game)
    if active_id == "wall_street_dividend" or pending_id == "wall_street_dividend":
        eff *= 2.0
    return eff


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

    holdings = (getattr(game, "stock_holdings", None) or {}).get(pid) or {}
    stock_on = bool(getattr(game, "house_rules", {}).get("stock_market", False))
    assets_on = bool(getattr(game, "features", {}).get("assets", True))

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
        own_cnt = sum(
            1 for i in GROUPS["railroad"] if game.props[i].owner == pid or (extra_owned and i in extra_owned)
        )
        if own_cnt >= 2:
            val *= 1.22
        elif is_smart and own_cnt == 1:
            # 2nd railroad unlocks Railroad Express Transfer mobility
            val *= 1.12
        elif is_smart:
            for opp in game.players:
                if opp.index != pid and opp.alive:
                    opp_cnt = sum(1 for i in GROUPS["railroad"] if game.props[i].owner == opp.index)
                    if opp_cnt >= 2:
                        val *= 1.25
                        break
        # V2.4 asset-stock dividend synergy with transit stock
        if is_smart and stock_on:
            t_shares = int(holdings.get("transit", 0) or 0)
            if t_shares > 0:
                val += t_shares * 18.0
    elif sp.kind == "utility" and is_smart:
        # V2.4 utility infrastructure build commission (20% house / 25% hotel)
        if assets_on:
            alive_opps = sum(1 for op in game.players if op.alive and op.index != pid)
            total_houses = sum(game.props[i].houses for i in PROPERTY_INDEXES)
            # Highest value early/mid-game when opponents still have many buildings to construct
            if total_houses < 24 and alive_opps >= 1:
                val += 28.0 * min(alive_opps, 3) * max(0.35, 1.0 - total_houses / 32.0)
        # V2.4 asset-stock dividend synergy with energy stock (+$3/share/utility)
        if stock_on:
            e_shares = int(holdings.get("energy", 0) or 0)
            if e_shares > 0:
                val += e_shares * 25.0
    return val


def _estimate_rent_free_pass_value(
    game: Any,
    landlord: int,
    extra_props: set[int] | None = None,
    lost_props: set[int] | None = None,
) -> float:
    """Estimated dollar value of ONE rent-free pass against ``landlord``."""
    extra = extra_props or set()
    lost = lost_props or set()
    owned: list[int] = []
    for idx in PROPERTY_INDEXES:
        if idx in lost:
            continue
        if game.props[idx].owner == landlord or idx in extra:
            owned.append(idx)
    if not owned:
        return 0.0

    owned_set = set(owned)
    rents: list[float] = []
    for idx in owned:
        sp = BOARD[idx]
        prop = game.props[idx]
        if prop.mortgaged and idx not in extra:
            continue
        if sp.kind == "street" and sp.group:
            has_mono = all(mi in owned_set for mi in GROUPS[sp.group])
            h = prop.houses
            if h > 0:
                r = float(sp.rent[h])
            elif has_mono:
                # Completed monopoly is likely to be developed to ~2-3 houses soon
                r = float(sp.rent[2]) * 0.65
            else:
                r = float(sp.rent[0])
            rents.append(r)
        elif sp.kind == "railroad":
            rr_cnt = sum(1 for ri in GROUPS["railroad"] if ri in owned_set)
            rents.append(float(25 * (2 ** max(0, rr_cnt - 1))))
        elif sp.kind == "utility":
            u_cnt = sum(1 for ui in GROUPS["utility"] if ui in owned_set)
            rents.append(float((10 if u_cnt >= 2 else 4) * 7))

    if not rents:
        return 0.0
    # Weighted toward higher-rent spaces since passes are most impactful there
    rents.sort(reverse=True)
    top_avg = sum(rents[:3]) / min(3, len(rents))
    overall_avg = sum(rents) / len(rents)
    return min(360.0, 0.6 * top_avg + 0.4 * overall_avg)


def _rent_free_bundle_value(single_val: float, count: int, existing_count: int = 0, cap: int = 4) -> float:
    """Discounted value of ``count`` rent-free passes with diminishing marginal utility."""
    if count <= 0 or single_val <= 0.0:
        return 0.0
    existing = max(0, int(existing_count))
    useful = max(0, min(count, cap - existing)) if cap > 0 else count
    if useful <= 0:
        return 0.0
    tot = 0.0
    disc = 0.85 ** existing
    for _ in range(useful):
        tot += single_val * disc
        disc *= 0.85
    return tot


def _required_cash_reserve(game: Any, actor: int, w: dict[str, float], is_smart: bool) -> float:
    """Dynamic cash reserve accounting for local 2d6 danger, upkeep, and pending events."""
    active_id, pending_id = _active_and_pending_events(game)
    rnd = int(getattr(game, "round_number", 1) or 1)
    p = game.players[actor]

    global_danger = _max_opponent_rent(game, actor)
    if is_smart:
        exp_ahead, max_ahead = _ahead_danger_from(game, actor, p.position)
        # Blend global threat with immediate 2d6 threat ahead
        eff_danger = 0.55 * global_danger + 0.45 * max_ahead + 0.35 * exp_ahead
    else:
        eff_danger = float(global_danger)

    reserve = w["build_reserve_base"] + w["build_danger_mult"] * eff_danger
    if is_smart:
        if active_id == "construction_boom":
            reserve *= 0.55
        if _has_rent_shield(game, actor):
            reserve *= 0.85
        if pending_id in ("financial_crisis", "wealth_tax_stimulus"):
            reserve += w["pending_tax_reserve"]
        if rnd % 5 == 4:
            reserve += _estimated_property_upkeep(game, actor)
    return reserve


def _choose_unmortgage_or_build(
    game: Any,
    actor: int,
    acts: dict[str, Any],
    w: dict[str, float],
    is_smart: bool,
) -> dict[str, Any] | None:
    p = game.players[actor]
    active_id, pending_id = _active_and_pending_events(game)
    active_params = _event_params(getattr(game, "active_world_event", None))
    pending_params = _event_params(getattr(game, "pending_world_event", None))
    reserve = _required_cash_reserve(game, actor, w, is_smart)

    # 1) Unmortgage properties: pause non-urgent redemptions if ecb_rate_cut (0% interest) is pending next round
    can_unmort: list[int] = acts.get("can_unmortgage") or []
    redeem_costs: dict[str, int] = acts.get("redeem_costs") or {}
    unmort_interest = bool(getattr(game, "features", {}).get("unmortgage_interest", False))
    stock_on = bool(getattr(game, "house_rules", {}).get("stock_market", False))
    holdings = (getattr(game, "stock_holdings", None) or {}).get(actor) or {}

    if can_unmort and not (is_smart and pending_id == "ecb_rate_cut" and unmort_interest):
        best_um = None
        best_um_score = -1.0
        for idx in can_unmort:
            cost = int(redeem_costs.get(str(idx), BOARD[idx].mortgage_value))
            sp = BOARD[idx]
            in_mono = sp.kind == "street" and sp.group and _has_monopoly(game, actor, sp.group)
            req_reserve = reserve * (0.55 if (in_mono or active_id == "ecb_rate_cut") else 1.15)
            if p.cash - cost < req_reserve:
                continue
            score = _group_w(w, sp.group) * (2.5 if in_mono else 1.0)
            if is_smart:
                if active_id == "world_expo" and idx == active_params.get("space"):
                    score *= 2.2
                elif active_id == "spring_festival_rush" and sp.kind == "railroad":
                    score *= 1.8
                elif active_id == "urban_renewal" and sp.group in ("brown", "lightblue"):
                    score *= 1.7
                if stock_on and sp.kind == "railroad" and int(holdings.get("transit", 0) or 0) > 0:
                    score *= 1.45
                if stock_on and sp.kind == "utility" and int(holdings.get("energy", 0) or 0) > 0:
                    score *= 1.50
            if score > best_um_score:
                best_um_score = score
                best_um = idx
        if best_um is not None:
            return {"type": "unmortgage", "space": best_um}

    # 2) Build houses/hotels
    can_build: list[int] = acts.get("can_build") or []
    build_costs: dict[str, int] = acts.get("build_costs") or {}
    if can_build and not (
        is_smart and (active_id == "rent_cap" or pending_id in ("rent_cap", "construction_boom"))
    ):
        quake_spaces: set[int] = set()
        if is_smart and pending_id == "earthquake":
            q_side = str(pending_params.get("side") or "")
            if q_side in BOARD_SIDES:
                quake_spaces = set(BOARD_SIDES[q_side])
            else:
                # Unknown side -> pause all building for 1 turn
                return None

        best_b = None
        best_roi = -1.0
        bonus_3h = w.get("build_3house_bonus", 1.0)
        for idx in can_build:
            if idx in quake_spaces:
                continue
            sp = BOARD[idx]
            # Wait 1 round for 50%-off urban_renewal on brown/lightblue
            if is_smart and pending_id == "urban_renewal" and sp.group in ("brown", "lightblue"):
                continue
            cost = int(build_costs.get(str(idx), sp.house_cost))
            eff_reserve = reserve * (0.6 if (is_smart and active_id == "urban_renewal" and sp.group in ("brown", "lightblue")) else 1.0)
            if p.cash - cost < eff_reserve:
                continue
            h = game.props[idx].houses
            if h >= 5:
                continue
            delta_r = sp.rent[h + 1] - sp.rent[h]
            # Account for V2.4 15% build-cost periodic upkeep drag
            upkeep_drag = sp.house_cost * 0.03 if is_smart else 0.0
            roi = (max(1.0, delta_r - upkeep_drag) / max(1, cost)) * _group_w(w, sp.group)
            if is_smart:
                if active_id == "world_expo" and idx == active_params.get("space"):
                    roi *= 2.0
                elif active_id == "urban_renewal" and sp.group in ("brown", "lightblue"):
                    roi *= 1.6
                if sp.group and bonus_3h > 1.0:
                    max_h_g = max(game.props[mi].houses for mi in GROUPS[sp.group])
                    if 1 <= max_h_g <= 2 and h < 3:
                        roi *= bonus_3h
                    elif h == 2:
                        roi *= 1.0 + (bonus_3h - 1.0) * 1.2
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
    # Cap AI to at most 2 stock actions per turn (e.g. 1 sell + 1 buy) to avoid churning
    if int(getattr(game, "stock_trades_this_turn", 0) or 0) >= 2:
        return None
    stocks = getattr(game, "stocks", None) or {}
    holdings = (getattr(game, "stock_holdings", None) or {}).get(actor) or {}
    bought_this_turn = set(acts.get("stock_bought_this_turn") or [])
    short_term_map: dict[str, int] = acts.get("stock_short_term_shares") or {}
    long_term_map: dict[str, int] = acts.get("stock_long_term_shares") or {}
    forecast_bullish = set(acts.get("stock_forecast_bullish") or [])
    sell_prices: dict[str, int] = acts.get("stock_sell_prices") or {}
    p = game.players[actor]
    rnd = int(getattr(game, "round_number", 1) or 1)
    active_id, pending_id = _active_and_pending_events(game)
    crisis_near = active_id == "financial_crisis" or pending_id == "financial_crisis"
    div_near = (rnd % STOCK_DIVIDEND_INTERVAL) in (STOCK_DIVIDEND_INTERVAL - 1, 0)

    # 1) Consider selling overvalued or bearish-event stocks (skip stocks bought this turn)
    if acts.get("can_sell_stock"):
        best_sell = None
        best_sell_score = 0.0
        for sid in STOCK_IDS:
            qty = int(holdings.get(sid, 0))
            if qty <= 0 or sid not in stocks or sid in bought_this_turn:
                continue
            price = int(stocks[sid]["price"])
            net_sell_p = int(sell_prices.get(sid, price))
            st_cnt = int(short_term_map.get(sid, 0))
            lt_cnt = int(long_term_map.get(sid, 0))
            ev_bias = _stock_event_bias(game, sid) if is_smart else 0.0

            # Hold techfin through pending ai_compute_boom (+$20/share instant cash + surge)
            if is_smart and sid == "techfin" and pending_id == "ai_compute_boom":
                continue

            eff_price = net_sell_p - ev_bias * 0.7
            if is_smart:
                eff_div = _effective_stock_dividend(game, actor, sid, long_term=(lt_cnt > 0))
                if (rnd % STOCK_DIVIDEND_INTERVAL == STOCK_DIVIDEND_INTERVAL - 1) and not crisis_near:
                    eff_price -= eff_div * w.get("stock_div_weight", 0.0) * 0.85
                elif lt_cnt > 0 and not crisis_near:
                    # Protect 1.5x long-term dividend shares from premature exit
                    eff_price -= eff_div * 1.2

            if eff_price >= w["stock_sell_min_price"] or (is_smart and ev_bias <= -12 and net_sell_p >= 85):
                # Prefer selling only tax-free shares first if a mix exists and it's not a severe crash
                sell_qty = qty
                if is_smart and 0 < st_cnt < qty and ev_bias > -12:
                    sell_qty = qty - st_cnt
                score = eff_price - w["stock_sell_min_price"] + max(0.0, -ev_bias)
                if score > best_sell_score:
                    best_sell_score = score
                    best_sell = (sid, sell_qty)
        if best_sell is not None:
            return {"type": "sell_stock", "stock": best_sell[0], "shares": best_sell[1]}

    # 2) Consider buying undervalued, dividend-rich, or bullish-event stocks
    if acts.get("can_buy_stock"):
        buy_prices: dict[str, int] = acts.get("stock_buy_prices") or {}
        unowned = sum(1 for i in PROPERTY_INDEXES if game.props[i].owner is None)
        reserve = _required_cash_reserve(game, actor, w, is_smart)
        avail = p.cash - reserve
        if avail < 60:
            return None
        early_gate = w.get("stock_early_unowned_gate", 0.0)
        cash_frac = w["stock_max_cash_frac"]
        if is_smart and unowned >= early_gate > 0:
            # Early land-grab cash protection: keep cash liquid for properties & auctions
            cash_frac *= 0.35
        max_budget = min(int(avail), int(p.cash * cash_frac))
        if max_budget < 50:
            return None
        total_held = sum(int(holdings.get(sid, 0)) for sid in STOCK_IDS)
        total_room = STOCK_MAX_TOTAL_SHARES - total_held
        if total_room <= 0:
            return None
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
            buyers_cnt = int(stocks[sid].get("round_buyers", 0) or 0)
            slip = max(0, buy_p - price)
            instant_bonus = 0.0

            if is_smart:
                # Special V2.3/V2.4 event: ai_compute_boom pays +$20/share cash to techfin holders
                if sid == "techfin" and pending_id == "ai_compute_boom":
                    instant_bonus = 20.0
                if unowned >= early_gate > 0 and ev_bias < 8 and instant_bonus <= 0 and price > 78:
                    continue
                # Respect crowded-trade dampening (2+ buyers)
                if buyers_cnt >= 1 and ev_bias > 0 and (ev_bias + instant_bonus) < 18:
                    continue
                # Respect 12% forecast premium: don't chase weak bullish forecasts
                if sid in forecast_bullish and (ev_bias + instant_bonus) < 14 and slip >= 12:
                    continue
                eff_div = _effective_stock_dividend(game, actor, sid, long_term=False)
                div_bonus = eff_div * w.get("stock_div_weight", 0.0)
                if div_near and not crisis_near:
                    div_bonus *= 1.4
                elif crisis_near:
                    div_bonus *= 0.3
            else:
                div_bonus = 0.0

            threshold = (
                w["stock_buy_max_price"]
                + div_bonus
                + instant_bonus
                + (w["stock_event_buy_boost"] if ev_bias > 5 else (-22.0 if ev_bias < -5 else 0.0))
                - slip
            )
            if price <= threshold:
                score = (threshold - price) + ev_bias * 0.6 + instant_bonus * 0.5
                if score > best_buy_score:
                    best_buy_score = score
                    best_buy = (sid, buy_p, min(STOCK_MAX_SHARES - cur_q, total_room))
        if best_buy is not None:
            sid, buy_p, room = best_buy
            qty = min(room, max_budget // buy_p)
            if qty >= 1:
                return {"type": "buy_stock", "stock": sid, "shares": int(qty)}
    return None


def _evaluate_position_ev(
    game: Any,
    actor: int,
    pos: int,
    w: dict[str, float],
    is_smart: bool,
) -> float:
    """Expected 1-turn value of starting next roll from ``pos`` (exact 2d6)."""
    p = game.players[actor]
    leader = _leader_id(game)
    double_go = bool(getattr(game, "house_rules", {}).get("double_go", False))
    fp_jackpot = bool(getattr(game, "house_rules", {}).get("free_parking_jackpot", False))
    fp_pool = int(getattr(game, "free_parking_pool", 0) or 0)
    ev = 0.0

    for step, prob in _DICE_2D6:
        dest = (pos + step) % 40
        step_val = 0.0
        # Passing or landing on GO
        if pos + step >= 40:
            step_val += 300.0 if (dest == 0 and double_go) else 200.0

        sp = BOARD[dest]
        if sp.is_property:
            prop = game.props[dest]
            if prop.owner is None:
                if p.cash >= sp.price:
                    strat = _property_strategic_value(game, actor, dest, w, is_smart)
                    step_val += max(0.0, strat - sp.price) * 0.65 + 15.0
            elif prop.owner != actor:
                r = float(_estimated_space_rent(game, actor, dest))
                # Risk-averse tail penalty when a single hit threatens liquidity/bankruptcy
                if r >= max(1.0, p.cash * 0.80):
                    r *= 1.85
                elif r >= max(1.0, p.cash * 0.50):
                    r *= 1.40
                step_val -= r
        elif sp.kind in ("income_tax", "luxury_tax"):
            step_val -= float(_estimated_space_tax(game, actor, sp.kind))
        elif sp.kind == "free_parking" and fp_jackpot and fp_pool > 0:
            # Leader receives half; non-leader receives full pool
            step_val += float(fp_pool * (0.5 if actor == leader else 1.0))
        elif sp.kind == "go_to_jail":
            # Jail is mildly bad early, mildly good when board is dangerous
            danger = _max_opponent_rent(game, actor)
            step_val += 20.0 if danger >= w["jail_danger_stay"] else -45.0

        ev += prob * step_val
    return ev


def _choose_railroad_transfer(
    game: Any,
    actor: int,
    acts: dict[str, Any],
    w: dict[str, float],
    is_smart: bool,
) -> dict[str, Any] | None:
    """Use V2.4 Railroad Express Transfer when jumping to another owned RR has positive EV."""
    if not is_smart:
        return None
    targets: list[int] = acts.get("railroad_transfer_targets") or []
    if not targets:
        return None
    fee = int(acts.get("railroad_transfer_fee", 50) or 50)
    p = game.players[actor]
    if p.cash - fee < max(60.0, w["buy_reserve"]):
        return None

    cur_pos = int(p.position)
    cur_ev = _evaluate_position_ev(game, actor, cur_pos, w, is_smart)
    best_target = None
    best_gain = 0.0
    for t in targets:
        t_ev = _evaluate_position_ev(game, actor, int(t), w, is_smart)
        net_gain = t_ev - cur_ev - fee
        if net_gain > best_gain:
            best_gain = net_gain
            best_target = int(t)

    # Require a clear positive edge ($18+ net EV) so AI doesn't waste $50 on noise
    if best_target is not None and best_gain >= 18.0:
        return {"type": "railroad_transfer", "to": best_target}
    return None


def _evaluate_incoming_trade(game: Any, actor: int, trade: dict[str, Any], w: dict[str, float], is_smart: bool) -> dict[str, Any]:
    # Trade fields: from, to, offer_cash, request_cash, offer_props, request_props,
    # offer_jail_cards, request_jail_cards, offer_rent_free, request_rent_free
    sender = int(trade["from"])
    offer_cash = int(trade.get("offer_cash", 0) or 0)
    request_cash = int(trade.get("request_cash", 0) or 0)
    offer_props = [int(x) for x in (trade.get("offer_props") or [])]
    request_props = [int(x) for x in (trade.get("request_props") or [])]
    offer_jc = int(trade.get("offer_jail_cards", 0) or 0)
    request_jc = int(trade.get("request_jail_cards", 0) or 0)
    offer_rf = int(trade.get("offer_rent_free", 0) or 0)
    request_rf = int(trade.get("request_rent_free", 0) or 0)

    p = game.players[actor]
    if request_cash > p.cash:
        return {"type": "reject_trade"}

    # Reject pure rent-free-pass-for-cash drain offers (no real property/card offered)
    if offer_rf > 0 and not offer_props and offer_jc == 0 and offer_cash == 0 and request_cash > 0:
        return {"type": "reject_trade"}

    offer_set = set(offer_props)
    req_set = set(request_props)

    # Value gained by AI
    gain = float(offer_cash) + offer_jc * 45.0
    for idx in offer_props:
        gain += _property_strategic_value(game, actor, idx, w, is_smart, extra_owned=offer_set)
    if offer_rf > 0:
        pass_v = _estimate_rent_free_pass_value(game, sender, extra_props=req_set, lost_props=offer_set)
        existing_rf = int(getattr(game, "rent_free_passes", {}).get(f"{actor}:{sender}", 0))
        gain += _rent_free_bundle_value(pass_v, offer_rf, existing_count=existing_rf, cap=4) * (0.85 if is_smart else 0.70)

    # Value lost by AI (including penalty if handing sender a monopoly, 3rd/4th RR, or 2nd utility)
    loss = float(request_cash) + request_jc * 45.0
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
        elif is_smart and sp.kind == "railroad":
            sender_rr = sum(1 for i in GROUPS["railroad"] if game.props[i].owner == sender or i in req_set)
            if sender_rr >= 3:
                v *= w.get("rr_34_block_mult", 1.55)
        elif is_smart and sp.kind == "utility":
            sender_u = sum(1 for i in GROUPS["utility"] if game.props[i].owner == sender or i in req_set)
            if sender_u == 2:
                v *= 1.35
        loss += v

    if request_rf > 0:
        my_pass_v = _estimate_rent_free_pass_value(game, actor, extra_props=offer_set, lost_props=req_set)
        rf_cost = _rent_free_bundle_value(my_pass_v, request_rf)
        if is_smart and request_rf >= 4:
            # Discourage giving away excessive rent-free passes on developed empires
            rf_cost *= 1.20
        loss += rf_cost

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

    margin = w["trade_accept_margin"]
    if is_smart and not ai_completes_monopoly and sender == _leader_id(game):
        margin *= w.get("leader_trade_penalty", 1.0)

    if gain >= loss * margin and (p.cash - request_cash >= 60 or ai_completes_monopoly):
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
                "offer_rent_free": 0,
                "request_rent_free": 0,
            }

        # 2) Cash (+ optional 1-2 rent-free passes if cash is tight) buyout for a stray property
        full_offer_cash = int(BOARD[target_sp].price * w["trade_cash_premium"])
        reserve = _required_cash_reserve(game, actor, w, is_smart)
        offer_cash = full_offer_cash
        offer_rf = 0
        if p.cash - full_offer_cash < reserve:
            # Try substituting 1-2 rent-free passes to preserve build reserve
            pass_val = _estimate_rent_free_pass_value(game, actor, extra_props={target_sp})
            reduced_cash = max(BOARD[target_sp].price, int(full_offer_cash - pass_val * 1.1))
            if p.cash - reduced_cash >= reserve:
                offer_cash = reduced_cash
                offer_rf = 2 if (full_offer_cash - reduced_cash) >= pass_val * 0.9 else 1
            else:
                continue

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
                "offer_rent_free": offer_rf,
                "request_rent_free": 0,
            }
    return None


def _choose_emergency_funds_action(
    game: Any,
    actor: int,
    acts: dict[str, Any],
    w: dict[str, float],
    is_smart: bool,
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
        short_term_map: dict[str, int] = acts.get("stock_short_term_shares") or {}
        long_term_map: dict[str, int] = acts.get("stock_long_term_shares") or {}
        sell_prices: dict[str, int] = acts.get("stock_sell_prices") or {}
        held = [
            (sid, int(holdings[sid]), int(stocks[sid]["price"]))
            for sid in STOCK_IDS
            if int(holdings.get(sid, 0)) > 0 and sid in stocks
        ]
        if held:
            def _emerg_stock_key(item: tuple[str, int, int]) -> float:
                sid, qty, raw_p = item
                net_p = int(sell_prices.get(sid, raw_p))
                if not is_smart:
                    return float(raw_p - _stock_event_bias(game, sid))
                # Prefer selling tax-free, non-long-term, bearish/low-dividend stocks first
                all_short = int(short_term_map.get(sid, 0)) >= qty
                has_long = int(long_term_map.get(sid, 0)) > 0
                eff_div = _effective_stock_dividend(game, actor, sid, long_term=has_long)
                return (
                    float(net_p)
                    - _stock_event_bias(game, sid)
                    - (18.0 if all_short else 0.0)
                    - eff_div * 1.5
                )

            held.sort(key=_emerg_stock_key, reverse=True)
            sid, _, _ = held[0]
            return {"type": "sell_stock", "stock": sid, "shares": 1}

    # 3) Mortgage non-monopoly properties first (preserve synergy utilities/railroads when possible)
    can_mort: list[int] = acts.get("can_mortgage") or []
    if can_mort:
        holdings = (getattr(game, "stock_holdings", None) or {}).get(actor) or {}
        stock_on = bool(getattr(game, "house_rules", {}).get("stock_market", False))
        non_mono = [
            i for i in can_mort
            if not (BOARD[i].kind == "street" and BOARD[i].group and _has_monopoly(game, actor, BOARD[i].group))
        ]
        pool = non_mono if non_mono else can_mort

        def _mort_keep_score(idx: int) -> tuple[float, int]:
            sp = BOARD[idx]
            keep = _group_w(w, sp.group)
            if is_smart:
                if stock_on and sp.kind == "railroad" and int(holdings.get("transit", 0) or 0) > 0:
                    keep += 0.35
                if stock_on and sp.kind == "utility" and int(holdings.get("energy", 0) or 0) > 0:
                    keep += 0.45
            return (keep, sp.price)

        sp_idx = min(pool, key=_mort_keep_score)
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
        return _choose_emergency_funds_action(game, pid, acts, w, is_smart)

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
            # In V2.3.2 early_auction (rounds 1-2), avoid overpaying above ~115% face value
            rnd = int(getattr(game, "round_number", 1) or 1)
            if is_smart and rnd <= 2 and getattr(game, "house_rules", {}).get("early_auction", False):
                val = min(val, BOARD[sp_idx].price * 1.15)
            upkeep_buf = _estimated_property_upkeep(game, pid) if (is_smart and rnd % 5 == 4) else 0
            max_spend = max(0, player.cash - int(w["buy_reserve"] * 0.5) - upkeep_buf)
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
        if sp_idx is not None:
            sp = BOARD[int(sp_idx)]
            val = _property_strategic_value(game, pid, int(sp_idx), w, is_smart)
            if "buy" in prim:
                # Buy if we have reserve cushion OR property is strategically high value (completes/blocks monopoly)
                if player.cash - sp.price >= w["buy_reserve"] or val >= sp.price * 1.15:
                    return {"type": "buy"}
            elif is_smart and val >= sp.price * 1.15 and acts.get("can_sell_stock"):
                # Liquidate stock to afford a high-value property (e.g. completing/blocking monopoly)
                sell_prices = acts.get("stock_sell_prices") or {}
                holdings = getattr(game, "stock_holdings", {}).get(pid, {})
                deficit = sp.price - player.cash
                best_sid = None
                best_u = 0
                for sid, qty in holdings.items():
                    if qty <= 0:
                        continue
                    u = int(sell_prices.get(sid, 0))
                    if u > best_u:
                        best_u = u
                        best_sid = sid
                if best_sid and best_u > 0:
                    need = min(int(holdings[best_sid]), (deficit + best_u - 1) // best_u)
                    if need > 0 and best_u * need >= deficit:
                        return {"type": "sell_stock", "stock": best_sid, "shares": need}
        return {"type": "skip_buy"}

    # ---- Jail choice ----
    if phase == "awaiting_jail_choice":
        unowned = sum(1 for i in PROPERTY_INDEXES if game.props[i].owner is None)
        if is_smart:
            exp_jail_exit, max_jail_exit = _ahead_danger_from(game, pid, 10)
            global_danger = _max_opponent_rent(game, pid)
            eff_jail_danger = max(max_jail_exit, global_danger * 0.75)
            # If protected by High-Rent Shield, exiting is safer
            if _has_rent_shield(game, pid):
                eff_jail_danger *= 0.75
            want_out = (
                eff_jail_danger < w["jail_danger_stay"]
                and exp_jail_exit < 85.0
                and (unowned >= 4 or player.jail_turns >= 2)
            )
        else:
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
        # 1) Unmortgage / build before rolling or ending turn
        mgmt = _choose_unmortgage_or_build(game, pid, acts, w, is_smart)
        if mgmt is not None:
            return mgmt

        # 2) Stock market trading (capped at 2 actions/turn)
        st_act = _choose_stock_action(game, pid, acts, w, is_smart)
        if st_act is not None:
            return st_act

        # 3) Post-roll V2.4 Railroad Express Transfer (before ending turn)
        if phase == "awaiting_turn_end":
            rr_tr = _choose_railroad_transfer(game, pid, acts, w, is_smart)
            if rr_tr is not None:
                return rr_tr

        # 4) Proactive monopoly trade (only on awaiting_turn_end so roll happens first)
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
