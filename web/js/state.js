// Shared client state, DOM helpers, constants, and token preferences.
export const App = {
  i18n: null,
  lang: "zh",
  meta: null,
  state: null,          // public state from server
  events: [],           // full event list
  actions: null,        // available_actions
  busy: false,
  lastSeq: 0,
  selectedSpace: null,
  setupPlayers: [],
  setupMode: "standard",
  gameOverModalShown: false,
  sideTab: "overview",  // "overview" | "assets"
  assetsSubTab: "properties", // "properties" | "stocks"
  assetsPlayer: null,   // selected player index in assets tab
  soundEnabled: true,
  animPos: {},          // playerIndex -> visual position during hop animation
  animHiddenPlayer: null,
  animTimers: [],
  diceRolling: false,
  cardQueue: [],
  popupQueue: [],
  eventAutoTimer: null,
  setupTheme: "us",
  prevCash: {},
  cashDeltas: {},
  seats: [],
  seatToken: (typeof localStorage !== "undefined" && localStorage.getItem("monopoly_seat_token")) || "",
  claimedSeat: (typeof localStorage !== "undefined" && localStorage.getItem("monopoly_claimed_seat") !== null) ? Number(localStorage.getItem("monopoly_claimed_seat")) : null,
  lanPollTimer: null,
  cardAutoTimer: null,
  darkMode: false,
  sse: null,
  sseConnected: false,
  turnDeadline: null,
  clockOffset: 0,
  turnTimerInterval: null,
  lastTickSec: null,
  autoActedVersion: -1,
  boardZoom: 1,
  boardPanX: 0,
  boardPanY: 0,
  mobileDrawer: null,
  landingTimer: null,
  lastEmoteSentAt: 0,
  isHost: true,
  isGuest: false,
  cloudMode: false,
  roomCode: "",
  hostToken: "",
  gameId: null,
  sseHasOpened: false,
  syncSeq: 0,
  lastEmoteId: 0,
  seenEmoteIds: new Set(),
  chatMessages: [],
  lastChatId: 0,
  unreadChat: 0,
  tradeHighlight: null, // { offer: Set<number>, request: Set<number> }
  tradePeekActive: false,
  longPollRunning: false,
  longPollHealthy: false,
};

export const $ = (sel) => document.querySelector(sel);
export const $$ = (sel) => Array.from(document.querySelectorAll(sel));
export const el = (tag, attrs, children) => {
  const node = document.createElement(tag);
  if (attrs) for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else if (k === "html") node.innerHTML = v;
    else if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2), v);
    else if (v === true) node.setAttribute(k, "");
    else node.setAttribute(k, String(v));
  }
  if (children) for (const c of [].concat(children)) {
    if (c === null || c === undefined || c === false) continue;
    node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return node;
};

// ---------------------------------------------------------------------------
// Storage keys & Vibrant Palette
// ---------------------------------------------------------------------------
export const LS_LANG = "monopoly.lang";
export const LS_SEEN = "monopoly.seen";
export const LS_SOUND = "monopoly.sound";
export const LS_TOKENS = "monopoly.tokens";

export const VIBRANT_PLAYER_COLORS = ["#ef4444", "#2563eb", "#22c55e", "#f59e0b", "#ec4899", "#8b5cf6"];
export const TOKEN_IDS = ["hat", "car", "cat", "duck", "crown", "rocket"];

export function groupColor(group) {
  const map = {
    brown: "#9E7454",
    lightblue: "#9FD8EE",
    pink: "#D83B8E",
    orange: "#F5931E",
    red: "#E62328",
    yellow: "#FDE101",
    green: "#2BB656",
    darkblue: "#0077C8",
    railroad: "#334155",
    utility: "#0284C7",
  };
  return map[group] || "#cbd5e1";
}

export function loadSavedTokens() {
  try {
    const raw = localStorage.getItem(LS_TOKENS);
    if (raw) {
      const arr = JSON.parse(raw);
      if (Array.isArray(arr)) return arr;
    }
  } catch (e) { /* ignore */ }
  return [...TOKEN_IDS];
}

export function savePlayerTokens(tokens) {
  try { localStorage.setItem(LS_TOKENS, JSON.stringify(tokens)); } catch (e) { /* ignore */ }
}

export function playerTokenId(index) {
  const seat = (App.seats || []).find((x) => x.player === index);
  if (seat && seat.icon && TOKEN_IDS.includes(seat.icon)) return seat.icon;
  const saved = loadSavedTokens();
  const id = saved[index];
  return TOKEN_IDS.includes(id) ? id : TOKEN_IDS[index % TOKEN_IDS.length];
}


export const CELL_EDGE = (() => {
  const map = {};
  for (let i = 0; i <= 10; i++) map[i] = "bottom";
  for (let i = 11; i <= 19; i++) map[i] = "left";
  for (let i = 20; i <= 30; i++) map[i] = "top";
  for (let i = 31; i <= 39; i++) map[i] = "right";
  for (const c of [0, 10, 20, 30]) map[c] = "corner";
  return map;
})();

export const BOARD_SIDES = {
  south: [1, 3, 6, 8, 9],
  west: [11, 13, 14, 16, 18, 19],
  north: [21, 23, 24, 26, 27, 29],
  east: [31, 32, 34, 37, 39],
};

const LS_RECENT_ROOMS = "monopoly.recent_rooms";

export function loadRoomAuth(code) {
  if (!code) return { hostToken: "", seatToken: "", claimedSeat: null };
  try {
    const raw = localStorage.getItem("monopoly.room." + code);
    if (raw) {
      const obj = JSON.parse(raw);
      return {
        hostToken: obj.hostToken || "",
        seatToken: obj.seatToken || "",
        claimedSeat: typeof obj.claimedSeat === "number" ? obj.claimedSeat : null,
      };
    }
  } catch (_) {}
  return { hostToken: "", seatToken: "", claimedSeat: null };
}

export function saveRoomAuth(code, patch) {
  if (!code) return;
  try {
    const cur = loadRoomAuth(code);
    const next = { ...cur, ...patch };
    localStorage.setItem("monopoly.room." + code, JSON.stringify(next));
  } catch (_) {}
}

export function loadRecentRooms() {
  try {
    const raw = localStorage.getItem(LS_RECENT_ROOMS);
    if (raw) {
      const arr = JSON.parse(raw);
      if (Array.isArray(arr)) return arr.filter((x) => x && /^\d{4}$/.test(String(x.code || ""))).slice(0, 5);
    }
  } catch (_) {}
  return [];
}

export function recordRecentRoom(code, isHost) {
  if (!/^\d{4}$/.test(String(code || ""))) return;
  try {
    const list = loadRecentRooms().filter((x) => x.code !== code);
    list.unshift({ code: String(code), isHost: Boolean(isHost), ts: Date.now() });
    localStorage.setItem(LS_RECENT_ROOMS, JSON.stringify(list.slice(0, 5)));
  } catch (_) {}
}

export function removeRecentRoom(code) {
  try {
    const list = loadRecentRooms().filter((x) => x.code !== code);
    localStorage.setItem(LS_RECENT_ROOMS, JSON.stringify(list));
  } catch (_) {}
}

