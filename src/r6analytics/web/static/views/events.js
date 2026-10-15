import { html, useState } from "../vendor/preact-htm-standalone.module.js";
import { api } from "../lib/api.js";
import { EVENT_COLOR, EVENT_LABEL, clockLabel, download, fmt, fmtDateShort, href, navigate, useAsync, usePersisted } from "../lib/util.js";
import { Card, Empty, ErrorBox, Loading, Select, Table } from "../components/ui.js";
import { matchLabel } from "../components/pickers.js";

const PAGE = 100;
const TYPES = Object.keys(EVENT_LABEL).filter((t) => t !== "marker");

export function detailText(e) {
  const d = e.detail || {};
  switch (e.type) {
    case "kill": return `${d.killer_operator || "?"} → ${d.victim_operator || "?"}${d.headshot ? " · headshot" : ""}${d.distance !== null && d.distance !== undefined ? ` · ~${Math.round(d.distance)} m` : ""}`;
    case "death": return `${d.killer ? "by " + d.killer : "no killer"}${d.headshot ? " · headshot" : ""}`;
    case "damage": return `${fmt(e.value)} damage${d.attribution ? ` (${d.attribution})` : " (source unknown)"} · ${d.hp_after} HP`;
    case "heal": return `+${fmt(e.value)} → ${d.hp_after} HP`;
    case "shot": return `${fmt(e.value)} rounds`;
    case "gadget_deployed": case "gadget_removed": return d.item || d.slot || "";
    case "drone_deployed": case "drone_removed": return d.item || "";
    case "wall_hit": return d.large ? "large hole (breach / shotgun)" : "small hole";
    case "reinforcement": return `${d.remaining} left`;
    case "operator_swap": return d.operator || "";
    default: return d.room || "";
  }
}

export function Events({ dataVersion }) {
  const [f, setF] = usePersisted("events.filters", { match: "", round: "", types: [], actor: "", map: "" });
  const [page, setPage] = useState(0);
  const matches = useAsync(() => api.matches(), [dataVersion]);
  const maps = useAsync(() => api.maps(), [dataVersion]);
  const params = { limit: PAGE, offset: page * PAGE };
  if (f.match) params.match = f.match;
  if (f.round !== "" && f.round !== null && f.round !== undefined && !Number.isNaN(+f.round)) params.round = Math.max(0, +f.round - 1);
  if (f.types.length) params.types = f.types.join(",");
  if (f.actor.trim()) params.actor = f.actor.trim();
  if (f.map) params.map = f.map;
  const key = JSON.stringify(params);
  const events = useAsync(() => api.events(params), [key, dataVersion]);
  const set = (patch) => { setF({ ...f, ...patch }); setPage(0); };
  const byId = new Map((matches.data ? matches.data.items : []).map((m) => [m.id, m]));
  const total = events.data ? events.data.total : 0;
  const pages = Math.max(1, Math.ceil(total / PAGE));
  const exportCsv = () => {
    if (!events.data) return;
    const cols = ["match", "round", "t", "clock", "phase", "type", "actor", "target", "value", "x", "y", "z", "estimated", "detail"];
    const esc = (v) => { const s = v === null || v === undefined ? "" : String(v); return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; };
    const lines = [cols.join(",")];
    for (const e of events.data.items) {
      const m = byId.get(e.match_pk);
      lines.push([m ? m.match_id : e.match_pk, e.round_number + 1, e.t, clockLabel(e.t, !!e.estimated), e.phase, e.type, e.actor, e.target, e.value, e.x, e.y, e.z, e.estimated, detailText(e)].map(esc).join(","));
    }
    download(`events_page${page + 1}.csv`, lines.join("\n"), "text/csv");
  };
  return html`
    <div class="page-head"><div><div class="crumbs">Analytics</div><h1>Event Timeline</h1></div>
      <div class="actions"><button class="btn" onClick=${exportCsv} disabled=${!events.data || !events.data.items.length}>Page as CSV</button></div></div>
    <${Card}>
      <div class="row" style="margin-bottom:8px">
        <${Select} value=${f.match} placeholder="all matches" options=${(matches.data ? matches.data.items : []).map((m) => ({ value: String(m.id), label: matchLabel(m) }))} onChange=${(v) => set({ match: v })} style="max-width:320px" />
        <input class="input" style="width:90px" type="number" min="1" placeholder="Round" value=${f.round} onInput=${(e) => set({ round: e.target.value })} />
        <${Select} value=${f.map} placeholder="all maps" options=${(maps.data ? maps.data.items : []).map((m) => ({ value: m.map_name, label: m.map_name }))} onChange=${(v) => set({ map: v })} />
        <input class="input" placeholder="Player (actor or target, exact)" value=${f.actor} onInput=${(e) => set({ actor: e.target.value })} style="min-width:220px" />
        <button class="btn sm" onClick=${() => set({ match: "", round: "", types: [], actor: "", map: "" })}>reset</button>
      </div>
      <div style="margin-bottom:10px">${TYPES.map((ty) => html`<span key=${ty} class=${"chip" + (f.types.includes(ty) ? " on" : "")} style=${f.types.includes(ty) ? `border-color:${EVENT_COLOR[ty]}` : ""} onClick=${() => set({ types: f.types.includes(ty) ? f.types.filter((x) => x !== ty) : [...f.types, ty] })}>${EVENT_LABEL[ty]}</span>`)}</div>
      ${events.error ? html`<${ErrorBox} error=${events.error} retry=${events.reload} />` : events.loading ? html`<${Loading} />` : !events.data.items.length ? html`<${Empty} title="No events" text="No event matches the filters." />` : html`
        <div class="row between small muted" style="margin-bottom:6px"><span>${fmt(total)} events · page ${page + 1} / ${pages}</span><span class="row"><button class="btn sm" disabled=${page === 0} onClick=${() => setPage(page - 1)}>‹</button><button class="btn sm" disabled=${page >= pages - 1} onClick=${() => setPage(page + 1)}>›</button></span></div>
        <${Table} dense pageSize=${PAGE} rows=${events.data.items} rowKey=${(e) => e.id} onRowClick=${(e) => navigate(`/viewer/${e.match_pk}/${e.round_number}`, e.t !== null ? { t: e.t } : undefined)} columns=${[
          { key: "match_pk", label: "Match", format: (v, e) => { const m = byId.get(v); return m ? html`<span title=${m.match_id}>${fmtDateShort(m.first_timestamp)} ${m.map_name}</span>` : e.map_name; } },
          { key: "round_number", label: "R", num: true, format: (v) => v + 1 },
          { key: "t", label: "Clock", format: (v, e) => html`<span class="mono">${clockLabel(v, !!e.estimated)}</span>` },
          { key: "type", label: "Type", format: (v) => html`<span><span class="dot" style=${`background:${EVENT_COLOR[v] || "#fff"}`}></span>${EVENT_LABEL[v] || v}</span>` },
          { key: "actor", label: "Actor", format: (v) => v ? html`<a href=${href(`/players/${encodeURIComponent(v)}`)} onClick=${(e) => e.stopPropagation()}>${v}</a>` : "–" },
          { key: "target", label: "Target", format: (v) => v || "–" },
          { key: "detail", label: "Detail", format: (v, e) => detailText(e) },
          { key: "x", label: "Position", format: (v, e) => v !== null && v !== undefined ? html`${e.room ? html`<b>${e.room}</b> ` : null}<span class="mono faint">${e.x.toFixed(0)} / ${e.y.toFixed(0)} / ${e.z.toFixed(0)}${e.estimated ? " ~" : ""}</span>` : html`<span class="faint">–</span>` },
        ]} />`}
    </${Card}>
    <div class="note-box" style="margin-top:12px">Times with ~ and positions come from the estimated movement clock. Damage sources are "probable" (nearest enemy shot) or "ambiguous". Clicking a row opens the viewer at that moment; the complete export of a round is under Round Review or Reports.</div>`;
}
