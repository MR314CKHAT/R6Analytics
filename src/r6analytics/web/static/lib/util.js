// Formatting, colors, routing helpers. Time axis: seconds since action start (prep negative).
import { useEffect, useState } from "../vendor/preact-htm-standalone.module.js";

export const ACTION_CLOCK = 180;
export const PREP_CLOCK = 45;
export const SIDE_COLOR = { Attack: "#ff9d57", Defense: "#4fa8ff" };
export const SIDE_LABEL = { Attack: "Attack", Defense: "Defense" };
export const PLAYER_PALETTE = ["#ff9d57", "#4fa8ff", "#5fd38d", "#ffcc4d", "#c792ea", "#ff6e9c", "#7fe3ff", "#f2a07b", "#9dd14d", "#ff5c5c", "#8ab4ff", "#f7d774"];
export const TAG_LABEL = { ranked: "Ranked", scrim: "Scrim", official: "Official", custom: "Custom", casual: "Casual", other: "Other" };

export function clockLabel(t, estimated = false) {
  if (t === null || t === undefined || Number.isNaN(t)) return "?";
  const prefix = estimated ? "~" : "";
  let secs;
  let tag = "";
  if (t < 0) { secs = Math.round(-t); tag = "Prep "; }
  else if (t > ACTION_CLOCK) { secs = Math.round(ACTION_CLOCK + PREP_CLOCK - t); tag = "Post-plant "; }
  else secs = Math.round(ACTION_CLOCK - t);
  secs = Math.max(0, secs);
  return `${prefix}${tag}${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, "0")}`;
}

export function elapsedLabel(t) {
  if (t === null || t === undefined) return "?";
  const s = Math.round(t);
  const sign = s < 0 ? "-" : "";
  const a = Math.abs(s);
  return `${sign}${Math.floor(a / 60)}:${String(a % 60).padStart(2, "0")}`;
}

export function fmt(n, digits = 0) {
  if (n === null || n === undefined || Number.isNaN(n)) return "–";
  return Number(n).toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

export function pct(part, whole, digits = 0) {
  if (!whole) return "–";
  return fmt((100 * part) / whole, digits) + "%";
}

export function ratio(a, b, digits = 2) {
  if (!b) return a ? "∞" : "–";
  return fmt(a / b, digits);
}

/** Human label of the statistics scope: tags and/or selected matches. */
export function scopeLabel(tags, matchIds) {
  const tagText = tags && tags.length ? tags.map((t) => TAG_LABEL[t] || t).join(", ") : "";
  const count = matchIds ? matchIds.length : 0;
  if (count) return `${count} selected ${count === 1 ? "match" : "matches"}${tagText ? " · " + tagText : ""}`;
  return tagText || "all matches";
}

export function fmtDate(iso) {
  if (!iso) return "–";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("en-GB", { year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });
}

export function fmtDateShort(iso) {
  if (!iso) return "–";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString("en-GB", { year: "2-digit", month: "2-digit", day: "2-digit" });
}

export function sideOf(player) {
  return player && player.side ? SIDE_LABEL[player.side] || player.side : "?";
}

export function colorForPlayer(index) {
  return PLAYER_PALETTE[index % PLAYER_PALETTE.length];
}

export function download(filename, text, type = "text/plain") {
  const blob = new Blob([text], { type });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

export function debounce(fn, ms) {
  let h;
  return (...args) => { clearTimeout(h); h = setTimeout(() => fn(...args), ms); };
}

// --- hash router: "#/path/a/b?x=1"
export function parseHash(hash) {
  const raw = (hash || location.hash || "#/").replace(/^#/, "");
  const [path, qs] = raw.split("?");
  const parts = path.split("/").filter(Boolean);
  const query = Object.fromEntries(new URLSearchParams(qs || ""));
  return { path: "/" + parts.join("/"), parts, query };
}

export function navigate(path, query) {
  const qs = query ? "?" + new URLSearchParams(Object.entries(query).filter(([, v]) => v !== undefined && v !== null && v !== "")) : "";
  location.hash = "#" + path + qs;
}

export function href(path, query) {
  const qs = query ? "?" + new URLSearchParams(Object.entries(query).filter(([, v]) => v !== undefined && v !== null && v !== "")) : "";
  return "#" + path + qs;
}

export function useRoute() {
  const [route, setRoute] = useState(() => parseHash());
  useEffect(() => {
    const on = () => setRoute(parseHash());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return route;
}

// Remembered UI state per key (filters, tabs) - per browser, never shared.
export function usePersisted(key, initial) {
  const [value, setValue] = useState(() => {
    try {
      const raw = localStorage.getItem("r6a:" + key);
      return raw === null ? initial : JSON.parse(raw);
    } catch { return initial; }
  });
  const set = (v) => {
    setValue((prev) => {
      const next = typeof v === "function" ? v(prev) : v;
      try { localStorage.setItem("r6a:" + key, JSON.stringify(next)); } catch { /* ignore */ }
      return next;
    });
  };
  return [value, set];
}

// Async loader hook: {data, error, loading, reload}
export function useAsync(fn, deps) {
  const [state, setState] = useState({ data: null, error: null, loading: true });
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let alive = true;
    setState((s) => ({ ...s, loading: true, error: null }));
    Promise.resolve().then(fn).then(
      (data) => alive && setState({ data, error: null, loading: false }),
      (error) => alive && setState({ data: null, error, loading: false }),
    );
    return () => { alive = false; };
  }, [...deps, tick]);
  return { ...state, reload: () => setTick((t) => t + 1) };
}

export function floorLabel(z, siteZ, step = 3) {
  if (siteZ === null || siteZ === undefined) return `z ${z.toFixed(0)} m`;
  const level = Math.round((z - siteZ) / step);
  if (level === 0) return "site level";
  return `${level > 0 ? "+" : ""}${level} level${Math.abs(level) > 1 ? "s" : ""}`;
}

export function floorBand(z, siteZ, step = 3) {
  return siteZ === null || siteZ === undefined ? Math.round(z / step) : Math.round((z - siteZ) / step);
}

export const ZONES = [[8, "on site"], [18, "near site"], [35, "mid range"], [Infinity, "far away"]];
export function zoneLabel(dist) {
  return ZONES.find(([limit]) => dist < limit)[1];
}

export const EVENT_LABEL = {
  kill: "Kill", death: "Death", downed: "DBNO", revived: "Revived", operator_swap: "Operator swap",
  plant_start: "Plant start", plant_complete: "Plant", disable_start: "Defuse start", disable_complete: "Defuse",
  damage: "Damage", heal: "Heal", shot: "Shot", gadget_deployed: "Gadget placed", gadget_removed: "Gadget removed",
  drone_deployed: "Drone", drone_removed: "Drone lost", wall_hit: "Wall hit", reinforcement: "Reinforcement", round_end: "Round end", marker: "Marker", reload: "Reload",
};
export const EVENT_COLOR = {
  kill: "#ff5c5c", death: "#ff5c5c", downed: "#ffcc4d", revived: "#5fd38d", plant_complete: "#ff7a45", plant_start: "#ff7a45", disable_complete: "#52b8ff", disable_start: "#52b8ff",
  damage: "#ff9d57", shot: "#6c7686", wall_hit: "#a2abb8", gadget_deployed: "#c792ea", gadget_removed: "#c792ea", drone_deployed: "#7fe3ff", drone_removed: "#7fe3ff", reinforcement: "#4fa8ff", operator_swap: "#9dd14d", heal: "#5fd38d", round_end: "#e8ebf0", marker: "#ffffff", reload: "#8ab4ff",
};
