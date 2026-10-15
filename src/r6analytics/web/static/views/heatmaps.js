import { html, useMemo, useRef, useState } from "../vendor/preact-htm-standalone.module.js";
import { api } from "../lib/api.js";
import { EVENT_LABEL, fmt, useAsync, usePersisted } from "../lib/util.js";
import { heatGrid } from "../lib/geometry.js";
import { SelectionControls, floorLabelRel, useRoundSelection } from "../lib/selection.js";
import { MapCanvas, imagesFor } from "../components/MapCanvas.js";
import { roomPolygons } from "../lib/rooms.js";
import { Card, Empty, ErrorBox, Loading, Select, Stat } from "../components/ui.js";

const MODES = [
  { id: "samples", label: "Position samples", text: "Counts position samples per cell (about one sample per second and player). Shows where players have been; longer stays produce more samples and therefore weigh more." },
  { id: "dwell", label: "Dwell time", text: "Sums, per sample, the estimated time until the next sample of the same player (capped at 3 s) into the cell. Result in seconds. The time axis comes from the estimated movement clock (median error ~1.5 s)." },
  { id: "events", label: "Events", text: "Counts events per cell at the estimated position of the actor (kill: shooter; death: victim). Positions are taken from the path at the event time." },
];
const EVENT_CHOICES = ["kill", "death", "downed", "plant_complete", "disable_complete", "gadget_deployed", "drone_deployed", "wall_hit"];

export function Heatmaps({ dataVersion, settings }) {
  const sel = useRoundSelection("heat", dataVersion);
  const [mode, setMode] = usePersisted("heat.mode", "samples");
  const [cell, setCell] = usePersisted("heat.cell", 2);
  const [floor, setFloor] = useState("all");
  const [eventTypes, setEventTypes] = usePersisted("heat.types", ["kill", "death"]);
  const [showPaths, setShowPaths] = usePersisted("heat.paths", false);
  const [showRooms, setShowRooms] = usePersisted("heat.rooms", true);
  const mapApi = useRef(null);
  const roomsQ = useAsync(() => (sel.map ? api.rooms(sel.map) : Promise.resolve({ items: [] })), [sel.map, dataVersion]);
  const rooms = roomsQ.data ? roomsQ.data.items : [];
  const typeKey = eventTypes.join(",");
  const events = useAsync(() => (sel.key && mode === "events" && typeKey ? api.events({ rounds: sel.key, types: typeKey, limit: 20000 }) : Promise.resolve(null)), [sel.key, mode, typeKey, dataVersion]);
  const eventPoints = useMemo(() => {
    if (!events.data) return [];
    const out = [];
    for (const e of events.data.items) {
      if (e.x === null || e.x === undefined) continue;
      const who = e.type === "damage" ? e.target : e.actor;
      if (sel.players.length && !sel.players.includes(who)) continue;
      if (sel.side !== "both") { const sides = (sel.positions.data && sel.positions.data.sides[String(e.round_pk)]) || {}; if (sides[who] && sides[who] !== sel.side) continue; }
      if (sel.window.params.t_min !== undefined && (e.t === null || e.t < sel.window.params.t_min)) continue;
      if (sel.window.params.t_max !== undefined && (e.t === null || e.t > sel.window.params.t_max)) continue;
      const r = sel.roundById.get(e.round_pk);
      out.push({ x: e.x, y: e.y, z: r && r.site_z !== null && r.site_z !== undefined ? e.z - r.site_z : e.z });
    }
    return out;
  }, [events.data, sel.players, sel.side, sel.window, sel.roundById, sel.positions.data]);
  const zFilter = floor === "all" ? null : (z) => Math.round(z / 3) === +floor;
  const heat = useMemo(() => heatGrid({ tracks: sel.tracks, points: eventPoints, cell: +cell, mode, zFilter }), [sel.tracks, eventPoints, cell, mode, floor]);
  const modeInfo = MODES.find((m) => m.id === mode) || MODES[0];
  const unit = mode === "dwell" ? "s" : mode === "events" ? "events" : "samples";
  const tracks = useMemo(() => (showPaths ? sel.tracks.map((tr) => ({ ...tr, color: "#ffffff", showSpawn: false })) : []), [sel.tracks, showPaths]);
  const zAbs = floor === "all" ? null : sel.selectedRounds.map((r) => (r.site_z ?? 0) + +floor * 3);
  const images = imagesFor(settings && settings.map_images, sel.map, zAbs);
  const polygons = showRooms ? roomPolygons(rooms, zAbs, "#ffffff") : [];
  const legend = html`<div class="heat-legend"><span>low</span><span class="ramp"></span><span>high (max ${fmt(heat.max, mode === "dwell" ? 1 : 0)} ${unit})</span></div>`;
  return html`
    <div class="page-head"><div><div class="crumbs">Analytics</div><h1>Heatmaps</h1></div>
      <div class="actions">
        <button class="btn" onClick=${() => mapApi.current && mapApi.current.fit()}>⤢ Fit</button>
        <button class="btn" onClick=${() => mapApi.current && mapApi.current.screenshot(`heatmap_${sel.map || "map"}_${mode}.png`)}>📷 Screenshot</button>
        <button class="btn" onClick=${() => mapApi.current && mapApi.current.fullscreen()}>⛶ Fullscreen</button>
      </div></div>
    <div class="viewer">
      <div>
        <${Card} style="margin-bottom:12px">
          <${SelectionControls} sel=${sel} dataVersion=${dataVersion}>
            <${Select} value=${mode} options=${MODES.map((m) => ({ value: m.id, label: m.label }))} onChange=${setMode} />
            <${Select} value=${String(cell)} options=${[1, 1.5, 2, 3, 5].map((c) => ({ value: String(c), label: `cell ${c} m` }))} onChange=${(v) => setCell(+v)} />
            <${Select} value=${floor} options=${[{ value: "all", label: "all levels" }, ...sel.floors.map((b) => ({ value: String(b), label: floorLabelRel(b) }))]} onChange=${setFloor} />
            <label class="chk"><input type="checkbox" checked=${showPaths} onChange=${(e) => setShowPaths(e.target.checked)} /> paths on top</label>
            ${rooms.length ? html`<label class="chk"><input type="checkbox" checked=${showRooms} onChange=${(e) => setShowRooms(e.target.checked)} /> rooms (${rooms.length})</label>` : null}
          </${SelectionControls}>
          ${mode === "events" ? html`<div style="margin-top:8px">${EVENT_CHOICES.map((ty) => html`<span key=${ty} class=${"chip" + (eventTypes.includes(ty) ? " on" : "")} onClick=${() => setEventTypes(eventTypes.includes(ty) ? eventTypes.filter((x) => x !== ty) : [...eventTypes, ty])}>${EVENT_LABEL[ty] || ty}</span>`)}</div>` : null}
        </${Card}>
        ${!sel.map ? html`<${Empty} title="Choose a map" text="Heatmaps aggregate position samples or events of many rounds of the same map into a grid." />`
          : sel.positions.error ? html`<${ErrorBox} error=${sel.positions.error} retry=${sel.positions.reload} />`
          : sel.positions.loading || events.loading ? html`<${Loading} text="computing heatmap …" />`
          : !sel.selected.length ? html`<${Empty} title="No round selected" text="Click rounds above." />`
          : heat.max === 0 ? html`<${Empty} title="No data in this selection" text=${mode === "events" ? "No events with a known position for the chosen types, players and time window." : "No position samples for the chosen rounds, players, side, level and time window."} />`
          : html`<${MapCanvas} tracks=${tracks} points=${sel.sitePoints} heat=${heat} time=${null} trail="all" floor=${zFilter} showNames=${false} height=${600} fitKey=${`${sel.key}|${mode}|${cell}`} api=${mapApi} legend=${legend} lineWidth=${0.6} images=${images} imageAlpha=${0.35} polygons=${polygons} />`}
      </div>
      <div class="side-panel">
        <div class="grid cols-2">
          <${Stat} label="Rounds" value=${sel.selected.length} />
          <${Stat} label="Paths" value=${sel.tracks.length} />
          <${Stat} label=${mode === "events" ? "Events" : "Samples"} value=${fmt(mode === "events" ? eventPoints.length : (sel.positions.data ? sel.positions.data.count : 0))} />
          <${Stat} label="Cells" value=${fmt(heat.cells.size)} sub=${`total ${fmt(heat.total, 0)} ${unit}`} />
        </div>
        <${Card} title=${modeInfo.label} hint="what the colour means">
          <div class="small muted">${modeInfo.text}</div>
          <div class="small muted" style="margin-top:8px">Colour scale: square root of the cell value relative to the maximum (dark = little, red = maximum). Empty cells stay transparent.</div>
        </${Card}>
        <${Card} title="Limitations">
          <ul class="small muted" style="margin:0;padding-left:18px">
            <li>Positions exist only for players with a path (pawn mapping); players without a path are missing from the heatmap.</li>
            <li>Time windows and dwell times rest on the estimated movement clock.</li>
            <li>Levels are 3 m bands relative to the site centre, not real floors.</li>
            <li>Event locations are the path position at the event time, not the exact hit position.</li>
          </ul>
        </${Card}>
      </div>
    </div>`;
}
