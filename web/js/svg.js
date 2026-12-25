// Vector SVG artwork for player tokens, buildings, and board space icons.
export function tokenSvg(tokenId) {
  const svgs = {
    hat: `<svg viewBox="0 0 32 32" fill="none"><path d="M9 21V11c0-2 1.5-3 3.5-3h7c2 0 3.5 1 3.5 3v10" fill="#ffffff" stroke="#1e293b" stroke-width="2.4" stroke-linejoin="round"/><rect x="5" y="20" width="22" height="4.5" rx="2.2" fill="#ffffff" stroke="#1e293b" stroke-width="2.4"/><path d="M9 17h14" stroke="#facc15" stroke-width="3"/></svg>`,
    car: `<svg viewBox="0 0 32 32" fill="none"><path d="M6 19l2.5-7.5A3 3 0 0 1 11.4 9.5h9.2a3 3 0 0 1 2.9 2L26 19v5H6v-5z" fill="#ffffff" stroke="#1e293b" stroke-width="2.3" stroke-linejoin="round"/><circle cx="10.5" cy="23.5" r="2.6" fill="#fde047" stroke="#1e293b" stroke-width="2"/><circle cx="21.5" cy="23.5" r="2.6" fill="#fde047" stroke="#1e293b" stroke-width="2"/><path d="M10.5 14h11" stroke="#38bdf8" stroke-width="2.4" stroke-linecap="round"/></svg>`,
    cat: `<svg viewBox="0 0 32 32" fill="none"><path d="M8 14l1.5-6.5 5 3.5h3l5-3.5L24 14c1.5 1.8 2 4 1.5 6.5-.8 3.6-4.4 5.5-9.5 5.5s-8.7-1.9-9.5-5.5C6 18 6.5 15.8 8 14z" fill="#ffffff" stroke="#1e293b" stroke-width="2.3" stroke-linejoin="round"/><circle cx="12.5" cy="17.5" r="1.5" fill="#1e293b"/><circle cx="19.5" cy="17.5" r="1.5" fill="#1e293b"/><path d="M14.5 20.5q1.5 1.5 3 0" stroke="#ec4899" stroke-width="2" stroke-linecap="round"/></svg>`,
    duck: `<svg viewBox="0 0 32 32" fill="none"><path d="M9 19c0-5 3.5-9 8-9 3.6 0 6.5 2.5 6.5 6 0 1.4-.4 2.5-1.2 3.5H26c-.5 4.2-4 6.5-9 6.5-5 0-8-2.5-8-7z" fill="#fef08a" stroke="#1e293b" stroke-width="2.3" stroke-linejoin="round"/><path d="M22.5 14.5h4.5l-2 2.5h-3z" fill="#f97316" stroke="#1e293b" stroke-width="1.8" stroke-linejoin="round"/><circle cx="18.5" cy="13.8" r="1.5" fill="#1e293b"/></svg>`,
    crown: `<svg viewBox="0 0 32 32" fill="none"><path d="M5 23L7.5 10l5.5 5 3-7 3 7 5.5-5L27 23H5z" fill="#fde047" stroke="#1e293b" stroke-width="2.3" stroke-linejoin="round"/><rect x="6" y="23" width="20" height="3.2" rx="1.5" fill="#ffffff" stroke="#1e293b" stroke-width="2"/></svg>`,
    rocket: `<svg viewBox="0 0 32 32" fill="none"><path d="M16 5c4.5 3 6.5 8 6.5 14l-3.5 3.5h-6L9.5 19C9.5 13 11.5 8 16 5z" fill="#ffffff" stroke="#1e293b" stroke-width="2.3" stroke-linejoin="round"/><circle cx="16" cy="14" r="2.5" fill="#38bdf8" stroke="#1e293b" stroke-width="1.8"/><path d="M9.5 18l-3.5 3.5h4.5M22.5 18l3.5 3.5h-4.5" stroke="#1e293b" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/><path d="M14 23l2 4.5 2-4.5" fill="#f97316" stroke="#1e293b" stroke-width="1.8" stroke-linejoin="round"/></svg>`,
  };
  return svgs[tokenId] || svgs.hat;
}

export function buildingSvg(color, isHotel) {
  if (isHotel) {
    return `<svg class="bld-svg hotel" viewBox="0 0 36 36" fill="none"><rect x="6" y="11" width="24" height="20" rx="2.5" fill="#DC2626" stroke="#1E293B" stroke-width="2.2"/><path d="M4 12L18 4l14 8H4z" fill="#F59E0B" stroke="#1E293B" stroke-width="2.2" stroke-linejoin="round"/><rect x="9.5" y="15" width="4.5" height="4.5" rx="0.9" fill="#FEF08A" stroke="#1E293B" stroke-width="1.3"/><rect x="22" y="15" width="4.5" height="4.5" rx="0.9" fill="#FEF08A" stroke="#1E293B" stroke-width="1.3"/><rect x="15.7" y="15" width="4.6" height="4.5" rx="0.9" fill="#FEF08A" stroke="#1E293B" stroke-width="1.3"/><path d="M14.5 31v-7a3.5 3.5 0 0 1 7 0v7" fill="#FFFBEB" stroke="#1E293B" stroke-width="1.8"/><circle cx="18" cy="7.5" r="2.2" fill="#FEF08A" stroke="#1E293B" stroke-width="1.2"/><rect x="4" y="30" width="28" height="2.6" rx="1.3" fill="${color}" stroke="#1E293B" stroke-width="1.2"/></svg>`;
  }
  return `<svg class="bld-svg" viewBox="0 0 30 30" fill="none"><rect x="19.5" y="6.5" width="3.6" height="6" rx="0.8" fill="#94A3B8" stroke="#1E293B" stroke-width="1.6"/><path d="M6 14h18v11.5a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 6 25.5V14z" fill="#FFFDF7" stroke="#1E293B" stroke-width="2.1" stroke-linejoin="round"/><path d="M3.5 14.5L15 5l11.5 9.5H3.5z" fill="${color}" stroke="#1E293B" stroke-width="2.1" stroke-linejoin="round"/><path d="M9.5 11.5L15 7.2l5.5 4.3" stroke="rgba(255,255,255,0.55)" stroke-width="1.4" stroke-linecap="round"/><rect x="9" y="17.5" width="4.8" height="4.5" rx="0.9" fill="#FDE047" stroke="#1E293B" stroke-width="1.4"/><rect x="16.2" y="18.2" width="4.8" height="8.8" rx="0.9" fill="${color}" stroke="#1E293B" stroke-width="1.5"/></svg>`;
}

export function spaceSvgIcon(sp) {
  if (sp.index === 0) {
    return `<svg viewBox="0 0 64 64" fill="none"><rect x="6" y="10" width="52" height="24" rx="8" fill="#ef4444" stroke="#1e293b" stroke-width="3"/><text x="32" y="28" text-anchor="middle" fill="#ffffff" font-size="18" font-weight="900" font-family="sans-serif">GO</text><path d="M48 46H16m0 0l9-8m-9 8l9 8" stroke="#ef4444" stroke-width="5.5" stroke-linecap="round" stroke-linejoin="round"/><path d="M48 46H16m0 0l9-8m-9 8l9 8" stroke="#1e293b" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
  }
  if (sp.index === 10) {
    return `<svg viewBox="0 0 64 64" fill="none"><rect x="14" y="8" width="42" height="42" rx="8" fill="#fb923c" stroke="#1e293b" stroke-width="3"/><circle cx="35" cy="27" r="9" fill="#fef08a" stroke="#1e293b" stroke-width="2.5"/><circle cx="32" cy="26" r="1.5" fill="#1e293b"/><circle cx="38" cy="26" r="1.5" fill="#1e293b"/><path d="M32 31h6" stroke="#1e293b" stroke-width="2" stroke-linecap="round"/><path d="M23 10v38M31 10v38M39 10v38M47 10v38" stroke="#1e293b" stroke-width="3"/></svg>`;
  }
  if (sp.index === 20) {
    return `<svg viewBox="0 0 64 64" fill="none"><path d="M12 38l5-14a5 5 0 0 1 4.7-3.4h20.6A5 5 0 0 1 47 24l5 14v10H12V38z" fill="#ef4444" stroke="#1e293b" stroke-width="3" stroke-linejoin="round"/><rect x="19" y="25" width="26" height="9" rx="3" fill="#bae6fd" stroke="#1e293b" stroke-width="2.4"/><circle cx="20" cy="48" r="5.5" fill="#facc15" stroke="#1e293b" stroke-width="3"/><circle cx="44" cy="48" r="5.5" fill="#facc15" stroke="#1e293b" stroke-width="3"/></svg>`;
  }
  if (sp.index === 30) {
    return `<svg viewBox="0 0 64 64" fill="none"><circle cx="32" cy="36" r="16" fill="#fde68a" stroke="#1e293b" stroke-width="3"/><path d="M16 28c0-9 7-15 16-15s16 6 16 15H16z" fill="#2563eb" stroke="#1e293b" stroke-width="3" stroke-linejoin="round"/><rect x="13" y="25" width="38" height="5" rx="2.5" fill="#1d4ed8" stroke="#1e293b" stroke-width="2.6"/><circle cx="32" cy="20" r="3.2" fill="#facc15" stroke="#1e293b" stroke-width="2"/><circle cx="26" cy="36" r="2.2" fill="#1e293b"/><circle cx="38" cy="36" r="2.2" fill="#1e293b"/><path d="M27 44c2.5-2 7.5-2 10 0" stroke="#1e293b" stroke-width="2.6" stroke-linecap="round"/></svg>`;
  }
  if (sp.kind === "railroad") {
    return `<svg viewBox="0 0 48 48" fill="none"><rect x="10" y="16" width="24" height="16" rx="4" fill="#334155" stroke="#1e293b" stroke-width="2.8"/><rect x="14" y="9" width="8" height="8" rx="2" fill="#ef4444" stroke="#1e293b" stroke-width="2.5"/><path d="M34 21h6l3 11h-9V21z" fill="#f97316" stroke="#1e293b" stroke-width="2.6" stroke-linejoin="round"/><circle cx="16" cy="34" r="4.5" fill="#facc15" stroke="#1e293b" stroke-width="2.5"/><circle cx="30" cy="34" r="4.5" fill="#facc15" stroke="#1e293b" stroke-width="2.5"/><rect x="24" y="20" width="6" height="5" rx="1" fill="#bae6fd"/></svg>`;
  }
  if (sp.kind === "chance") {
    return `<svg viewBox="0 0 48 48" fill="none"><path d="M16 17c0-4.8 3.6-8 8.5-8 4.8 0 8.5 3 8.5 7.4 0 3.6-2 5.4-5 7-2.2 1.2-3.5 2.4-3.5 5.1v1.5" stroke="#f97316" stroke-width="7.5" stroke-linecap="round"/><path d="M16 17c0-4.8 3.6-8 8.5-8 4.8 0 8.5 3 8.5 7.4 0 3.6-2 5.4-5 7-2.2 1.2-3.5 2.4-3.5 5.1v1.5" stroke="#1e293b" stroke-width="2.2" stroke-linecap="round"/><circle cx="24.5" cy="37.5" r="4" fill="#facc15" stroke="#1e293b" stroke-width="2.4"/></svg>`;
  }
  if (sp.kind === "community") {
    return `<svg viewBox="0 0 48 48" fill="none"><rect x="8" y="20" width="32" height="19" rx="4" fill="#3b82f6" stroke="#1e293b" stroke-width="2.8"/><path d="M8 21l4-9h24l4 9H8z" fill="#60a5fa" stroke="#1e293b" stroke-width="2.8" stroke-linejoin="round"/><rect x="20" y="24" width="8" height="7" rx="2" fill="#facc15" stroke="#1e293b" stroke-width="2.2"/><circle cx="24" cy="14" r="3.5" fill="#fde047" stroke="#1e293b" stroke-width="2"/></svg>`;
  }
  if (sp.kind === "utility" && sp.index === 12) {
    return `<svg viewBox="0 0 48 48" fill="none"><path d="M24 8c-7 0-12 5-12 11.5 0 4.5 2.5 7.5 5 10.5h14c2.5-3 5-6 5-10.5C36 13 31 8 24 8z" fill="#fde047" stroke="#1e293b" stroke-width="2.8" stroke-linejoin="round"/><rect x="18" y="30" width="12" height="5" rx="2" fill="#94a3b8" stroke="#1e293b" stroke-width="2.4"/><rect x="20" y="35" width="8" height="4" rx="2" fill="#64748b" stroke="#1e293b" stroke-width="2.2"/><path d="M24 14v8m-4-4h8" stroke="#f97316" stroke-width="2.5" stroke-linecap="round"/></svg>`;
  }
  if (sp.kind === "utility") {
    return `<svg viewBox="0 0 48 48" fill="none"><path d="M10 22h18a8 8 0 0 1 8 8v3h-6v-3a2 2 0 0 0-2-2H10v-6z" fill="#94a3b8" stroke="#1e293b" stroke-width="2.6" stroke-linejoin="round"/><path d="M18 14h12M24 14v8" stroke="#1e293b" stroke-width="3.2" stroke-linecap="round"/><path d="M33 35c0 0 5 5.2 5 8a5 5 0 0 1-10 0c0-2.8 5-8 5-8z" fill="#38bdf8" stroke="#1e293b" stroke-width="2.2"/></svg>`;
  }
  if (sp.kind === "income_tax") {
    return `<svg viewBox="0 0 48 48" fill="none"><path d="M15 16h18l5 22H10l5-22z" fill="#facc15" stroke="#1e293b" stroke-width="2.8" stroke-linejoin="round"/><path d="M18 16l-3-6h18l-3 6" fill="#fde047" stroke="#1e293b" stroke-width="2.6" stroke-linejoin="round"/><text x="24" y="33" text-anchor="middle" fill="#1e293b" font-size="16" font-weight="900" font-family="sans-serif">$</text></svg>`;
  }
  if (sp.kind === "luxury_tax") {
    return `<svg viewBox="0 0 48 48" fill="none"><circle cx="24" cy="29" r="11" stroke="#facc15" stroke-width="5"/><circle cx="24" cy="29" r="11" stroke="#1e293b" stroke-width="2.2"/><path d="M17 15l4-6h6l4 6-7 7-7-7z" fill="#38bdf8" stroke="#1e293b" stroke-width="2.4" stroke-linejoin="round"/></svg>`;
  }
  return "";
}

