import { html, useMemo, useRef, useState } from "../vendor/preact-htm-standalone.module.js";
import { api } from "../lib/api.js";
import { EVENT_COLOR, EVENT_LABEL, clockLabel, fmt, useAsync, usePersisted } from "../lib/util.js";
import { SelectionControls, floorLabelRel, useRoundSelection } from "../lib/selection.js";
import { MapCanvas, imagesFor } from "../components/MapCanvas.js";
import { roomPolygons } from "../lib/rooms.js";
import { Card, Empty, ErrorBox, Loading, Select, Stat } from "../components/ui.js";

const EVENT_TYPES = "kill,death,plant_complete,disable_complete";

export function TacticalMap({ dataVersion, settings }) {
  const sel = useRoundSelection("map", dataVersion);
  const [floor, setFloor] = useState("all");
  const [showEvents, setShowEvents] = usePersisted("map.events", true);
  const [showSpawns, setShowSpawns] = usePersisted("map.spawns", true);
  const [trail, setTrail] = usePersisted("map.trail", "all");
  const [highlight, setHighlight] = useState(null);
  const [showRooms, setShowRooms] = usePersisted("map.rooms", true);
  const mapApi = useRef(null);
  const roomsQ = useAsync(() => (sel.map ? api.rooms(sel.map) : Promise.resolve({ items: [] })), [sel.map, dataVersion]);
  const rooms = roomsQ.data ? roomsQ.data.items : [];
  const events = useAsync(() => (sel.key && showEvents ? api.events({ rounds: sel.key, types: EVENT_TYPES, limit: 5000 }) : Promise.resolve(null)), [sel.key, showEvents, dataVersion]);
  const [showHoles, setShowHoles] = usePersisted("map.holes", false);
  const holes = useAsync(() => (sel.key && showHoles ? api.holes(sel.key) : Promise.resolve(null)), [sel.key, showHoles, dataVersion]);
  const points = useMemo(() => {
    const pts = [...sel.sitePoints];
    if (events.data) {
      for (const e of events.data.items) {
        if (e.x === null || e.x === undefined) continue;
        if (sel.side !== "both") { const sides = (sel.positions.data && sel.positions.data.sides[String(e.round_pk)]) || {}; const who = e.actor || e.target; if (sides[who] && sides[who] !== sel.side) continue; }
        if (sel.players.length && !sel.players.includes(e.actor) && !sel.players.includes(e.target)) continue;
        const r = sel.roundById.get(e.round_pk);
        const z = r && r.site_z !== null && r.site_z !== undefined ? e.z - r.site_z : e.z;
        const text = e.type === "kill" ? `${e.actor} kills ${e.target}` : e.type === "death" ? `${e.actor} dies${e.target ? ` to ${e.target}` : ""}` : `${e.actor} ${EVENT_LABEL[e.type] || e.type}`;
        pts.push({ x: e.x, y: e.y, z, t: null, color: EVENT_COLOR[e.type] || "#fff", shape: e.type === "death" ? "x" : "diamond", size: e.type === "kill" || e.type === "death" ? 5 : 7, tip: `R${e.round_number + 1} ${clockLabel(e.t, !!e.estimated)} ${text}` });
      }
    }
    if (holes.data) {
      for (const h of holes.data.items) {
        if (sel.players.length && !sel.players.includes(h.username)) continue;
        const r = sel.roundById.get(h.round_pk);
        const z = r && r.site_z !== null && r.site_z !== undefined ? h.z - r.site_z : h.z;
        const where = h.rooms && h.rooms.length >= 2 ? ` between ${h.rooms[0]} and ${h.rooms[1]}` : h.rooms && h.rooms.length ? ` in ${h.rooms[0]}` : "";
        pts.push({ x: h.x, y: h.y, z, t: null, color: h.hits >= 20 ? "#ffcc4d" : "#a2abb8", shape: "square", size: Math.min(12, 4 + Math.sqrt(h.hits)), alpha: 0.8, tip: `R${h.round_number + 1} ~${clockLabel(h.t)} ${h.username}: ${h.kind}${where}, ${h.hits} ${h.hits === 1 ? "hit" : "hits"}${h.tool ? ", " + h.tool : ""}` });
      }
    }
    return pts;
  }, [events.data, holes.data, sel.sitePoints, sel.side, sel.players, sel.roundById, sel.positions.data]);
  const tracks = useMemo(() => sel.tracks.map((tr) => ({ ...tr, showSpawn: showSpawns, highlight: highlight === tr.key })), [sel.tracks, showSpawns, highlight]);
  const floorFn = floor === "all" ? null : (z) => Math.round(z / 3) === +floor;
  const sampleCount = sel.positions.data ? sel.positions.data.count : 0;
  const zAbs = floor === "all" ? null : sel.selectedRounds.map((r) => (r.site_z ?? 0) + +floor * 3);
  const images = imagesFor(settings && settings.map_images, sel.map, zAbs);
  const polygons = showRooms ? roomPolygons(rooms, zAbs) : [];
  const legend = html`<div>orange = attack · blue = defense · ring = spawn / site centre · ◆ kill/plant/defuse · ✕ death</div><div>10 m grid · levels relative to the site level (3 m)${images.length ? " · blueprint image" : ""}</div>`;
  return html`
    <div class="page-head"><div><div class="crumbs">Replay</div><h1>Tactical Map</h1></div>
      <div class="actions">
        <button class="btn" onClick=${() => mapApi.current && mapApi.current.fit()}>⤢ Fit</button>
        <button class="btn" onClick=${() => mapApi.current && mapApi.current.screenshot(`tactical_${sel.map || "map"}.png`)}>📷 Screenshot</button>
        <button class="btn" onClick=${() => mapApi.current && mapApi.current.fullscreen()}>⛶ Fullscreen</button>
      </div></div>
    <div class="viewer">
      <div>
        <${Card} style="margin-bottom:12px">
          <${SelectionControls} sel=${sel} dataVersion=${dataVersion}>
            <${Select} value=${floor} options=${[{ value: "all", label: "all levels" }, ...sel.floors.map((b) => ({ value: String(b), label: floorLabelRel(b) }))]} onChange=${setFloor} />
            <${Select} value=${trail} options=${[{ value: "all", label: "show paths" }, { value: "none", label: "end points only" }]} onChange=${setTrail} />
            <label class="chk"><input type="checkbox" checked=${showEvents} onChange=${(e) => setShowEvents(e.target.checked)} /> kills / plants</label>
            <label class="chk"><input type="checkbox" checked=${showSpawns} onChange=${(e) => setShowSpawns(e.target.checked)} /> spawns</label>
            <label class="chk"><input type="checkbox" checked=${showHoles} onChange=${(e) => setShowHoles(e.target.checked)} /> holes (est.)</label>
            ${rooms.length ? html`<label class="chk"><input type="checkbox" checked=${showRooms} onChange=${(e) => setShowRooms(e.target.checked)} /> rooms (${rooms.length})</label>` : null}
          </${SelectionControls}>
        </${Card}>
        ${!sel.map ? html`<${Empty} title="Choose a map" text="The tactical map overlays the estimated paths of many rounds of the same map." />`
          : sel.positions.error ? html`<${ErrorBox} error=${sel.positions.error} retry=${sel.positions.reload} />`
          : sel.positions.loading ? html`<${Loading} text="loading positions …" />`
          : !sel.selected.length ? html`<${Empty} title="No round selected" text="Click rounds above." />`
          : html`<${MapCanvas} tracks=${tracks} points=${points} time=${null} trail=${trail} floor=${floorFn} showNames=${false} height=${600} fitKey=${sel.key} api=${mapApi} legend=${legend} lineWidth=${1} images=${images} polygons=${polygons} />`}
        ${sel.positions.data && sel.positions.data.truncated ? html`<div class="note-box warn" style="margin-top:8px">The position query was capped at ${fmt(sampleCount)} samples. Select fewer rounds or players.</div>` : null}
      </div>
      <div class="side-panel">
        <div class="grid cols-2">
          <${Stat} label="Rounds" value=${sel.selected.length} />
          <${Stat} label="Paths" value=${tracks.length} />
          <${Stat} label="Samples" value=${fmt(sampleCount)} sub="~1 per second" />
          <${Stat} label="Events" value=${events.data ? events.data.items.length : 0} />
        </div>
        <${Card} title="Paths" hint="click = highlight">
          <div class="event-list" style="max-height:480px">
            ${tracks.length ? tracks.map((tr) => html`<div key=${tr.key} class=${"ev" + (highlight === tr.key ? " now" : "")} onClick=${() => setHighlight(highlight === tr.key ? null : tr.key)}>
              <span class="dot" style=${`background:${tr.color};flex:none`}></span><span style="flex:1">${tr.label} <span class="faint">${tr.sublabel}${tr.round && tr.round.site ? " · " + tr.round.site.split(",")[0] : ""}</span></span><span class="faint">${tr.samples.length}</span>
            </div>`) : html`<div class="muted small">no paths</div>`}
          </div>
        </${Card}>
        <div class="note-box">${images.length ? "Background: your calibrated blueprint image(s) from config/map_images (Settings → Map images)." : "No map image: drop blueprint images into config/map_images and calibrate them under Settings → Map images; until then the background is a 10 m grid in world coordinates."} The site centre (mean of the defenders' spawns) is the blue ring. Times along the paths are estimated.</div>
      </div>
    </div>`;
}
