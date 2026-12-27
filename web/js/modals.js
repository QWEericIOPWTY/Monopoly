// Modals: property detail, trade/counter-offer, world events, saves, LAN/guest seats, game over.
import { App, $, el, groupColor, TOKEN_IDS, playerTokenId, saveRoomAuth } from "./state.js";
import { t, tf, setBilingual, spaceName, groupName, playerName, errorText, sideName, worldEventText, stockName, setLang } from "./i18n.js";
import { tokenSvg } from "./svg.js";
import { MiniQR } from "./qr.js";
import { toggleSound } from "./audio.js";
import { toast, api, postAction, syncMySeatFromPayload, updateHostGuestFlags, updateLanButtonState, reconnectSSE, startLanPolling } from "./network.js";
import { myClaimedSeat, isActionAllowedForMe, renderSpectatorBar, renderPlayers, renderCenter } from "./panels.js";
import { updateBoard, applyTradeHighlights, spaceEdgeBadge } from "./board.js";
import { buildSettlementNode } from "./effects.js";
import { newGameFlow, resetSetupPlayers, leaveCloudRoom, toggleDarkMode } from "./setup.js";
import { applyPayload, render } from "../app.js";

export function groupHasBuildings(spaceIdx) {
  const sp = App.meta.spaces[spaceIdx];
  if (!sp || sp.kind !== "street" || !sp.group) return false;
  for (const s of App.meta.spaces) {
    if (s.group === sp.group) {
      const pst = App.state.props[String(s.index)];
      if (pst && pst.houses > 0) return true;
    }
  }
  return false;
}

export function openTradeModal(counterFrom) {
  const st = App.state;
  if (!st) return;
  const isCounter = Boolean(counterFrom);
  const acts = App.actions || {};
  const proposer = isCounter
    ? counterFrom.to
    : ((acts.actor !== null && acts.actor !== undefined) ? acts.actor : st.current);
  const opponents = isCounter
    ? [st.players[counterFrom.from]].filter((p) => p && p.alive)
    : st.players.filter((p) => p.alive && p.index !== proposer);
  if (!opponents.length) return;

  const draft = {
    to: opponents[0].index,
    offer_cash: isCounter ? (counterFrom.request_cash || 0) : 0,
    request_cash: isCounter ? (counterFrom.offer_cash || 0) : 0,
    offer_props: new Set(isCounter ? (counterFrom.request_props || []) : []),
    request_props: new Set(isCounter ? (counterFrom.offer_props || []) : []),
    offer_jail_cards: isCounter ? (counterFrom.request_jail_cards || 0) : 0,
    request_jail_cards: isCounter ? (counterFrom.offer_jail_cards || 0) : 0,
    offer_rent_free: isCounter ? (counterFrom.request_rent_free || 0) : 0,
    request_rent_free: isCounter ? (counterFrom.offer_rent_free || 0) : 0,
  };

  const wrap = el("div", { class: "trade-modal" });

  function syncDraftHighlights() {
    App.tradeHighlight = {
      offer: new Set(draft.offer_props),
      request: new Set(draft.request_props),
    };
    applyTradeHighlights();
  }

  function renderModalBody() {
    syncDraftHighlights();
    wrap.innerHTML = "";
    if (!isCounter) {
      const partnerBar = el("div", { class: "trade-partner-bar" });
      for (const opp of opponents) {
        partnerBar.append(el("button", {
          type: "button",
          class: "trade-partner-btn" + (draft.to === opp.index ? " active" : ""),
          onclick: () => {
            draft.to = opp.index;
            draft.request_cash = 0;
            draft.request_props.clear();
            draft.request_jail_cards = 0;
            draft.request_rent_free = 0;
            renderModalBody();
          },
        }, [
          el("span", { class: "turn-dot", style: "background:" + opp.color }),
          el("span", { text: opp.name + " ($" + opp.cash + ")" }),
        ]));
      }
      wrap.append(el("div", { class: "muted small", style: "margin-bottom:6px", text: t("ui", "trade_partner") }), partnerBar);
    }

    const buildCol = (pIdx, isOffer) => {
      const pl = st.players[pIdx];
      const col = el("div", { class: "trade-col" });
      col.append(el("div", { class: "trade-col-head" }, [
        el("span", { class: "turn-dot", style: "background:" + pl.color }),
        el("span", { text: tf("ui", isOffer ? "trade_you_give" : "trade_they_give", { name: pl.name }) }),
      ]));

      const cashInput = el("input", {
        type: "number",
        min: "0",
        max: String(pl.cash),
        value: String(isOffer ? draft.offer_cash : draft.request_cash),
        oninput: (e) => {
          const v = Math.max(0, Math.min(pl.cash, parseInt(e.target.value, 10) || 0));
          if (isOffer) draft.offer_cash = v; else draft.request_cash = v;
        },
      });
      col.append(el("label", { class: "trade-field" }, [
        el("span", { text: t("ui", "trade_cash") + " (≤" + pl.cash + ")" }),
        cashInput,
      ]));

      const jcMax = (pl.jail_cards || []).length;
      if (jcMax > 0) {
        const jcInput = el("input", {
          type: "number",
          min: "0",
          max: String(jcMax),
          value: String(isOffer ? draft.offer_jail_cards : draft.request_jail_cards),
          oninput: (e) => {
            const v = Math.max(0, Math.min(jcMax, parseInt(e.target.value, 10) || 0));
            if (isOffer) draft.offer_jail_cards = v; else draft.request_jail_cards = v;
          },
        });
        col.append(el("label", { class: "trade-field" }, [
          el("span", { text: t("ui", "trade_jail_cards") + " (≤" + jcMax + ")" }),
          jcInput,
        ]));
      }

      const rfVal = isOffer ? draft.offer_rent_free : draft.request_rent_free;
      const rfCheck = el("input", {
        type: "checkbox",
        checked: rfVal > 0,
        onchange: (e) => {
          const next = e.target.checked ? Math.max(1, rfVal || 1) : 0;
          if (isOffer) draft.offer_rent_free = next; else draft.request_rent_free = next;
          renderModalBody();
        },
      });
      const rfNum = el("input", {
        type: "number",
        min: "1",
        max: "10",
        value: String(Math.max(1, rfVal || 1)),
        style: "width:58px",
        oninput: (e) => {
          const v = Math.max(1, Math.min(10, parseInt(e.target.value, 10) || 1));
          if (isOffer) draft.offer_rent_free = v; else draft.request_rent_free = v;
        },
      });
      const rfRow = el("div", { class: "trade-field", style: "display:flex;align-items:center;gap:6px;flex-wrap:wrap" }, [
        el("label", { style: "display:flex;align-items:center;gap:4px;cursor:pointer" }, [
          rfCheck,
          el("span", { text: "🎟️ " + t("ui", "trade_rent_free") }),
        ]),
        rfVal > 0 ? rfNum : null,
      ]);
      col.append(rfRow);

      col.append(el("div", { class: "muted small", style: "margin:6px 0 4px", text: t("ui", "trade_props") }));
      const propList = el("div", { class: "trade-prop-list" });
      const owned = App.meta.property_indexes.filter((idx) => {
        const pst = st.props[String(idx)];
        return pst && pst.owner === pIdx && !groupHasBuildings(idx);
      });
      const selSet = isOffer ? draft.offer_props : draft.request_props;
      if (!owned.length) {
        propList.append(el("div", { class: "muted small", text: t("ui", "trade_no_props") }));
      } else {
        for (const idx of owned) {
          const sp = App.meta.spaces[idx];
          const pst = st.props[String(idx)];
          const isMort = Boolean(pst && pst.mortgaged);
          const chip = el("button", {
            type: "button",
            class: "trade-prop-chip" + (selSet.has(idx) ? " selected" : "") + (isMort ? " is-mortgaged" : ""),
            onclick: () => {
              if (selSet.has(idx)) selSet.delete(idx); else selSet.add(idx);
              renderModalBody();
            },
          });
          chip.append(el("span", { class: "trade-prop-swatch", style: "background:" + groupColor(sp.group) }));
          const nm = el("span", { class: "trade-prop-name" });
          setBilingual(nm, "spaces", String(idx), null, true);
          chip.append(nm);
          const edgeTxt = spaceEdgeBadge(idx);
          if (edgeTxt) {
            chip.append(el("span", { class: "trade-edge-tag", text: edgeTxt }));
          }
          if (isMort) {
            chip.append(el("span", { class: "trade-mort-tag", text: t("ui", "trade_mortgaged_badge") }));
          }
          propList.append(chip);
        }
      }
      col.append(propList);
      return col;
    };

    wrap.append(el("div", { class: "trade-cols" }, [
      buildCol(proposer, true),
      buildCol(draft.to, false),
    ]));

    const hasSelectedMort = [...draft.offer_props, ...draft.request_props].some((idx) => st.props[String(idx)] && st.props[String(idx)].mortgaged);
    if (st.mode === "full" && hasSelectedMort) {
      wrap.append(el("div", { class: "trade-fee-note", text: "⚠️ " + t("ui", "trade_fee_notice") }));
    }

    const hasAnyProp = draft.offer_props.size > 0 || draft.request_props.size > 0;
    wrap.append(el("div", { class: "modal-actions", style: "margin-top:14px" }, [
      el("button", { class: "btn ghost", type: "button", text: t("ui", "cancel"), onclick: hideModal }),
      hasAnyProp ? el("button", {
        class: "btn blue small",
        type: "button",
        text: "👁 " + t("ui", "trade_peek_board"),
        onclick: () => enterTradePeek(),
      }) : null,
      el("button", {
        class: "btn primary",
        type: "button",
        text: (isCounter ? "🔄 " + t("ui", "trade_counter_btn") : "🤝 " + t("ui", "trade_send")),
        onclick: async () => {
          hideModal();
          const payload = {
            type: isCounter ? "counter_trade" : "propose_trade",
            offer_cash: draft.offer_cash,
            request_cash: draft.request_cash,
            offer_props: Array.from(draft.offer_props),
            request_props: Array.from(draft.request_props),
            offer_jail_cards: draft.offer_jail_cards,
            request_jail_cards: draft.request_jail_cards,
            offer_rent_free: draft.offer_rent_free,
            request_rent_free: draft.request_rent_free,
          };
          if (!isCounter) payload.to = draft.to;
          await postAction(payload);
        },
      }),
    ]));
  }

  renderModalBody();
  showModal(isCounter ? tf("ui", "trade_counter_title", { name: playerName(draft.to) }) : t("ui", "trade_title"), wrap);
}

export function enterTradePeek() {
  App.tradePeekActive = true;
  $("#modal").classList.add("hidden");
  const bar = $("#trade-peek-bar");
  if (bar) {
    const leg = $("#trade-peek-legend");
    if (leg) leg.textContent = "🟢 " + t("ui", "trade_hl_give") + " · 🟠 " + t("ui", "trade_hl_want");
    const back = $("#btn-trade-peek-back");
    if (back) back.textContent = t("ui", "trade_peek_back");
    bar.classList.remove("hidden");
  }
  applyTradeHighlights();
}

export function exitTradePeek() {
  App.tradePeekActive = false;
  const bar = $("#trade-peek-bar");
  if (bar) bar.classList.add("hidden");
  $("#modal").classList.remove("hidden");
  syncOverlayViewport();
}

export function openWorldEventModal() {
  const st = App.state;
  if (!st) return;
  const wrap = el("div", { class: "we-modal" });
  const awe = st.active_world_event;
  const pwe = st.pending_world_event;

  if (awe) {
    const params = awe.params || {};
    const sideLabel = params.side ? sideName(params.side) : "";
    const extraLines = [];
    if (typeof params.space === "number") {
      extraLines.push("📍 " + spaceName(params.space));
    }
    if (params.group) {
      extraLines.push("⚖️ " + groupName(params.group) + (typeof params.target_player === "number" ? " (" + playerName(params.target_player) + ")" : ""));
    }
    wrap.append(el("div", { class: "we-card active" }, [
      el("div", { class: "we-card-head" }, [
        el("span", { class: "we-card-icon", text: awe.icon || "🌍" }),
        el("div", null, [
          el("div", { class: "we-card-title", text: worldEventText(awe.id, "name") }),
          el("div", { class: "muted small", text: tf("ui", "we_active_badge", { name: worldEventText(awe.id, "name"), rounds: String(awe.remaining_rounds || 1) }) }),
        ]),
      ]),
      el("p", { class: "we-card-desc", text: worldEventText(awe.id, "desc", { side: sideLabel }) }),
      extraLines.length ? el("div", { class: "we-card-extra", text: extraLines.join(" · ") }) : null,
    ]));
  }

  if (pwe) {
    const params = pwe.params || {};
    const sideLabel = params.side ? sideName(params.side) : "";
    wrap.append(el("div", { class: "we-card warning" }, [
      el("div", { class: "we-card-head" }, [
        el("span", { class: "we-card-icon", text: pwe.icon || "⚠️" }),
        el("div", null, [
          el("div", { class: "we-card-title", text: tf("ui", "we_warning_badge", { name: worldEventText(pwe.id, "name") }) }),
          el("div", { class: "muted small", text: tf("ui", "round_n", { round: String(pwe.trigger_round || "") }) }),
        ]),
      ]),
      el("p", { class: "we-card-desc", text: worldEventText(pwe.id, "warning", { side: sideLabel }) }),
    ]));
  }

  const sett = st.last_world_event_settlement;
  if (sett) {
    const sNode = buildSettlementNode(sett);
    if (sNode) {
      wrap.append(el("div", { class: "we-card settlement-card" }, [
        el("div", { class: "we-card-title", style: "margin-bottom:6px", text: "📋 " + t("ui", "we_settlement_title") + " · " + worldEventText(sett.event_id, "name") }),
        sNode,
      ]));
    }
  }

  wrap.append(el("div", { class: "modal-actions", style: "margin-top:14px" }, [
    el("button", { class: "btn primary", type: "button", text: t("ui", "close"), onclick: hideModal }),
  ]));
  showModal(t("ui", "we_detail_title"), wrap);
}

function stockSparklineSvg(history, isUp, isDown) {
  const pts = Array.isArray(history) && history.length ? history : [100];
  const w = 68;
  const h = 22;
  const pad = 3;
  const min = Math.min(...pts);
  const max = Math.max(...pts);
  const span = Math.max(1, max - min);
  const coords = pts.map((v, idx) => {
    const x = pts.length === 1 ? w / 2 : pad + (idx / (pts.length - 1)) * (w - pad * 2);
    const y = h - pad - ((v - min) / span) * (h - pad * 2);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(" ");
  const stroke = isUp ? "#16a34a" : isDown ? "#dc2626" : "#64748b";
  return `<svg class="stock-sparkline" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" aria-hidden="true"><polyline fill="none" stroke="${stroke}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" points="${coords}"/></svg>`;
}

export function buildStockMarketView(forPlayerIdx, inModal) {
  const st = App.state;
  const acts = App.actions || {};
  const wrap = el("div", { class: "stock-view" + (inModal ? " in-modal" : "") });
  if (!st || !st.stocks) return wrap;

  const actorIdx = acts.actor !== null && acts.actor !== undefined ? acts.actor : st.current;
  const viewIdx = typeof forPlayerIdx === "number" ? forPlayerIdx : actorIdx;
  const viewingActor = viewIdx === actorIdx;
  const canActMe = viewingActor && isActionAllowedForMe();
  const emergency = st.phase === "awaiting_funds";
  const holdings = (st.stock_holdings && st.stock_holdings[String(viewIdx)]) || {};
  const costBasisMap = (st.stock_cost_basis && st.stock_cost_basis[String(viewIdx)]) || {};
  const maxShares = acts.stock_max_shares || 3;
  const maxTotalShares = acts.stock_max_total_shares || 8;
  const totalHeld = Object.values(holdings).reduce((s, v) => s + Number(v || 0), 0);
  const totalRoom = Math.max(0, maxTotalShares - totalHeld);
  const buyPrices = acts.stock_buy_prices || {};
  const sellPrices = acts.stock_sell_prices || {};
  const actorObj = st.players[viewIdx];
  const cash = actorObj ? actorObj.cash : 0;

  if (emergency && viewingActor) {
    wrap.append(el("div", { class: "stock-banner emergency", text: "🚨 " + t("ui", "stock_emergency_banner") }));
  } else {
    wrap.append(el("div", { class: "stock-banner info", text: t("ui", "stock_rules_banner") }));
  }

  const curRound = Number(st.round_number || 1);
  const nextDivRound = Math.floor(curRound / 5) * 5 + 5;
  const leftDiv = Math.max(1, nextDivRound - curRound);
  wrap.append(el("div", {
    class: "stock-div-banner",
    text: tf("ui", "stock_div_countdown", { next_round: String(nextDivRound), left: String(leftDiv) }),
  }));

  const drv = st.last_stock_driver;
  const crowded = (drv && Array.isArray(drv.crowded_stocks)) ? drv.crowded_stocks : [];
  if (drv && (drv.event_id || drv.oil_strike || drv.buildings_delta || crowded.length)) {
    const parts = [];
    if (drv.event_id) parts.push("🌍 " + worldEventText(drv.event_id, "name"));
    if (drv.oil_strike) parts.push("🛢️ " + t("ui", "popup_oil_title"));
    if (drv.buildings_delta) {
      const sign = drv.buildings_delta > 0 ? "+" : "-";
      parts.push("🏗️ " + sign + "$" + Math.abs(drv.buildings_delta));
    }
    if (crowded.length) {
      parts.push("⚠️ " + tf("ui", "stock_crowded_driver", { stocks: crowded.map((s) => stockName(s)).join("/") }));
    }
    if (parts.length) {
      wrap.append(el("div", { class: "stock-driver-bar", text: tf("ui", "stock_driver_label", { factors: parts.join(" · ") }) }));
    }
  }

  const defs = (App.meta && App.meta.stocks) || [
    { id: "transit", icon: "🚄", dividend: 5 },
    { id: "energy", icon: "⚡", dividend: 6 },
    { id: "realestate", icon: "🏙️", dividend: 4 },
    { id: "techfin", icon: "💻", dividend: 4 },
    { id: "gold", icon: "🪙", dividend: 5 },
  ];
  const boughtThisTurn = new Set(Array.isArray(acts.stock_bought_this_turn) ? acts.stock_bought_this_turn : []);
  const forecastBullish = new Set(Array.isArray(acts.stock_forecast_bullish) ? acts.stock_forecast_bullish : []);
  const shortTermMap = acts.stock_short_term_shares || {};
  const longTermMap = acts.stock_long_term_shares || {};

  const list = el("div", { class: "stock-list" });
  for (const sdef of defs) {
    const sid = sdef.id;
    const sdata = st.stocks[sid] || { price: 100, prev_price: 100, history: [100], round_buyers: 0 };
    const price = Number(sdata.price || 100);
    const prev = Number(sdata.prev_price || price);
    const pct = prev > 0 ? Math.round(((price - prev) * 100) / prev) : 0;
    const isUp = price > prev;
    const isDown = price < prev;
    const held = Number(holdings[sid] || 0);
    const buyPrice = buyPrices[sid] !== undefined ? Number(buyPrices[sid]) : price;
    const sellPrice = sellPrices[sid] !== undefined ? Number(sellPrices[sid]) : price;
    const slippage = Math.max(0, buyPrice - price);
    const isForecastHot = forecastBullish.has(sid);
    const isLockedTurn = !emergency && viewingActor && boughtThisTurn.has(sid);
    const shortTermCnt = viewingActor ? Number(shortTermMap[sid] || 0) : 0;
    const longTermCnt = viewingActor ? Number(longTermMap[sid] || 0) : 0;

    const canBuyThis = canActMe && Boolean(acts.can_buy_stock) && held < maxShares && totalRoom > 0 && cash >= buyPrice;
    const canSellThis = canActMe && Boolean(acts.can_sell_stock) && held > 0 && !isLockedTurn;
    const maxBuyable = buyPrice > 0 ? Math.min(maxShares - held, totalRoom, Math.floor(cash / buyPrice)) : 0;
    const totalCost = Number(costBasisMap[sid] || 0);
    let pnlNode = null;
    if (held > 0 && totalCost > 0) {
      const avgCost = Math.round(totalCost / held);
      const marketVal = held * price;
      const pnl = marketVal - totalCost;
      const pnlPct = Math.round((pnl * 100) / totalCost);
      const sign = pnl > 0 ? "+" : (pnl < 0 ? "-" : "");
      const pnlCls = pnl > 0 ? "up" : (pnl < 0 ? "down" : "flat");
      pnlNode = el("span", {
        class: "stock-pnl " + pnlCls,
        text: tf("ui", "stock_avg_pnl", {
          avg: String(avgCost),
          pnl: `${sign}$${Math.abs(pnl)} (${pnl > 0 ? "+" : ""}${pnlPct}%)`,
        }),
      });
    }

    const doBuy = async (qty) => {
      await postAction({ type: "buy_stock", stock: sid, shares: qty });
      const modalEl = $("#modal");
      if (inModal && modalEl && !modalEl.classList.contains("hidden")) openStockModal();
    };
    const doSell = async (qty) => {
      await postAction({ type: "sell_stock", stock: sid, shares: qty });
      const modalEl = $("#modal");
      if (inModal && modalEl && !modalEl.classList.contains("hidden")) {
        if (App.state && App.state.phase !== "awaiting_funds" && emergency) hideModal();
        else openStockModal();
      }
    };

    const chgText = (pct > 0 ? "+" : "") + pct + "%";
    const card = el("div", { class: "stock-card" }, [
      el("div", { class: "stock-card-main" }, [
        el("div", { class: "stock-card-head" }, [
          el("span", { class: "stock-icon", text: sdef.icon || "📈" }),
          el("div", { class: "stock-title-wrap" }, [
            el("div", { class: "stock-name", text: stockName(sid) }),
            el("div", { class: "stock-desc", text: t("ui", "stock_desc_" + sid) }),
          ]),
        ]),
        el("div", { class: "stock-quote" }, [
          el("span", { html: stockSparklineSvg(sdata.history, isUp, isDown) }),
          el("div", { class: "stock-price-col" }, [
            el("span", { class: "stock-price", text: "$" + price }),
            el("span", { class: "stock-chg " + (isUp ? "up" : isDown ? "down" : "flat"), text: chgText }),
          ]),
        ]),
      ]),
      el("div", { class: "stock-card-foot" }, [
        el("div", { class: "stock-meta" }, [
          el("span", { class: "stock-held", text: tf("ui", "stock_held_n", { n: String(held), max: String(maxShares) }) }),
          sdef.dividend ? el("span", { class: "stock-div-tag", text: tf("ui", "stock_div_per_share", { div: String(sdef.dividend) }) }) : null,
          pnlNode,
          isForecastHot ? el("span", { class: "stock-slip", text: t("ui", "stock_forecast_premium_tip") }) : (slippage > 0 ? el("span", { class: "stock-slip", text: tf("ui", "stock_slippage_tip", { extra: String(slippage) }) }) : null),
          isLockedTurn ? el("span", { class: "stock-slip", text: t("ui", "stock_locked_turn_tip") }) : null,
          (!emergency && shortTermCnt > 0 && !isLockedTurn) ? el("span", { class: "stock-slip", text: tf("ui", "stock_short_term_tip", { n: String(shortTermCnt) }) }) : null,
          longTermCnt > 0 ? el("span", { class: "stock-div-tag", text: tf("ui", "stock_long_term_tip", { n: String(longTermCnt) }) }) : null,
        ]),
        el("div", { class: "stock-actions" }, [
          el("button", {
            type: "button",
            class: "btn small primary stock-btn" + (canBuyThis ? "" : " btn-turn-locked"),
            text: tf("ui", "stock_buy_btn", { price: String(buyPrice) }),
            disabled: !canBuyThis,
            onclick: canBuyThis ? () => doBuy(1) : null,
          }),
          (canBuyThis && maxBuyable >= 2) ? el("button", {
            type: "button",
            class: "btn small blue stock-btn",
            text: tf("ui", "stock_buy_all_btn", { n: String(maxBuyable) }),
            onclick: () => doBuy(maxBuyable),
          }) : null,
          el("button", {
            type: "button",
            class: "btn small " + (emergency ? "warn" : "ghost") + " stock-btn" + (canSellThis ? "" : " btn-turn-locked"),
            text: tf("ui", "stock_sell_btn", { price: String(sellPrice) }),
            disabled: !canSellThis,
            onclick: canSellThis ? () => doSell(1) : null,
          }),
          (canSellThis && held >= 2) ? el("button", {
            type: "button",
            class: "btn small " + (emergency ? "danger" : "warn") + " stock-btn",
            text: tf("ui", "stock_sell_all_btn", { n: String(held) }),
            onclick: () => doSell(held),
          }) : null,
        ]),
      ]),
    ]);
    list.append(card);
  }
  wrap.append(list);
  return wrap;
}

export function openStockModal() {
  const st = App.state;
  if (!st || !(st.house_rules && st.house_rules.stock_market)) return;
  const acts = App.actions || {};
  const actorIdx = acts.actor !== null && acts.actor !== undefined ? acts.actor : st.current;
  const body = buildStockMarketView(actorIdx, true);
  body.append(el("div", { class: "modal-actions", style: "margin-top:12px" }, [
    el("button", { class: "btn primary", type: "button", text: t("ui", "close"), onclick: hideModal }),
  ]));
  showModal("📈 " + t("ui", "stock_modal_title"), body);
}

export function showGameOverModal() {
  const st = App.state;
  if (!st || st.phase !== "game_over") return;
  App.gameOverModalShown = true;
  const body = el("div");
  const winner = st.winner;
  if (winner !== null && winner !== undefined) {
    body.append(el("div", { class: "winner-banner", text: "🏆 " + tf("ui", "winner_is", { player: playerName(winner) }) }));
  }
  const lastEv = [...App.events].reverse().find((e) => e.type === "game_over");
  const reason = lastEv ? lastEv.params.reason : (winner !== null && winner !== undefined ? "last_alive" : "round_limit");
  const reasonText = reason === "round_limit" ? t("ui", "game_over_limit") : t("ui", "game_over_last_alive");
  body.append(el("p", { class: "muted center", text: reasonText }));

  const table = el("table", { class: "rank-table" });
  table.append(el("tr", null, [
    el("th", { text: t("ui", "rank_col") }),
    el("th", { text: t("ui", "player_col") }),
    el("th", { text: t("ui", "networth_col") }),
    el("th", { text: t("ui", "cash_col") }),
    el("th", { text: t("ui", "property_col") }),
    el("th", { text: t("ui", "building_col") }),
  ]));
  for (const row of st.ranking) {
    table.append(el("tr", { class: (row.alive && row.player === winner ? "winner " : "") + (row.alive ? "" : "dead") }, [
      el("td", { text: row.alive ? String(row.rank) : "—" }),
      el("td", { text: playerName(row.player) + (row.alive ? "" : " (" + t("ui", "game_over_eliminated") + ")") }),
      el("td", { text: "$" + row.net_worth }),
      el("td", { text: "$" + row.cash }),
      el("td", { text: "$" + row.property_value }),
      el("td", { text: "$" + row.building_value }),
    ]));
  }
  body.append(table);
  const analytics = buildGameOverAnalytics(st);
  if (analytics) body.append(analytics);
  const modalBtns = [
    el("button", { class: "btn", type: "button", text: t("ui", "close"), onclick: hideModal }),
  ];
  if (!App.isGuest) {
    modalBtns.push(el("button", {
      class: "btn primary", type: "button", text: t("ui", "play_again"),
      onclick: () => { hideModal(); App.state = null; App.events = []; App.actions = null; App.lastSeq = 0; resetSetupPlayers(); render(); },
    }));
  }
  body.append(el("div", { class: "modal-actions" }, modalBtns));
  showModal(t("ui", "game_over_title"), body);
}


export function syncOverlayViewport() {
  const vv = window.visualViewport;
  const keyboardOpen = Boolean(vv && window.innerHeight - vv.height > 120);
  for (const id of ["#modal", "#card-overlay", "#event-overlay"]) {
    const node = $(id);
    if (!node) continue;
    node.style.top = "";
    node.style.left = "";
    node.style.right = "";
    node.style.width = "";
    if (keyboardOpen) {
      node.style.height = Math.round(vv.height) + "px";
      node.style.bottom = "auto";
    } else {
      node.style.height = "";
      node.style.bottom = "";
    }
  }
}

export function showModal(title, bodyNode) {
  $("#modal-title").textContent = title;
  const body = $("#modal-body");
  body.innerHTML = "";
  if (typeof bodyNode === "string") body.textContent = bodyNode;
  else body.append(bodyNode);
  $("#modal").classList.remove("hidden");
  syncOverlayViewport();
}
export function hideModal() {
  $("#modal").classList.add("hidden");
  App.tradePeekActive = false;
  const bar = $("#trade-peek-bar");
  if (bar) bar.classList.add("hidden");
  if (App.tradeHighlight) {
    App.tradeHighlight = null;
    applyTradeHighlights();
  }
}

export function confirmDialog(title, text, onConfirm) {
  const body = el("div");
  body.append(el("p", { text }));
  body.append(el("div", { class: "modal-actions" }, [
    el("button", { class: "btn", type: "button", text: t("ui", "cancel"), onclick: hideModal }),
    el("button", { class: "btn danger", type: "button", text: t("ui", "confirm"), onclick: () => { hideModal(); onConfirm(); } }),
  ]));
  showModal(title, body);
}

// ---------------------------------------------------------------------------
// Property detail modal
// ---------------------------------------------------------------------------
export function openPropertyModal(index) {
  const st = App.state;
  if (!st) return;
  const sp = App.meta.spaces[index];
  const prop = st.props[String(index)] || { owner: null, houses: 0, mortgaged: false };
  const body = el("div");
  const head = el("div", { class: "prop-head" }, [
    el("div", { class: "prop-band", style: "background:" + (sp.group ? groupColor(sp.group) : "#e2e8f0") }),
    el("div", null, [
      (() => { const d = el("div", { style: "font-size:16px;font-weight:900" }); setBilingual(d, "spaces", String(index), null, true); return d; })(),
      el("div", { class: "muted small", text: sp.group ? groupName(sp.group) : t("ui", "modal_property") }),
    ]),
  ]);
  body.append(head);

  const meta = el("dl", { class: "prop-meta" });
  const addMeta = (label, value) => { meta.append(el("dt", { text: label }), el("dd", { text: value })); };
  if (sp.price) addMeta(t("ui", "price"), "$" + sp.price);
  if (sp.house_cost) addMeta(t("ui", "house_cost"), "$" + sp.house_cost);
  if (sp.price) addMeta(t("ui", "mortgage_value"), "$" + sp.mortgage_value);
  const ownerText = prop.owner !== null && prop.owner !== undefined
    ? playerName(prop.owner) + (prop.mortgaged ? " · " + t("ui", "mortgaged_tag") : "")
    : t("ui", "unowned");
  addMeta(t("ui", "owner"), ownerText);
  if (sp.kind === "street" && prop.owner !== null && prop.owner !== undefined) {
    addMeta(tf("ui", "houses_n", { n: prop.houses === 5 ? t("ui", "hotel_tag") : String(prop.houses) }), "");
  }
  body.append(meta);

  if (sp.kind === "street") {
    body.append(el("div", { class: "muted small", text: t("ui", "rent_title") }));
    const table = el("table", { class: "rent" });
    const labels = ["rent_base", "rent_1", "rent_2", "rent_3", "rent_4", "rent_hotel"];
    for (let h = 0; h < 6; h++) {
      table.append(el("tr", { class: (sp.rent[h] === undefined ? "" : (prop.houses === h ? "active" : "")) }, [
        el("td", { text: t("ui", labels[h]) }),
        el("td", { text: "$" + sp.rent[h] }),
      ]));
    }
    body.append(table);
  } else if (sp.kind === "railroad") {
    body.append(el("div", { class: "prop-rule-line", text: t("ui", "rent_railroad") }));
    body.append(el("div", { class: "prop-perk-box" }, [
      el("div", { class: "prop-perk-title", text: t("ui", "perk_railroad_title") }),
      el("div", { class: "prop-perk-desc", text: t("ui", "perk_railroad_desc") }),
    ]));
  } else if (sp.kind === "utility") {
    body.append(el("div", { class: "prop-rule-line", text: t("ui", "rent_utility") }));
    body.append(el("div", { class: "prop-perk-box" }, [
      el("div", { class: "prop-perk-title", text: t("ui", "perk_utility_title") }),
      el("div", { class: "prop-perk-desc", text: t("ui", "perk_utility_desc") }),
    ]));
  } else if (sp.tax) {
    body.append(el("p", { class: "small", text: "$" + sp.tax }));
  }

  const acts = App.actions;
  if (acts && sp.is_property) {
    const canActModal = isActionAllowedForMe();
    const perms = el("div", { class: "perm" });
    const addRow = (label, sub, buttons) => {
      if (!canActModal) {
        for (const b of buttons) {
          b.disabled = true;
          b.dataset.locked = "1";
          b.classList.add("btn-turn-locked");
          b.onclick = null;
        }
      }
      perms.append(el("div", { class: "perm-row" }, [
        el("div", { class: "pname" }, [label, sub ? el("small", { text: sub }) : null]),
        el("div", { class: "perm-btns" }, buttons),
      ]));
    };
    if (acts.can_build && acts.can_build.includes(index)) {
      const cost = (acts.build_costs && acts.build_costs[String(index)] !== undefined) ? acts.build_costs[String(index)] : sp.house_cost;
      const isHotel = prop.houses === 4;
      addRow(t("actions", "build"), "", [el("button", {
        class: "btn small primary", type: "button",
        text: isHotel ? tf("ui", "btn_build_hotel", { cost }) : tf("ui", "btn_build", { cost }),
        onclick: () => { postAction({ type: "build", space: index }); hideModal(); },
      })]);
    } else if (sp.kind === "street" && prop.owner !== null && prop.owner !== undefined && prop.owner === acts.actor) {
      let reason = "";
      if (st.mode === "simple") {
        reason = t("ui", "build_hint_simple");
      } else if (prop.houses >= 5) {
        reason = t("ui", "build_hint_max");
      } else {
        const groupSpaces = App.meta.spaces.filter((s) => s.group === sp.group);
        const missing = groupSpaces.filter((s) => {
          const ps = st.props[String(s.index)];
          return !ps || ps.owner !== prop.owner;
        });
        const anyMort = groupSpaces.some((s) => {
          const ps = st.props[String(s.index)];
          return ps && ps.mortgaged;
        });
        const actorPl = st.players[prop.owner];
        if (missing.length > 0) {
          reason = tf("ui", "build_hint_group", { missing: missing.map((s) => spaceName(s.index)).join("、") });
        } else if (anyMort) {
          reason = t("ui", "build_hint_mortgaged");
        } else if (st.phase === "awaiting_buy" || st.phase === "awaiting_auction" || st.phase === "awaiting_funds") {
          reason = t("ui", "build_hint_phase");
        } else if (actorPl && actorPl.cash < sp.house_cost) {
          reason = tf("ui", "build_hint_cash", { cost: sp.house_cost });
        } else {
          const others = groupSpaces.filter((s) => s.index !== index).map((s) => (st.props[String(s.index)] || { houses: 0 }).houses);
          if (others.length && prop.houses + 1 > Math.min(...others) + 1) {
            reason = t("ui", "build_hint_even");
          }
        }
      }
      if (reason) {
        body.append(el("div", { class: "prop-build-hint", text: "💡 " + reason }));
      }
    }
    if (acts.can_sell && acts.can_sell.includes(index)) {
      const isHotel = prop.houses === 5;
      const isHotelShortage = isHotel && st.mode === "full" && st.bank_houses < 4;
      const levels = isHotelShortage ? (5 - st.bank_houses) : 1;
      const gain = sp.house_cost ? levels * Math.floor(sp.house_cost / 2) : 0;
      addRow(
        isHotel ? t("ui", "btn_sell_hotel").split("（")[0].split("(")[0] : t("ui", "btn_sell_building").split("（")[0].split("(")[0],
        "",
        [el("button", {
          class: "btn small", type: "button",
          text: isHotelShortage
            ? tf("ui", "btn_sell_hotel_shortage", { bank: st.bank_houses, gain })
            : (isHotel ? tf("ui", "btn_sell_hotel", { amount: gain }) : tf("ui", "btn_sell_building", { amount: gain })),
          onclick: () => { postAction({ type: "sell_building", space: index }); hideModal(); },
        })]
      );
    }
    if (acts.can_mortgage && acts.can_mortgage.includes(index)) {
      const mVal = (acts.mortgage_values && acts.mortgage_values[String(index)] !== undefined) ? acts.mortgage_values[String(index)] : sp.mortgage_value;
      addRow(t("ui", "btn_mortgage").split("（")[0].split("(")[0], "", [el("button", {
        class: "btn small warn", type: "button", text: tf("ui", "btn_mortgage", { amount: mVal }),
        onclick: () => {
          hideModal();
          confirmDialog(
            t("ui", "confirm_mortgage_title"),
            tf("ui", "confirm_mortgage_body", { space: spaceName(index), amount: mVal }),
            () => postAction({ type: "mortgage", space: index })
          );
        },
      })]);
    }
    if (acts.can_unmortgage && acts.can_unmortgage.includes(index)) {
      const cost = (acts.redeem_costs && acts.redeem_costs[String(index)] !== undefined)
        ? acts.redeem_costs[String(index)]
        : (st.mode === "full" ? sp.mortgage_value + Math.floor((sp.mortgage_value * 10 + 50) / 100) : sp.mortgage_value);
      addRow(t("ui", "btn_unmortgage").split("（")[0].split("(")[0], "", [el("button", {
        class: "btn small blue", type: "button", text: tf("ui", "btn_unmortgage", { amount: cost }),
        onclick: () => { postAction({ type: "unmortgage", space: index }); hideModal(); },
      })]);
    }
    if (acts.can_auction && acts.can_auction.includes(index)) {
      const defaultMin = Math.max(1, sp.mortgage_value || Math.floor(sp.price / 2));
      const maxStart = Math.max(sp.price, Math.floor(sp.price * 1.5));
      const minInput = el("input", {
        type: "number",
        class: "auction-min-input",
        min: "1",
        max: String(maxStart),
        value: String(defaultMin),
        title: t("ui", "auction_min_label"),
      });
      const startBtn = el("button", {
        class: "btn small blue",
        type: "button",
        text: "🔨 " + t("ui", "btn_public_auction"),
        onclick: () => {
          const val = Math.max(1, Math.min(maxStart, parseInt(minInput.value, 10) || defaultMin));
          hideModal();
          confirmDialog(
            t("ui", "confirm_public_auction_title"),
            tf("ui", "confirm_public_auction_body", { space: spaceName(index), amount: val }),
            () => postAction({ type: "start_property_auction", space: index, min_bid: val })
          );
        },
      });
      addRow(t("ui", "btn_public_auction"), tf("ui", "auction_min_hint", { min: defaultMin, max: maxStart }), [minInput, startBtn]);
    }
    if (perms.childNodes.length) body.append(perms);
  }
  body.append(el("div", { class: "modal-actions" }, [
    el("button", { class: "btn", type: "button", text: t("ui", "close"), onclick: hideModal }),
  ]));
  showModal(t("ui", "modal_property"), body);
}


export async function exportSave() {
  if (!App.state) { toast(t("ui", "error_no_game"), true); return; }
  try {
    const hdrs = {};
    if (App.roomCode) hdrs["X-Room-Code"] = App.roomCode;
    if (App.hostToken) hdrs["X-Host-Token"] = App.hostToken;
    const res = await fetch("/api/save", { headers: hdrs });
    if (!res.ok) {
      let payload = null; try { payload = await res.json(); } catch (e) { /* ignore */ }
      throw new Error(errorText(payload && payload.code, payload && payload.message));
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const fname = App.roomCode ? `monopoly-room-${App.roomCode}.json` : "monopoly-save.json";
    const a = el("a", { href: url, download: fname });
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (err) {
    toast(err.message || String(err), true);
  }
}

export function openCloudInviteModal() {
  if (!App.roomCode) return;
  const joinUrl = `${window.location.origin}/?room=${encodeURIComponent(App.roomCode)}`;
  const wrap = el("div", { class: "cloud-invite-modal" });

  const digits = String(App.roomCode).split("");
  wrap.append(
    el("div", { class: "invite-role-row" }, [
      el("span", {
        class: "invite-role-badge " + (App.isHost ? "host" : "guest"),
        text: t("ui", App.isHost ? "room_host_badge" : "room_guest_badge"),
      }),
      el("span", { class: "muted small", text: t("ui", "room_code_heading") }),
    ]),
    el("div", { class: "invite-code-display" }, digits.map((d) => el("span", { class: "invite-digit", text: d }))),
    el("div", { class: "invite-qr-wrap" }, [
      el("div", { class: "lan-qr-svg", html: MiniQR.svg(joinUrl) }),
    ]),
    el("div", { class: "invite-url-box", text: joinUrl }),
    el("div", { class: "invite-cta-row" }, [
      el("button", {
        class: "btn primary big",
        type: "button",
        text: t("ui", "room_copy_link"),
        onclick: async () => {
          try {
            await navigator.clipboard.writeText(joinUrl);
            toast(t("ui", "room_copied"), false);
          } catch (_) {
            const ta = el("textarea", { style: "position:fixed;opacity:0" });
            ta.value = joinUrl;
            document.body.append(ta);
            ta.select();
            try { document.execCommand("copy"); toast(t("ui", "room_copied"), false); } catch (__) {}
            ta.remove();
          }
        },
      }),
      (typeof navigator !== "undefined" && navigator.share) ? el("button", {
        class: "btn blue big",
        type: "button",
        text: t("ui", "room_share_btn"),
        onclick: async () => {
          try {
            await navigator.share({
              title: t("ui", "title"),
              text: `${t("ui", "title")} · ${tf("ui", "room_pill_label", { code: App.roomCode })}`,
              url: joinUrl,
            });
          } catch (_) {}
        },
      }) : null,
    ]),
    el("div", { class: "invite-extra-actions" }, [
      App.state ? el("button", {
        class: "btn ghost small",
        type: "button",
        text: t("ui", "btn_seat_pick"),
        onclick: () => { hideModal(); openGuestSeatModal(); },
      }) : null,
      App.state ? el("button", {
        class: "btn ghost small",
        type: "button",
        text: t("ui", "room_export_json"),
        onclick: () => exportSave(),
      }) : null,
      App.isHost ? el("button", {
        class: "btn ghost small",
        type: "button",
        text: t("ui", "room_import_json"),
        onclick: () => {
          const fi = $("#cloud-file-import");
          if (fi) fi.click();
        },
      }) : null,
      el("button", {
        class: "btn danger small",
        type: "button",
        text: t("ui", "room_leave_btn"),
        onclick: () => {
          hideModal();
          confirmDialog(t("ui", "room_leave_btn"), t("ui", "room_leave_confirm"), () => leaveCloudRoom());
        },
      }),
    ]),
    el("p", { class: "muted small center", style: "margin:6px 0 0", text: t("ui", "room_cloud_hint") }),
  );
  showModal(t("ui", "room_invite_title"), wrap);
}

export function openMobileMoreModal() {
  const wrap = el("div", { class: "mobile-more-sheet" });

  // Language switcher row
  const langRow = el("div", { class: "more-lang-row" });
  for (const l of (App.i18n && App.i18n.languages) || ["zh", "en", "ru"]) {
    const label = l === "zh" ? "中文" : l === "en" ? "English" : "Русский";
    langRow.append(el("button", {
      type: "button",
      class: "btn small " + (App.lang === l ? "primary" : "ghost"),
      text: label,
      onclick: () => { setLang(l); hideModal(); },
    }));
  }
  wrap.append(langRow);

  const actions = el("div", { class: "more-actions-grid" });
  actions.append(
    el("button", {
      type: "button",
      class: "btn ghost",
      text: (App.soundEnabled ? "🔊 " : "🔇 ") + t("ui", App.soundEnabled ? "sound_on" : "sound_off"),
      onclick: () => { toggleSound(); hideModal(); },
    }),
    el("button", {
      type: "button",
      class: "btn ghost",
      text: App.darkMode ? ("☀️ " + t("ui", "light_mode")) : ("🌙 " + t("ui", "dark_mode")),
      onclick: () => { toggleDarkMode(); hideModal(); },
    }),
  );

  if (App.cloudMode && App.roomCode) {
    actions.append(el("button", {
      type: "button",
      class: "btn blue",
      text: "📲 " + tf("ui", "room_pill_label", { code: App.roomCode }),
      onclick: () => { hideModal(); openCloudInviteModal(); },
    }));
    if (App.state) {
      actions.append(el("button", {
        type: "button",
        class: "btn ghost",
        text: t("ui", "btn_seat_pick"),
        onclick: () => { hideModal(); openGuestSeatModal(); },
      }));
      actions.append(el("button", {
        type: "button",
        class: "btn ghost",
        text: t("ui", "room_export_json"),
        onclick: () => { hideModal(); exportSave(); },
      }));
    }
    if (App.isHost) {
      actions.append(el("button", {
        type: "button",
        class: "btn ghost",
        text: t("ui", "room_import_json"),
        onclick: () => { hideModal(); const fi = $("#cloud-file-import"); if (fi) fi.click(); },
      }));
      actions.append(el("button", {
        type: "button",
        class: "btn warn",
        text: t("ui", "new_game"),
        onclick: () => { hideModal(); newGameFlow(); },
      }));
    }
    actions.append(el("button", {
      type: "button",
      class: "btn danger",
      text: t("ui", "room_leave_btn"),
      onclick: () => {
        hideModal();
        confirmDialog(t("ui", "room_leave_btn"), t("ui", "room_leave_confirm"), () => leaveCloudRoom());
      },
    }));
  } else if (!App.cloudMode) {
    actions.append(el("button", {
      type: "button",
      class: "btn blue",
      text: App.isGuest ? t("ui", "btn_seat_pick") : t("ui", "btn_lan"),
      onclick: () => { hideModal(); if (App.isGuest) openGuestSeatModal(); else openLanModal(); },
    }));
    if (!App.isGuest) {
      actions.append(el("button", {
        type: "button",
        class: "btn ghost",
        text: t("ui", "btn_saves"),
        onclick: () => { hideModal(); openSaveSlotsModal(); },
      }));
      actions.append(el("button", {
        type: "button",
        class: "btn warn",
        text: t("ui", "new_game"),
        onclick: () => { hideModal(); newGameFlow(); },
      }));
    }
  }

  wrap.append(actions);
  showModal(t("ui", "mobile_more_title"), wrap);
}


export function formatSlotTime(ms) {
  if (!ms) return "";
  try {
    const d = new Date(ms);
    const pad = (n) => String(n).padStart(2, "0");
    return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  } catch (_) {
    return "";
  }
}

export async function openSaveSlotsModal() {
  if (App.isGuest) {
    toast(t("ui", "error_host_only"), true);
    return;
  }
  let slots = [];
  try {
    const res = await api("/api/slots");
    if (res && Array.isArray(res.slots)) slots = res.slots;
  } catch (err) {
    toast(err.message || String(err), true);
    return;
  }

  let saveLabel = "";
  const wrap = el("div", { class: "saves-modal" });

  function renderSlots() {
    wrap.innerHTML = "";
    const hasGame = Boolean(App.state);

    if (hasGame) {
      wrap.append(el("div", { class: "saves-name-row" }, [
        el("input", {
          type: "text",
          class: "saves-name-input",
          maxlength: 32,
          value: saveLabel,
          placeholder: t("ui", "saves_name_placeholder"),
          oninput: (e) => { saveLabel = e.target.value; },
        }),
      ]));
    }

    const list = el("div", { class: "saves-slot-list" });
    for (const s of slots) {
      const card = el("div", { class: "save-slot-card" + (s.empty ? " empty" : "") });
      if (s.empty) {
        const head = el("div", { class: "save-slot-head" }, [
          el("div", { class: "save-slot-title", text: tf("ui", "slot_title", { n: s.slot }) }),
          el("span", { class: "save-slot-time", text: t("ui", "slot_empty") }),
        ]);
        card.append(head);
        if (hasGame) {
          card.append(el("div", { class: "save-slot-actions" }, [
            el("button", {
              type: "button",
              class: "btn primary small",
              text: t("ui", "slot_save_btn"),
              onclick: async () => {
                try {
                  const res = await api("/api/slots/save", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ slot: s.slot, name: saveLabel.trim() }),
                  });
                  if (res && Array.isArray(res.slots)) {
                    slots = res.slots;
                    saveLabel = "";
                    toast(tf("ui", "slot_saved_ok", { n: s.slot }), false);
                    renderSlots();
                  }
                } catch (err) {
                  toast(err.message || String(err), true);
                }
              },
            }),
          ]));
        }
      } else {
        const sum = s.summary || {};
        const roundText = sum.round ? tf("ui", "round_n", { round: String(sum.round) }) : "";
        const modeText = sum.mode ? t("ui", "mode_" + sum.mode) : "";
        const head = el("div", { class: "save-slot-head" }, [
          el("div", { class: "save-slot-title" }, [
            el("span", { text: `${tf("ui", "slot_title", { n: s.slot })} · ${s.name}` }),
            roundText ? el("span", { class: "save-slot-badge", text: roundText + (modeText ? " · " + modeText : "") }) : null,
          ]),
          el("span", { class: "save-slot-time", text: formatSlotTime(s.saved_at) }),
        ]);
        card.append(head);

        if (Array.isArray(sum.players) && sum.players.length) {
          const pRow = el("div", { class: "save-slot-players" });
          for (const pl of sum.players) {
            pRow.append(el("span", { class: "save-slot-player-chip" }, [
              el("span", { class: "turn-dot", style: "background:" + (pl.color || "#14B8A6") }),
              el("span", { text: `${pl.name} $${pl.cash}` }),
            ]));
          }
          card.append(pRow);
        }

        const doLoad = async () => {
          try {
            const res = await api("/api/slots/load", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ slot: s.slot }),
            });
            if (res && res.ok !== false) {
              App.lastSeq = 0;
              App.prevCash = {};
              App.cashDeltas = {};
              hideModal();
              applyPayload(res, false);
              toast(tf("ui", "slot_loaded_ok", { n: s.slot }), false);
            }
          } catch (err) {
            toast(err.message || String(err), true);
          }
        };

        const doOverwrite = async () => {
          try {
            const res = await api("/api/slots/save", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ slot: s.slot, name: saveLabel.trim() || s.name }),
            });
            if (res && Array.isArray(res.slots)) {
              slots = res.slots;
              saveLabel = "";
              toast(tf("ui", "slot_saved_ok", { n: s.slot }), false);
              renderSlots();
            }
          } catch (err) {
            toast(err.message || String(err), true);
          }
        };

        const doDelete = async () => {
          try {
            const res = await api("/api/slots/delete", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ slot: s.slot }),
            });
            if (res && Array.isArray(res.slots)) {
              slots = res.slots;
              toast(tf("ui", "slot_deleted_ok", { n: s.slot }), false);
              renderSlots();
            }
          } catch (err) {
            toast(err.message || String(err), true);
          }
        };

        const btns = [
          el("button", {
            type: "button",
            class: "btn blue small",
            text: t("ui", "slot_load_btn"),
            onclick: () => {
              if (hasGame && App.state.phase !== "game_over") {
                confirmDialog(t("ui", "slot_load_btn"), t("ui", "slot_confirm_load"), doLoad);
              } else {
                doLoad();
              }
            },
          }),
        ];
        if (hasGame) {
          btns.push(el("button", {
            type: "button",
            class: "btn primary small",
            text: t("ui", "slot_overwrite_btn"),
            onclick: () => confirmDialog(t("ui", "slot_overwrite_btn"), tf("ui", "slot_confirm_overwrite", { n: s.slot }), doOverwrite),
          }));
        }
        btns.push(el("button", {
          type: "button",
          class: "btn ghost small",
          text: t("ui", "slot_delete_btn"),
          onclick: () => confirmDialog(t("ui", "slot_delete_btn"), tf("ui", "slot_confirm_delete", { n: s.slot }), doDelete),
        }));
        card.append(el("div", { class: "save-slot-actions" }, btns));
      }
      list.append(card);
    }
    wrap.append(list);

    // Secondary JSON file import/export row
    const fileInput = el("input", {
      type: "file",
      accept: "application/json,.json",
      hidden: true,
      onchange: async (e) => {
        const file = e.target.files && e.target.files[0];
        if (file) {
          hideModal();
          await importSaveFile(file);
        }
        e.target.value = "";
      },
    });
    const fileBar = el("div", { class: "saves-file-bar" }, [
      el("span", { class: "muted small", text: t("ui", "saves_file_section") }),
      el("div", { class: "saves-file-btns" }, [
        hasGame ? el("button", { type: "button", class: "btn ghost small", text: "📤 " + t("ui", "export_save"), onclick: exportSave }) : null,
        el("label", { class: "btn ghost small", style: "cursor:pointer;" }, [
          el("span", { text: "📥 " + t("ui", "import_save") }),
          fileInput,
        ]),
      ]),
    ]);
    wrap.append(fileBar);
  }

  renderSlots();
  showModal(t("ui", "saves_modal_title"), wrap);
}

export async function importSaveFile(file) {
  try {
    const text = await file.text();
    let payload;
    try { payload = JSON.parse(text); } catch (e) { throw new Error(t("ui", "import_invalid")); }
    const res = await api("/api/import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (res.ok === false) throw new Error(errorText(res.code, res.message));
    App.lastSeq = 0;
    applyPayload(res, false);
    toast(t("ui", "import_success"));
  } catch (err) {
    toast(err.message === t("ui", "import_invalid") ? err.message : errorText(null, err.message), true);
  }
}


export async function openLanModal() {
  let info = null;
  try {
    info = await api("/api/lan-info");
  } catch (_) {
    info = { ok: true, lan_enabled: false, lan_url: window.location.href, seats: App.seats || [] };
  }
  if (!info || info.ok === false) return;
  updateHostGuestFlags(info);
  if (Array.isArray(info.seats)) App.seats = info.seats;
  startLanPolling();

  const wrap = el("div", { class: "lan-modal" });

  function renderLanBody() {
    wrap.innerHTML = "";
    const lanUrl = info.lan_url || window.location.href;
    const qrBox = el("div", { class: "lan-qr-card" }, [
      el("div", { class: "lan-qr-svg", html: MiniQR.svg(lanUrl) }),
      el("div", { class: "lan-qr-info" }, [
        el("div", {
          class: "small lan-qr-hint",
          text: info.public_enabled
            ? "🌍 " + t("ui", "lan_hint_on")
            : info.tunnel_status === "starting"
              ? "⏳ 正在生成 Cloudflare 公网链接，请 3 秒后重新点开此窗口…"
              : t("ui", info.lan_enabled ? "lan_hint_on" : "lan_hint_off"),
        }),
        el("div", { class: "lan-url-row" }, [
          el("input", { class: "lan-url-input", type: "text", readonly: true, value: lanUrl }),
          el("button", {
            class: "btn primary small",
            type: "button",
            text: t("ui", "lan_copy"),
            onclick: async () => {
              try {
                await navigator.clipboard.writeText(lanUrl);
                toast(t("ui", "lan_copied"), false);
              } catch (_) {
                toast(lanUrl, false);
              }
            },
          }),
        ]),
      ]),
    ]);
    wrap.append(qrBox);

    if (App.state && App.state.players && App.state.players.length) {
      wrap.append(el("div", { style: "font-weight:800;font-size:13px", text: t("ui", "lan_seats_title") }));
      const seatList = el("div", { class: "lan-seat-list" });
      for (const pl of App.state.players) {
        const sInfo = (App.seats || []).find((x) => x.player === pl.index) || { claimed: false };
        const isMine = sInfo.is_mine !== undefined ? Boolean(sInfo.is_mine) : (sInfo.claimed && App.claimedSeat === pl.index && Boolean(App.seatToken));
        const onlineSuffix = sInfo.claimed
          ? (" · " + (sInfo.online ? t("ui", "seat_online") : t("ui", "seat_offline")))
          : "";
        const statusText = (isMine
          ? t("ui", "lan_claimed_you")
          : sInfo.claimed
            ? t("ui", "lan_claimed_other")
            : t("ui", "lan_unclaimed")) + onlineSuffix;
        const statusEl = el("div", { class: "lan-seat-status" }, [
          sInfo.claimed ? el("span", { class: "seat-online-dot " + (sInfo.online ? "on" : "off") }) : null,
          statusText,
        ]);
        const row = el("div", { class: "lan-seat-row" }, [
          el("div", { class: "lan-seat-left" }, [
            el("span", { class: "turn-dot", style: "background:" + pl.color }),
            el("div", {}, [
              el("div", { style: "font-weight:800;font-size:13px", text: pl.name }),
              statusEl,
            ]),
          ]),
        ]);
        if (isMine) {
          row.append(el("button", {
            class: "btn ghost small",
            type: "button",
            text: t("ui", "lan_release"),
            onclick: async () => {
              const res = await api("/api/seat/release", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ player: pl.index }),
              });
              if (res && res.ok !== false) {
                App.claimedSeat = null;
                try { localStorage.removeItem("monopoly_claimed_seat"); } catch (_) {}
                App.seats = res.seats || [];
                reconnectSSE();
                updateLanButtonState();
                render();
                renderLanBody();
              }
            },
          }));
        } else if (sInfo.claimed && App.isHost) {
          row.append(el("button", {
            class: "btn ghost small",
            type: "button",
            text: t("ui", "lan_force_release"),
            onclick: async () => {
              const res = await api("/api/seat/release", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ player: pl.index, force: true }),
              });
              if (res && res.ok !== false) {
                App.seats = res.seats || [];
                updateLanButtonState();
                render();
                renderLanBody();
              }
            },
          }));
        } else {
          row.append(el("button", {
            class: sInfo.claimed ? "btn ghost small" : "btn primary small",
            type: "button",
            disabled: sInfo.claimed,
            text: t("ui", "lan_claim"),
            onclick: async () => {
              try {
                const res = await api("/api/seat/claim", {
                  method: "POST",
                  headers: { "Content-Type": "application/json" },
                  body: JSON.stringify({ player: pl.index, label: navigator.platform || "Device" }),
                });
                if (res && res.ok !== false) {
                  App.seatToken = res.token || App.seatToken;
                  App.claimedSeat = pl.index;
                  try {
                    localStorage.setItem("monopoly_seat_token", App.seatToken);
                    localStorage.setItem("monopoly_claimed_seat", String(pl.index));
                  } catch (_) {}
                  App.seats = res.seats || [];
                  reconnectSSE();
                  updateLanButtonState();
                  render();
                  renderLanBody();
                } else if (res && res.code) {
                  toast(errorText(res.code, res.message), true);
                }
              } catch (err) {
                toast(err.message || String(err), true);
              }
            },
          }));
        }
        seatList.append(row);
      }
      wrap.append(seatList);
    }
  }

  renderLanBody();
  showModal(t("ui", "lan_title"), wrap);
  if (info.tunnel_status === "starting") {
    const pollTunnel = async () => {
      if ($("#modal").classList.contains("hidden")) return;
      try {
        const nextInfo = await api("/api/lan-info");
        if (nextInfo && nextInfo.ok !== false) {
          info = nextInfo;
          updateHostGuestFlags(info);
          if (Array.isArray(info.seats)) App.seats = info.seats;
          renderLanBody();
          if (info.tunnel_status === "starting") {
            setTimeout(pollTunnel, 1800);
          }
        }
      } catch (_) {}
    };
    setTimeout(pollTunnel, 1800);
  }
}


export async function openGuestSeatModal() {
  if (!App.state || !App.state.players || !App.state.players.length) return;
  try {
    const info = await api("/api/lan-info");
    if (info && info.ok !== false) {
      updateHostGuestFlags(info);
      if (Array.isArray(info.seats)) App.seats = info.seats;
    }
  } catch (_) {}
  startLanPolling();

  let chosenIcon = "";
  let customName = "";
  const wrap = el("div", { class: "guest-seat-modal" });

  function renderGuestBody() {
    wrap.innerHTML = "";
    wrap.append(el("p", { class: "muted small", style: "margin:0;", text: t("ui", "guest_welcome_sub") }));

    const customizeBox = el("div", { class: "guest-customize-box" });
    const nameInput = el("input", {
      type: "text",
      class: "guest-name-input",
      maxlength: 24,
      value: customName,
      placeholder: t("ui", "guest_name_placeholder"),
      oninput: (e) => { customName = e.target.value; },
    });
    const tokenLabel = el("div", { class: "small muted", style: "font-weight:700;", text: t("ui", "guest_pick_token") });
    const tokenPicker = el("div", { class: "guest-token-picker" });
    for (const tk of TOKEN_IDS) {
      tokenPicker.append(el("button", {
        type: "button",
        class: "token-choice" + (chosenIcon === tk ? " selected" : ""),
        html: tokenSvg(tk),
        onclick: () => {
          chosenIcon = chosenIcon === tk ? "" : tk;
          renderGuestBody();
        },
      }));
    }
    customizeBox.append(nameInput, tokenLabel, tokenPicker);
    wrap.append(customizeBox);

    const openSeats = App.state.players.filter((pl) => {
      if (pl.is_ai) return false;
      const sInfo = (App.seats || []).find((x) => x.player === pl.index);
      return !(sInfo && sInfo.claimed);
    });
    const grid = el("div", { class: "guest-seat-grid" });
    for (const pl of App.state.players) {
      const sInfo = (App.seats || []).find((x) => x.player === pl.index) || { claimed: false };
      const isAiSeat = Boolean(pl.is_ai || sInfo.is_ai);
      const isMine = !isAiSeat && (sInfo.is_mine !== undefined ? Boolean(sInfo.is_mine) : (sInfo.claimed && App.claimedSeat === pl.index && Boolean(App.seatToken)));
      const isLastOpen = !isAiSeat && !sInfo.claimed && openSeats.length === 1;
      const statusText = isAiSeat
        ? t("ui", "ai_seat_label")
        : isMine
          ? t("ui", "lan_claimed_you")
          : sInfo.claimed
            ? (t("ui", "lan_claimed_other") + " · " + (sInfo.online ? t("ui", "seat_online") : t("ui", "seat_offline")))
            : t("ui", "lan_unclaimed");
      const card = el("button", {
        type: "button",
        class: "guest-seat-card" + (isMine ? " is-mine" : "") + (isLastOpen ? " last-open" : "") + (isAiSeat ? " is-ai-seat" : ""),
        disabled: isAiSeat || (sInfo.claimed && !isMine),
        onclick: async () => {
          if (isMine) {
            hideModal();
            return;
          }
          try {
            const payload = {
              player: pl.index,
              label: navigator.platform || "Mobile",
            };
            if (customName.trim()) payload.name = customName.trim();
            if (chosenIcon) payload.icon = chosenIcon;
            const res = await api("/api/seat/claim", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify(payload),
            });
            if (res && res.ok !== false) {
              App.seatToken = res.token || App.seatToken;
              App.claimedSeat = pl.index;
              try {
                localStorage.setItem("monopoly_seat_token", App.seatToken);
                localStorage.setItem("monopoly_claimed_seat", String(pl.index));
              } catch (_) {}
              if (Array.isArray(res.seats)) App.seats = res.seats;
              if (res.state) App.state = res.state;
              reconnectSSE();
              updateLanButtonState();
              hideModal();
              render();
            } else if (res && res.code) {
              toast(errorText(res.code, res.message), true);
            }
          } catch (err) {
            toast(err.message || String(err), true);
          }
        },
      }, [
        isLastOpen ? el("span", { class: "guest-seat-badge", text: t("ui", "guest_last_seat") }) : null,
        el("span", {
          class: "guest-seat-avatar",
          style: "background:" + pl.color,
          html: tokenSvg(playerTokenId(pl.index)),
        }),
        el("div", { class: "guest-seat-info" }, [
          el("div", { class: "guest-seat-name", text: pl.name }),
          el("div", { class: "guest-seat-sub", text: statusText }),
        ]),
      ]);
      grid.append(card);
    }
    wrap.append(grid);

    const footer = el("div", { class: "guest-seat-footer" });
    if (myClaimedSeat() !== null) {
      footer.append(el("button", {
        type: "button",
        class: "btn ghost small",
        text: t("ui", "lan_release"),
        onclick: async () => {
          const res = await api("/api/seat/release", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ player: myClaimedSeat() }),
          });
          if (res && res.ok !== false) {
            App.claimedSeat = null;
            try { localStorage.removeItem("monopoly_claimed_seat"); } catch (_) {}
            App.seats = res.seats || [];
            reconnectSSE();
            render();
            renderGuestBody();
          }
        },
      }));
    } else {
      footer.append(el("span"));
    }
    footer.append(el("button", {
      type: "button",
      class: "btn ghost small",
      text: t("ui", "guest_watch_only"),
      onclick: () => {
        hideModal();
        renderSpectatorBar();
      },
    }));
    wrap.append(footer);
  }

  renderGuestBody();
  showModal(t("ui", "guest_welcome_title"), wrap);
}


export function buildGameOverAnalytics(st) {
  const wrap = el("div", { class: "gameover-analytics" });

  // 1. SVG Net Worth History Chart
  const hist = Array.isArray(st.net_worth_history) && st.net_worth_history.length >= 2
    ? st.net_worth_history
    : [
        { round: 0, values: st.players.map(() => st.starting_cash || 1500) },
        { round: st.round_number || 1, values: st.players.map((p) => {
            const row = (st.ranking || []).find((r) => r.player === p.index);
            return row ? row.net_worth : p.cash;
          }) },
      ];
  const chartCard = el("div", { class: "chart-card" }, [
    el("h4", { text: t("ui", "chart_title") }),
  ]);
  const W = 420, H = 175, padL = 42, padR = 14, padT = 12, padB = 24;
  let maxVal = 100;
  for (const pt of hist) {
    for (const v of pt.values || []) if (v > maxVal) maxVal = v;
  }
  maxVal = Math.ceil(maxVal / 200) * 200;
  const xOf = (i) => padL + (hist.length <= 1 ? 0 : (i / (hist.length - 1)) * (W - padL - padR));
  const yOf = (v) => padT + (1 - Math.max(0, v) / maxVal) * (H - padT - padB);
  let svgParts = [`<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block;">`];
  for (let g = 0; g <= 4; g++) {
    const gv = Math.round((maxVal * g) / 4);
    const gy = yOf(gv);
    svgParts.push(`<line x1="${padL}" y1="${gy.toFixed(1)}" x2="${W - padR}" y2="${gy.toFixed(1)}" stroke="#CBD5E1" stroke-dasharray="3,3" stroke-width="1"/>`);
    svgParts.push(`<text x="${padL - 5}" y="${(gy + 3).toFixed(1)}" text-anchor="end" font-size="9" fill="#64748B">$${gv}</text>`);
  }
  hist.forEach((pt, i) => {
    if (hist.length <= 8 || i === 0 || i === hist.length - 1 || i % Math.ceil(hist.length / 6) === 0) {
      svgParts.push(`<text x="${xOf(i).toFixed(1)}" y="${H - 6}" text-anchor="middle" font-size="9" fill="#64748B">R${pt.round}</text>`);
    }
  });
  st.players.forEach((pl, pIdx) => {
    const pts = hist.map((pt, i) => `${xOf(i).toFixed(1)},${yOf((pt.values && pt.values[pIdx]) || 0).toFixed(1)}`).join(" ");
    svgParts.push(`<polyline fill="none" stroke="${pl.color}" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round" points="${pts}"/>`);
    const lastPt = hist[hist.length - 1];
    const ly = yOf((lastPt.values && lastPt.values[pIdx]) || 0);
    svgParts.push(`<circle cx="${xOf(hist.length - 1).toFixed(1)}" cy="${ly.toFixed(1)}" r="3.5" fill="${pl.color}" stroke="#fff" stroke-width="1.2"/>`);
  });
  svgParts.push("</svg>");
  chartCard.append(el("div", { html: svgParts.join("") }));
  const legend = el("div", { class: "chart-legend" });
  for (const pl of st.players) {
    legend.append(el("span", { class: "chart-legend-item" }, [
      el("span", { class: "chart-legend-dot", style: "background:" + pl.color }),
      el("span", { text: pl.name }),
    ]));
  }
  chartCard.append(legend);
  wrap.append(chartCard);

  // 2. Fun Awards Badges
  const propCount = st.players.map(() => 0);
  for (const ps of Object.values(st.props || {})) {
    if (ps && ps.owner !== null && ps.owner !== undefined && propCount[ps.owner] !== undefined) {
      propCount[ps.owner] += 1 + (ps.houses || 0);
    }
  }
  const rentEarned = st.players.map(() => 0);
  const jailCount = st.players.map(() => 0);
  const spentTotal = st.players.map(() => 0);
  const doublesCount = st.players.map(() => 0);
  for (const ev of App.events || []) {
    const p = ev.params || {};
    if (ev.type === "rent_paid") {
      if (typeof p.to === "number") rentEarned[p.to] += Number(p.amount || 0);
      if (typeof p.from === "number") spentTotal[p.from] += Number(p.amount || 0);
    } else if (ev.type === "tax_paid") {
      if (typeof p.player === "number") spentTotal[p.player] += Number(p.amount || 0);
    } else if (ev.type === "jailed") {
      if (typeof p.player === "number") jailCount[p.player] += 1;
    } else if (ev.type === "roll" && p.doubles) {
      if (typeof p.player === "number") doublesCount[p.player] += 1;
    }
  }
  const bestOf = (arr) => {
    let bestI = 0;
    for (let i = 1; i < arr.length; i++) if (arr[i] > arr[bestI]) bestI = i;
    return { idx: bestI, val: arr[bestI] };
  };
  const awardDefs = [
    { icon: "🏰", key: "award_tycoon", data: bestOf(propCount), fmt: (v) => v + " pts" },
    { icon: "💰", key: "award_rent_king", data: bestOf(rentEarned), fmt: (v) => "$" + v },
    { icon: "🚔", key: "award_jail", data: bestOf(jailCount), fmt: (v) => v + "×" },
    { icon: "🎁", key: "award_philanthropist", data: bestOf(spentTotal), fmt: (v) => "$" + v },
    { icon: "🎲", key: "award_lucky", data: bestOf(doublesCount), fmt: (v) => v + "×" },
  ].filter((a) => a.data.val > 0);

  if (awardDefs.length) {
    const awardsCard = el("div", { class: "awards-card" }, [
      el("h4", { text: t("ui", "awards_title") }),
    ]);
    const grid = el("div", { class: "awards-grid" });
    for (const a of awardDefs) {
      grid.append(el("div", { class: "award-badge" }, [
        el("div", { class: "award-badge-top", text: a.icon + " " + t("ui", a.key) }),
        el("div", { class: "award-badge-winner", text: playerName(a.data.idx) }),
        el("div", { class: "award-badge-val", text: a.fmt(a.data.val) }),
      ]));
    }
    awardsCard.append(grid);
    wrap.append(awardsCard);
  }
  return wrap;
}

