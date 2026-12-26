// 40-space board DOM construction, ownership/building rendering, tokens, and zoom/pan.
import { App, $, $$, el, CELL_EDGE, BOARD_SIDES, groupColor, playerTokenId } from "./state.js";
import { t, tf, setBilingual, spaceName, playerName } from "./i18n.js";
import { tokenSvg, buildingSvg, spaceSvgIcon } from "./svg.js";
import { syncMobileDockHeight } from "./panels.js";
import { openPropertyModal } from "./modals.js";

let _cellCache = [];
let _boardStaticKey = "";
let _cellDynSig = [];

export function buildBoard() {
  const board = $("#board");
  board.innerHTML = "";
  _cellCache = [];
  _boardStaticKey = "";
  _cellDynSig = new Array(40).fill("");
  for (let i = 0; i < 40; i++) {
    const sp = App.meta && App.meta.spaces ? App.meta.spaces[i] : { kind: "street" };
    const cls = "cell " + CELL_EDGE[i] + " kind-" + sp.kind + (sp.kind === "street" ? " has-band" : "");
    const cell = el("div", { class: cls, "data-i": i });
    const band = el("div", { class: "band" });
    const nameEl = el("div", { class: "name" });
    const iconEl = el("div", { class: "icon" });
    const priceEl = el("div", { class: "price" });
    const dot = el("div", { class: "owner-dot" });
    const tag = el("span", { class: "owner-tag" });
    const buildings = el("div", { class: "buildings" });
    const tokens = el("div", { class: "tokens" });
    cell.append(band, el("div", { class: "body" }, [nameEl, iconEl, priceEl]), dot, tag, buildings, tokens);
    cell.addEventListener("click", () => openPropertyModal(i));
    board.append(cell);
    _cellCache[i] = { cell, band, nameEl, iconEl, priceEl, dot, tag, buildings, tokens };
  }
}

export function updateBoard() {
  const st = App.state;
  if (!st || !App.meta) return;
  const staticKey = App.lang + "|" + (st.theme || "us");
  const needStatic = staticKey !== _boardStaticKey;
  if (needStatic) _boardStaticKey = staticKey;

  // Precompute monopoly ownership per group once (O(28) instead of O(40*40))
  const groupOwner = {};
  for (const sp of App.meta.spaces) {
    if (sp.kind !== "street" || !sp.group) continue;
    const p = st.props[String(sp.index)];
    const ow = (p && p.owner !== null && p.owner !== undefined) ? p.owner : -1;
    if (!(sp.group in groupOwner)) groupOwner[sp.group] = ow;
    else if (groupOwner[sp.group] !== ow) groupOwner[sp.group] = -1;
  }

  for (let i = 0; i < 40; i++) {
    const sp = App.meta.spaces[i];
    const ref = _cellCache[i];
    if (!ref) continue;
    const { cell, nameEl, priceEl, iconEl, band, dot, tag, buildings } = ref;

    if (needStatic) {
      setBilingual(nameEl, "spaces", String(i));
      cell.title = spaceName(i);

      if (sp.kind === "street") {
        band.style.background = groupColor(sp.group);
        iconEl.style.display = "none";
        iconEl.innerHTML = "";
        nameEl.style.display = "";
      } else {
        band.style.background = "";
        iconEl.style.display = "";
        iconEl.innerHTML = spaceSvgIcon(sp);
        nameEl.style.display = i === 0 ? "none" : "";
      }

      if (i === 0) {
        priceEl.textContent = t("ui", "go_salary");
        priceEl.style.display = "";
      } else if (sp.price) {
        priceEl.textContent = "$" + sp.price;
        priceEl.style.display = "";
      } else if (sp.tax) {
        priceEl.textContent = "-$" + sp.tax;
        priceEl.style.display = "";
      } else {
        priceEl.textContent = "";
        priceEl.style.display = "none";
      }
    }

    // Property ownership & color-synced SVG buildings (skip DOM rewrite when unchanged)
    const p = st.props[String(i)];
    const ownerIdx = (p && p.owner !== null && p.owner !== undefined) ? p.owner : -1;
    const ownerPl = ownerIdx >= 0 ? st.players[ownerIdx] : null;
    const mort = !!(p && p.mortgaged);
    const houses = p ? (p.houses || 0) : 0;
    const isMono = Boolean(sp.kind === "street" && sp.group && ownerIdx >= 0 && groupOwner[sp.group] === ownerIdx);
    const sig = ownerPl
      ? `${ownerIdx}|${ownerPl.color}|${ownerPl.name}|${houses}|${mort ? 1 : 0}|${isMono ? 1 : 0}`
      : `none|${mort ? 1 : 0}`;
    if (sig !== _cellDynSig[i]) {
      _cellDynSig[i] = sig;
      buildings.innerHTML = "";
      cell.classList.toggle("mortgaged", mort);
      if (ownerPl) {
        const ownerColor = ownerPl.color;
        if (dot) {
          dot.classList.remove("show");
          dot.style.background = "";
        }
        cell.classList.add("owned-cell");
        cell.classList.toggle("monopoly-cell", isMono);
        cell.style.setProperty("--owner-color", ownerColor);
        if (tag) {
          const shortName = ownerPl.name.length > 5 ? ownerPl.name.slice(0, 5) : ownerPl.name;
          tag.textContent = (isMono ? "★ " : "") + shortName;
        }
        if (houses === 5) {
          buildings.append(el("span", { html: buildingSvg(ownerColor, true), title: t("ui", "hotel_tag") }));
        } else {
          for (let h = 0; h < houses; h++) {
            buildings.append(el("span", { html: buildingSvg(ownerColor, false) }));
          }
        }
      } else {
        dot.classList.remove("show");
        dot.style.background = "";
        cell.classList.remove("owned-cell", "monopoly-cell");
        cell.style.removeProperty("--owner-color");
        if (tag) tag.textContent = "";
      }
    }

    // World Events visual overlays on board cells
    cell.classList.remove("quake-warn", "expo-hotspot", "rent-waived-cell");
    const oldWeBadge = cell.querySelector(".we-cell-badge");
    if (oldWeBadge) oldWeBadge.remove();
  }

  // Apply World Events cell badges & directional highlights
  const pwe = st.pending_world_event;
  if (pwe && pwe.id === "earthquake" && pwe.params && pwe.params.side) {
    const sideSpaces = BOARD_SIDES[pwe.params.side] || [];
    for (const sIdx of sideSpaces) {
      const c = document.querySelector('.cell[data-i="' + sIdx + '"]');
      if (c) c.classList.add("quake-warn");
    }
  }
  const awe = st.active_world_event;
  if (awe) {
    const params = awe.params || {};
    if (awe.id === "world_expo" && typeof params.space === "number") {
      const c = document.querySelector('.cell[data-i="' + params.space + '"]');
      if (c) {
        c.classList.add("expo-hotspot");
        c.append(el("span", { class: "we-cell-badge expo", text: "🎪 " + t("ui", "we_expo_badge") }));
      }
    } else if (awe.id === "antitrust_audit" && params.group) {
      for (const sp of App.meta.spaces) {
        if (sp.group === params.group) {
          const c = document.querySelector('.cell[data-i="' + sp.index + '"]');
          if (c) {
            c.classList.add("rent-waived-cell");
            c.append(el("span", { class: "we-cell-badge waived", text: "⚖️ " + t("ui", "we_waived_badge") }));
          }
        }
      }
    } else if (awe.id === "blizzard") {
      for (const sp of App.meta.spaces) {
        if (sp.kind === "railroad" || sp.kind === "utility" || (sp.index >= 31 && sp.index <= 39 && sp.is_property)) {
          const c = document.querySelector('.cell[data-i="' + sp.index + '"]');
          if (c) {
            c.classList.add("rent-waived-cell");
            c.append(el("span", { class: "we-cell-badge waived", text: "❄️ " + t("ui", "we_waived_badge") }));
          }
        }
      }
    }
  }

  const fpCell = $('.cell[data-i="20"]');
  if (fpCell) {
    const oldBadge = fpCell.querySelector(".fp-pool-badge");
    if (oldBadge) oldBadge.remove();
    if (st.house_rules && st.house_rules.free_parking_jackpot && st.free_parking_pool > 0) {
      fpCell.append(el("span", {
        class: "fp-pool-badge",
        text: "💰 $" + st.free_parking_pool,
      }));
    }
  }
  updateBoardTokens();
  applyTradeHighlights();
}

export function spaceEdgeBadge(spaceIdx) {
  if (spaceIdx >= 1 && spaceIdx <= 9) return t("ui", "edge_bottom");
  if (spaceIdx >= 11 && spaceIdx <= 19) return t("ui", "edge_left");
  if (spaceIdx >= 21 && spaceIdx <= 29) return t("ui", "edge_top");
  if (spaceIdx >= 31 && spaceIdx <= 39) return t("ui", "edge_right");
  return "";
}

export function applyTradeHighlights() {
  for (const c of $$(".cell.trade-hl-offer, .cell.trade-hl-request")) {
    c.classList.remove("trade-hl-offer", "trade-hl-request");
  }
  for (const b of $$(".cell .trade-hl-badge")) b.remove();

  let offerSet = null;
  let reqSet = null;
  if (App.tradeHighlight) {
    offerSet = App.tradeHighlight.offer;
    reqSet = App.tradeHighlight.request;
  } else if (App.state && App.state.phase === "awaiting_trade_response" && App.state.pending_trade) {
    const tr = App.state.pending_trade;
    offerSet = new Set(tr.offer_props || []);
    reqSet = new Set(tr.request_props || []);
  }
  if (!offerSet && !reqSet) return;
  const giveTag = t("ui", "trade_hl_give");
  const wantTag = t("ui", "trade_hl_want");
  if (offerSet) {
    for (const idx of offerSet) {
      const c = document.querySelector('.cell[data-i="' + idx + '"]');
      if (c) {
        c.classList.add("trade-hl-offer");
        c.append(el("span", { class: "trade-hl-badge offer", text: giveTag }));
      }
    }
  }
  if (reqSet) {
    for (const idx of reqSet) {
      const c = document.querySelector('.cell[data-i="' + idx + '"]');
      if (c) {
        c.classList.add("trade-hl-request");
        c.append(el("span", { class: "trade-hl-badge request", text: wantTag }));
      }
    }
  }
}

export function updateBoardTokens(hoppingPlayerIdx) {
  const st = App.state;
  if (!st) return;
  const currentPl = st.players[st.current];
  const highlightPos = currentPl && currentPl.alive
    ? (App.animPos[currentPl.index] !== undefined ? App.animPos[currentPl.index] : currentPl.position)
    : -1;

  for (let i = 0; i < 40; i++) {
    const ref = _cellCache[i];
    if (!ref) continue;
    const { cell, tokens } = ref;
    tokens.innerHTML = "";
    for (const pl of st.players) {
      if (!pl.alive || pl.index === App.animHiddenPlayer) continue;
      const visualPos = App.animPos[pl.index] !== undefined ? App.animPos[pl.index] : pl.position;
      if (visualPos !== i) continue;
      const isCur = pl.index === st.current && st.phase !== "game_over";
      const isHop = pl.index === hoppingPlayerIdx;
      const tk = el("span", {
        class: "token" + (isCur ? " current" : "") + (isHop ? " hopping" : ""),
        title: pl.name,
        style: "background:" + pl.color,
        html: tokenSvg(playerTokenId(pl.index)),
      });
      tokens.append(tk);
    }
    cell.classList.toggle("current-space", i === highlightPos && st.phase !== "game_over");
  }
}


export function clampBoardPan() {
  const wrap = $(".board-wrap");
  const w = wrap ? wrap.clientWidth : 340;
  const h = wrap ? wrap.clientHeight : 340;
  const maxX = Math.max(0, (w * (App.boardZoom - 1)) / 2);
  const maxY = Math.max(0, (h * (App.boardZoom - 1)) / 2);
  App.boardPanX = Math.max(-maxX, Math.min(maxX, App.boardPanX));
  App.boardPanY = Math.max(-maxY, Math.min(maxY, App.boardPanY));
}

export function applyBoardZoom() {
  const stage = $("#board-stage") || $("#board");
  const resetBtn = $("#btn-zoom-reset");
  if (!stage) return;
  if (App.boardZoom <= 1.01) {
    App.boardZoom = 1;
    App.boardPanX = 0;
    App.boardPanY = 0;
    stage.classList.remove("zoomed");
    stage.style.transform = "";
  } else {
    clampBoardPan();
    stage.classList.add("zoomed");
    stage.style.transform = `translate(${App.boardPanX.toFixed(1)}px, ${App.boardPanY.toFixed(1)}px) scale(${App.boardZoom.toFixed(3)})`;
  }
  if (resetBtn) resetBtn.textContent = App.boardZoom === 1 ? "1×" : App.boardZoom.toFixed(1) + "×";
}

export function showLandingPreview(spaceIdx) {
  const box = $("#landing-preview");
  if (!box || !App.meta || !App.state) return;
  const sp = App.meta.spaces[spaceIdx];
  if (!sp || !sp.is_property) return;
  const prop = App.state.props[String(spaceIdx)];
  const ownerText = (prop && prop.owner !== null && prop.owner !== undefined)
    ? playerName(prop.owner)
    : t("ui", "landing_preview_unowned");
  const bandColor = sp.group ? groupColor(sp.group) : "#14B8A6";
  box.innerHTML = "";
  box.append(
    el("div", { class: "landing-preview-band", style: "background:" + bandColor }),
    el("div", { class: "landing-preview-body" }, [
      el("div", { class: "landing-preview-head" }, [
        el("span", { class: "landing-preview-title", text: spaceName(spaceIdx) }),
        el("button", { class: "landing-preview-close", type: "button", text: "×", onclick: () => box.classList.add("hidden") }),
      ]),
      el("div", { class: "landing-preview-meta" }, [
        el("span", { text: t("ui", "landing_preview_price") + ": $" + (sp.price || 0) }),
        el("span", { text: t("ui", "landing_preview_owner") + ": " + ownerText }),
      ]),
      el("button", {
        class: "btn small blue",
        type: "button",
        text: t("ui", "landing_preview_detail"),
        onclick: () => { box.classList.add("hidden"); openPropertyModal(spaceIdx); },
      }),
    ])
  );
  box.classList.remove("hidden");
  if (App.landingTimer) clearTimeout(App.landingTimer);
  App.landingTimer = setTimeout(() => box.classList.add("hidden"), 4200);
}


export function fitBoardToViewport() {
  const wrap = $(".board-wrap");
  if (!wrap) return;
  const vw = window.visualViewport ? window.visualViewport.width : window.innerWidth;
  const vh = window.visualViewport ? window.visualViewport.height : window.innerHeight;
  if (vw <= 768) {
    const topEl = $("#topbar");
    const specEl = $("#spectator-bar");
    const weBarEl = $("#world-event-bar-mobile");
    const zoomEl = $("#board-zoom-bar");
    const dockEl = $("#mobile-dock");
    const topH = topEl ? topEl.getBoundingClientRect().height : 48;
    const specH = (specEl && !specEl.classList.contains("hidden")) ? specEl.getBoundingClientRect().height : 0;
    const weH = (weBarEl && !weBarEl.classList.contains("hidden")) ? weBarEl.getBoundingClientRect().height : 0;
    const zoomH = zoomEl ? zoomEl.getBoundingClientRect().height + 8 : 38;
    syncMobileDockHeight();
    const dockH = dockEl && dockEl.offsetHeight ? dockEl.getBoundingClientRect().height : 84;
    const availW = Math.max(260, vw - 10);
    const availH = Math.max(240, vh - topH - specH - weH - zoomH - dockH - 12);
    const size = Math.floor(Math.min(availW, availH));
    wrap.style.width = size + "px";
    wrap.style.height = size + "px";
    wrap.style.minWidth = "0px";
    wrap.style.maxWidth = "none";
  } else {
    wrap.style.width = "";
    wrap.style.height = "";
    wrap.style.minWidth = "";
    wrap.style.maxWidth = "";
  }
  applyBoardZoom();
}
