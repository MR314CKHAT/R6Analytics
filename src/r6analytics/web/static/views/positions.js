import { html, useMemo, useState } from "../vendor/preact-htm-standalone.module.js";
import { api } from "../lib/api.js";
import { ZONES, clockLabel, floorLabel, fmt, href, useAsync } from "../lib/util.js";
import { roundModel } from "../lib/round.js";
import { distance, pathLength, positionAt, spread } from "../lib/geometry.js";
import { Legend, LineChart } from "../components/charts.js";
import { Badge, Card, Empty, ErrorBox, Loading, SideBadge, Table } from "../components/ui.js";
import { MatchRoundPicker } from "../components/pickers.js";
import { hpAt } from "./viewer.js";
import { roomAt, roomDwell } from "../lib/rooms.js";

const ZONE_NAMES = ZONES.map((z) => z[1]);

// Seconds per zone (per phase) from consecutive samples; dt capped at 3 s like the dwell heatmap.
export function zoneDwell(model, samples) {
  const out = { prep: {}, action: {} };
  for (let i = 0; i < samples.length - 1; i++) {
    const a = samples[i], b = samples[i + 1];
    if (a.t === null || a.t === undefined || b.t === null || b.t === undefined) continue;
    const dt = Math.min(3, Math.max(0, b.t - a.t));
    const zone = model.zoneOf(a);
    const phase = a.t < 0 ? "prep" : "action";
    out[phase][zone] = (out[phase][zone] || 0) + dt;
  }
  return out;
}

function dwellText(d) { return ZONE_NAMES.filter((z) => d[z]).map((z) => `${z} ${Math.round(d[z])} s`).join(" · ") || "–"; }

export function sideSpread(model, side, t) {
  const pts = model.tracks.filter((tr) => tr.side === side && (tr.deathT === null || tr.deathT === undefined || tr.deathT > t)).map((tr) => positionAt(tr.samples, t)).filter(Boolean);
  return spread(pts);
}

export function Positions({ matchId, round, dataVersion }) {
  return html`
    <div class="page-head"><div><div class="crumbs">Analytics</div><h1>Positioning</h1></div>
      <div class="actions">${matchId && round !== undefined ? html`<a class="btn" href=${href(`/viewer/${matchId}/${round}`)}>▶ Replay Viewer</a><a class="btn" href=${href(`/review/${matchId}/${round}`)}>Round Review</a>` : null}</div></div>
    <${MatchRoundPicker} base="/positions" matchId=${matchId} round=${round} dataVersion=${dataVersion} />
    ${matchId && round !== undefined
      ? html`<${RoundPositions} key=${`${matchId}/${round}`} matchId=${matchId} round=${round} dataVersion=${dataVersion} />`
      : html`<div style="margin-top:14px"><${Empty} title="Choose a round" text="Distance to the site over time, team spread, dwell time per zone and 'who was where' at a given moment – all from the estimated paths of one round." /></div>`}`;
}

function RoundPositions({ matchId, round, dataVersion }) {
  const data = useAsync(() => api.round(matchId, round), [matchId, round, dataVersion]);
  const mapNameEarly = data.data ? data.data.meta.map_name : null;
  const roomsEarly = useAsync(() => (mapNameEarly ? api.rooms(mapNameEarly) : Promise.resolve({ items: [] })), [mapNameEarly]);
  const model = useMemo(() => (data.data ? roundModel(data.data, roomsEarly.data ? roomsEarly.data.items : []) : null), [data.data, roomsEarly.data]);
  const [t, setT] = useState(0);
  const tMax = model ? Math.max(1, Math.ceil(model.tMax)) : 180;
  const rooms = roomsEarly.data ? roomsEarly.data.items : [];
  const distSeries = useMemo(() => (model && model.site ? model.tracks.map((tr) => ({ label: tr.label, color: tr.color, points: tr.samples.filter((s) => s.t !== null && s.t !== undefined).map((s) => [s.t, model.distToSite(s)]) })).filter((s) => s.points.length > 1) : []), [model]);
  const spreadSeries = useMemo(() => {
    if (!model) return [];
    const out = [];
    for (const [side, color, label] of [["Attack", "#ff9d57", "Attack"], ["Defense", "#4fa8ff", "Defense"]]) {
      const pts = [];
      for (let x = -45; x <= tMax; x += 5) { const v = sideSpread(model, side, x); if (v !== null) pts.push([x, v]); }
      if (pts.length > 1) out.push({ label, color, points: pts });
    }
    return out;
  }, [model, tMax]);
  if (data.error) return html`<div style="margin-top:14px"><${ErrorBox} error=${data.error} retry=${data.reload} /></div>`;
  if (data.loading || !model) return html`<${Loading} text="loading round …" />`;
  const meta = data.data.meta;
  const health = model.payload.healthEvents || [];
  const killMarkers = model.events.filter((e) => e.type === "kill" && e.t !== null).map((e) => ({ x: e.t, color: "#ff5c5c" }));
  const rows = model.players.map((p) => {
    const tr = model.trackOf[p.username];
    const samples = tr ? tr.samples : [];
    const d = zoneDwell(model, samples);
    const floors = [...new Set(samples.map((s) => floorLabel(s.z, model.site ? model.site.z : null)))];
    let reach = null, leave = null;
    if (model.site && samples.length) {
      if (p.side === "Attack") { const s = samples.find((q) => q.t !== null && q.t >= 0 && model.distToSite(q) < 18); reach = s ? s.t : null; }
      else if (p.side === "Defense") { const s = samples.find((q) => q.t !== null && model.distToSite(q) > 18); leave = s ? s.t : null; }
    }
    const rd = rooms.length ? roomDwell(rooms, samples.filter((s) => s.t !== null && s.t >= 0)) : {};
    const roomsText = Object.entries(rd).sort((a, b) => b[1] - a[1]).map(([k, v]) => `${k} ${Math.round(v)} s`).join(" · ");
    return { ...p, tracked: !!tr, samples: samples.length, distance: pathLength(samples), prep: dwellText(d.prep), action: dwellText(d.action), floors: floors.join(", ") || "–", reach, leave, deathT: model.deathT[p.username] ?? null, roomsText };
  });
  const atT = model.players.map((p) => {
    const tr = model.trackOf[p.username];
    const pos = tr ? positionAt(tr.samples, t) : null;
    const d = model.deathT[p.username];
    const dead = d !== null && d !== undefined && t >= d;
    const hp = hpAt(health, p.username, t);
    let mate = null;
    if (pos && !dead) for (const q of model.players) {
      if (q === p || q.side !== p.side) continue;
      const tq = model.trackOf[q.username], dq = model.deathT[q.username];
      if (!tq || (dq !== null && dq !== undefined && t >= dq)) continue;
      const qp = positionAt(tq.samples, t);
      if (!qp) continue;
      const dist = distance(pos, qp);
      if (mate === null || dist < mate.dist) mate = { name: q.username, dist };
    }
    return { ...p, pos, dead, hp, mate };
  });
  return html`<div class="stack" style="margin-top:14px">
    <div class="row">
      <${Badge}>Site: ${meta.site || "?"}</${Badge}>
      <${Badge} kind=${model.movementClock.usable ? "est" : "bad"}>movement clock: ${model.movementClock.usable ? `estimated, ${model.movementClock.anchors} anchors` : "unusable"}</${Badge}>
      <${Badge} kind=${model.site ? "good" : "bad"}>${model.site ? `site centre x ${model.site.x.toFixed(0)} y ${model.site.y.toFixed(0)} z ${model.site.z.toFixed(0)}` : "site centre unknown (no defender spawns)"}</${Badge}>
      <${Badge}>${model.tracks.length}/${model.players.length} players with a path</${Badge}>
    </div>
    <${Card} title="Who was where" hint="pick a moment">
      <div class="row" style="margin-bottom:8px"><input type="range" min="-45" max=${tMax} step="1" value=${t} onInput=${(e) => setT(+e.target.value)} style="flex:1;accent-color:var(--accent)" /><span class="mono" style="min-width:120px">~${clockLabel(t)}</span></div>
      <${Table} dense rows=${atT} rowKey=${(p) => p.username} columns=${[
        { key: "username", label: "Player", format: (v, p) => html`<span class="dot" style=${`background:${p.color}`}></span>${v}` },
        { key: "side", label: "Side", format: (v) => html`<${SideBadge} side=${v} />` }, { key: "operator", label: "Operator", format: (v) => v || "?" },
        { key: "dead", label: "State", format: (v, p) => (v ? html`<span style="color:var(--bad)">dead</span>` : p.hp.state === "dbno" ? html`<span style="color:var(--warn)">DBNO</span>` : `${p.hp.hp} HP`) },
        ...(rooms.length ? [{ key: "pos", label: "Room", format: (v) => (v ? roomAt(rooms, v.x, v.y, v.z) || html`<span class="faint">–</span>` : html`<span class="faint">no path</span>`) }] : []),
        { key: "pos", label: "Zone", format: (v) => (v ? model.zoneOf(v) : html`<span class="faint">no path</span>`) },
        { key: "pos", label: "Site distance", num: true, format: (v) => (v && model.site ? `${fmt(model.distToSite(v), 0)} m` : "–") },
        { key: "pos", label: "Level", format: (v) => (v ? floorLabel(v.z, model.site ? model.site.z : null) : "–") },
        { key: "pos", label: "Position", format: (v) => (v ? html`<span class="mono faint">${v.x.toFixed(0)} / ${v.y.toFixed(0)} / ${v.z.toFixed(0)}</span>` : "–") },
        { key: "mate", label: "Nearest teammate", format: (v) => (v ? `${v.name} (${fmt(v.dist, 0)} m)` : "–") },
      ]} />
    </${Card}>
    <div class="grid cols-2">
      <${Card} title="Distance to the site centre" hint="red lines = kills">
        ${distSeries.length ? html`<${LineChart} series=${distSeries} xMin=${-45} xMax=${tMax} xFormat=${(v) => clockLabel(v)} yFormat=${(v) => `${fmt(v, 0)} m`} markers=${killMarkers} height=${220} /><${Legend} items=${distSeries} />` : html`<div class="muted small">${model.site ? "no paths" : "site centre unknown"}</div>`}
      </${Card}>
      <${Card} title="Team spread" hint="mean distance between living players">
        ${spreadSeries.length ? html`<${LineChart} series=${spreadSeries} xMin=${-45} xMax=${tMax} xFormat=${(v) => clockLabel(v)} yFormat=${(v) => `${fmt(v, 0)} m`} markers=${killMarkers} height=${220} /><${Legend} items=${spreadSeries} />` : html`<div class="muted small">no paths</div>`}
      </${Card}>
    </div>
    <${Card} title="Dwell time per zone and player" hint="seconds, from the path samples">
      <${Table} dense rows=${rows} rowKey=${(p) => p.username} columns=${[
        { key: "username", label: "Player", format: (v, p) => html`<span class="dot" style=${`background:${p.color}`}></span>${v}` },
        { key: "side", label: "Side", format: (v) => html`<${SideBadge} side=${v} />` }, { key: "operator", label: "Operator", format: (v) => v || "?" },
        { key: "distance", label: "Distance", num: true, format: (v, p) => (p.tracked ? `~${fmt(v, 0)} m` : html`<span class="faint">no path</span>`) },
        { key: "prep", label: "Preparation" }, { key: "action", label: "Action" }, ...(rooms.length ? [{ key: "roomsText", label: "Rooms (action)", format: (v) => v || "–" }] : []), { key: "floors", label: "Levels" },
        { key: "reach", label: "Site area reached / left", format: (v, p) => (p.side === "Attack" ? (v === null ? html`<span class="faint">not reached</span>` : `reached ~${clockLabel(v)}`) : p.side === "Defense" ? (p.leave === null ? html`<span class="faint">stayed within 18 m</span>` : `left ~${clockLabel(p.leave)}`) : "–") },
        { key: "deathT", label: "Death", format: (v) => (v === null || v === undefined ? html`<span style="color:var(--good)">survived</span>` : clockLabel(v)) },
      ]} />
    </${Card}>
    <div class="note-box">Zones: on site (under 8 m), near site (under 18 m), mid range (under 35 m), far away – measured to the site centre (mean of the defenders' spawns). Levels are 3 m bands relative to the site level. Times come from the estimated movement clock.</div>
  </div>`;
}
