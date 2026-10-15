import { html, useEffect } from "../vendor/preact-htm-standalone.module.js";
import { api } from "../lib/api.js";
import { fmtDateShort, navigate, useAsync } from "../lib/util.js";
import { Empty, ErrorBox, Loading, Select } from "./ui.js";

export function matchLabel(m) {
  const score = m.final_scores ? ` ${m.final_scores.join(":")}` : "";
  return `${fmtDateShort(m.first_timestamp)} · ${m.map_name || "?"}${score} · ${m.rounds} R${m.tag ? " · " + m.tag : ""}`;
}

export function sideWord(side) {
  return side === "Attack" ? "Attack" : side === "Defense" ? "Defense" : "?";
}

// Match + round selector that navigates to `${base}/${matchId}/${round}`
export function MatchRoundPicker({ base, matchId, round, dataVersion, roundQuery }) {
  const matches = useAsync(() => api.matches(), [dataVersion]);
  const match = useAsync(() => (matchId ? api.match(matchId) : null), [matchId, dataVersion]);
  if (matches.error) return html`<${ErrorBox} error=${matches.error} />`;
  if (matches.loading) return html`<${Loading} />`;
  const items = matches.data.items;
  if (!items.length) return html`<${Empty} title="No matches yet" text="Import replays first." action=${html`<a class="btn primary" href="#/matches?import=1">Import replays</a>`} />`;
  const rounds = match.data ? match.data.round_list : [];
  return html`<div class="row">
    <${Select} value=${matchId || ""} placeholder="Choose a match …" options=${items.map((m) => ({ value: String(m.id), label: matchLabel(m) }))} onChange=${(v) => v && navigate(`${base}/${v}/0`, roundQuery)} />
    ${matchId ? html`<${Select} value=${round ?? ""} placeholder="Round …" options=${rounds.map((r) => ({ value: String(r.round_number), label: `R${r.round_number + 1} · ${r.site || "?"} · ${sideWord(r.winner_side)} win` }))} onChange=${(v) => v !== "" && navigate(`${base}/${matchId}/${v}`, roundQuery)} />` : null}
    ${matchId && round !== undefined && rounds.length ? html`
      <button class="btn sm" disabled=${+round <= 0} onClick=${() => navigate(`${base}/${matchId}/${+round - 1}`, roundQuery)}>‹ previous</button>
      <button class="btn sm" disabled=${+round >= rounds.length - 1} onClick=${() => navigate(`${base}/${matchId}/${+round + 1}`, roundQuery)}>next ›</button>` : null}
  </div>`;
}

export function MapPicker({ value, onChange, dataVersion, allowAll }) {
  const maps = useAsync(() => api.maps(), [dataVersion]);
  useEffect(() => {
    if (maps.data && !value && maps.data.items.length && !allowAll) onChange(maps.data.items[0].map_name);
  }, [maps.data]);
  if (maps.error) return html`<${ErrorBox} error=${maps.error} />`;
  if (maps.loading) return html`<${Loading} />`;
  const items = maps.data.items;
  if (!items.length) return html`<span class="muted">no maps in the database</span>`;
  return html`<${Select} value=${value || ""} placeholder=${allowAll ? "all maps" : "Map …"} options=${items.map((m) => ({ value: m.map_name, label: `${m.map_name} (${m.rounds} rounds, ${m.matches} matches)` }))} onChange=${onChange} />`;
}

export function RoundChips({ rounds, selected, onToggle, onAll, onNone, label = "Rounds" }) {
  return html`<div>
    <div class="row between"><span class="lbl" style="margin:0">${label} (${selected.size}/${rounds.length})</span><span><button class="btn sm" onClick=${onAll}>all</button> <button class="btn sm" onClick=${onNone}>none</button></span></div>
    <div style="max-height:150px;overflow:auto;margin-top:4px">
      ${rounds.map((r) => html`<span key=${r.id} class=${"chip" + (selected.has(r.id) ? " on" : "")} title=${`${r.match_id} · ${fmtDateShort(r.timestamp)}`} onClick=${() => onToggle(r.id)}>${fmtDateShort(r.timestamp)} R${r.round_number + 1} ${r.site ? "· " + r.site.split(",")[0] : ""} ${r.winner_side === "Attack" ? "⚔" : r.winner_side === "Defense" ? "⛨" : ""}</span>`)}
    </div>
  </div>`;
}
