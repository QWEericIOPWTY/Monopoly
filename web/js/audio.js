// Web Audio API sound effects synthesizer.
import { App, LS_SOUND } from "./state.js";
import { applyChrome } from "./setup.js";

export const Sound = (() => {
  let ctx = null;
  function getCtx() {
    if (!App.soundEnabled) return null;
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return null;
    if (!ctx) ctx = new AudioCtx();
    if (ctx.state === "suspended") ctx.resume().catch(() => {});
    return ctx;
  }
  function tone(freq, dur, type, vol, delay) {
    const c = getCtx();
    if (!c) return;
    const t0 = c.currentTime + (delay || 0);
    const osc = c.createOscillator();
    const gain = c.createGain();
    osc.type = type || "triangle";
    osc.frequency.setValueAtTime(freq, t0);
    gain.gain.setValueAtTime(0.0001, t0);
    gain.gain.exponentialRampToValueAtTime(vol || 0.08, t0 + 0.015);
    gain.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
    osc.connect(gain);
    gain.connect(c.destination);
    osc.start(t0);
    osc.stop(t0 + dur + 0.02);
  }
  return {
    roll() {
      [260, 340, 290, 420, 360].forEach((f, i) => tone(f, 0.055, "square", 0.035, i * 0.055));
    },
    hop() {
      tone(520, 0.06, "triangle", 0.06, 0);
    },
    buy() {
      tone(523.25, 0.1, "triangle", 0.08, 0);
      tone(659.25, 0.1, "triangle", 0.08, 0.08);
      tone(783.99, 0.16, "triangle", 0.09, 0.16);
    },
    build() {
      tone(392, 0.08, "triangle", 0.07, 0);
      tone(587.33, 0.14, "triangle", 0.08, 0.07);
    },
    moneyUp() {
      tone(660, 0.09, "sine", 0.07, 0);
      tone(880, 0.14, "sine", 0.08, 0.07);
    },
    moneyDown() {
      tone(330, 0.1, "triangle", 0.07, 0);
      tone(246.94, 0.14, "triangle", 0.07, 0.08);
    },
    card() {
      tone(440, 0.07, "sine", 0.06, 0);
      tone(554.37, 0.08, "sine", 0.07, 0.06);
      tone(659.25, 0.12, "sine", 0.07, 0.12);
    },
    jail() {
      tone(220, 0.16, "sawtooth", 0.055, 0);
      tone(164.81, 0.24, "sawtooth", 0.055, 0.15);
    },
    win() {
      [523.25, 659.25, 783.99, 1046.5].forEach((f, i) => tone(f, 0.22, "triangle", 0.09, i * 0.1));
    },
    yourTurn() {
      tone(587.33, 0.09, "sine", 0.09, 0);
      tone(880.0, 0.11, "sine", 0.1, 0.09);
      tone(1174.66, 0.18, "triangle", 0.09, 0.18);
    },
    emote() {
      tone(740, 0.06, "sine", 0.055, 0);
      tone(987.77, 0.08, "sine", 0.055, 0.05);
    },
    tick() {
      tone(880, 0.04, "sine", 0.04, 0);
    },
    worldEvent(isWarning) {
      if (isWarning) {
        tone(659.25, 0.08, "triangle", 0.075, 0);
        tone(880.0, 0.14, "triangle", 0.08, 0.09);
      } else {
        tone(392.0, 0.11, "triangle", 0.09, 0);
        tone(523.25, 0.12, "triangle", 0.09, 0.1);
        tone(783.99, 0.22, "sine", 0.1, 0.2);
      }
    },
  };
})();

export function loadSoundPref() {
  try {
    const v = localStorage.getItem(LS_SOUND);
    if (v === "0") return false;
  } catch (e) { /* ignore */ }
  return true;
}

export function toggleSound() {
  App.soundEnabled = !App.soundEnabled;
  try { localStorage.setItem(LS_SOUND, App.soundEnabled ? "1" : "0"); } catch (e) { /* ignore */ }
  if (App.soundEnabled) Sound.hop();
  applyChrome();
}

