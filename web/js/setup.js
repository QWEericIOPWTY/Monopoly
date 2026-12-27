// Chrome text, setup lobby, new-game flow, dark mode, and turn timer display.
import { App, $, $$, el, VIBRANT_PLAYER_COLORS, TOKEN_IDS, loadSavedTokens, savePlayerTokens, loadRoomAuth, saveRoomAuth, loadRecentRooms, recordRecentRoom, removeRecentRoom } from "./state.js";
import { t, tf, setBilingual, errorText } from "./i18n.js";
import { tokenSvg } from "./svg.js";
import { Sound } from "./audio.js";
import { toast, api, postAction, setBusyUI, updateLanButtonState, updateConnPill, syncLatestStateFromServer, disconnectSSE, startLanPolling } from "./network.js";
import { clearAnimTimers } from "./effects.js";
import { isActionAllowedForMe, renderSpectatorBar, myClaimedSeat } from "./panels.js";
import { confirmDialog, openCloudInviteModal, openGuestSeatModal } from "./modals.js";
import { applyPayload, render } from "../app.js";

let _chromeKey = "";
export function applyChrome(force) {
  const key = [
    App.lang,
    App.cloudMode ? "1" : "0",
    App.roomCode || "",
    App.isHost ? "1" : "0",
    App.isGuest ? "1" : "0",
    App.soundEnabled ? "1" : "0",
    App.darkMode ? "1" : "0",
    App.setupMode || "",
    App.state ? "g" : "s",
  ].join("|");
  if (!force && key === _chromeKey) return;
  _chromeKey = key;
  document.title = t("ui", "title");
  $("#brand-title").textContent = t("ui", "title");
  if ($("#btn-saves")) $("#btn-saves").textContent = t("ui", "btn_saves");
  if ($("#btn-setup-load")) $("#btn-setup-load").textContent = t("ui", "setup_load_btn");
  if ($("#btn-export")) $("#btn-export").textContent = t("ui", "export_save");
  if ($("#btn-import-label")) $("#btn-import-label").textContent = t("ui", "import_save");
  $("#btn-new").textContent = t("ui", "new_game");
  const soundBtn = $("#btn-sound");
  if (soundBtn) {
    soundBtn.setAttribute("aria-pressed", App.soundEnabled ? "true" : "false");
    soundBtn.textContent = (App.soundEnabled ? "🔊 " : "🔇 ") + t("ui", App.soundEnabled ? "sound_on" : "sound_off");
  }
  const darkBtn = $("#btn-dark");
  if (darkBtn) {
    darkBtn.setAttribute("aria-pressed", App.darkMode ? "true" : "false");
    darkBtn.textContent = App.darkMode ? ("☀️ " + t("ui", "light_mode")) : ("🌙 " + t("ui", "dark_mode"));
  }
  if ($("#label-turn-timer")) {
    $("#label-turn-timer").textContent = t("ui", "turn_timer_label");
    $("#opt-timer-0").textContent = t("ui", "turn_timer_off");
    $("#opt-timer-30").textContent = t("ui", "turn_timer_30");
    $("#opt-timer-60").textContent = t("ui", "turn_timer_60");
  }
  if ($("#label-world-events")) {
    $("#label-world-events").textContent = t("ui", "world_events_label");
    $("#opt-we-off").textContent = t("ui", "world_events_off");
    $("#opt-we-gentle").textContent = t("ui", "world_events_gentle");
    $("#opt-we-standard").textContent = t("ui", "world_events_standard");
    $("#opt-we-chaotic").textContent = t("ui", "world_events_chaotic");
  }
  if ($("#m-tab-players")) {
    $("#m-tab-players").textContent = t("ui", "mobile_tab_players");
    $("#m-tab-assets").textContent = t("ui", "mobile_tab_assets");
    $("#m-tab-log").textContent = t("ui", "mobile_tab_log");
    if ($("#m-tab-chat")) $("#m-tab-chat").textContent = t("ui", "mobile_tab_chat");
  }
  $("#setup-title").textContent = t("ui", "setup_title");
  $("#setup-hint").textContent = t("ui", "setup_hint");
  $("#label-mode").textContent = t("ui", "mode");
  $("#label-cash").textContent = t("ui", "starting_cash");
  $("#label-rounds").textContent = t("ui", "round_limit");
  $("#btn-start").textContent = t("ui", "start_game");
  $("#btn-add-player").textContent = "+ " + t("ui", "players");
  $("#autosave-hint").textContent = App.cloudMode ? t("ui", "room_cloud_hint") : t("ui", "autosave_hint");
  if ($("#lobby-title")) {
    $("#lobby-title").textContent = t("ui", "lobby_title");
    $("#lobby-sub").textContent = t("ui", "lobby_sub");
    $("#btn-create-room").textContent = t("ui", "lobby_create_btn");
    $("#lobby-or-join").textContent = t("ui", "lobby_or_join");
    $("#btn-join-room").textContent = t("ui", "lobby_join_btn");
    $("#lobby-recent-title").textContent = t("ui", "lobby_recent_title");
  }
  const roomPill = $("#btn-room-pill");
  if (roomPill) {
    const showRoom = Boolean(App.cloudMode && App.roomCode);
    roomPill.classList.toggle("hidden", !showRoom);
    if (showRoom) {
      roomPill.textContent = "📲 " + tf("ui", "room_pill_label", { code: App.roomCode });
    }
  }
  if ($("#house-rules-title")) {
    $("#house-rules-title").textContent = t("ui", "house_rules_title");
    $("#label-rule-auctions").textContent = t("ui", "rule_auctions");
    if ($("#label-rule-early-auction")) $("#label-rule-early-auction").textContent = t("ui", "rule_early_auction");
    $("#label-rule-free-parking").textContent = t("ui", "rule_free_parking");
    $("#label-rule-double-go").textContent = t("ui", "rule_double_go");
    $("#label-rule-quick-start").textContent = t("ui", "rule_quick_start");
    if ($("#label-rule-bankruptcy-unowned")) $("#label-rule-bankruptcy-unowned").textContent = t("ui", "rule_bankruptcy_unowned");
    if ($("#label-rule-rank-balance")) $("#label-rule-rank-balance").textContent = t("ui", "rule_rank_balance");
    if ($("#label-rule-stock-market")) $("#label-rule-stock-market").textContent = t("ui", "rule_stock_market");
  }
  if ($("#theme-title")) {
    $("#theme-title").textContent = t("ui", "theme_title");
    $("#label-theme-us").textContent = t("ui", "theme_us");
    $("#label-theme-china").textContent = t("ui", "theme_china");
    $("#label-theme-europe").textContent = t("ui", "theme_europe");
  }
  if ($("#btn-lan")) {
    if (App.cloudMode) {
      $("#btn-lan").classList.toggle("hidden", !App.roomCode);
      $("#btn-lan").textContent = App.isHost ? ("📲 " + t("ui", "room_share_btn").replace(/^📤\s*/, "")) : t("ui", "btn_seat_pick");
    } else {
      $("#btn-lan").classList.remove("hidden");
      $("#btn-lan").textContent = App.isGuest ? t("ui", "btn_seat_pick") : t("ui", "btn_lan");
    }
  }
  const hideForGuest = App.isGuest || (App.cloudMode && !App.roomCode);
  if ($("#btn-new")) $("#btn-new").classList.toggle("hidden", hideForGuest);
  if ($("#btn-saves")) $("#btn-saves").classList.toggle("hidden", hideForGuest || App.cloudMode);
  if ($("#btn-setup-load")) $("#btn-setup-load").classList.toggle("hidden", App.cloudMode);
  if ($("#btn-export")) $("#btn-export").classList.toggle("hidden", hideForGuest);
  const importBtn = $(".file-btn");
  if (importBtn) importBtn.classList.toggle("hidden", hideForGuest);
  if ($("#guest-wait-title")) $("#guest-wait-title").textContent = t("ui", "guest_waiting_title");
  if ($("#guest-wait-sub")) $("#guest-wait-sub").textContent = t("ui", "guest_waiting_sub");
  updateConnPill();
  $("#players-title").textContent = t("ui", "players_panel");
  $("#log-title").textContent = t("ui", "log_panel");
  if ($("#chat-title")) $("#chat-title").textContent = t("ui", "chat_panel");
  if ($("#tab-chat-label")) $("#tab-chat-label").textContent = t("ui", "tab_chat");
  if ($("#chat-input")) $("#chat-input").placeholder = t("ui", "chat_placeholder");
  if ($("#chat-send")) $("#chat-send").textContent = t("ui", "chat_send");
  $("#loading").textContent = t("ui", "loading");
  $("#tab-overview").textContent = t("ui", "tab_overview");
  $("#tab-assets").textContent = t("ui", "tab_assets");
  setBilingual($("#deck-community-label"), "decks", "community");
  setBilingual($("#deck-chance-label"), "decks", "chance");

  const modeSel = $("#mode-select");
  const modes = ["simple", "standard", "full"];
  modeSel.innerHTML = "";
  for (const m of modes) {
    modeSel.append(el("option", { value: m, text: t("ui", "mode_" + m) + " — " + t("ui", "mode_" + m + "_desc") }));
  }
  modeSel.value = App.setupMode;
  const langSel = $("#lang-select");
  langSel.innerHTML = "";
  for (const l of App.i18n.languages) {
    const label = l === "zh" ? "中文" : l === "en" ? "English" : l === "ru" ? "Русский" : l;
    langSel.append(el("option", { value: l, text: label }));
  }
  langSel.value = App.lang;
}

// ---------------------------------------------------------------------------
// Setup screen
// ---------------------------------------------------------------------------
const DEFAULT_NAMES = {
  zh: ["玩家 1", "玩家 2", "玩家 3", "玩家 4"],
  en: ["Player 1", "Player 2", "Player 3", "Player 4"],
  ru: ["Игрок 1", "Игрок 2", "Игрок 3", "Игрок 4"],
};

export function defaultPlayerName(i) {
  const names = DEFAULT_NAMES[App.lang] || DEFAULT_NAMES.zh;
  return names[i] || tf("ui", "player_n", { n: i + 1 });
}

export function resetSetupPlayers() {
  const savedTokens = loadSavedTokens();
  App.setupPlayers = [0, 1].map((i) => ({
    name: defaultPlayerName(i),
    color: VIBRANT_PLAYER_COLORS[i % VIBRANT_PLAYER_COLORS.length],
    token: savedTokens[i] || TOKEN_IDS[i % TOKEN_IDS.length],
    is_ai: false,
    ai_level: "smart",
  }));
}

export function renderSetup() {
  const list = $("#player-list");
  list.innerHTML = "";
  App.setupPlayers.forEach((p, i) => {
    const picker = el("div", { class: "token-picker", title: t("ui", "token_label") });
    for (const tk of TOKEN_IDS) {
      const btn = el("button", {
        type: "button",
        class: "token-choice" + (p.token === tk ? " selected" : ""),
        html: tokenSvg(tk),
        onclick: () => {
          p.token = tk;
          renderSetup();
        },
      });
      picker.append(btn);
    }
    const roleVal = p.is_ai ? (p.ai_level === "casual" ? "ai_casual" : "ai_smart") : "human";
    const roleSel = el("select", {
      class: "player-role-select" + (p.is_ai ? " is-ai" : ""),
      onchange: (e) => {
        const v = e.target.value;
        const wasAi = Boolean(p.is_ai);
        if (v === "human") {
          p.is_ai = false;
          if (wasAi && /^AI\b|^🤖|^🧠/i.test((p.name || "").trim())) {
            p.name = defaultPlayerName(i);
          }
        } else {
          p.is_ai = true;
          p.ai_level = v === "ai_casual" ? "casual" : "smart";
          const curName = (p.name || "").trim();
          if (!curName || curName === defaultPlayerName(i)) {
            p.name = (p.ai_level === "smart" ? "AI-" : "Bot-") + (i + 1);
          }
        }
        renderSetup();
      },
    }, [
      el("option", { value: "human", text: t("ui", "role_human") }),
      el("option", { value: "ai_smart", text: t("ui", "role_ai_smart") }),
      el("option", { value: "ai_casual", text: t("ui", "role_ai_casual") }),
    ]);
    roleSel.value = roleVal;
    const row = el("div", { class: "player-row" }, [
      el("input", {
        type: "color",
        value: p.color,
        title: tf("ui", "player_n", { n: i + 1 }),
        oninput: (e) => { p.color = e.target.value; },
      }),
      el("input", {
        type: "text",
        value: p.name,
        maxlength: 24,
        placeholder: tf("ui", "player_n", { n: i + 1 }),
        oninput: (e) => { p.name = e.target.value; },
      }),
      roleSel,
      picker,
      el("button", {
        class: "btn small ghost",
        type: "button",
        text: "×",
        title: t("ui", "close"),
        disabled: App.setupPlayers.length <= 2,
        onclick: () => { if (App.setupPlayers.length > 2) { App.setupPlayers.splice(i, 1); renderSetup(); } },
      }),
    ]);
    list.append(row);
  });
  const addBtn = $("#btn-add-player");
  addBtn.disabled = App.setupPlayers.length >= 4;
  addBtn.textContent = "+ " + tf("ui", "player_n", { n: App.setupPlayers.length + 1 });
  $("#mode-desc").textContent = t("ui", "mode_" + App.setupMode + "_desc");
}

export async function startGame() {
  if (App.busy) return;
  const players = App.setupPlayers.map((p, i) => ({
    name: (p.name || "").trim() || defaultPlayerName(i),
    color: p.color,
    is_ai: Boolean(p.is_ai),
    ai_level: p.ai_level || "smart",
  }));
  savePlayerTokens(App.setupPlayers.map((p) => p.token || TOKEN_IDS[0]));
  const cash = parseInt($("#cash-input").value, 10) || 1500;
  const rounds = parseInt($("#rounds-input").value, 10) || 50;
  const mode = App.setupMode;
  App.busy = true;
  try {
    const payload = await api("/api/new-game", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        players,
        mode,
        theme: App.setupTheme || "us",
        startingCash: cash,
        roundLimit: rounds,
        turnTimer: parseInt(($("#turn-timer-select") && $("#turn-timer-select").value) || "0", 10) || 0,
        worldEvents: ($("#world-events-select") && $("#world-events-select").value) || "off",
        rollForOrder: true,
        houseRules: {
          auctions: Boolean($("#rule-auctions") && $("#rule-auctions").checked),
          early_auction: Boolean($("#rule-early-auction") && $("#rule-early-auction").checked),
          free_parking_jackpot: Boolean($("#rule-free-parking") && $("#rule-free-parking").checked),
          double_go: Boolean($("#rule-double-go") && $("#rule-double-go").checked),
          quick_start: Boolean($("#rule-quick-start") && $("#rule-quick-start").checked),
          bankruptcy_unowned: Boolean($("#rule-bankruptcy-unowned") && $("#rule-bankruptcy-unowned").checked),
          rank_balance: Boolean($("#rule-rank-balance") && $("#rule-rank-balance").checked),
          stock_market: Boolean($("#rule-stock-market") && $("#rule-stock-market").checked),
        },
      }),
    });
    if (payload.ok === false) throw new Error(errorText(payload.code, payload.message));
    App.lastSeq = 0;
    App.assetsPlayer = 0;
    App.prevCash = {};
    App.cashDeltas = {};
    App.seats = [];
    App.claimedSeat = null;
    try { localStorage.removeItem("monopoly_claimed_seat"); } catch (_) {}
    applyPayload(payload, false);
  } catch (err) {
    toast(err.message || String(err), true);
  } finally {
    App.busy = false;
    setBusyUI();
  }
}


export function renderLobby() {
  const recentWrap = $("#lobby-recent-wrap");
  const recentList = $("#lobby-recent-list");
  if (!recentWrap || !recentList) return;
  const items = loadRecentRooms();
  recentList.innerHTML = "";
  if (!items.length) {
    recentWrap.classList.add("hidden");
    return;
  }
  recentWrap.classList.remove("hidden");
  for (const item of items) {
    recentList.append(el("button", {
      type: "button",
      class: "recent-room-pill",
      onclick: () => joinCloudRoom(item.code),
    }, [
      el("span", { class: "recent-room-code", text: item.code }),
      el("span", { class: "recent-room-role", text: item.isHost ? "👑" : "👤" }),
    ]));
  }
}

function setUrlRoomParam(code) {
  try {
    const u = new URL(window.location.href);
    if (code) u.searchParams.set("room", code);
    else u.searchParams.delete("room");
    window.history.replaceState({}, "", u.toString());
  } catch (_) {}
}

export async function createCloudRoom() {
  if (App.busy) return;
  App.busy = true;
  try {
    const res = await api("/api/rooms", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    if (!res || res.ok === false || !res.room_code) {
      throw new Error(errorText(res && res.code, res && res.message));
    }
    const code = String(res.room_code);
    App.roomCode = code;
    App.hostToken = String(res.host_token || "");
    App.seatToken = "";
    App.claimedSeat = null;
    App.isHost = true;
    App.isGuest = false;
    App.state = null;
    App.events = [];
    App.actions = null;
    App.seats = [];
    saveRoomAuth(code, { hostToken: App.hostToken, seatToken: "", claimedSeat: null });
    recordRecentRoom(code, true);
    setUrlRoomParam(code);
    disconnectSSE();
    startLanPolling();
    render();
    openCloudInviteModal();
  } catch (err) {
    toast(err.message || String(err), true);
  } finally {
    App.busy = false;
  }
}

export async function joinCloudRoom(rawCode) {
  const code = String(rawCode || "").replace(/\D/g, "").slice(0, 4);
  if (code.length !== 4) {
    toast(t("ui", "lobby_enter_4digits"), true);
    return false;
  }
  if (App.busy) return false;
  App.busy = true;
  try {
    await api("/api/rooms/" + encodeURIComponent(code));
    const saved = loadRoomAuth(code);
    App.roomCode = code;
    App.hostToken = saved.hostToken || "";
    App.seatToken = saved.seatToken || "";
    App.claimedSeat = saved.claimedSeat;
    App.lastSeq = 0;
    App.state = null;
    App.events = [];
    App.actions = null;
    App.seats = [];
    setUrlRoomParam(code);
    const statePayload = await api("/api/state");
    recordRecentRoom(code, Boolean(statePayload && statePayload.is_host));
    disconnectSSE();
    applyPayload(statePayload, false);
    startLanPolling();
    if (App.isGuest && App.state && myClaimedSeat() === null) {
      setTimeout(() => openGuestSeatModal(), 160);
    }
    return true;
  } catch (err) {
    if (err && err.code === "room_not_found") {
      removeRecentRoom(code);
      renderLobby();
    }
    toast(err.message || String(err), true);
    return false;
  } finally {
    App.busy = false;
  }
}

export function leaveCloudRoom() {
  disconnectSSE();
  clearAnimTimers();
  App.roomCode = "";
  App.hostToken = "";
  App.seatToken = "";
  App.claimedSeat = null;
  App.state = null;
  App.events = [];
  App.actions = null;
  App.seats = [];
  App.gameId = null;
  App.isHost = true;
  App.isGuest = false;
  setUrlRoomParam("");
  render();
}

export function newGameFlow() {
  if (App.state && App.state.phase !== "game_over") {
    confirmDialog(t("ui", "new_game"), t("ui", "confirm_new_game"), () => {
      clearAnimTimers();
      App.state = null; App.events = []; App.actions = null; App.lastSeq = 0;
      resetSetupPlayers();
      render();
    });
  } else {
    clearAnimTimers();
    App.state = null; App.events = []; App.actions = null; App.lastSeq = 0;
    resetSetupPlayers();
    render();
  }
}

export async function refreshState() {
  try {
    const payload = await api("/api/state");
    if (payload.ok === false) throw new Error(errorText(payload.code, payload.message));
    App.lastSeq = 0;
    applyPayload(payload, false);
  } catch (err) {
    toast(errorText(null, err.message), true);
  }
}


export function initDarkMode() {
  try {
    App.darkMode = localStorage.getItem("monopoly.dark_mode") === "1";
  } catch (_) {
    App.darkMode = false;
  }
  document.documentElement.dataset.theme = App.darkMode ? "dark" : "light";
}

export function toggleDarkMode() {
  App.darkMode = !App.darkMode;
  try { localStorage.setItem("monopoly.dark_mode", App.darkMode ? "1" : "0"); } catch (_) {}
  document.documentElement.dataset.theme = App.darkMode ? "dark" : "light";
  applyChrome();
}


export function startTurnTimerLoop() {
  if (App.turnTimerInterval) return;
  App.turnTimerInterval = setInterval(updateTurnTimerDisplay, 500);
}

export function updateTurnTimerDisplay() {
  const pill = $("#turn-timer-pill");
  if (!pill) return;
  const st = App.state;
  if (!st || st.phase === "game_over" || !App.turnDeadline || !(st.turn_timer > 0)) {
    pill.classList.add("hidden");
    pill.classList.remove("urgent");
    return;
  }
  const nowServer = Date.now() + (App.clockOffset || 0);
  const remSec = Math.max(0, Math.ceil((App.turnDeadline - nowServer) / 1000));
  pill.classList.remove("hidden");
  pill.textContent = "⏱️ " + remSec + "s";
  pill.classList.toggle("urgent", remSec <= 10);

  if (isActionAllowedForMe()) {
    if (remSec > 0 && remSec <= 5 && App.lastTickSec !== remSec) {
      App.lastTickSec = remSec;
      Sound.tick();
    }
  }
  // Server watchdog is authoritative for timeouts (prevents client/server double-action races).
  // If countdown has been at 0s for >2.5s without a server push, gently pull latest state.
  const overdueMs = nowServer - App.turnDeadline;
  if (overdueMs > 2500 && !App.busy && App.autoActedVersion !== st.version) {
    App.autoActedVersion = st.version;
    syncLatestStateFromServer();
  }
}

export function autoActOnTimeout() {
  syncLatestStateFromServer();
}

