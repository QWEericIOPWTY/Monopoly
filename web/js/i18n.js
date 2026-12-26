// Localization helpers (zh/en/ru), theme-aware space & card names, and error text.
import { App, $, el, LS_LANG, LS_SEEN } from "./state.js";
import { render } from "../app.js";

export function tRaw(section, key, lang) {
  const L = lang || App.lang;
  if (section === "spaces" && App.state && App.state.theme && App.state.theme !== "us") {
    const themeMap = App.i18n && App.i18n.themes && App.i18n.themes[App.state.theme];
    if (themeMap && themeMap[key]) {
      const te = themeMap[key];
      return te[L] || te[App.i18n.default_language] || te.zh || key;
    }
  }
  const dict = App.i18n && App.i18n[section];
  if (!dict) return key;
  const entry = dict[key];
  if (!entry) return key;
  if (typeof entry === "string") return entry;
  if (Array.isArray(entry)) return entry.join(", ");
  return entry[L] || entry[App.i18n.default_language] || entry.zh || key;
}

export function fmtStr(template, params, lang) {
  let text = template;
  if (params) {
    for (const [k, v] of Object.entries(params)) {
      let val = v;
      if (v && typeof v === "object" && ("ru" in v || "zh" in v)) {
        val = v[lang] !== undefined ? v[lang] : (v.zh || v.ru || "");
      }
      text = text.split("{" + k + "}").join(val === null || val === undefined ? "" : String(val));
    }
  }
  return text;
}

export function t(section, key, lang) {
  const L = lang || App.lang;
  const dict = App.i18n && App.i18n[section];
  if (!dict) return key;
  const entry = dict[key];
  if (!entry) return key;
  if (typeof entry === "string") return entry;
  if (Array.isArray(entry)) return entry.join(", ");
  return entry[L] || entry[App.i18n.default_language] || entry.zh || key;
}

export function tf(section, key, params, lang) {
  const L = lang || App.lang;
  return fmtStr(tRaw(section, key, L), params, L);
}

export function biParts(section, key, params) {
  return { primary: fmtStr(tRaw(section, key, App.lang), params, App.lang), secondary: null };
}

export function setBilingual(node, section, key, params, alignLeft) {
  const parts = biParts(section, key, params);
  node.innerHTML = "";
  if (parts.secondary) {
    node.append(el("span", { class: "bi-stack" + (alignLeft ? " left" : "") }, [
      el("span", { class: "bi-primary", text: parts.primary }),
      el("span", { class: "bi-secondary", text: parts.secondary }),
    ]));
  } else {
    node.textContent = parts.primary;
  }
}

const CARD_TARGET_SPACE = {
  ch_illinois: 24,
  ch_stcharles: 11,
  ch_reading: 5,
  ch_boardwalk: 39,
};

export function spacePair(i) { return { ru: tRaw("spaces", String(i), "ru"), zh: tRaw("spaces", String(i), "zh"), en: tRaw("spaces", String(i), "en") }; }
export function spaceName(i, lang) { return tRaw("spaces", String(i), lang || App.lang); }
export function groupName(g) { return t("groups", g); }
export function sideName(side, lang) { return tRaw("sides", String(side || ""), lang || App.lang); }
export function playerName(idx) {
  const p = App.state && App.state.players && App.state.players[idx];
  return p ? p.name : "#" + idx;
}
const CARD_DEFAULT_AMOUNT = {
  ch_dividend: 50,
  ch_speeding: 40,
  ch_chairman: 40,
  ch_loan: 150,
  cc_bank_error: 200,
  cc_doctor: 60,
  cc_stock: 50,
  cc_holiday: 100,
  cc_tax_refund: 50,
  cc_birthday: 30,
  cc_life_insurance: 100,
  cc_hospital: 100,
  cc_school: 60,
  cc_consultancy: 50,
  cc_beauty: 50,
  cc_inherit: 100,
};

export function cardText(cardId, lang, amount) {
  const L = lang || App.lang;
  const tpl = t("cards", cardId, L);
  const vars = {};
  if (cardId in CARD_TARGET_SPACE) {
    vars.space = spaceName(CARD_TARGET_SPACE[cardId], L);
  }
  const amt = (amount !== undefined && amount !== null) ? amount : CARD_DEFAULT_AMOUNT[cardId];
  if (amt !== undefined) {
    vars.amount = String(amt);
  }
  return Object.keys(vars).length ? fmtStr(tpl, vars, L) : tpl;
}
export function worldEventText(evId, field, params, lang) {
  const L = lang || App.lang;
  const dict = App.i18n && App.i18n.world_events && App.i18n.world_events[evId];
  const entry = dict && dict[field];
  if (!entry) return evId || "";
  const tpl = entry[L] || entry[App.i18n.default_language] || entry.zh || evId;
  return fmtStr(tpl, params, L);
}
export function worldEventPair(evId) {
  return {
    zh: worldEventText(evId, "name", null, "zh"),
    en: worldEventText(evId, "name", null, "en"),
    ru: worldEventText(evId, "name", null, "ru"),
  };
}
export function stockName(stockId, lang) {
  const L = lang || App.lang;
  const theme = (App.state && App.state.theme) || "us";
  const dict = App.i18n && App.i18n.stocks && App.i18n.stocks[stockId];
  const entry = dict && (dict[theme] || dict.us);
  if (!entry) return stockId || "";
  return entry[L] || entry[App.i18n.default_language] || entry.zh || stockId;
}
export function stockPair(stockId) {
  return {
    zh: stockName(stockId, "zh"),
    en: stockName(stockId, "en"),
    ru: stockName(stockId, "ru"),
  };
}


export function errorText(code, fallback) {
  if (code) {
    const key = "error_" + code;
    const dict = App.i18n && App.i18n.ui;
    if (dict && dict[key]) return t("ui", key);
  }
  if (fallback) return fallback;
  return tf("ui", "error_generic", { message: code || "" });
}


export function detectLang() {
  let saved = null;
  try { saved = localStorage.getItem(LS_LANG); } catch (e) { /* ignore */ }
  if (saved && App.i18n && App.i18n.languages.includes(saved)) return saved;
  const nav = (typeof navigator !== "undefined" && (navigator.language || (navigator.languages && navigator.languages[0]))) || "";
  const lower = String(nav).toLowerCase();
  if (lower.startsWith("ru") && App.i18n && App.i18n.languages.includes("ru")) return "ru";
  if (lower.startsWith("en") && App.i18n && App.i18n.languages.includes("en")) return "en";
  if (lower.startsWith("zh") && App.i18n && App.i18n.languages.includes("zh")) return "zh";
  if (App.i18n) return App.i18n.default_language || "zh";
  return "zh";
}

export function saveGameSeen(state) {
  try { localStorage.setItem(LS_SEEN, JSON.stringify({ id: state.round_number + "-" + state.starting_cash, seq: App.lastSeq })); } catch (e) { /* ignore */ }
}

export function setLang(lang) {
  App.lang = lang;
  try { localStorage.setItem(LS_LANG, lang); } catch (e) { /* ignore */ }
  document.documentElement.lang = lang === "zh" ? "zh-CN" : lang;
  $("#lang-select").value = lang;
  render();
}


export function pairOf(section, key) {
  return { ru: tRaw(section, key, "ru"), zh: tRaw(section, key, "zh"), en: tRaw(section, key, "en") };
}

