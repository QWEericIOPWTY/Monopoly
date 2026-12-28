/* Monopoly web client — ES Module entry point (zero build tools, zero dependencies). */
import { App, $, $$, LS_LANG, VIBRANT_PLAYER_COLORS, TOKEN_IDS } from "./js/state.js";
import { loadSoundPref, toggleSound } from "./js/audio.js";
import { t, detectLang, saveGameSeen, setLang, errorText } from "./js/i18n.js";
import { toast, hideToast, api, postAction, setBusyUI, updateHostGuestFlags, updateLanButtonState, startLanPolling, sendEmote, sendChatMessage, syncChatFromList, syncLatestStateFromServer, reconnectSSE, wakeLongPoll } from "./js/network.js";
import { clearAnimTimers, hideCardReveal, hideEventPopup, triggerEffectsForEvents, triggerYourTurnAlert, showTurnOrderPopup } from "./js/effects.js";
import { buildBoard, updateBoard, clampBoardPan, applyBoardZoom, fitBoardToViewport } from "./js/board.js";
import { renderPlayers, renderAssetsManager, setSideTab, renderCenter, renderLog, renderSpectatorBar, myClaimedSeat, isActionAllowedForMe, syncMobileActionBar, syncMobileDockHeight, setMobileDrawer } from "./js/panels.js";
import { syncOverlayViewport, hideModal, exitTradePeek, showGameOverModal, openSaveSlotsModal, openLanModal, openGuestSeatModal, openCloudInviteModal, openMobileMoreModal, exportSave, importSaveFile } from "./js/modals.js";
import { applyChrome, defaultPlayerName, resetSetupPlayers, renderSetup, renderLobby, createCloudRoom, joinCloudRoom, startGame, newGameFlow, initDarkMode, toggleDarkMode, startTurnTimerLoop, stopTurnTimerLoop, updateTurnTimerDisplay } from "./js/setup.js";

let _lastFitKey = "";

export function applyPayload(payload, animate) {
  if (!payload || payload.ok === false) return;
  updateHostGuestFlags(payload);
  const prevAllowed = App.state ? isActionAllowedForMe() : false;
  const prevSeq = App.lastSeq;
  const prevPlayers = App.state ? App.state.players : null;
  const prevHadState = Boolean(App.state);
  const prevGameId = App.gameId;
  const nextGameId = payload.game_id || null;
  const gameChanged = Boolean(nextGameId && prevGameId && nextGameId !== prevGameId);
  if (nextGameId) App.gameId = nextGameId;
  if (typeof payload.sync_seq === "number") App.syncSeq = payload.sync_seq;
  if (gameChanged) {
    App.lastSeq = 0;
    App.events = [];
    App.prevCash = {};
    App.cashDeltas = {};
    _lastFitKey = "";
    if (App.isGuest) {
      App.claimedSeat = null;
      try { localStorage.removeItem("monopoly_claimed_seat"); } catch (_) {}
    }
  }
  if (Array.isArray(payload.seats)) App.seats = payload.seats;
  if (Array.isArray(payload.chat)) syncChatFromList(payload.chat, animate);
  App.state = payload.state;
  const incomingEvents = payload.events || [];
  if (payload.events_delta && !gameChanged && App.events.length > 0) {
    let tailSeq = App.events[App.events.length - 1].seq;
    for (const ev of incomingEvents) {
      if (ev.seq > tailSeq) {
        App.events.push(ev);
        tailSeq = ev.seq;
      }
    }
    if (App.events.length > 250) {
      App.events = App.events.slice(-250);
    }
  } else {
    App.events = incomingEvents;
  }
  App.actions = payload.available_actions;
  if ("turn_deadline" in payload) {
    App.turnDeadline = payload.turn_deadline || null;
    if (payload.server_now) App.clockOffset = payload.server_now - Date.now();
  }
  if (App.state && Array.isArray(App.state.players)) {
    const now = Date.now();
    for (const pl of App.state.players) {
      const oldVal = App.prevCash[pl.index];
      if (animate && typeof oldVal === "number" && oldVal !== pl.cash) {
        App.cashDeltas[pl.index] = { from: oldVal, to: pl.cash, delta: pl.cash - oldVal, ts: now };
      }
      App.prevCash[pl.index] = pl.cash;
    }
  }
  updateLanButtonState();
  if (!App.state || App.state.phase !== "game_over") App.gameOverModalShown = false;

  const newEvents = [];
  for (const ev of App.events) {
    if (ev.seq > prevSeq) newEvents.push(ev);
    if (ev.seq > App.lastSeq) App.lastSeq = ev.seq;
  }

  if (App.state) {
    saveGameSeen(App.state);
    if (App.assetsPlayer === null || App.assetsPlayer >= App.state.players.length) {
      App.assetsPlayer = App.actions && App.actions.actor !== null ? App.actions.actor : App.state.current;
    }
  }

  if (animate && newEvents.length) {
    clearAnimTimers();
  }
  render();
  const stNow = App.state;
  const fitKey = [
    stNow ? "g" : "s",
    window.innerWidth,
    window.innerHeight,
    Boolean(stNow && (stNow.active_world_event || stNow.pending_world_event || (stNow.house_rules && stNow.house_rules.stock_market))) ? "1" : "0",
    Boolean(App.isGuest && stNow && myClaimedSeat() === null) ? "1" : "0",
  ].join("|");
  if (fitKey !== _lastFitKey) {
    _lastFitKey = fitKey;
    fitBoardToViewport();
  }
  updateTurnTimerDisplay();
  const nowAllowed = App.state ? isActionAllowedForMe() : false;
  if (animate && myClaimedSeat() !== null && !prevAllowed && nowAllowed && App.state && App.state.phase !== "game_over") {
    triggerYourTurnAlert();
  }
  if (animate && newEvents.length) {
    triggerEffectsForEvents(newEvents, prevPlayers);
  } else if (!animate && App.state && App.state.version === 0 && Array.isArray(App.state.order_rolls) && App.state.order_rolls.length && prevSeq === 0) {
    const orderStr = App.state.players.map((pl) => pl.name).join(" → ");
    showTurnOrderPopup(App.state.order_rolls, orderStr);
  }
  if (App.isGuest && App.state && (gameChanged || (!prevHadState && myClaimedSeat() === null))) {
    if (gameChanged) toast(t("ui", "new_game_reselect"), false);
    setTimeout(() => openGuestSeatModal(), 160);
  }
}


export function render() {
  if (!App.i18n) return;
  applyChrome();
  const hasGame = !!App.state;
  $("#loading").classList.toggle("hidden", true);
  const lobbyEl = $("#lobby");
  const guestWaitEl = $("#guest-wait");
  if (App.cloudMode && !App.roomCode) {
    if (lobbyEl) {
      lobbyEl.classList.remove("hidden");
      renderLobby();
    }
    if (guestWaitEl) guestWaitEl.classList.add("hidden");
    $("#setup").classList.add("hidden");
    $("#game").classList.add("hidden");
    renderSpectatorBar();
    return;
  }
  if (lobbyEl) lobbyEl.classList.add("hidden");
  if (!hasGame) {
    if (App.isGuest && guestWaitEl) {
      guestWaitEl.classList.remove("hidden");
      $("#setup").classList.add("hidden");
    } else {
      if (guestWaitEl) guestWaitEl.classList.add("hidden");
      $("#setup").classList.remove("hidden");
      renderSetup();
    }
    $("#game").classList.add("hidden");
    renderSpectatorBar();
    return;
  }
  if (guestWaitEl) guestWaitEl.classList.add("hidden");
  $("#setup").classList.add("hidden");
  $("#game").classList.remove("hidden");
  renderSpectatorBar();
  updateBoard();
  renderPlayers();
  renderCenter();
  renderLog();
  if (App.sideTab === "assets") renderAssetsManager();
  if (App.state.phase === "game_over") {
    if (!App.gameOverModalShown) showGameOverModal();
  } else if (!$("#modal").classList.contains("hidden") && $("#modal-title").textContent === t("ui", "game_over_title")) {
    hideModal();
  }
}


async function fetchBootWithWakeRetry(url) {
  const delays = [0, 2000, 3500, 5000, 6000];
  let lastErr = null;
  for (let i = 0; i < delays.length; i++) {
    if (delays[i] > 0) {
      const ld = $("#loading");
      if (ld) {
        ld.innerHTML = `<div class="waking-box"><div class="waking-icon">☁️</div><div class="waking-title">${App.i18n ? t("ui", "lobby_waking") : "Waking up cloud server…"}</div><div class="muted small">${App.i18n ? t("ui", "lobby_waking_sub") : "Please wait 15–30s…"}</div></div>`;
      }
      await new Promise((r) => setTimeout(r, delays[i]));
    }
    try {
      return await api(url);
    } catch (err) {
      lastErr = err;
    }
  }
  throw lastErr || new Error("Failed to connect");
}

export async function boot() {
  try {
    App.soundEnabled = loadSoundPref();
    initDarkMode();
    const i18n = await fetchBootWithWakeRetry("/web/i18n.json");
    App.i18n = i18n;
    App.lang = detectLang();
    const queryLang = new URLSearchParams(location.search).get("lang");
    if (queryLang && i18n.languages.includes(queryLang)) {
      App.lang = queryLang;
      try { localStorage.setItem(LS_LANG, queryLang); } catch (e) { /* ignore */ }
    }
    document.documentElement.lang = App.lang === "zh" ? "zh-CN" : App.lang;

    const meta = await fetchBootWithWakeRetry("/api/meta");
    App.meta = meta.meta;
    App.cloudMode = Boolean(App.meta && App.meta.cloud_mode);
    buildBoard();
    resetSetupPlayers();
    bindEvents();
    bindEnhancedEvents();
    startTurnTimerLoop();

    if (App.cloudMode) {
      const roomParam = (new URLSearchParams(location.search).get("room") || "").replace(/\D/g, "").slice(0, 4);
      if (roomParam.length === 4) {
        const joined = await joinCloudRoom(roomParam);
        if (!joined) render();
      } else {
        render();
      }
      return;
    }

    const statePayload = await api("/api/state");
    updateHostGuestFlags(statePayload);
    if (statePayload.ok && statePayload.game_id) App.gameId = statePayload.game_id;
    if (statePayload.ok && statePayload.state) {
      App.state = statePayload.state;
      App.events = statePayload.events || [];
      App.actions = statePayload.available_actions;
      App.seats = statePayload.seats || [];
      App.lastSeq = App.events.length ? App.events[App.events.length - 1].seq : 0;
      App.assetsPlayer = App.state.current;
      App.prevCash = {};
      for (const pl of App.state.players || []) App.prevCash[pl.index] = pl.cash;
    }
    if (statePayload.ok && statePayload.turn_deadline) {
      App.turnDeadline = statePayload.turn_deadline;
      if (statePayload.server_now) App.clockOffset = statePayload.server_now - Date.now();
    }
    startLanPolling();
    render();
    updateLanButtonState();
    if (App.isGuest) {
      startLanPolling();
      if (App.state && myClaimedSeat() === null) {
        openGuestSeatModal();
      }
    }
  } catch (err) {
    $("#loading").textContent = (App.i18n && t("ui", "load_failed")) || "Failed to load";
    toast(errorText(null, err.message), true);
  }
}

export function bindEvents() {
  $("#lang-select").addEventListener("change", (e) => setLang(e.target.value));
  $("#btn-sound").addEventListener("click", toggleSound);
  if ($("#btn-room-pill")) $("#btn-room-pill").addEventListener("click", openCloudInviteModal);
  if ($("#btn-mobile-more")) $("#btn-mobile-more").addEventListener("click", openMobileMoreModal);
  if ($("#btn-lan")) $("#btn-lan").addEventListener("click", () => {
    if (App.cloudMode && App.roomCode) {
      if (App.isHost) openCloudInviteModal();
      else openGuestSeatModal();
    } else if (App.isGuest) {
      openGuestSeatModal();
    } else {
      openLanModal();
    }
  });
  if ($("#btn-create-room")) $("#btn-create-room").addEventListener("click", createCloudRoom);
  const codeInputs = $$("#room-code-boxes .code-digit");
  const readCodeDigits = () => codeInputs.map((i) => i.value.replace(/\D/g, "")).join("");
  const fillCodeDigits = (str) => {
    const m = String(str || "").match(/(\d{4})/);
    const digits = (m ? m[1] : String(str || "").replace(/\D/g, "")).slice(0, 4);
    codeInputs.forEach((inp, idx) => { inp.value = digits[idx] || ""; });
    const focusIdx = Math.min(digits.length, 3);
    if (codeInputs[focusIdx]) codeInputs[focusIdx].focus();
    return digits;
  };
  codeInputs.forEach((inp, idx) => {
    inp.addEventListener("input", () => {
      const clean = inp.value.replace(/\D/g, "");
      if (clean.length > 1) {
        const d = fillCodeDigits(clean);
        if (d.length === 4) joinCloudRoom(d);
        return;
      }
      inp.value = clean;
      if (clean && idx < codeInputs.length - 1) codeInputs[idx + 1].focus();
    });
    inp.addEventListener("keydown", (e) => {
      if (e.key === "Backspace" && !inp.value && idx > 0) {
        codeInputs[idx - 1].focus();
        codeInputs[idx - 1].value = "";
      } else if (e.key === "Enter") {
        joinCloudRoom(readCodeDigits());
      }
    });
    inp.addEventListener("paste", (e) => {
      e.preventDefault();
      const text = (e.clipboardData || window.clipboardData).getData("text");
      const d = fillCodeDigits(text);
      if (d.length === 4) joinCloudRoom(d);
    });
  });
  if ($("#btn-join-room")) $("#btn-join-room").addEventListener("click", () => joinCloudRoom(readCodeDigits()));
  if ($("#cloud-file-import")) $("#cloud-file-import").addEventListener("change", (e) => {
    const file = e.target.files && e.target.files[0];
    if (file) importSaveFile(file);
    e.target.value = "";
  });
  const themePicker = $("#theme-picker");
  if (themePicker) {
    themePicker.querySelectorAll(".theme-card").forEach((btn) => {
      btn.addEventListener("click", () => {
        App.setupTheme = btn.dataset.theme || "us";
        themePicker.querySelectorAll(".theme-card").forEach((b) => b.classList.toggle("active", b === btn));
      });
    });
  }
  if ($("#btn-saves")) $("#btn-saves").addEventListener("click", openSaveSlotsModal);
  if ($("#btn-setup-load")) $("#btn-setup-load").addEventListener("click", openSaveSlotsModal);
  if ($("#btn-export")) $("#btn-export").addEventListener("click", exportSave);
  if ($("#file-import")) $("#file-import").addEventListener("change", (e) => {
    const file = e.target.files && e.target.files[0];
    if (file) importSaveFile(file);
    e.target.value = "";
  });
  $("#btn-new").addEventListener("click", newGameFlow);
  $("#btn-add-player").addEventListener("click", () => {
    if (App.setupPlayers.length >= 4) return;
    const i = App.setupPlayers.length;
    App.setupPlayers.push({
      name: defaultPlayerName(i),
      color: VIBRANT_PLAYER_COLORS[i % VIBRANT_PLAYER_COLORS.length],
      token: TOKEN_IDS[i % TOKEN_IDS.length],
      is_ai: false,
      ai_level: "smart",
    });
    renderSetup();
  });
  $("#mode-select").addEventListener("change", () => {
    App.setupMode = $("#mode-select").value;
    $("#mode-desc").textContent = t("ui", "mode_" + App.setupMode + "_desc");
  });
  $("#btn-start").addEventListener("click", startGame);
  $("#tab-overview").addEventListener("click", () => setSideTab("overview"));
  $("#tab-assets").addEventListener("click", () => setSideTab("assets"));
  if ($("#tab-chat")) $("#tab-chat").addEventListener("click", () => setSideTab("chat"));
  const chatForm = $("#chat-form");
  if (chatForm) {
    chatForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const inp = $("#chat-input");
      if (!inp) return;
      const txt = inp.value.trim();
      if (!txt) return;
      inp.value = "";
      await sendChatMessage(txt);
    });
  }
  if ($("#btn-trade-peek-back")) {
    $("#btn-trade-peek-back").addEventListener("click", exitTradePeek);
  }
  const emoteMoreBtn = $("#btn-emote-more");
  if (emoteMoreBtn) {
    emoteMoreBtn.addEventListener("click", () => {
      const extras = $$("#emote-bar .emote-extra");
      const opening = extras.length && extras[0].classList.contains("hidden");
      for (const b of extras) b.classList.toggle("hidden", !opening);
      emoteMoreBtn.textContent = opening ? "−" : "＋";
    });
  }
  $("#modal-close").addEventListener("click", hideModal);
  $("#modal").addEventListener("click", (e) => { if (e.target === $("#modal")) hideModal(); });
  $("#card-reveal-ok").addEventListener("click", hideCardReveal);
  $("#card-overlay").addEventListener("click", (e) => { if (e.target === $("#card-overlay")) hideCardReveal(); });
  $("#event-banner-ok").addEventListener("click", hideEventPopup);
  $("#event-overlay").addEventListener("click", (e) => { if (e.target === $("#event-overlay")) hideEventPopup(); });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      hideModal();
      hideCardReveal();
      hideEventPopup();
      return;
    }
    const tag = (e.target && e.target.tagName || "").toUpperCase();
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || (e.target && e.target.isContentEditable)) return;
    if (e.ctrlKey || e.metaKey || e.altKey) return;

    const cardOpen = $("#card-overlay") && !$("#card-overlay").classList.contains("hidden");
    const evOpen = $("#event-overlay") && !$("#event-overlay").classList.contains("hidden");
    const modalOpen = $("#modal") && !$("#modal").classList.contains("hidden");

    if (e.key === "Enter") {
      if (cardOpen) { e.preventDefault(); hideCardReveal(); return; }
      if (evOpen) { e.preventDefault(); hideEventPopup(); return; }
      if (modalOpen || !App.state || App.busy || !isActionAllowedForMe()) return;
      const prim = (App.actions && App.actions.primary) || [];
      if (prim.includes("buy")) { e.preventDefault(); postAction({ type: "buy" }); }
      else if (prim.includes("end_turn")) { e.preventDefault(); postAction({ type: "end_turn" }); }
      else if (prim.includes("roll")) { e.preventDefault(); postAction({ type: "roll" }); }
      else if (prim.includes("roll_jail")) { e.preventDefault(); postAction({ type: "roll_jail" }); }
      return;
    }
    if (e.code === "Space") {
      if (cardOpen || evOpen || modalOpen || !App.state || App.busy || !isActionAllowedForMe()) return;
      const prim = (App.actions && App.actions.primary) || [];
      if (prim.includes("roll")) { e.preventDefault(); postAction({ type: "roll" }); }
      else if (prim.includes("roll_jail")) { e.preventDefault(); postAction({ type: "roll_jail" }); }
    }
  });
  $("#toast").addEventListener("click", hideToast);
}

document.addEventListener("DOMContentLoaded", boot);


export function bindEnhancedEvents() {
  const darkBtn = $("#btn-dark");
  if (darkBtn) darkBtn.addEventListener("click", toggleDarkMode);

  for (const b of $$(".emote-btn")) {
    b.addEventListener("click", () => {
      if (b.dataset.emote) sendEmote(b.dataset.emote);
      const strip = $("#mobile-emote-strip");
      if (strip) strip.classList.add("hidden");
      syncMobileDockHeight();
    });
  }
  const mEmoteToggle = $("#m-emote-toggle");
  if (mEmoteToggle) {
    mEmoteToggle.addEventListener("click", () => {
      const strip = $("#mobile-emote-strip");
      if (strip) strip.classList.toggle("hidden");
      syncMobileDockHeight();
    });
  }
  const dockEl = $("#mobile-dock");
  if (dockEl && typeof ResizeObserver !== "undefined") {
    const ro = new ResizeObserver(() => syncMobileDockHeight());
    ro.observe(dockEl);
  }
  for (const b of $$("#mobile-drawer-tabs .m-tab-btn[data-drawer]")) {
    b.addEventListener("click", () => setMobileDrawer(b.dataset.drawer));
  }
  const backdrop = $("#mobile-drawer-backdrop");
  if (backdrop) backdrop.addEventListener("click", () => setMobileDrawer(null));

  const zIn = $("#btn-zoom-in");
  const zOut = $("#btn-zoom-out");
  const zReset = $("#btn-zoom-reset");
  if (zIn) zIn.addEventListener("click", () => { App.boardZoom = Math.min(2.5, +(App.boardZoom + 0.35).toFixed(2)); applyBoardZoom(); });
  if (zOut) zOut.addEventListener("click", () => { App.boardZoom = Math.max(1.0, +(App.boardZoom - 0.35).toFixed(2)); applyBoardZoom(); });
  if (zReset) zReset.addEventListener("click", () => { App.boardZoom = 1; applyBoardZoom(); });

  // Touch drag pan + two-finger pinch-to-zoom on phone/iPad
  const stageEl = $("#board-stage") || $("#board");
  if (stageEl) {
    let dragging = false, pinching = false;
    let sx = 0, sy = 0, ox = 0, oy = 0;
    let pinchStartDist = 0, pinchStartZoom = 1;
    const touchDist = (t1, t2) => Math.hypot(t2.clientX - t1.clientX, t2.clientY - t1.clientY);

    stageEl.addEventListener("touchstart", (e) => {
      if (e.touches.length === 2) {
        pinching = true;
        dragging = false;
        pinchStartDist = touchDist(e.touches[0], e.touches[1]) || 1;
        pinchStartZoom = App.boardZoom;
        stageEl.classList.add("dragging");
      } else if (e.touches.length === 1 && App.boardZoom > 1) {
        dragging = true;
        pinching = false;
        sx = e.touches[0].clientX;
        sy = e.touches[0].clientY;
        ox = App.boardPanX;
        oy = App.boardPanY;
        stageEl.classList.add("dragging");
      }
    }, { passive: true });

    stageEl.addEventListener("touchmove", (e) => {
      if (pinching && e.touches.length === 2) {
        e.preventDefault();
        const dist = touchDist(e.touches[0], e.touches[1]);
        const nextZoom = Math.max(1.0, Math.min(2.5, pinchStartZoom * (dist / pinchStartDist)));
        App.boardZoom = +nextZoom.toFixed(3);
        applyBoardZoom();
      } else if (dragging && App.boardZoom > 1 && e.touches.length === 1) {
        e.preventDefault();
        App.boardPanX = ox + (e.touches[0].clientX - sx);
        App.boardPanY = oy + (e.touches[0].clientY - sy);
        applyBoardZoom();
      }
    }, { passive: false });

    stageEl.addEventListener("touchend", (e) => {
      if (e.touches.length < 2) pinching = false;
      if (e.touches.length === 0) {
        dragging = false;
        stageEl.classList.remove("dragging");
      }
    }, { passive: true });
  }

  document.addEventListener("visibilitychange", () => {
    document.documentElement.classList.toggle("page-hidden", document.hidden);
    if (document.hidden) {
      stopTurnTimerLoop();
      return;
    }
    startTurnTimerLoop();
    wakeLongPoll();
    if (App.i18n) {
      document.title = t("ui", "title");
      syncLatestStateFromServer();
      if (!App.sseConnected) reconnectSSE();
    }
  });
  let _fitRaf = 0;
  let _ovRaf = 0;
  const scheduleFit = () => {
    if (_fitRaf) return;
    _fitRaf = requestAnimationFrame(() => { _fitRaf = 0; fitBoardToViewport(); });
  };
  const scheduleOverlay = () => {
    if (_ovRaf) return;
    _ovRaf = requestAnimationFrame(() => { _ovRaf = 0; syncOverlayViewport(); });
  };
  window.addEventListener("resize", () => { scheduleFit(); scheduleOverlay(); }, { passive: true });
  window.addEventListener("orientationchange", () => setTimeout(() => { scheduleFit(); scheduleOverlay(); }, 120), { passive: true });
  if (window.visualViewport) {
    window.visualViewport.addEventListener("resize", () => { scheduleFit(); scheduleOverlay(); }, { passive: true });
    window.visualViewport.addEventListener("scroll", scheduleOverlay, { passive: true });
  }
  syncOverlayViewport();
  fitBoardToViewport();
}

