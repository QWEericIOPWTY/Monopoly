// Center panel, dice, player list, assets manager, event log, spectator bar, and mobile dock.
import { App, $, $$, el, groupColor, playerTokenId } from "./state.js";
import { t, tf, tRaw, setBilingual, spacePair, spaceName, groupName, playerName, pairOf, cardText, worldEventText, worldEventPair, stockPair } from "./i18n.js";
import { tokenSvg } from "./svg.js";
import { postAction, setBusyUI } from "./network.js";
import { animateCashCounter } from "./effects.js";
import { confirmDialog, openPropertyModal, openTradeModal, openGuestSeatModal, openWorldEventModal, openStockModal, buildStockMarketView, openRailroadTransferModal } from "./modals.js";
import { fitBoardToViewport } from "./board.js";

export function estimateStockValue(st, playerIdx) {
  if (!st || !(st.house_rules && st.house_rules.stock_market) || !st.stocks || !st.stock_holdings) return 0;
  const holdings = st.stock_holdings[String(playerIdx)] || {};
  let total = 0;
  for (const [sid, qty] of Object.entries(holdings)) {
    const n = Number(qty || 0);
    if (n > 0 && st.stocks[sid]) total += n * Number(st.stocks[sid].price || 0);
  }
  return total;
}

export function estimateNetWorth(st, playerIdx) {
  const p = st.players[playerIdx];
  let total = p.cash;
  for (const [k, prop] of Object.entries(st.props)) {
    if (prop.owner !== playerIdx) continue;
    const sp = App.meta.spaces[Number(k)];
    total += prop.mortgaged ? sp.mortgage_value : sp.price;
    if (prop.houses && sp.house_cost) total += prop.houses * sp.house_cost;
  }
  total += estimateStockValue(st, playerIdx);
  return total;
}

export function renderPlayers() {
  const box = $("#players");
  box.innerHTML = "";
  const st = App.state;
  if (!st) return;
  const actor = App.actions ? App.actions.actor : st.current;
  const debtor = st.pending ? st.pending.debtor : null;

  for (const p of st.players) {
    const owned = Object.entries(st.props).filter(([, v]) => v.owner === p.index).map(([k]) => Number(k));
    const card = el("div", {
      class: "pcard" + (p.index === actor && st.phase !== "game_over" ? " current" : "") + (p.alive ? "" : " dead"),
    });
    card.style.borderLeftColor = p.color;

    const top = el("div", { class: "pcard-top" });
    top.append(el("span", {
      class: "pcard-avatar",
      style: "background:" + p.color,
      html: tokenSvg(playerTokenId(p.index)),
    }));
    top.append(el("span", { text: p.name }));
    if (p.is_ai) {
      const isSmart = p.ai_level !== "casual";
      top.append(el("span", {
        class: "ai-badge" + (isSmart ? " smart" : ""),
        text: t("ui", isSmart ? "ai_badge_smart" : "ai_badge_casual"),
      }));
    }
    if (p.index === myClaimedSeat()) top.append(el("span", { class: "lan-seat-badge", text: "📱 YOU" }));
    if (p.index === st.current && st.phase !== "game_over") top.append(el("span", { class: "tag current-tag", text: t("ui", "current_tag") }));
    if (p.index === debtor) top.append(el("span", { class: "tag debtor-tag", text: t("ui", "debtor_tag") }));
    if (!p.alive) top.append(el("span", { class: "tag", text: t("ui", "bankrupt") }));
    card.append(top);

    const cashValEl = el("span", { class: "cash-val", text: "$" + p.cash });
    const cashWrap = el("span", { class: "cash-wrap" }, [cashValEl]);
    const cd = App.cashDeltas[p.index];
    if (cd && cd.delta !== 0) {
      delete App.cashDeltas[p.index];
      const isUp = cd.delta > 0;
      cashValEl.classList.add(isUp ? "flash-up" : "flash-down");
      cashWrap.append(el("span", {
        class: "cash-delta " + (isUp ? "up" : "down"),
        text: (isUp ? "+$" : "-$") + Math.abs(cd.delta),
      }));
      animateCashCounter(cashValEl, cd.from, cd.to, 480);
    }
    card.append(el("div", { class: "line" }, [
      el("span", { text: t("ui", "cash") }),
      cashWrap,
    ]));
    card.append(el("div", { class: "line muted" }, [
      el("span", { text: t("ui", "net_worth_short") }),
      el("span", { text: "$" + estimateNetWorth(st, p.index) }),
    ]));
    const stockVal = estimateStockValue(st, p.index);
    if (stockVal > 0) {
      card.append(el("div", { class: "line muted stock-line" }, [
        el("span", { text: "📈 " + t("ui", "stock_value_short") }),
        el("span", { text: "$" + stockVal }),
      ]));
    }

    if (p.in_jail) {
      card.append(el("div", { class: "line" }, [
        el("span", { text: t("ui", "in_jail_short") }),
        el("span", { text: tf("ui", "in_jail", { n: String(p.jail_turns) }) }),
      ]));
    }
    if (p.jail_cards && p.jail_cards.length) {
      card.append(el("div", { class: "line" }, [
        el("span", { text: tf("ui", "jail_cards", { n: String(p.jail_cards.length) }) }),
      ]));
    }
    if (owned.length) {
      const chips = el("div", { class: "props" });
      for (const idx of owned) {
        const prop = st.props[String(idx)];
        const color = App.meta.spaces[idx].group ? groupColor(App.meta.spaces[idx].group) : "#888";
        const chip = el("span", {
          class: "prop-chip",
          title: spaceName(idx),
          onclick: () => openPropertyModal(idx),
        });
        setBilingual(chip, "spaces", String(idx), null, true);
        chip.style.borderLeftColor = color;
        if (prop.mortgaged) chip.style.opacity = "0.52";
        chips.append(chip);
      }
      card.append(chips);
    }
    box.append(card);
  }
}

export function renderAssetsManager() {
  const st = App.state;
  const bar = $("#assets-player-bar");
  const list = $("#assets-list");
  if (!st || !bar || !list) return;

  const stockOn = Boolean(st.house_rules && st.house_rules.stock_market);
  const subtabs = $("#assets-subtabs");
  const subProps = $("#assets-subtab-props");
  const subStocks = $("#assets-subtab-stocks");
  if (!stockOn) App.assetsSubTab = "properties";
  if (subtabs && subProps && subStocks) {
    subtabs.classList.toggle("hidden", !stockOn);
    subProps.textContent = "🏠 " + t("ui", "assets_tab_props");
    subStocks.textContent = "📈 " + t("ui", "assets_tab_stocks");
    subProps.classList.toggle("active", App.assetsSubTab !== "stocks");
    subStocks.classList.toggle("active", App.assetsSubTab === "stocks");
    subProps.onclick = () => { App.assetsSubTab = "properties"; renderAssetsManager(); };
    subStocks.onclick = () => { App.assetsSubTab = "stocks"; renderAssetsManager(); };
  }

  bar.innerHTML = "";
  const activeIdx = App.assetsPlayer !== null ? App.assetsPlayer : st.current;
  for (const p of st.players) {
    const btn = el("button", {
      type: "button",
      class: "asset-player-btn" + (p.index === activeIdx ? " active" : ""),
      onclick: () => { App.assetsPlayer = p.index; renderAssetsManager(); },
    }, [
      el("span", { class: "asset-player-dot", style: "background:" + p.color }),
      el("span", { text: p.name }),
    ]);
    bar.append(btn);
  }

  list.innerHTML = "";
  if (stockOn && App.assetsSubTab === "stocks") {
    list.append(buildStockMarketView(activeIdx, false));
    return;
  }
  const ownedByGroup = {};
  const groupTotals = {};
  for (const sp of App.meta.spaces) {
    if (!sp.group) continue;
    groupTotals[sp.group] = (groupTotals[sp.group] || 0) + 1;
    const prop = st.props[String(sp.index)];
    if (prop && prop.owner === activeIdx) {
      if (!ownedByGroup[sp.group]) ownedByGroup[sp.group] = [];
      ownedByGroup[sp.group].push({ sp, prop });
    }
  }

  const groupOrder = ["brown", "lightblue", "pink", "orange", "red", "yellow", "green", "darkblue", "railroad", "utility"];
  const acts = App.actions || {};
  let renderedCount = 0;

  for (const g of groupOrder) {
    const items = ownedByGroup[g];
    if (!items || !items.length) continue;
    renderedCount += items.length;
    const total = groupTotals[g] || items.length;
    const isComplete = items.length === total;

    const card = el("div", { class: "asset-group" });
    const head = el("div", {
      class: "asset-group-head" + (g === "yellow" || g === "lightblue" ? " light-text" : ""),
      style: "background:" + groupColor(g),
    }, [
      el("span", { text: groupName(g) }),
      el("div", { class: "asset-group-badges" }, [
        isComplete && g !== "railroad" && g !== "utility" ? el("span", { class: "asset-pill monopoly", text: t("ui", "monopoly_badge") }) : null,
        el("span", { class: "asset-pill", text: items.length + "/" + total }),
      ]),
    ]);
    card.append(head);

    for (const { sp, prop } of items) {
      const idx = sp.index;
      const statusParts = [];
      if (prop.mortgaged) statusParts.push(t("ui", "mortgaged_tag"));
      else if (sp.kind === "street") {
        statusParts.push(prop.houses === 5 ? t("ui", "hotel_tag") : tf("ui", "houses_n", { n: String(prop.houses) }));
      } else {
        statusParts.push("$" + sp.price);
      }

      const canActAssets = isActionAllowedForMe();
      const assetLock = canActAssets ? {} : { disabled: "disabled", "data-locked": "1" };
      const assetCls = (c) => (canActAssets ? c : c + " btn-turn-locked");
      const btns = el("div", { class: "asset-actions" });
      if (acts.can_build && acts.can_build.includes(idx)) {
        const isHotel = prop.houses === 4;
        const bCost = (acts.build_costs && acts.build_costs[String(idx)] !== undefined) ? acts.build_costs[String(idx)] : sp.house_cost;
        btns.append(el("button", {
          type: "button",
          class: assetCls("btn small primary"),
          text: isHotel ? "+H $" + bCost : "+🏠 $" + bCost,
          onclick: canActAssets ? () => postAction({ type: "build", space: idx }) : null,
          ...assetLock,
        }));
      }
      if (acts.can_sell && acts.can_sell.includes(idx)) {
        const isHotelShortage = prop.houses === 5 && st.mode === "full" && st.bank_houses < 4;
        const levels = isHotelShortage ? (5 - st.bank_houses) : 1;
        const gain = levels * Math.floor((sp.house_cost || 0) / 2);
        btns.append(el("button", {
          type: "button",
          class: assetCls("btn small"),
          text: (isHotelShortage ? "-H $" : "-🏠 $") + gain,
          title: isHotelShortage ? tf("ui", "btn_sell_hotel_shortage", { bank: st.bank_houses, gain }) : "",
          onclick: canActAssets ? () => postAction({ type: "sell_building", space: idx }) : null,
          ...assetLock,
        }));
      }
      if (acts.can_mortgage && acts.can_mortgage.includes(idx)) {
        const mVal = (acts.mortgage_values && acts.mortgage_values[String(idx)] !== undefined) ? acts.mortgage_values[String(idx)] : sp.mortgage_value;
        btns.append(el("button", {
          type: "button",
          class: assetCls("btn small warn"),
          text: tf("ui", "btn_mortgage", { amount: mVal }),
          onclick: canActAssets ? () => confirmDialog(
            t("ui", "confirm_mortgage_title"),
            tf("ui", "confirm_mortgage_body", { space: spaceName(idx), amount: mVal }),
            () => postAction({ type: "mortgage", space: idx })
          ) : null,
          ...assetLock,
        }));
      }
      if (acts.can_unmortgage && acts.can_unmortgage.includes(idx)) {
        const cost = (acts.redeem_costs && acts.redeem_costs[String(idx)] !== undefined)
          ? acts.redeem_costs[String(idx)]
          : (st.mode === "full" ? sp.mortgage_value + Math.floor((sp.mortgage_value * 10 + 50) / 100) : sp.mortgage_value);
        btns.append(el("button", {
          type: "button",
          class: assetCls("btn small blue"),
          text: tf("ui", "btn_unmortgage", { amount: cost }),
          onclick: canActAssets ? () => postAction({ type: "unmortgage", space: idx }) : null,
          ...assetLock,
        }));
      }

      card.append(el("div", { class: "asset-row" }, [
        el("div", { class: "asset-info", onclick: () => openPropertyModal(idx) }, [
          (() => { const s = el("span", { class: "asset-name" }); setBilingual(s, "spaces", String(idx), null, true); return s; })(),
          el("span", { class: "asset-sub", text: statusParts.join(" · ") }),
        ]),
        btns,
      ]));
    }
    list.append(card);
  }

  if (!renderedCount) {
    list.append(el("div", { class: "assets-empty", text: t("ui", "assets_empty") }));
  }
}

export function setSideTab(tab) {
  App.sideTab = tab;
  $("#tab-overview").classList.toggle("active", tab === "overview");
  $("#tab-overview").setAttribute("aria-selected", tab === "overview" ? "true" : "false");
  $("#tab-assets").classList.toggle("active", tab === "assets");
  $("#tab-assets").setAttribute("aria-selected", tab === "assets" ? "true" : "false");
  if ($("#tab-chat")) {
    $("#tab-chat").classList.toggle("active", tab === "chat");
    $("#tab-chat").setAttribute("aria-selected", tab === "chat" ? "true" : "false");
  }
  $("#pane-overview").classList.toggle("hidden", tab !== "overview");
  $("#pane-assets").classList.toggle("hidden", tab !== "assets");
  if ($("#pane-chat")) $("#pane-chat").classList.toggle("hidden", tab !== "chat");
  if (tab === "assets") renderAssetsManager();
  if (tab === "chat") {
    App.unreadChat = 0;
    updateChatBadges();
    renderChat();
  }
}

export function updateChatBadges() {
  const show = App.unreadChat > 0;
  const label = App.unreadChat > 9 ? "9+" : String(App.unreadChat || "");
  for (const id of ["#chat-badge-desk", "#chat-badge-mob"]) {
    const b = $(id);
    if (!b) continue;
    b.classList.toggle("hidden", !show);
    b.textContent = show ? label : "";
  }
}

export function renderChat() {
  const list = $("#chat-list");
  if (!list) return;
  list.innerHTML = "";
  const msgs = App.chatMessages || [];
  if (!msgs.length) {
    list.append(el("div", { class: "chat-empty muted small", text: t("ui", "chat_empty") }));
    return;
  }
  const me = myClaimedSeat();
  for (const m of msgs) {
    const isMine = me !== null && m.player === me;
    const row = el("div", { class: "chat-msg" + (isMine ? " mine" : "") }, [
      el("div", { class: "chat-msg-head" }, [
        el("span", { class: "turn-dot", style: "background:" + (m.color || "#0EA5E9") }),
        el("span", { class: "chat-msg-name", text: m.name || "Guest" }),
      ]),
      el("div", { class: "chat-msg-body", text: m.text }),
    ]);
    list.append(row);
  }
  list.scrollTop = list.scrollHeight;
}

export function showChatPopup(item) {
  const host = $("#chat-popups");
  if (!host || !item || !item.text) return;
  const pill = el("div", { class: "chat-popup-pill" }, [
    el("span", { class: "turn-dot", style: "background:" + (item.color || "#0EA5E9") }),
    el("strong", { text: (item.name || "Guest") + ": " }),
    el("span", { text: item.text }),
  ]);
  host.append(pill);
  while (host.children.length > 2) host.firstChild.remove();
  setTimeout(() => {
    pill.classList.add("fade-out");
    setTimeout(() => pill.remove(), 260);
  }, 3000);
}

// ---------------------------------------------------------------------------
// Center panel, Pip Dice & Primary Actions
// ---------------------------------------------------------------------------
const PIP_MAP = {
  1: [4],
  2: [0, 8],
  3: [0, 4, 8],
  4: [0, 2, 6, 8],
  5: [0, 2, 4, 6, 8],
  6: [0, 2, 3, 5, 6, 8],
};

export function buildDieNode(val, isDoubles, isRolling) {
  if (val === null || val === undefined) {
    return el("div", { class: "die placeholder", text: "?" });
  }
  const pips = PIP_MAP[val] || [];
  const die = el("div", { class: "die" + (isDoubles ? " doubles" : "") + (isRolling ? " rolling" : "") });
  for (let cell = 0; cell < 9; cell++) {
    if (pips.includes(cell)) {
      die.append(el("span", { class: "pip" + (val === 1 || val === 4 ? " red" : "") }));
    } else {
      die.append(el("span"));
    }
  }
  return die;
}

export function renderDice(isRolling) {
  const st = App.state;
  const diceBox = $("#dice-box");
  if (!st || !diceBox) return;
  diceBox.innerHTML = "";
  const hasRoll = st.last_roll && Array.isArray(st.last_roll.dice) && st.last_roll.dice.length;
  const diceValues = hasRoll ? st.last_roll.dice : [null, null];
  const doubles = !isRolling && st.last_roll && st.last_roll.doubles;
  for (const d of diceValues) {
    diceBox.append(buildDieNode(d, doubles, isRolling));
  }
  if (doubles) {
    diceBox.append(el("span", { class: "doubles-pill", text: t("ui", "suffix_doubles") }));
  }
}

export function renderPhaseLabel() {
  const st = App.state;
  const node = $("#phase-label");
  if (!st || !node) return;
  if (st.phase === "awaiting_funds") {
    const pending = st.pending;
    if (!pending || pending.debtor === null || pending.debtor === undefined || pending.amount === null || pending.amount === undefined) {
      setBilingual(node, "ui", "phase_awaiting_roll");
      return;
    }
    if (pending.kind === "transfer_fee") {
      setBilingual(node, "ui", "phase_awaiting_funds_transfer", {
        player: playerName(pending.debtor), space: spacePair(pending.space), amount: pending.amount,
      });
      return;
    }
    setBilingual(node, "ui", "phase_awaiting_funds", { player: playerName(pending.debtor), amount: pending.amount });
    return;
  }
  if (st.phase === "awaiting_buy") {
    const idx = App.actions && App.actions.buy_space !== null ? App.actions.buy_space : st.buy_space;
    const price = App.meta.spaces[idx].price;
    setBilingual(node, "ui", "phase_awaiting_buy", { space: spacePair(idx), price });
    return;
  }
  if (st.phase === "awaiting_auction" && st.auction) {
    setBilingual(node, "ui", "auction_title", { space: spacePair(st.auction.space) });
    return;
  }
  if (st.phase === "awaiting_trade_response" && st.pending_trade) {
    setBilingual(node, "ui", "trade_pending_title", {
      from: playerName(st.pending_trade.from),
      to: playerName(st.pending_trade.to),
    });
    return;
  }
  setBilingual(node, "ui", "phase_" + st.phase);
}

export function myClaimedSeat() {
  const mine = (App.seats || []).find((x) => x.claimed && x.is_mine === true);
  if (mine) return mine.player;
  if (App.claimedSeat === null || App.claimedSeat === undefined || !App.seatToken) return null;
  const s = (App.seats || []).find((x) => x.player === App.claimedSeat);
  if (!s || !s.claimed || s.is_mine === false) return null;
  return App.claimedSeat;
}

export function isActionAllowedForMe(kind) {
  const st = App.state;
  if (!st || st.phase === "game_over") return false;
  const me = myClaimedSeat();
  const acts = App.actions || {};
  let requiredActor = (acts.actor !== null && acts.actor !== undefined) ? acts.actor : st.current;
  if (st.phase === "awaiting_trade_response" && st.pending_trade) {
    if (kind === "cancel_trade") requiredActor = st.pending_trade.from;
    else if (kind === "accept_trade" || kind === "reject_trade") requiredActor = st.pending_trade.to;
  }
  const reqPl = st.players && st.players[requiredActor];
  if (reqPl && reqPl.is_ai) return false;
  // If I claimed a seat, I can ONLY act when requiredActor === me
  if (me !== null) return me === requiredActor;
  // Guests who have not claimed a seat are strict read-only spectators
  if (App.isGuest) return false;
  // If I didn't claim a seat on host device, I still cannot act on a seat claimed by another device
  const seatInfo = (App.seats || []).find((x) => x.player === requiredActor);
  if (seatInfo && seatInfo.claimed) return false;
  return true;
}

export function renderWorldEventBar() {
  const bars = [$("#world-event-bar"), $("#world-event-bar-mobile")].filter(Boolean);
  if (!bars.length) return;
  const st = App.state;
  const pwe = st && st.pending_world_event;
  const awe = st && st.active_world_event;
  const stockOn = Boolean(st && st.house_rules && st.house_rules.stock_market);
  for (const bar of bars) {
    bar.innerHTML = "";
    if (!pwe && !awe && !stockOn) {
      bar.classList.add("hidden");
      continue;
    }
    bar.classList.remove("hidden");
    if (awe) {
      const nm = worldEventText(awe.id, "name");
      bar.append(el("button", {
        type: "button",
        class: "we-pill we-active polarity-" + (awe.polarity || "mixed"),
        onclick: () => openWorldEventModal(),
      }, [
        el("span", { text: (awe.icon || "🌍") + " " + tf("ui", "we_active_badge", { name: nm, rounds: String(awe.remaining_rounds || 1) }) }),
      ]));
    }
    if (pwe) {
      const nm = worldEventText(pwe.id, "name");
      bar.append(el("button", {
        type: "button",
        class: "we-pill we-warning",
        onclick: () => openWorldEventModal(),
      }, [
        el("span", { text: tf("ui", "we_warning_badge", { name: nm }) }),
      ]));
    }
    if (stockOn) {
      bar.append(el("button", {
        type: "button",
        class: "we-pill stock-pill",
        onclick: () => openStockModal(),
      }, [
        el("span", { text: "📈 " + t("ui", "stock_pill_label") }),
      ]));
    }
  }
}

export function renderCenter() {
  const st = App.state;
  if (!st) return;
  $("#round-label").textContent = tf("ui", "round_n", { round: String(st.round_number) });
  const actor = App.actions && App.actions.actor !== null && App.actions.actor !== undefined ? App.actions.actor : st.current;
  const turnLabel = $("#turn-label");
  turnLabel.innerHTML = "";
  if (st.phase === "game_over") {
    turnLabel.textContent = t("ui", "phase_game_over");
  } else {
    const pl = st.players[actor];
    if (pl) turnLabel.append(el("span", { class: "turn-dot", style: "background:" + pl.color }));
    turnLabel.append(document.createTextNode(tf("ui", "turn_of", { player: playerName(actor) })));
  }

  renderWorldEventBar();
  renderDice(App.diceRolling);
  renderPhaseLabel();

  const box = $("#primary-actions");
  box.innerHTML = "";
  const acts = App.actions;
  const canActMain = isActionAllowedForMe();
  const makeActingBanner = (whoIdx) => {
    const whoPl = st.players[whoIdx];
    const isAiActor = Boolean(whoPl && whoPl.is_ai);
    return el("div", { class: "lan-wait-pill acting-banner" + (isAiActor ? " ai-acting" : "") }, [
      el("span", { class: "lan-pulse-dot", style: "background:" + (whoPl ? whoPl.color : "#F59E0B") }),
      el("span", { text: tf("ui", isAiActor ? "ai_thinking" : "lan_acting_now", { player: playerName(whoIdx) }) }),
    ]);
  };
  const lockProps = (allowed) => (allowed ? {} : { disabled: "disabled", "data-locked": "1" });
  const lockCls = (base, allowed) => (allowed ? base : base + " btn-turn-locked");

  if (st.phase === "game_over") {
    // no primary actions
  } else if (st.phase === "awaiting_trade_response" && st.pending_trade) {
    const tr = st.pending_trade;
    const renderSide = (whoIdx, cash, props, jailCards, rentFree) => {
      const side = el("div", { class: "trade-contract-side" });
      side.append(el("strong", { text: tf("ui", "trade_you_give", { name: playerName(whoIdx) }) }));
      let hasAny = false;
      if (cash > 0) {
        side.append(el("div", { class: "trade-contract-item", text: "💵 $" + cash }));
        hasAny = true;
      }
      let hasMortgaged = false;
      for (const spIdx of props || []) {
        const pst = st.props && st.props[String(spIdx)];
        const isMort = Boolean(pst && pst.mortgaged);
        if (isMort) hasMortgaged = true;
        const itemNode = el("div", { class: "trade-contract-item" }, [
          el("span", { text: "🏠 " + spaceName(spIdx) }),
          isMort ? el("span", { class: "trade-mort-tag", text: t("ui", "trade_mortgaged_badge") }) : null,
        ]);
        side.append(itemNode);
        hasAny = true;
      }
      if (jailCards > 0) {
        side.append(el("div", { class: "trade-contract-item", text: "🔑 ×" + jailCards }));
        hasAny = true;
      }
      if (rentFree > 0) {
        side.append(el("div", { class: "trade-contract-item", text: tf("ui", "trade_rent_free_badge", { n: rentFree }) }));
        hasAny = true;
      }
      if (!hasAny) {
        side.append(el("div", { class: "trade-contract-item muted", text: t("ui", "trade_nothing") }));
      }
      side.dataset.hasMortgaged = hasMortgaged ? "1" : "";
      return side;
    };
    const leftSide = renderSide(tr.from, tr.offer_cash, tr.offer_props, tr.offer_jail_cards, tr.offer_rent_free || 0);
    const rightSide = renderSide(tr.to, tr.request_cash, tr.request_props, tr.request_jail_cards, tr.request_rent_free || 0);
    const anyMortgaged = leftSide.dataset.hasMortgaged === "1" || rightSide.dataset.hasMortgaged === "1";
    const card = el("div", { class: "trade-contract-card" }, [
      el("div", { class: "trade-contract-grid" }, [leftSide, rightSide]),
      (st.mode === "full" && anyMortgaged)
        ? el("div", { class: "trade-fee-note", text: "⚠️ " + t("ui", "trade_fee_notice") })
        : null,
    ]);
    box.append(card);
    const canRespond = isActionAllowedForMe("accept_trade");
    if (!canRespond) {
      box.append(makeActingBanner(tr.to));
    }
    box.append(el("button", {
      class: lockCls("btn primary", canRespond),
      type: "button",
      text: "✅ " + t("actions", "accept_trade"),
      onclick: canRespond ? () => postAction({ type: "accept_trade" }) : null,
      ...lockProps(canRespond),
    }));
    box.append(el("button", {
      class: lockCls("btn warn", canRespond),
      type: "button",
      text: "🔄 " + t("ui", "trade_counter_btn"),
      onclick: canRespond ? () => openTradeModal(tr) : null,
      ...lockProps(canRespond),
    }));
    box.append(el("button", {
      class: lockCls("btn danger", canRespond),
      type: "button",
      text: "❌ " + t("actions", "reject_trade"),
      onclick: canRespond ? () => postAction({ type: "reject_trade" }) : null,
      ...lockProps(canRespond),
    }));
    if (isActionAllowedForMe("cancel_trade")) {
      box.append(el("button", { class: "btn ghost small", type: "button", text: t("actions", "cancel_trade"), onclick: () => postAction({ type: "cancel_trade" }) }));
    }
  } else if (st.phase === "awaiting_auction" && st.auction) {
    const auc = st.auction;
    const sp = App.meta.spaces[auc.space];
    const bidder = auc.current_bidder;
    const bidderObj = st.players[bidder];
    const startMin = Math.max(1, Number(auc.min_bid || 1));
    const minBid = (auc.current_bid || 0) === 0 ? startMin : (auc.current_bid + 1);
    if (!canActMain) {
      box.append(makeActingBanner(bidder));
    }
    const aucBox = el("div", { class: "auction-box" });
    const propBar = el("div", { class: "auction-prop-bar" });
    if (sp && sp.group) {
      propBar.append(el("span", { class: "auction-swatch", style: "background:" + groupColor(sp.group) }));
    }
    const nameSpan = el("span", { class: "auction-prop-name", text: spaceName(auc.space) });
    propBar.append(nameSpan);
    if (auc.seller !== null && auc.seller !== undefined) {
      propBar.append(el("span", { class: "auction-seller-tag", text: tf("ui", "auction_seller_tag", { player: playerName(auc.seller) }) }));
    }
    const infoText = auc.highest_bidder !== null && auc.highest_bidder !== undefined
      ? tf("ui", "auction_current", { amount: auc.current_bid, bidder: playerName(auc.highest_bidder) })
      : (startMin > 1 ? tf("ui", "auction_start_min", { amount: startMin }) : t("ui", "auction_none"));
    aucBox.append(propBar, el("div", { class: "auction-bid-info", text: infoText }));
    const turnPill = el("div", { class: "auction-turn-pill" }, [
      el("span", { class: "turn-dot", style: "background:" + (bidderObj ? bidderObj.color : "#334155") }),
      el("span", { text: tf("ui", "auction_turn", { player: playerName(bidder) }) + " ($" + (bidderObj ? bidderObj.cash : 0) + ")" }),
    ]);
    aucBox.append(turnPill);
    box.append(aucBox);

    if (bidderObj && bidderObj.cash >= minBid) {
      const quickRow = el("div", { class: "auction-quick-row" });
      for (const inc of [10, 50, 100]) {
        const targetBid = (auc.current_bid || 0) === 0
          ? (inc === 10 ? minBid : minBid + inc)
          : auc.current_bid + inc;
        if (targetBid <= bidderObj.cash) {
          quickRow.append(el("button", {
            class: lockCls("btn primary small", canActMain),
            type: "button",
            text: tf("ui", "auction_bid_btn", { amount: targetBid }),
            onclick: canActMain ? () => postAction({ type: "bid", amount: targetBid }) : null,
            ...lockProps(canActMain),
          }));
        }
      }
      box.append(quickRow);

      const customInput = el("input", {
        type: "number",
        min: String(minBid),
        max: String(bidderObj.cash),
        value: String(Math.min(bidderObj.cash, (auc.current_bid || 0) === 0 ? minBid : auc.current_bid + 10)),
        ...(canActMain ? {} : { disabled: "disabled" }),
      });
      const customBtn = el("button", {
        class: lockCls("btn blue small", canActMain),
        type: "button",
        text: t("actions", "bid"),
        onclick: canActMain ? () => {
          const val = parseInt(customInput.value, 10);
          postAction({ type: "bid", amount: val });
        } : null,
        ...lockProps(canActMain),
      });
      box.append(el("div", { class: "auction-custom-row" }, [customInput, customBtn]));
    }
    box.append(el("button", {
      class: lockCls("btn danger", canActMain),
      type: "button",
      text: t("actions", "pass_auction"),
      "data-kind": "pass_auction",
      onclick: canActMain ? () => postAction({ type: "pass_auction" }) : null,
      ...lockProps(canActMain),
    }));

  } else if (acts && Array.isArray(acts.primary)) {
    if (!canActMain) {
      box.append(makeActingBanner(actor));
    }
    const pending = st.pending || {};
    for (const kind of acts.primary) {
      let label = "";
      let cls = "btn primary";
      let onClick = null;
      if (kind === "roll") { label = "🎲 " + t("ui", "btn_roll"); onClick = () => postAction({ type: "roll" }); }
      else if (kind === "roll_jail") { label = "🎲 " + t("ui", "btn_roll_jail"); onClick = () => postAction({ type: "roll_jail" }); }
      else if (kind === "pay_bail") { label = t("ui", "btn_pay_bail"); cls = "btn warn"; onClick = () => postAction({ type: "pay_bail" }); }
      else if (kind === "use_jail_card") { label = t("ui", "btn_use_jail_card"); cls = "btn blue"; onClick = () => postAction({ type: "use_jail_card" }); }
      else if (kind === "buy") {
        const idx = acts.buy_space !== null ? acts.buy_space : st.buy_space;
        const price = App.meta.spaces[idx].price;
        label = "🏠 " + tf("ui", "btn_buy", { price });
        onClick = () => postAction({ type: "buy" });
      }
      else if (kind === "skip_buy") { label = t("ui", "btn_skip_buy"); cls = "btn"; onClick = () => postAction({ type: "skip_buy" }); }
      else if (kind === "end_turn") { label = t("ui", "btn_end_turn"); cls = "btn blue"; onClick = () => postAction({ type: "end_turn" }); }
      else if (kind === "declare_bankruptcy") {
        label = t("ui", "btn_declare_bankruptcy"); cls = "btn danger";
        onClick = () => confirmDialog(t("ui", "confirm_bankrupt_title"), t("ui", "confirm_bankrupt_body"), () => postAction({ type: "declare_bankruptcy" }));
      }
      else if (kind === "forfeit_property") {
        label = t("ui", "btn_forfeit_property"); cls = "btn danger";
        const space = pending.space;
        onClick = () => confirmDialog(t("ui", "confirm_forfeit_title"), tf("ui", "confirm_forfeit_body", { space: spaceName(space) }), () => postAction({ type: "forfeit_property" }));
      }
      if (onClick) {
        box.append(el("button", {
          class: lockCls(cls, canActMain),
          type: "button",
          text: label,
          onclick: canActMain ? onClick : null,
          "data-kind": kind,
          ...lockProps(canActMain),
        }));
      }
    }
    if (Array.isArray(acts.railroad_transfer_targets) && acts.railroad_transfer_targets.length > 0 && st.phase === "awaiting_turn_end") {
      const fee = acts.railroad_transfer_fee || 50;
      const targets = acts.railroad_transfer_targets;
      if (targets.length === 1) {
        const targetSp = targets[0];
        box.append(el("button", {
          class: lockCls("btn small warn", canActMain),
          type: "button",
          text: tf("ui", "btn_railroad_transfer", { space: spaceName(targetSp), fee }),
          onclick: canActMain ? () => postAction({ type: "railroad_transfer", to: targetSp }) : null,
          ...lockProps(canActMain),
        }));
      } else {
        box.append(el("button", {
          class: lockCls("btn small warn", canActMain),
          type: "button",
          text: tf("ui", "btn_railroad_transfer_open", { n: targets.length, fee }),
          onclick: canActMain ? () => openRailroadTransferModal(targets, fee) : null,
          ...lockProps(canActMain),
        }));
      }
    }
    if (Array.isArray(acts.can_build) && acts.can_build.length > 0 && st.phase !== "awaiting_buy") {
      const curPl = st.players[actor];
      const curPos = curPl ? curPl.position : -1;
      if (acts.can_build.includes(curPos)) {
        const curSp = App.meta.spaces[curPos];
        const curProp = st.props[String(curPos)] || { houses: 0 };
        const isHotel = curProp.houses === 4;
        const effCost = (acts.build_costs && acts.build_costs[String(curPos)] != null)
          ? acts.build_costs[String(curPos)]
          : curSp.house_cost;
        const quickLabel = isHotel
          ? tf("ui", "btn_quick_hotel", { space: spaceName(curPos), cost: effCost })
          : tf("ui", "btn_quick_build", { space: spaceName(curPos), cost: effCost });
        box.append(el("button", {
          class: lockCls("btn primary small quick-build-btn", canActMain),
          type: "button",
          text: quickLabel,
          onclick: canActMain ? () => postAction({ type: "build", space: curPos }) : null,
          ...lockProps(canActMain),
        }));
      }
      box.append(el("button", {
        class: lockCls("btn small ghost manage-build-btn", canActMain),
        type: "button",
        text: tf("ui", "btn_manage_build", { n: acts.can_build.length }),
        onclick: canActMain ? () => {
          App.assetsPlayer = actor;
          const vw = window.visualViewport ? window.visualViewport.width : window.innerWidth;
          if (vw <= 768) {
            if (App.mobileDrawer !== "assets") setMobileDrawer("assets");
            else renderAssetsManager();
          } else {
            setSideTab("assets");
          }
        } : null,
        ...lockProps(canActMain),
      }));
    }
    if (st.phase === "awaiting_funds" && acts.can_sell_stock) {
      box.append(el("button", {
        class: lockCls("btn small warn stock-emergency-btn", canActMain),
        type: "button",
        text: t("ui", "stock_emergency_btn"),
        onclick: canActMain ? () => openStockModal() : null,
        ...lockProps(canActMain),
      }));
    }
    if (acts.can_trade) {
      box.append(el("button", {
        class: lockCls("btn small trade-open-btn", canActMain),
        type: "button",
        text: t("ui", "trade_btn"),
        onclick: canActMain ? () => openTradeModal() : null,
        ...lockProps(canActMain),
      }));
    }
  }

  const hint = $("#action-hint");
  if (st.phase === "game_over") {
    hint.textContent = "";
  } else if (App.actions && App.actions.primary && App.actions.primary.length === 0) {
    hint.textContent = t("ui", "no_actions_hint");
  } else {
    hint.textContent = App.actions && (App.actions.can_build.length || App.actions.can_sell.length || App.actions.can_mortgage.length || App.actions.can_unmortgage.length)
      ? t("ui", "no_actions_hint") : "";
  }
  syncMobileActionBar();
  setBusyUI();
}


const MONEY_EVENTS = new Set(["passed_go", "property_bought", "free_parking_jackpot", "free_parking_jackpot_half", "auction_won", "rent_paid", "tax_paid", "money_received", "money_paid", "collect_paid", "pay_each_player_paid", "repairs_paid", "house_sold", "hotel_sold", "mortgaged", "unmortgaged", "asset_liquidated", "bail_paid", "jail_forced_payment", "transfer_fee_paid", "repairs_assessed", "world_event_payout", "world_event_unmortgaged"]);
const TURN_EVENTS = new Set(["turn_start", "turn_end"]);
const ROUND_EVENTS = new Set(["round_start", "world_event_warning", "world_event_started", "world_event_ended"]);
const BAD_EVENTS = new Set(["bankrupt", "bankrupt_personal", "bankrupt_to_bank", "jailed", "three_doubles", "world_event_tax", "world_event_earthquake"]);


export function eventParams(ev) {
  const params = ev.params || {};
  const out = {};
  for (const [k, v] of Object.entries(params)) {
    if ((ev.type === "move" || ev.type === "railroad_transferred") && (k === "from" || k === "to")) {
      out[k] = (v === null || v === undefined) ? "" : spacePair(v);
    } else if (k === "player" || k === "from" || k === "from_player" || k === "to" || k === "creditor" || k === "winner" || k === "builder" || k === "owner") {
      if (v === null || v === undefined) out[k] = "";
      else if (typeof v === "number") out[k] = playerName(v);
      else out[k] = String(v);
    } else if (k === "debtor") {
      out[k] = typeof v === "number" ? playerName(v) : String(v);
    } else if (k === "space") {
      out[k] = (v === null || v === undefined) ? "" : spacePair(v);
    } else if (k === "dice") {
      out[k] = Array.isArray(v) ? v.join(" + ") : String(v);
    } else if (k === "doubles") {
      out[k] = v ? pairOf("ui", "suffix_doubles") : "";
    } else if (k === "in_jail") {
      out[k] = v ? pairOf("ui", "suffix_in_jail") : "";
    } else if (k === "tax") {
      out[k] = pairOf("taxes", v);
    } else if (k === "deck") {
      out[k] = pairOf("decks", v);
    } else if (k === "card") {
      out[k] = {
        zh: cardText(v, "zh", params.amount),
        en: cardText(v, "en", params.amount),
        ru: cardText(v, "ru", params.amount),
      };
    } else if (k === "event_id") {
      out.event_id = v;
      out.event_name = worldEventPair(v);
    } else if (k === "stock") {
      out[k] = stockPair(v);
    } else if (k === "side") {
      out[k] = v ? pairOf("sides", v) : "";
    } else if (k === "reason") {
      out[k] = pairOf("reasons", v);
    } else if (k === "creditors" || k === "payees") {
      out[k] = Array.isArray(v) ? v.map((x) => playerName(x)).join(", ") : String(v || "");
    } else if (k === "to_bank") {
      out[k] = "";
    } else {
      out[k] = v;
    }
  }
  return out;
}

let _logRenderedLang = "";
let _logRenderedGameId = null;
let _logLastSeq = 0;
const LOG_MAX_ROWS = 150;

function _buildLogRow(ev) {
  const key = ev.type;
  let cls = "log-line";
  if (MONEY_EVENTS.has(key)) cls += " money";
  else if (BAD_EVENTS.has(key)) cls += " bad";
  else if (TURN_EVENTS.has(key)) cls += " turn";
  else if (ROUND_EVENTS.has(key)) cls += " round";
  let text = "";
  const uiDict = App.i18n.events || {};
  if (uiDict[key]) {
    text = tf("events", key, eventParams(ev));
    if (key === "bankrupt") {
      const p = ev.params || {};
      if (p.creditor !== null && p.creditor !== undefined) {
        text = tf("events", "bankrupt_personal", eventParams(ev));
      } else if (p.to_bank) {
        text = tf("events", "bankrupt_to_bank", eventParams(ev));
      }
    }
  } else {
    text = key;
  }
  return el("div", { class: cls }, [
    el("span", { class: "seq", text: "#" + ev.seq }),
    el("span", { text }),
  ]);
}

export function renderLog(forceRebuild) {
  const box = $("#log");
  if (!box) return;
  const events = App.events || [];
  const needFull = Boolean(
    forceRebuild
    || _logRenderedLang !== App.lang
    || _logRenderedGameId !== App.gameId
    || box.childElementCount === 0
    || (events.length > 0 && events[events.length - 1].seq < _logLastSeq)
  );
  if (needFull) {
    box.innerHTML = "";
    _logRenderedLang = App.lang;
    _logRenderedGameId = App.gameId;
    _logLastSeq = 0;
    const frag = document.createDocumentFragment();
    const start = Math.max(0, events.length - LOG_MAX_ROWS);
    for (let i = events.length - 1; i >= start; i--) {
      const ev = events[i];
      if (ev.seq > _logLastSeq) _logLastSeq = ev.seq;
      frag.append(_buildLogRow(ev));
    }
    box.append(frag);
    return;
  }
  // O(1) incremental prepend of only newly arrived events
  let added = false;
  const frag = document.createDocumentFragment();
  for (let i = events.length - 1; i >= 0; i--) {
    const ev = events[i];
    if (ev.seq <= _logLastSeq) break;
    frag.append(_buildLogRow(ev));
    added = true;
  }
  if (!added) return;
  _logLastSeq = events[events.length - 1].seq;
  box.prepend(frag);
  while (box.childElementCount > LOG_MAX_ROWS) {
    box.lastElementChild.remove();
  }
}


export function renderSpectatorBar() {
  const bar = $("#spectator-bar");
  if (!bar || !App.i18n) return;
  const show = Boolean(App.isGuest && App.state && myClaimedSeat() === null);
  bar.classList.toggle("hidden", !show);
  if (!show) {
    bar.innerHTML = "";
    return;
  }
  bar.innerHTML = "";
  bar.append(
    el("span", { text: t("ui", "spectator_banner") }),
    el("button", {
      type: "button",
      class: "btn primary small",
      text: t("ui", "spectator_btn"),
      onclick: () => openGuestSeatModal(),
    })
  );
}


export function syncMobileActionBar() {
  const target = $("#mobile-primary-actions");
  const srcBox = $("#primary-actions");
  if (!target || !srcBox) return;
  target.innerHTML = "";
  const banner = srcBox.querySelector(".lan-wait-pill");
  if (banner) {
    target.append(banner.cloneNode(true));
  }

  const st = App.state;
  if (st && st.phase === "awaiting_auction" && st.auction) {
    const auc = st.auction;
    const bidInfo = srcBox.querySelector(".auction-bid-info");
    const propName = spaceName(auc.space);
    target.append(el("div", {
      class: "mobile-auction-info",
      text: "🔨 " + propName + (bidInfo ? (" · " + bidInfo.textContent) : ""),
    }));

    const quickBtns = Array.from(srcBox.querySelectorAll(".auction-quick-row button"));
    if (quickBtns.length) {
      const qRow = el("div", { class: "mobile-auction-row" });
      for (const b of quickBtns) {
        qRow.append(el("button", {
          type: "button",
          class: b.className,
          text: b.textContent,
          ...(b.disabled ? { disabled: "disabled", "data-locked": "1" } : {}),
          onclick: b.disabled ? null : () => b.click(),
        }));
      }
      target.append(qRow);
    }

    const bottomRow = el("div", { class: "mobile-auction-row" });
    const srcCustomInput = srcBox.querySelector(".auction-custom-row input");
    const srcCustomBtn = srcBox.querySelector(".auction-custom-row button");
    if (srcCustomInput && srcCustomBtn) {
      const mInput = el("input", {
        type: "number",
        class: "mobile-auction-input",
        min: srcCustomInput.min,
        max: srcCustomInput.max,
        value: srcCustomInput.value,
        ...(srcCustomInput.disabled ? { disabled: "disabled" } : {}),
        oninput: (e) => { srcCustomInput.value = e.target.value; },
      });
      bottomRow.append(mInput, el("button", {
        type: "button",
        class: srcCustomBtn.className,
        text: srcCustomBtn.textContent,
        ...(srcCustomBtn.disabled ? { disabled: "disabled", "data-locked": "1" } : {}),
        onclick: srcCustomBtn.disabled ? null : () => {
          srcCustomInput.value = mInput.value;
          srcCustomBtn.click();
        },
      }));
    }
    const passBtn = srcBox.querySelector('button[data-kind="pass_auction"]');
    if (passBtn) {
      bottomRow.append(el("button", {
        type: "button",
        class: passBtn.className,
        text: passBtn.textContent,
        ...(passBtn.disabled ? { disabled: "disabled", "data-locked": "1" } : {}),
        onclick: passBtn.disabled ? null : () => passBtn.click(),
      }));
    }
    if (bottomRow.childNodes.length) target.append(bottomRow);
    syncMobileDockHeight();
    return;
  }

  const stTrade = App.state;
  if (stTrade && stTrade.phase === "awaiting_trade_response" && stTrade.pending_trade) {
    const tr = stTrade.pending_trade;
    const fmtSide = (cash, props, jc, rf) => {
      const parts = [];
      if (cash > 0) parts.push("$" + cash);
      if (Array.isArray(props) && props.length) parts.push(props.map((idx) => spaceName(idx)).join(", "));
      if (jc > 0) parts.push("🎫×" + jc);
      if (rf > 0) parts.push("🎟️×" + rf);
      return parts.length ? parts.join(" + ") : "—";
    };
    const fromName = playerName(tr.from);
    const toName = playerName(tr.to);
    const offerStr = fmtSide(tr.offer_cash || 0, tr.offer_props, tr.offer_jail_cards || 0, tr.offer_rent_free || 0);
    const reqStr = fmtSide(tr.request_cash || 0, tr.request_props, tr.request_jail_cards || 0, tr.request_rent_free || 0);
    target.append(el("div", { class: "mobile-trade-summary" }, [
      el("span", { text: `🤝 ${fromName}→${toName} | ${t("ui", "mobile_trade_offer")}: ${offerStr} ⇄ ${t("ui", "mobile_trade_request")}: ${reqStr}` }),
    ]));
  }

  const btns = Array.from(srcBox.querySelectorAll("button"));
  for (const b of btns) {
    const clone = el("button", {
      type: "button",
      class: b.className,
      text: b.textContent,
      ...(b.disabled ? { disabled: "disabled", "data-locked": "1" } : {}),
      onclick: b.disabled ? null : () => b.click(),
    });
    target.append(clone);
  }
  syncMobileDockHeight();
}

let _lastMobileDockH = 0;
export function syncMobileDockHeight() {
  const dockEl = $("#mobile-dock");
  const root = document.documentElement;
  if (!dockEl || !root) return;
  const vw = window.visualViewport ? window.visualViewport.width : window.innerWidth;
  if (vw <= 768 && dockEl.offsetHeight > 0) {
    const h = Math.ceil(dockEl.getBoundingClientRect().height);
    if (Math.abs(h - _lastMobileDockH) > 4) {
      _lastMobileDockH = h;
      root.style.setProperty("--mobile-dock-h", h + "px");
      requestAnimationFrame(() => fitBoardToViewport());
    }
  } else if (_lastMobileDockH !== 0) {
    _lastMobileDockH = 0;
    root.style.removeProperty("--mobile-dock-h");
  }
}

export function setMobileDrawer(which) {
  const side = $("#game .side");
  const backdrop = $("#mobile-drawer-backdrop");
  if (!side || !backdrop) return;
  if (App.mobileDrawer === which || !which) {
    App.mobileDrawer = null;
    side.classList.remove("drawer-open");
    backdrop.classList.add("hidden");
    for (const b of $$("#mobile-drawer-tabs .m-tab-btn")) b.classList.remove("active");
    return;
  }
  App.mobileDrawer = which;
  syncMobileDockHeight();
  side.classList.add("drawer-open");
  backdrop.classList.remove("hidden");
  for (const b of $$("#mobile-drawer-tabs .m-tab-btn")) {
    b.classList.toggle("active", b.dataset.drawer === which);
  }
  const playersPanel = $(".players-panel");
  const logPanel = $(".log-panel");
  if (which === "assets") {
    App.sideTab = "assets";
    $("#pane-overview").classList.add("hidden");
    $("#pane-assets").classList.remove("hidden");
    if ($("#pane-chat")) $("#pane-chat").classList.add("hidden");
    renderAssetsManager();
  } else if (which === "chat") {
    App.sideTab = "chat";
    $("#pane-overview").classList.add("hidden");
    $("#pane-assets").classList.add("hidden");
    if ($("#pane-chat")) $("#pane-chat").classList.remove("hidden");
    App.unreadChat = 0;
    updateChatBadges();
    renderChat();
  } else {
    App.sideTab = "overview";
    $("#pane-overview").classList.remove("hidden");
    $("#pane-assets").classList.add("hidden");
    if ($("#pane-chat")) $("#pane-chat").classList.add("hidden");
    if (playersPanel) playersPanel.style.display = which === "players" ? "" : "none";
    if (logPanel) logPanel.style.display = which === "log" ? "" : "none";
  }
}

