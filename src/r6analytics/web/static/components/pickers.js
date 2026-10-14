import { html, useEffect, useState } from "../vendor/preact-htm-standalone.module.js";
import { api } from "../lib/api.js";
import { fmtDateShort, href, navigate, useAsync } from "../lib/util.js";
import { Empty, ErrorBox, Loading, Select } from "./ui.js";

export function matchLabel(m) {
  const score = m.final_scores ? ` ${m.final_scores.join(":")}` : "";
  return `${fmtDateShort(m.first_timestamp)} · ${m.map_name || "?"}${score} · ${m.rounds} R.`;
}

// Match + round selector that navigates to `${base}/${matchId}/${round}`
export function MatchRoundPicker({ base, matchId, round, dataVersion, roundQuery }) {
  const matches = useAsync(() => api.matches(), [dataVersion]);
  const match = useAsync(() => (matchId ? api.match(matchId) : null), [matchId, dataVersion]);
  if (matches.error) return html`<${ErrorBox} error=${matches.error} />`;
  if (matches.loading) return html`<${Loading} />`;
  const items = matches.data.items;
  if (!items.length) return html`<${Empty} title="Noch keine Matches" text="Importiere zuerst Replays." action=${html`<a class="btn primary" href="#/matches?import=1">Replays importieren</a>`} />`;
  const rounds = match.data ? match.data.round_list : [];
  return html`<div class="row">
    <${Select} value=${matchId || ""} placeholder="Match wählen …" options=${items.map((m) => ({ value: String(m.id), label: matchLabel(m) }))} onChange=${(v) => v && navigate(`${base}/${v}/0`, roundQuery)} />
    ${matchId ? html`<${Select} value=${round ?? ""} placeholder="Runde …" options=${rounds.map((r) => ({ value: String(r.round_number), label: `R${r.round_number + 1} · ${r.site || "?"} · ${r.winner_side === "Attack" ? "Angriff" : r.winner_side === "Defense" ? "Verteidigung" : "?"}` }))} onChange=${(v) => v !== "" && navigate(`${base}/${matchId}/${v}`, roundQuery)} />` : null}
    ${matchId && round !== undefined && rounds.length ? html`
      <button class="btn sm" disabled=${+round <= 0} onClick=${() => navigate(`${base}/${matchId}/${+round - 1}`, roundQuery)}>‹ vorige</button>
      <button class="btn sm" disabled=${+round >= rounds.length - 1} onClick=${() => navigate(`${base}/${matchId}/${+round + 1}`, roundQuery)}>nächste ›</button>` : null}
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
  if (!items.length) return html`<span class="muted">keine Karten in der Datenbank</span>`;
  return html`<${Select} value=${value || ""} placeholder=${allowAll ? "alle Karten" : "Karte …"} options=${items.map((m) => ({ value: m.map_name, label: `${m.map_name} (${m.rounds} Runden, ${m.matches} Matches)` }))} onChange=${onChange} />`;
}

export function RoundChips({ rounds, selected, onToggle, onAll, onNone, label = "Runden" }) {
  return html`<div>
    <div class="row between"><span class="lbl" style="margin:0">${label} (${selected.size}/${rounds.length})</span><span><button class="btn sm" onClick=${onAll}>alle</button> <button class="btn sm" onClick=${onNone}>keine</button></span></div>
    <div style="max-height:150px;overflow:auto;margin-top:4px">
      ${rounds.map((r) => html`<span key=${r.id} class=${"chip" + (selected.has(r.id) ? " on" : "")} title=${`${r.match_id} · ${fmtDateShort(r.timestamp)}`} onClick=${() => onToggle(r.id)}>${fmtDateShort(r.timestamp)} R${r.round_number + 1} ${r.site ? "· " + r.site.split(",")[0] : ""} ${r.winner_side === "Attack" ? "⚔" : r.winner_side === "Defense" ? "⛨" : ""}</span>`)}
    </div>
  </div>`;
}
