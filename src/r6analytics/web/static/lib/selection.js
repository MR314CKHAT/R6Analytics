// Shared selection state for the cross-round views (tactical map, heatmaps):
// map -> rounds -> players/side/time window -> position tracks from /api/positions.
import { html, useEffect, useMemo, useState } from "../vendor/preact-htm-standalone.module.js";
import { api } from "./api.js";
import { SIDE_COLOR, useAsync, usePersisted } from "./util.js";
import { MapPicker, RoundChips } from "../components/pickers.js";
import { Select } from "../components/ui.js";

export const WINDOWS = [
  { id: "all", label: "ganze Runde", params: {} },
  { id: "prep", label: "Vorbereitung", params: { t_max: 0 } },
  { id: "action", label: "Aktionsphase", params: { t_min: 0 } },
  { id: "first30", label: "erste 30 s Aktion", params: { t_min: 0, t_max: 30 } },
  { id: "first60", label: "erste 60 s Aktion", params: { t_min: 0, t_max: 60 } },
  { id: "late", label: "letzte 60 s (+Post-Plant)", params: { t_min: 120 } },
];

// samples: [[round_pk, username, t, x, y, z], ...]; z is made relative to the round's site
// level so one floor filter works across rounds.
export function buildTracks(samples, sides, roundById) {
  const map = new Map();
  for (const [rpk, user, t, x, y, z] of samples) {
    const key = `${rpk}|${user}`;
    let tr = map.get(key);
    if (!tr) {
      const r = roundById.get(rpk);
      const side = (sides[String(rpk)] || {})[user] || null;
      const siteZ = r && r.site_z !== null && r.site_z !== undefined ? r.site_z : null;
      tr = { key, label: user, sublabel: r ? `R${r.round_number + 1}` : "", color: SIDE_COLOR[side] || "#9aa3b2", side, round: r, roundPk: rpk, siteZ, samples: [] };
      map.set(key, tr);
    }
    tr.samples.push({ t, x, y, z: tr.siteZ !== null ? z - tr.siteZ : z });
  }
  return [...map.values()];
}

export function useRoundSelection(storageKey, dataVersion) {
  const [map, setMap] = usePersisted(storageKey + ".map", "");
  const rounds = useAsync(() => (map ? api.rounds(map) : Promise.resolve({ items: [] })), [map, dataVersion]);
  const [selected, setSelected] = useState([]);
  const [side, setSide] = usePersisted(storageKey + ".side", "both");
  const [players, setPlayers] = useState([]);
  const [win, setWin] = usePersisted(storageKey + ".window", "all");
  useEffect(() => {
    if (rounds.data) { setSelected(rounds.data.items.slice(-10).map((r) => r.id)); setPlayers([]); }
  }, [rounds.data]);
  const items = rounds.data ? rounds.data.items : [];
  const roundById = useMemo(() => new Map(items.map((r) => [r.id, r])), [items]);
  const selectedRounds = items.filter((r) => selected.includes(r.id));
  const playerNames = [...new Set(selectedRounds.flatMap((r) => (r.players || []).map((p) => p.username).filter(Boolean)))].sort((a, b) => a.localeCompare(b, "de"));
  const window = WINDOWS.find((w) => w.id === win) || WINDOWS[0];
  const key = selected.slice().sort((a, b) => a - b).join(",");
  const playerKey = players.join("|");
  const positions = useAsync(
    () => (key ? api.positions({ rounds: key, ...window.params, ...(playerKey ? { players: playerKey } : {}) }) : Promise.resolve(null)),
    [key, win, playerKey, dataVersion],
  );
  const tracks = useMemo(
    () => (positions.data ? buildTracks(positions.data.samples, positions.data.sides, roundById).filter((tr) => side === "both" || tr.side === side) : []),
    [positions.data, roundById, side],
  );
  const floors = useMemo(() => [...new Set(tracks.flatMap((tr) => tr.samples.map((s) => Math.round(s.z / 3))))].sort((a, b) => a - b), [tracks]);
  const sitePoints = selectedRounds.filter((r) => r.site_x !== null && r.site_x !== undefined).map((r) => ({ x: r.site_x, y: r.site_y, z: 0, t: null, color: "#52b8ff", shape: "ring", size: 8, tip: `Site-Mitte R${r.round_number + 1} (${r.site || "?"})` }));
  return { map, setMap, rounds, items, selected, setSelected, side, setSide, players, setPlayers, playerNames, win, setWin, window, positions, tracks, floors, roundById, selectedRounds, key, sitePoints };
}

export function floorLabelRel(band) {
  if (band === 0) return "Site-Ebene";
  return `${band > 0 ? "+" : ""}${band} Ebene${Math.abs(band) > 1 ? "n" : ""}`;
}

export function SelectionControls({ sel, dataVersion, children }) {
  const toggle = (id) => sel.setSelected(sel.selected.includes(id) ? sel.selected.filter((x) => x !== id) : [...sel.selected, id]);
  return html`<div class="stack">
    <div class="row">
      <${MapPicker} value=${sel.map} onChange=${sel.setMap} dataVersion=${dataVersion} />
      <${Select} value=${sel.side} options=${[{ value: "both", label: "beide Seiten" }, { value: "Attack", label: "nur Angriff" }, { value: "Defense", label: "nur Verteidigung" }]} onChange=${sel.setSide} />
      <${Select} value=${sel.win} options=${WINDOWS.map((w) => ({ value: w.id, label: w.label }))} onChange=${sel.setWin} />
      ${children}
    </div>
    ${sel.rounds.loading ? html`<span class="muted small">lade Runden …</span>` : sel.items.length ? html`<${RoundChips} rounds=${sel.items} selected=${new Set(sel.selected)} onToggle=${toggle} onAll=${() => sel.setSelected(sel.items.map((r) => r.id))} onNone=${() => sel.setSelected([])} />` : sel.map ? html`<span class="muted small">keine Runden für diese Karte</span>` : null}
    ${sel.playerNames.length ? html`<div>
      <div class="row between"><span class="lbl" style="margin:0">Spieler (${sel.players.length ? sel.players.length : "alle"})</span><button class="btn sm" onClick=${() => sel.setPlayers([])}>alle</button></div>
      <div>${sel.playerNames.map((n) => html`<span key=${n} class=${"chip" + (sel.players.includes(n) ? " on" : "")} onClick=${() => sel.setPlayers(sel.players.includes(n) ? sel.players.filter((x) => x !== n) : [...sel.players, n])}>${n}</span>`)}</div>
    </div>` : null}
  </div>`;
}
