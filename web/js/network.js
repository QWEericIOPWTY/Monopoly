// HTTP API, Toast notifications, SSE live stream, fallback long-poll, and emotes.
import { App, $, $$, saveRoomAuth } from "./state.js";
import { t, tf, errorText } from "./i18n.js";
import { updateBoard } from "./board.js";
import { myClaimedSeat, renderPlayers, renderCenter, renderSpectatorBar, renderChat, showChatPopup, updateChatBadges } from "./panels.js";
import { spawnFloatingEmote } from "./effects.js";
import { refreshState } from "./setup.js";
import { applyPayload } from "../app.js";

let toastTimer = null;
export function toast(message, isError) {
  const box = $("#toast");
  box.textContent = message;
  box.className = "toast" + (isError ? " error" : "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(hideToast, isError ? 5000 : 3000);
}
export function hideToast() { $("#toast").className = "toast hidden"; }


export async function api(path, options) {
  const opts = { cache: "no-store", ...(options || {}) };
  const hdrs = { ...(opts.headers || {}) };
  if (App.seatToken) hdrs["X-Seat-Token"] = App.seatToken;
  if (App.roomCode) hdrs["X-Room-Code"] = App.roomCode;
  if (App.hostToken) hdrs["X-Host-Token"] = App.hostToken;
  opts.headers = hdrs;
  const res = await fetch(path, opts);
  if (!res.ok) {
    let payload = null;
    try { payload = await res.json(); } catch (e) { /* ignore */ }
    if (payload && payload.code) {
      const err = new Error(errorText(payload.code, payload.message));
      err.code = payload.code;
      err.status = res.status;
      throw err;
    }
    const err = new Error(tf("ui", "error_generic", { message: "HTTP " + res.status }));
    err.status = res.status;
    throw err;
  }
  return res.json();
}

export async function postAction(body) {
  if (App.busy || !App.state) return;
  App.busy = true;
  setBusyUI();
  try {
    const payload = await api("/api/action", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(Object.assign({ state_version: App.state.version }, body)),
    });
    if (payload.ok === false) throw new Error(errorText(payload.code, payload.message));
    const curVer = App.state ? App.state.version : -1;
    const nextVer = payload.state ? payload.state.version : -1;
    if (nextVer !== curVer) {
      applyPayload(payload, true);
    } else if (Array.isArray(payload.seats)) {
      App.seats = payload.seats;
      updateLanButtonState();
    }
  } catch (err) {
    toast(err.message || String(err), true);
    if (String(err.message || "").includes(t("ui", "error_stale_state"))) await refreshState();
  } finally {
    App.busy = false;
    setBusyUI();
  }
}

export function setBusyUI() {
  for (const b of $$("#primary-actions button, .perm-btns button, .modal-actions button, .asset-actions button")) {
    b.disabled = App.busy || b.dataset.locked === "1";
  }
}


export function syncMySeatFromPayload(payload) {
  if (!payload || !("my_seat" in payload)) return;
  if (typeof payload.my_seat === "number") {
    App.claimedSeat = payload.my_seat;
    if (App.cloudMode && App.roomCode) {
      saveRoomAuth(App.roomCode, { claimedSeat: payload.my_seat, seatToken: App.seatToken });
    } else {
      try { localStorage.setItem("monopoly_claimed_seat", String(payload.my_seat)); } catch (_) {}
    }
  } else {
    App.claimedSeat = null;
    if (App.cloudMode && App.roomCode) {
      saveRoomAuth(App.roomCode, { claimedSeat: null });
    } else {
      try { localStorage.removeItem("monopoly_claimed_seat"); } catch (_) {}
    }
  }
}

export function updateHostGuestFlags(payload) {
  if (payload && typeof payload.is_host === "boolean") {
    App.isHost = payload.is_host;
  }
  syncMySeatFromPayload(payload);
  if (App.cloudMode) {
    App.isGuest = App.isHost === false;
  } else {
    const hasJoinParam = typeof window !== "undefined" && window.location && window.location.search.includes("join=1");
    App.isGuest = hasJoinParam || App.isHost === false;
  }
}


export function updateLanButtonState() {
  const btn = $("#btn-lan");
  if (!btn) return;
  const anyClaimed = (App.seats || []).some((s) => s.claimed);
  btn.classList.toggle("sync-active", anyClaimed || Boolean(App.longPollRunning) || Boolean(App.sseConnected));
  if (anyClaimed && !App.longPollRunning) startLanPolling();
}

export function updateConnPill() {
  const pill = $("#conn-pill");
  if (!pill || !App.i18n) return;
  const show = Boolean(App.isGuest || App.sseHasOpened || (App.seats || []).some((s) => s.claimed));
  pill.classList.toggle("hidden", !show);
  if (!show) return;
  if (App.sseConnected || App.longPollHealthy) {
    pill.classList.remove("reconnecting");
    pill.textContent = t("ui", "conn_live");
  } else {
    pill.classList.add("reconnecting");
    pill.textContent = t("ui", "conn_reconnecting");
  }
}


export async function syncLatestStateFromServer() {
  if (App.busy) return;
  if (App.cloudMode && !App.roomCode) return;
  try {
    const ver = App.state ? App.state.version : -1;
    const url = ver >= 0 ? ("/api/state?since=" + encodeURIComponent(ver)) : "/api/state";
    const payload = await api(url);
    if (!payload || payload.ok === false) return;
    updateHostGuestFlags(payload);
    if (Array.isArray(payload.seats)) App.seats = payload.seats;
    const gameChanged = Boolean(payload.game_id && App.gameId && payload.game_id !== App.gameId);
    if (payload.unchanged && !gameChanged) {
      updateLanButtonState();
      renderSpectatorBar();
      return;
    }
    if (gameChanged || (!App.state && payload.state) || (payload.state && payload.state.version !== ver)) {
      applyPayload(payload, true);
    } else {
      updateLanButtonState();
      renderPlayers();
      renderCenter();
    }
  } catch (_) {}
}

export function disconnectSSE() {
  if (App.sse) {
    try { App.sse.close(); } catch (_) {}
    App.sse = null;
  }
  App.sseConnected = false;
  App.sseHasOpened = false;
  updateConnPill();
}

export function reconnectSSE() {
  if (App.sse) {
    try { App.sse.close(); } catch (_) {}
    App.sse = null;
  }
  App.sseConnected = false;
  connectSSE();
}

export function connectSSE() {
  if (typeof EventSource === "undefined") return;
  if (App.cloudMode && !App.roomCode) return;
  if (App.sse) return;
  try {
    const qs = [];
    if (App.roomCode) qs.push("room=" + encodeURIComponent(App.roomCode));
    if (App.seatToken) qs.push("token=" + encodeURIComponent(App.seatToken));
    const sseUrl = "/api/events" + (qs.length ? "?" + qs.join("&") : "");
    const es = new EventSource(sseUrl);
    App.sse = es;
    es.onopen = () => {
      const wasOpened = App.sseHasOpened;
      App.sseConnected = true;
      App.sseHasOpened = true;
      updateConnPill();
      updateLanButtonState();
      if (wasOpened) {
        syncLatestStateFromServer();
      }
    };
    es.addEventListener("state", (evt) => {
      try {
        const data = JSON.parse(evt.data);
        if (!data || data.ok === false) return;
        const curVer = App.state ? App.state.version : -1;
        const nextVer = data.state ? data.state.version : -1;
        const gameChanged = Boolean(data.game_id && App.gameId && data.game_id !== App.gameId);
        const seatsChanged = JSON.stringify(data.seats || []) !== JSON.stringify(App.seats || []);
        if (nextVer !== curVer || gameChanged || (!App.state && data.state)) {
          applyPayload(data, true);
        } else if (seatsChanged) {
          App.seats = data.seats || [];
          updateLanButtonState();
          renderSpectatorBar();
          updateBoard();
          renderPlayers();
          renderCenter();
        }
      } catch (_) {}
    });
    es.addEventListener("emote", (evt) => {
      try {
        const item = JSON.parse(evt.data);
        if (item && item.emote) handleIncomingEmote(item);
      } catch (_) {}
    });
    es.addEventListener("chat", (evt) => {
      try {
        const item = JSON.parse(evt.data);
        if (item && item.text) handleIncomingChat(item);
      } catch (_) {}
    });
    es.onerror = () => {
      App.sseConnected = false;
      updateConnPill();
    };
  } catch (_) {
    App.sseConnected = false;
    updateConnPill();
  }
}

export function handleIncomingEmote(item) {
  if (!item || !item.emote) return;
  if (typeof item.id === "number") {
    if (App.seenEmoteIds.has(item.id)) return;
    App.seenEmoteIds.add(item.id);
    if (item.id > App.lastEmoteId) App.lastEmoteId = item.id;
    if (App.seenEmoteIds.size > 60) {
      const first = App.seenEmoteIds.values().next().value;
      App.seenEmoteIds.delete(first);
    }
  }
  spawnFloatingEmote(item);
}

export function syncChatFromList(list, allowPopup) {
  if (!Array.isArray(list)) return;
  const prevLast = App.lastChatId;
  const prevLen = (App.chatMessages || []).length;
  const incoming = [];
  for (const item of list) {
    if (!item || typeof item.id !== "number") continue;
    if (item.id > App.lastChatId) {
      App.lastChatId = item.id;
      if (prevLast > 0 || allowPopup) incoming.push(item);
    }
  }
  const sliced = list.slice(-60);
  const changed = incoming.length > 0 || sliced.length !== prevLen;
  App.chatMessages = sliced;
  if (incoming.length) {
    const vw = window.visualViewport ? window.visualViewport.width : window.innerWidth;
    const chatOpen = vw <= 768 ? (App.mobileDrawer === "chat") : (App.sideTab === "chat");
    if (!chatOpen) {
      App.unreadChat += incoming.length;
      showChatPopup(incoming[incoming.length - 1]);
    }
    updateChatBadges();
  }
  if (changed) renderChat();
}

export function handleIncomingChat(item) {
  if (!item || typeof item.id !== "number") return;
  if (item.id <= App.lastChatId) return;
  App.lastChatId = item.id;
  App.chatMessages.push(item);
  if (App.chatMessages.length > 60) App.chatMessages = App.chatMessages.slice(-60);
  const vw = window.visualViewport ? window.visualViewport.width : window.innerWidth;
  const chatOpen = vw <= 768 ? (App.mobileDrawer === "chat") : (App.sideTab === "chat");
  if (!chatOpen) {
    App.unreadChat += 1;
    showChatPopup(item);
  }
  updateChatBadges();
  renderChat();
}

export async function sendChatMessage(text) {
  const clean = String(text || "").trim();
  if (!clean) return false;
  const seat = myClaimedSeat();
  try {
    const res = await api("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: clean, player: seat !== null ? seat : (App.state ? App.state.current : null) }),
    });
    if (res && res.ok && res.message) {
      handleIncomingChat(res.message);
      return true;
    }
  } catch (err) {
    toast(err.message || String(err), true);
  }
  return false;
}

export async function runLongPollLoop() {
  if (App.longPollRunning) return;
  App.longPollRunning = true;
  while (App.longPollRunning) {
    // Pause long-polling while SSE is healthy, tab is hidden, or user is in Cloud Lobby.
    if (document.hidden || App.sseConnected || (App.cloudMode && !App.roomCode)) {
      await new Promise((r) => setTimeout(r, 450));
      continue;
    }
    try {
      const ver = App.state ? App.state.version : -1;
      const gid = App.gameId || "";
      const url = `/api/state?since=${encodeURIComponent(ver)}&seq=${encodeURIComponent(App.syncSeq)}&game_id=${encodeURIComponent(gid)}&emote_id=${encodeURIComponent(App.lastEmoteId)}&wait=12&_t=${Date.now()}`;
      const payload = await api(url);
      if (payload && payload.ok !== false) {
        App.longPollHealthy = true;
        updateConnPill();
        updateHostGuestFlags(payload);
        if (typeof payload.sync_seq === "number") App.syncSeq = payload.sync_seq;
        if (Array.isArray(payload.new_emotes)) {
          for (const em of payload.new_emotes) handleIncomingEmote(em);
        }
        if (Array.isArray(payload.chat)) {
          syncChatFromList(payload.chat, true);
        }
        const curVer = App.state ? App.state.version : -1;
        const nextVer = payload.state ? payload.state.version : -1;
        const gameChanged = Boolean(payload.game_id && App.gameId && payload.game_id !== App.gameId);
        const seatsChanged = Array.isArray(payload.seats) && JSON.stringify(payload.seats) !== JSON.stringify(App.seats || []);
        if (!payload.unchanged && (nextVer !== curVer || gameChanged || (!App.state && payload.state))) {
          applyPayload(payload, true);
        } else if (seatsChanged) {
          App.seats = payload.seats;
          updateLanButtonState();
          renderSpectatorBar();
          updateBoard();
          renderPlayers();
          renderCenter();
        }
      }
      await new Promise((r) => setTimeout(r, 60));
    } catch (_) {
      App.longPollHealthy = false;
      updateConnPill();
      await new Promise((r) => setTimeout(r, 1500));
    }
  }
}

export function startLanPolling() {
  connectSSE();
  if (!App.longPollRunning) runLongPollLoop();
  const btn = $("#btn-lan");
  if (btn) {
    const anyClaimed = (App.seats || []).some((s) => s.claimed);
    btn.classList.toggle("sync-active", anyClaimed || Boolean(App.longPollRunning) || Boolean(App.sseConnected));
  }
}


export async function sendEmote(emote) {
  const now = Date.now();
  if (now - App.lastEmoteSentAt < 450) return;
  App.lastEmoteSentAt = now;
  const me = myClaimedSeat();
  const player = me !== null ? me : (App.state ? App.state.current : 0);
  try {
    const res = await api("/api/emote", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ emote, player }),
    });
    if (!App.sseConnected && res && res.emote) {
      spawnFloatingEmote(res.emote);
    }
  } catch (_) {}
}

