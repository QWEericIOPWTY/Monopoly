// Visual effects, animations, popup queue, broadcast notices, and turn alerts.
import { App, $, $$, el, playerTokenId } from "./state.js";
import { Sound } from "./audio.js";
import { tokenSvg } from "./svg.js";
import { t, tf, setBilingual, spacePair, spaceName, groupName, playerName, pairOf, cardText, sideName, worldEventText, stockName } from "./i18n.js";
import { updateBoardTokens, showLandingPreview } from "./board.js";
import { myClaimedSeat, renderDice, eventParams } from "./panels.js";
import { syncOverlayViewport } from "./modals.js";

export function clearAnimTimers() {
  for (const id of App.animTimers) clearTimeout(id);
  App.animTimers = [];
  App.animPos = {};
  App.animHiddenPlayer = null;
  App.diceRolling = false;
  for (const node of $$("#board-fx .fx-moving-token, #board-fx .fx-hop-ring")) node.remove();
}

export function cellCenterPercent(spaceIdx) {
  // Exact center coordinates matching 1.48fr + 9*1fr + 1.48fr = 11.96fr
  const total = 11.96;
  const colCenter = (c) => {
    if (c === 1) return (0.74 / total) * 100;
    if (c === 11) return ((total - 0.74) / total) * 100;
    return ((1.48 + (c - 2) + 0.5) / total) * 100;
  };
  let col = 11, row = 11;
  if (spaceIdx <= 10) { col = 11 - spaceIdx; row = 11; }
  else if (spaceIdx <= 20) { col = 1; row = 11 - (spaceIdx - 10); }
  else if (spaceIdx <= 30) { col = 1 + (spaceIdx - 20); row = 1; }
  else { col = 11; row = 1 + (spaceIdx - 30); }
  return { x: colCenter(col), y: colCenter(row) };
}

export function spawnMoneyFloat(spaceIdx, delta, delayMs) {
  if (!delta) return;
  const run = () => {
    const fx = $("#board-fx");
    if (!fx) return;
    const pos = cellCenterPercent(spaceIdx);
    const pill = el("div", {
      class: "fx-float " + (delta > 0 ? "plus" : "minus"),
      text: (delta > 0 ? "+$" : "-$") + Math.abs(delta),
      style: `left:${pos.x}%;top:${pos.y}%;`,
    });
    fx.append(pill);
    setTimeout(() => pill.remove(), 1450);
  };
  if (delayMs) App.animTimers.push(setTimeout(run, delayMs));
  else run();
}

export function showNextPopup() {
  if (!$("#card-overlay").classList.contains("hidden") || !$("#event-overlay").classList.contains("hidden")) {
    return;
  }
  if (!App.popupQueue.length) return;
  const item = App.popupQueue.shift();
  if (item.kind === "card") {
    showCardReveal(item.ev);
  } else {
    showEventPopup(item);
  }
}

export function isObserverForEvent(evPlayerIdx) {
  const me = myClaimedSeat();
  if (me === null) {
    if (evPlayerIdx === null || evPlayerIdx === undefined) return false;
    const s = (App.seats || []).find((x) => x.player === evPlayerIdx);
    return Boolean(s && s.claimed);
  }
  return evPlayerIdx !== null && evPlayerIdx !== undefined && me !== evPlayerIdx;
}

export function startPopupAutoBar(barId, ms) {
  const bar = $(barId);
  if (!bar) return;
  bar.classList.remove("hidden", "running");
  bar.style.setProperty("--auto-ms", ms + "ms");
  void bar.offsetWidth;
  bar.classList.add("running");
}

export function stopPopupAutoBar(barId) {
  const bar = $(barId);
  if (!bar) return;
  bar.classList.add("hidden");
  bar.classList.remove("running");
}

export function showCardReveal(ev) {
  if (App.cardAutoTimer) {
    clearTimeout(App.cardAutoTimer);
    App.cardAutoTimer = null;
  }
  const deck = ev.params && ev.params.deck === "community" ? "community" : "chance";
  const deckEl = $(deck === "community" ? "#deck-community" : "#deck-chance");
  if (deckEl) {
    deckEl.classList.remove("deck-pop");
    void deckEl.offsetWidth;
    deckEl.classList.add("deck-pop");
  }
  const box = $("#card-reveal");
  box.className = "card-reveal " + (deck === "community" ? "deck-community" : "deck-chance");
  $("#card-reveal-icon").textContent = deck === "community" ? "🧰" : "❓";
  $("#card-reveal-deck").textContent = t("decks", deck);
  $("#card-reveal-player").textContent = playerName(ev.params.player);
  const cardStr = cardText(ev.params.card, null, ev.params.amount);
  $("#card-reveal-text").textContent = cardStr;
  const observer = isObserverForEvent(ev.params ? ev.params.player : null);
  const hasNums = /[\d$]/.test(cardStr);
  const autoMs = hasNums ? 4600 : 3000;
  if (observer) {
    $("#card-reveal-ok").textContent = t("ui", "card_ok") + " · " + t("ui", "popup_auto_close");
    startPopupAutoBar("#card-auto-bar", autoMs);
    App.cardAutoTimer = setTimeout(() => {
      hideCardReveal();
    }, autoMs);
  } else {
    $("#card-reveal-ok").textContent = t("ui", "card_ok");
    stopPopupAutoBar("#card-auto-bar");
  }
  $("#card-overlay").classList.remove("hidden");
  syncOverlayViewport();
  Sound.card();
}

export function hideCardReveal() {
  if (App.cardAutoTimer) {
    clearTimeout(App.cardAutoTimer);
    App.cardAutoTimer = null;
  }
  stopPopupAutoBar("#card-auto-bar");
  $("#card-overlay").classList.add("hidden");
  if (App.popupQueue.length) {
    setTimeout(showNextPopup, 140);
  }
}

export function buildSettlementNode(settlement) {
  if (!settlement) return null;
  const wrap = el("div", { class: "we-settlement" });
  const ruleKey = settlement.rule_key ? ("we_rule_" + settlement.rule_key) : "";
  const rp = settlement.rule_params || {};
  const ruleParams = {
    side: rp.side ? sideName(rp.side) : "",
    space: typeof rp.space === "number" ? spaceName(rp.space) : "",
  };
  if (ruleKey && App.i18n && App.i18n.ui && App.i18n.ui[ruleKey]) {
    wrap.append(el("div", { class: "we-sett-rule", text: tf("ui", ruleKey, ruleParams) }));
  }
  const items = Array.isArray(settlement.items) ? settlement.items : [];
  if (items.length) {
    const list = el("div", { class: "we-sett-list" });
    for (const it of items) {
      const pIdx = it.player;
      const pl = App.state && App.state.players && App.state.players[pIdx];
      let valText = "";
      let valCls = "neutral";
      if (typeof it.cash_delta === "number" && it.cash_delta !== 0) {
        valText = (it.cash_delta > 0 ? "+$" : "-$") + Math.abs(it.cash_delta);
        valCls = it.cash_delta > 0 ? "pos" : "neg";
      } else if (typeof it.houses_delta === "number" && it.houses_delta !== 0) {
        valText = tf("ui", "we_sett_houses_lost", { n: Math.abs(it.houses_delta) });
        valCls = "neg";
      } else if (it.unmortgaged && typeof it.space === "number") {
        valText = "🔓 " + spaceName(it.space);
        valCls = "pos";
      } else if (it.freed) {
        valText = "🔓 " + t("ui", "we_sett_freed");
        valCls = "pos";
      } else if (it.group) {
        valText = "⚖️ " + groupName(it.group);
        valCls = "neg";
      } else if (typeof it.space === "number") {
        valText = "📍 " + spaceName(it.space);
        valCls = "pos";
      }
      if (!valText) continue;
      const subTxt = (typeof it.net_worth === "number") ? (" (" + t("ui", "networth_col") + " $" + it.net_worth + ")") : "";
      list.append(el("div", { class: "we-sett-row" }, [
        el("span", { class: "we-sett-who" }, [
          el("span", { class: "turn-dot", style: "background:" + (pl ? pl.color : "#64748b") }),
          el("span", { text: playerName(pIdx) + subTxt }),
        ]),
        el("span", { class: "we-sett-val " + valCls, text: valText }),
      ]));
    }
    if (list.childNodes.length) wrap.append(list);
  }
  return wrap.childNodes.length ? wrap : null;
}

export function buildOrderRollsNode(rounds, orderStr) {
  if (!Array.isArray(rounds) || !rounds.length) return null;
  const wrap = el("div", { class: "we-settlement order-rolls-box" });
  for (const r of rounds) {
    const lbl = r.is_tiebreak
      ? tf("ui", "order_tiebreak_round", { n: String(r.round) })
      : t("ui", "order_initial_round");
    wrap.append(el("div", { class: "we-sett-rule", text: lbl }));
    const list = el("div", { class: "we-sett-list", style: "margin-bottom:6px" });
    for (const item of (r.rolls || [])) {
      const d = Array.isArray(item.dice) ? `${item.dice[0]}+${item.dice[1]}` : "";
      list.append(el("div", { class: "we-sett-row" }, [
        el("span", { class: "we-sett-who" }, [
          el("span", { class: "turn-dot", style: "background:" + (item.color || "#64748b") }),
          el("span", { text: item.name }),
        ]),
        el("span", { class: "we-sett-val neutral", text: `🎲 ${d} = ${item.total}` }),
      ]));
    }
    wrap.append(list);
  }
  if (orderStr) {
    wrap.append(el("div", { class: "order-final-line", text: "🏁 " + orderStr }));
  }
  return wrap;
}

export function showTurnOrderPopup(rounds, orderStr) {
  if (!Array.isArray(rounds) || !rounds.length) return;
  App.popupQueue.push({
    kind: "event",
    player: null,
    theme: "theme-world-active",
    icon: "🎲",
    titleKey: "popup_order_title",
    subKey: "popup_order_sub",
    amountText: "",
    orderRolls: { rounds, orderStr },
    autoMs: 5600,
    sound: () => Sound.roll(),
  });
  showNextPopup();
}

export function showEventPopup(item) {
  if (App.eventAutoTimer) {
    clearTimeout(App.eventAutoTimer);
    App.eventAutoTimer = null;
  }
  const banner = $("#event-banner");
  banner.className = "event-banner " + item.theme;
  void banner.offsetWidth;
  $("#event-banner-icon").textContent = item.icon;
  if (item.titleText) {
    $("#event-banner-title").textContent = item.titleText;
  } else {
    setBilingual($("#event-banner-title"), "ui", item.titleKey, item.titleParams);
  }
  if (item.subText) {
    $("#event-banner-sub").textContent = item.subText;
  } else {
    setBilingual($("#event-banner-sub"), "ui", item.subKey, item.subParams);
  }
  $("#event-banner-amount").textContent = item.amountText || "";
  const detBox = $("#event-banner-details");
  if (detBox) {
    detBox.innerHTML = "";
    const detailNode = item.orderRolls
      ? buildOrderRollsNode(item.orderRolls.rounds, item.orderRolls.orderStr)
      : (item.settlement ? buildSettlementNode(item.settlement) : null);
    if (detailNode) {
      detBox.append(detailNode);
      detBox.classList.remove("hidden");
    } else {
      detBox.classList.add("hidden");
    }
  }
  const observer = isObserverForEvent(item.player);
  const subTextVal = ($("#event-banner-sub") && $("#event-banner-sub").textContent) || "";
  const hasNums = Boolean(item.amountText || item.settlement || item.orderRolls || /[\d$]/.test(subTextVal));
  const defaultMs = (item.settlement || item.orderRolls) ? 5400 : (hasNums ? 4500 : (observer ? 2600 : 2800));
  const autoMs = item.autoMs || defaultMs;
  $("#event-banner-ok").textContent = observer
    ? (t("ui", "card_ok") + " · " + t("ui", "popup_auto_close"))
    : t("ui", "card_ok");
  startPopupAutoBar("#event-auto-bar", autoMs);
  $("#event-overlay").classList.remove("hidden");
  syncOverlayViewport();
  if (item.sound) item.sound();
  App.eventAutoTimer = setTimeout(() => {
    hideEventPopup();
  }, autoMs);
}

export function hideEventPopup() {
  if (App.eventAutoTimer) {
    clearTimeout(App.eventAutoTimer);
    App.eventAutoTimer = null;
  }
  stopPopupAutoBar("#event-auto-bar");
  $("#event-overlay").classList.add("hidden");
  if (App.popupQueue.length) {
    setTimeout(showNextPopup, 140);
  }
}

const BROADCAST_META = {
  property_bought: { icon: "🏠", kind: "money" },
  rent_paid: { icon: "💸", kind: "bad" },
  house_built: { icon: "🏗️", kind: "money" },
  hotel_built: { icon: "🏨", kind: "special" },
  house_sold: { icon: "🏚️", kind: "info" },
  hotel_sold: { icon: "🏚️", kind: "info" },
  mortgaged: { icon: "🏦", kind: "info" },
  unmortgaged: { icon: "🔓", kind: "money" },
  card_drawn: { icon: "🃏", kind: "special" },
  jailed: { icon: "🚔", kind: "bad" },
  three_doubles: { icon: "🎲", kind: "bad" },
  bail_paid: { icon: "🔑", kind: "money" },
  jail_card_used: { icon: "🔑", kind: "special" },
  jail_freed: { icon: "🔓", kind: "money" },
  passed_go: { icon: "🏁", kind: "money" },
  tax_paid: { icon: "🧾", kind: "bad" },
  tax_exempt: { icon: "🛡️", kind: "good" },
  turn_order_bonus: { icon: "🪙", kind: "money" },
  rent_shield_granted: { icon: "🛡️", kind: "special" },
  rent_shield_triggered: { icon: "🛡️", kind: "good" },
  utility_infra_paid: { icon: "⚡", kind: "money" },
  railroad_transferred: { icon: "🚄", kind: "special" },
  rent_free_pass_used: { icon: "🎟️", kind: "good" },
  assets_released: { icon: "💥", kind: "bad" },
  player_auction_started: { icon: "🔨", kind: "special" },
  rare_windfall: { icon: "🛢️", kind: "money" },
  turn_order_rolled: { icon: "🎲", kind: "special" },
  free_parking_jackpot: { icon: "🏆", kind: "special" },
  free_parking_jackpot_half: { icon: "🏆", kind: "special" },
  trade_proposed: { icon: "🤝", kind: "special" },
  trade_countered: { icon: "🔄", kind: "special" },
  trade_accepted: { icon: "✅", kind: "money" },
  trade_rejected: { icon: "❌", kind: "bad" },
  trade_cancelled: { icon: "↩️", kind: "info" },
  auction_started: { icon: "🔨", kind: "special" },
  auction_won: { icon: "🔨", kind: "money" },
  auction_no_sale: { icon: "🔨", kind: "info" },
  bankrupt: { icon: "💥", kind: "bad" },
  game_over: { icon: "👑", kind: "special" },
  world_event_warning: { icon: "📰", kind: "special" },
  world_event_started: { icon: "🌍", kind: "special" },
  world_event_ended: { icon: "🌍", kind: "info" },
  world_event_tax: { icon: "📉", kind: "bad" },
  world_event_payout: { icon: "🎁", kind: "money" },
  world_event_earthquake: { icon: "🌋", kind: "bad" },
  world_event_unmortgaged: { icon: "🏦", kind: "money" },
  rent_waived: { icon: "🛡️", kind: "info" },
  stock_bought: { icon: "📈", kind: "money" },
  stock_sold: { icon: "💵", kind: "money" },
  stock_market_updated: { icon: "📊", kind: "special" },
  stock_liquidated: { icon: "💥", kind: "bad" },
  stock_dividend_paid: { icon: "💰", kind: "money" },
  stock_dividend_suspended: { icon: "⚠️", kind: "bad" },
  property_upkeep_charged: { icon: "🏠", kind: "bad" },
  card_stock_impact: { icon: "📊", kind: "special" },
};

export function formatEventMessage(ev) {
  const key = ev.type;
  const uiDict = (App.i18n && App.i18n.events) || {};
  if (!uiDict[key]) return key;
  if (key === "stock_market_updated" && ev.params && ev.params.changes) {
    const items = Object.entries(ev.params.changes)
      .sort((a, b) => Math.abs((b[1] && b[1].pct) || 0) - Math.abs((a[1] && a[1].pct) || 0))
      .slice(0, 2)
      .map(([sid, ch]) => {
        const pct = Number((ch && ch.pct) || 0);
        const arrow = pct > 0 ? "📈" : pct < 0 ? "📉" : "➖";
        return `${arrow} ${stockName(sid)} $${ch.price} (${pct > 0 ? "+" : ""}${pct}%)`;
      });
    if (items.length) {
      return tf("ui", "stock_close_broadcast", { summary: items.join(" · ") });
    }
  }
  let text = tf("events", key, eventParams(ev));
  if (key === "bankrupt") {
    const p = ev.params || {};
    if (p.creditor !== null && p.creditor !== undefined) {
      text = tf("events", "bankrupt_personal", eventParams(ev));
    } else if (p.to_bank) {
      text = tf("events", "bankrupt_to_bank", eventParams(ev));
    }
  }
  return text;
}

export function pushBroadcastNotice(ev, delayMs) {
  const meta = BROADCAST_META[ev.type];
  if (!meta) return;
  const run = () => {
    const stack = $("#broadcast-stack");
    if (!stack) return;
    const msg = formatEventMessage(ev);
    const item = el("div", { class: "broadcast-item kind-" + meta.kind }, [
      el("span", { class: "broadcast-icon", text: meta.icon }),
      el("span", { class: "broadcast-text", text: msg }),
    ]);
    stack.append(item);
    while (stack.children.length > 3) {
      stack.firstElementChild.remove();
    }
    setTimeout(() => {
      item.classList.add("leaving");
      setTimeout(() => item.remove(), 300);
    }, 3600);
  };
  if (delayMs) setTimeout(run, delayMs);
  else run();
}

export function triggerEffectsForEvents(newEvents, prevPlayers) {
  if (!newEvents.length || !App.state) return;
  let hasRoll = false;
  const moveEvents = [];
  let floatDelay = 120;
  let broadcastDelay = 0;

  const isAiEvent = (idx) => {
    const pl = (idx !== null && idx !== undefined && App.state && App.state.players) ? App.state.players[idx] : null;
    return Boolean(pl && pl.is_ai);
  };
  const enqueuePopup = (item, highPriority) => {
    // Prevent AI multi-turn popup pile-up from making the UI feel lagged
    if (!highPriority && App.popupQueue.length >= 2) return;
    if (highPriority && App.popupQueue.length >= 3) App.popupQueue.shift();
    App.popupQueue.push(item);
  };

  for (const ev of newEvents) {
    const p = ev.params || {};
    if (BROADCAST_META[ev.type]) {
      pushBroadcastNotice(ev, broadcastDelay);
      broadcastDelay += 220;
    }
    if (ev.type === "roll" || ev.type === "utility_roll") hasRoll = true;
    if (ev.type === "move") moveEvents.push(ev);
    if (ev.type === "card_drawn") {
      enqueuePopup({ kind: "card", ev }, !isAiEvent(p.player));
    } else if (ev.type === "jailed") {
      enqueuePopup({
        kind: "event",
        player: p.player,
        theme: "theme-jail",
        icon: "🚔",
        titleKey: "popup_jail_title",
        subKey: "popup_jail_sub",
        subParams: { player: playerName(p.player) },
        amountText: "",
        sound: () => Sound.jail(),
      }, !isAiEvent(p.player));
    } else if (ev.type === "passed_go") {
      const isDouble = Number(p.amount) >= 300;
      if (!isAiEvent(p.player) || isDouble) {
        enqueuePopup({
          kind: "event",
          player: p.player,
          theme: "theme-go",
          icon: isDouble ? "🌟" : "🏁",
          titleKey: isDouble ? "popup_go_double_title" : "popup_go_title",
          subKey: "popup_go_sub",
          subParams: { player: playerName(p.player), amount: p.amount },
          amountText: "+$" + p.amount,
          sound: () => Sound.moneyUp(),
        }, false);
      }
    } else if (ev.type === "tax_paid") {
      if (!isAiEvent(p.player)) {
        enqueuePopup({
          kind: "event",
          player: p.player,
          theme: "theme-tax",
          icon: "🧾",
          titleKey: "popup_tax_title",
          subKey: "popup_tax_sub",
          subParams: { player: playerName(p.player), tax: pairOf("taxes", p.tax || "income"), amount: p.amount },
          amountText: "-$" + p.amount,
          sound: () => Sound.moneyDown(),
        }, false);
      }
    } else if (ev.type === "free_parking_jackpot" || ev.type === "free_parking_jackpot_half") {
      enqueuePopup({
        kind: "event",
        player: p.player,
        theme: "theme-jackpot",
        icon: "🏆",
        titleKey: "popup_jackpot_title",
        subKey: "popup_jackpot_sub",
        subParams: { player: playerName(p.player), amount: p.amount },
        amountText: "+$" + p.amount,
        sound: () => Sound.win(),
      }, true);
      spawnMoneyFloat(20, +p.amount, floatDelay);
      floatDelay += 180;
    } else if (ev.type === "bankrupt") {
      enqueuePopup({
        kind: "event",
        player: p.player,
        theme: "theme-bankrupt",
        icon: "💥",
        titleKey: "popup_bankrupt_title",
        subKey: "popup_bankrupt_sub",
        subParams: { player: playerName(p.player) },
        amountText: "",
        sound: () => Sound.jail(),
      }, true);
    } else if (ev.type === "world_event_warning") {
      const evId = p.event_id || "";
      const def = ((App.meta && App.meta.world_events) || []).find((x) => x.id === evId);
      const sideLabel = p.side ? sideName(p.side) : "";
      enqueuePopup({
        kind: "event",
        player: null,
        theme: "theme-world-warn",
        icon: (def && def.icon) || "⚠️",
        titleText: t("ui", "we_warning_popup_title") + " · " + worldEventText(evId, "name"),
        subText: worldEventText(evId, "warning", { side: sideLabel }),
        amountText: tf("ui", "round_n", { round: String(p.round || "") }),
        autoMs: 3600,
        sound: () => Sound.worldEvent(true),
      }, true);
    } else if (ev.type === "world_event_started") {
      const evId = p.event_id || "";
      const def = ((App.meta && App.meta.world_events) || []).find((x) => x.id === evId);
      const awe = App.state && App.state.active_world_event;
      const sideRaw = (awe && awe.params && awe.params.side) || (p.settlement && p.settlement.rule_params && p.settlement.rule_params.side) || "";
      const sideLabel = sideRaw ? sideName(sideRaw) : "";
      const sett = p.settlement || (App.state && App.state.last_world_event_settlement) || null;
      App.popupQueue.push({
        kind: "event",
        player: null,
        theme: evId === "oil_strike" ? "theme-jackpot" : "theme-world-active",
        icon: (def && def.icon) || "🌍",
        titleText: t("ui", "we_started_popup_title") + " · " + worldEventText(evId, "name"),
        subText: worldEventText(evId, "desc", { side: sideLabel }),
        amountText: p.duration > 0 ? tf("ui", "we_active_badge", { name: worldEventText(evId, "name"), rounds: String(p.duration) }) : "",
        settlement: sett,
        autoMs: sett && sett.items && sett.items.length ? 4800 : 3600,
        sound: () => evId === "oil_strike" ? Sound.win() : Sound.worldEvent(false),
      });
    } else if (ev.type === "turn_order_rolled") {
      App.popupQueue.push({
        kind: "event",
        player: null,
        theme: "theme-world-active",
        icon: "🎲",
        titleKey: "popup_order_title",
        subKey: "popup_order_sub",
        amountText: "",
        orderRolls: { rounds: p.rounds || [], orderStr: p.order || "" },
        autoMs: 5600,
        sound: () => Sound.roll(),
      });
    } else if (ev.type === "rare_windfall") {
      App.popupQueue.push({
        kind: "event",
        player: p.player,
        theme: "theme-jackpot",
        icon: "🛢️",
        titleKey: "popup_oil_title",
        subKey: "popup_oil_sub",
        subParams: { player: playerName(p.player), amount: p.amount },
        amountText: "+$" + p.amount,
        autoMs: 3600,
        sound: () => Sound.win(),
      });
      const rPl = App.state && App.state.players && App.state.players[p.player];
      spawnMoneyFloat(rPl ? rPl.position : 0, +p.amount, floatDelay);
      floatDelay += 180;
    } else if (ev.type === "auction_won") {
      App.popupQueue.push({
        kind: "event",
        player: p.player,
        theme: "theme-auction-won",
        icon: "🔨",
        titleKey: "popup_auction_won_title",
        subKey: "popup_auction_won_sub",
        subParams: { player: playerName(p.player), space: spacePair(p.space), amount: p.amount },
        amountText: "$" + p.amount,
        sound: () => Sound.buy(),
      });
      spawnMoneyFloat(p.space, -p.amount, floatDelay);
      floatDelay += 180;
    }
    if (ev.type === "jailed" || ev.type === "three_doubles") Sound.jail();
    if (ev.type === "property_bought") Sound.buy();
    if (ev.type === "house_built" || ev.type === "hotel_built") Sound.build();
    if (ev.type === "game_over") Sound.win();

    // Floating money indicators
    const playerPos = (idx) => {
      const pl = App.state.players && App.state.players[idx];
      return pl ? pl.position : 0;
    };
    if (ev.type === "passed_go") {
      spawnMoneyFloat(0, +p.amount, floatDelay);
      Sound.moneyUp();
      floatDelay += 180;
    } else if (ev.type === "property_bought") {
      spawnMoneyFloat(p.space, -p.price, floatDelay);
      floatDelay += 180;
    } else if (ev.type === "rent_paid") {
      spawnMoneyFloat(p.space, -p.amount, floatDelay);
      Sound.moneyDown();
      floatDelay += 180;
    } else if (ev.type === "tax_paid" || ev.type === "money_paid" || ev.type === "repairs_paid" || ev.type === "bail_paid" || ev.type === "jail_forced_payment" || ev.type === "unmortgaged" || ev.type === "transfer_fee_paid") {
      spawnMoneyFloat(playerPos(p.player), -p.amount, floatDelay);
      Sound.moneyDown();
      floatDelay += 180;
    } else if (ev.type === "money_received" || ev.type === "mortgaged" || ev.type === "house_sold" || ev.type === "hotel_sold") {
      spawnMoneyFloat(playerPos(p.player), +p.amount, floatDelay);
      Sound.moneyUp();
      floatDelay += 180;
    }
  }

  if (hasRoll) {
    Sound.roll();
    App.diceRolling = true;
    renderDice(true);
    App.animTimers.push(setTimeout(() => {
      App.diceRolling = false;
      renderDice(false);
    }, 360));
  }

  // Animate token hops sequentially across chained moves (e.g. roll -> Chance -> target)
  let totalAnimMs = hasRoll ? 220 : 20;
  if (moveEvents.length) {
    const pIdx = moveEvents[0].params.player;
    const allSteps = [];
    for (const mev of moveEvents) {
      if (!mev.params || mev.params.player !== pIdx) continue;
      const from = mev.params.from;
      const to = mev.params.to;
      if (typeof from !== "number" || typeof to !== "number" || from === to) continue;
      const forwardDist = (to - from + 40) % 40;
      const backwardDist = (from - to + 40) % 40;
      const isBack = backwardDist <= 4 && backwardDist < forwardDist;
      if (isBack) {
        for (let s = 1; s <= backwardDist; s++) allSteps.push((from - s + 40) % 40);
      } else if (forwardDist <= 14) {
        for (let s = 1; s <= forwardDist; s++) allSteps.push((from + s) % 40);
      } else {
        // Long card advance: step smoothly in stride of 2 so movement is always visible
        for (let s = 2; s < forwardDist; s += 2) allSteps.push((from + s) % 40);
        allSteps.push(to);
      }
    }
    if (allSteps.length) {
      const startPos = moveEvents[0].params.from;
      const plObj = App.state.players[pIdx];
      const fx = $("#board-fx");
      App.animPos[pIdx] = startPos;
      App.animHiddenPlayer = pIdx;
      updateBoardTokens();

      let mover = null;
      let moverInner = null;
      if (fx && plObj) {
        const p0 = cellCenterPercent(startPos);
        moverInner = el("span", {
          class: "fx-token-inner",
          style: "background:" + plObj.color,
          html: tokenSvg(playerTokenId(pIdx)),
        });
        mover = el("div", {
          class: "fx-moving-token",
          style: `left:${p0.x}%;top:${p0.y}%;`,
        }, [moverInner]);
        fx.append(mover);
      }

      const isAiMover = Boolean(plObj && plObj.is_ai);
      const stepMs = isAiMover
        ? (allSteps.length > 10 ? 75 : 95)
        : (allSteps.length > 10 ? 115 : 140);
      const startDelay = isAiMover ? Math.min(totalAnimMs, 140) : totalAnimMs;
      let prevCurCell = document.querySelector(".cell.current-space");
      allSteps.forEach((pos, idx) => {
        const tId = setTimeout(() => {
          App.animPos[pIdx] = pos;
          Sound.hop();
          const pt = cellCenterPercent(pos);
          if (mover && moverInner) {
            mover.style.left = pt.x + "%";
            mover.style.top = pt.y + "%";
            moverInner.classList.remove("hop-arc");
            requestAnimationFrame(() => moverInner.classList.add("hop-arc"));
          }
          if (fx && plObj) {
            const ring = el("div", {
              class: "fx-hop-ring",
              style: `left:${pt.x}%;top:${pt.y}%;border-color:${plObj.color};`,
            });
            fx.append(ring);
            setTimeout(() => ring.remove(), 420);
          }
          if (prevCurCell) prevCurCell.classList.remove("current-space");
          const curCell = document.querySelector('.cell[data-i="' + pos + '"]');
          if (curCell) {
            curCell.classList.add("current-space");
            prevCurCell = curCell;
          }

          if (idx === allSteps.length - 1) {
            const finId = setTimeout(() => {
              if (mover) mover.remove();
              App.animHiddenPlayer = null;
              delete App.animPos[pIdx];
              updateBoardTokens(pIdx);
              if (window.innerWidth <= 1180) {
                showLandingPreview(pos);
              }
            }, stepMs);
            App.animTimers.push(finId);
          }
        }, startDelay + (idx + 1) * stepMs);
        App.animTimers.push(tId);
      });
      totalAnimMs = startDelay + (allSteps.length + 1) * stepMs + 100;
    }
  }

  if (App.popupQueue.length && $("#card-overlay").classList.contains("hidden") && $("#event-overlay").classList.contains("hidden")) {
    const delay = moveEvents.length ? Math.min(totalAnimMs, 900) : 140;
    App.animTimers.push(setTimeout(showNextPopup, delay));
  }
}


export function animateCashCounter(node, fromVal, toVal, durationMs) {
  const start = performance.now();
  const diff = toVal - fromVal;
  node.textContent = "$" + fromVal;
  function step(now) {
    const t = Math.min(1, (now - start) / durationMs);
    const eased = 1 - Math.pow(1 - t, 3);
    const cur = Math.round(fromVal + diff * eased);
    node.textContent = "$" + cur;
    if (t < 1) requestAnimationFrame(step);
    else node.textContent = "$" + toVal;
  }
  requestAnimationFrame(step);
}


export function spawnFloatingEmote(item) {
  const layer = $("#emote-layer");
  if (!layer) return;
  const leftPct = 14 + Math.random() * 68;
  const bubble = el("div", { class: "emote-float", style: `left:${leftPct.toFixed(1)}%;` }, [
    el("span", { class: "emote-float-emoji", text: item.emote }),
    item.name ? el("span", { class: "emote-float-name", style: "background:" + (item.color || "#14B8A6"), text: item.name }) : null,
  ]);
  layer.append(bubble);
  Sound.emote();
  setTimeout(() => bubble.remove(), 2700);
}

let turnAlertTimer = null;
export function triggerYourTurnAlert() {
  Sound.yourTurn();
  if (navigator.vibrate) {
    try { navigator.vibrate([120, 60, 120]); } catch (_) {}
  }
  const banner = $("#turn-alert");
  if (banner) {
    banner.textContent = t("ui", "your_turn_alert");
    banner.classList.remove("hidden");
    if (turnAlertTimer) clearTimeout(turnAlertTimer);
    turnAlertTimer = setTimeout(() => banner.classList.add("hidden"), 3200);
  }
  if (document.hidden) {
    document.title = t("ui", "your_turn_alert") + " · " + t("ui", "title");
  }
}

