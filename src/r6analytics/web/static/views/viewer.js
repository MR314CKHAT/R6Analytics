import { html, useEffect, useMemo, useRef, useState } from "../vendor/preact-htm-standalone.module.js";
import { api } from "../lib/api.js";
import { EVENT_COLOR, EVENT_LABEL, clockLabel, floorBand, href, useAsync, usePersisted } from "../lib/util.js";
import { elapsedOf, roundModel } from "../lib/round.js";
import { positionAt } from "../lib/geometry.js";
import { MapCanvas, imagesFor } from "../components/MapCanvas.js";
import { roomAt, roomPolygons } from "../lib/rooms.js";
import { Timeline } from "../components/Timeline.js";
import { Badge, Card, Empty, ErrorBox, Loading, Select, SideBadge, confirmDialog, toast } from "../components/ui.js";
import { MatchRoundPicker } from "../components/pickers.js";

export const EVENT_GROUPS = [
  { id: "fights", label: "Kills / deaths", types: ["kill", "death", "downed", "revived"] },
  { id: "objective", label: "Plant / defuse", types: ["plant_start", "plant_complete", "disable_start", "disable_complete"] },
  { id: "gadgets", label: "Gadgets / drones", types: ["gadget_deployed", "gadget_removed", "drone_deployed", "drone_removed"] },
  { id: "walls", label: "Wall hits", types: ["wall_hit"] },
  { id: "damage", label: "Damage", types: ["damage"] },
  { id: "shots", label: "Shots / reloads", types: ["shot", "reload"] },
  { id: "reinf", label: "Reinforcements", types: ["reinforcement"] },
  { id: "other", label: "Other", types: ["operator_swap", "heal"] },
];

// Health of one player at elapsed time t, from the round's health events (hpAfter).
export function hpAt(health, name, t) {
  let hp = 100, state = "alive";
  for (const h of health) {
    if (h.username !== name) continue;
    const et = elapsedOf(h);
    if (et === null || et > t) continue;
    if (h.hpAfter !== undefined && h.hpAfter !== null) hp = h.hpAfter;
    if (h.kind === "dead") state = "dead";
    else if (h.kind === "down") state = "dbno";
    else if (h.kind === "revive") state = "alive";
  }
  return { hp, state };
}

export function floorOptions(model) {
  return model.floors.map((b) => ({ value: String(b), label: model.site ? (b === 0 ? "site level" : `${b > 0 ? "+" : ""}${b} level${Math.abs(b) > 1 ? "s" : ""}`) : `z ≈ ${b * 3} m` }));
}

export function floorFilter(model, floor) {
  if (floor === "all") return null;
  const band = +floor;
  const siteZ = model.site ? model.site.z : null;
  return (z) => floorBand(z, siteZ) === band;
}

export function eventPoints(model, types, hidden) {
  const pts = [];
  for (const e of model.events) {
    if (!e.pos || !types.has(e.type)) continue;
    const who = e.type === "damage" ? e.target : e.actor;
    if (who && hidden.has(who)) continue;
    const base = { x: e.pos.x, y: e.pos.y, z: e.pos.z, t: e.t, color: EVENT_COLOR[e.type] || "#fff", tip: `${clockLabel(e.t, e.estimated)} ${e.text}` };
    if (e.type === "kill") pts.push({ ...base, shape: "diamond", size: 6 });
    else if (e.type === "death") pts.push({ ...base, shape: "x", size: 6 });
    else if (e.type === "downed" || e.type === "revived") pts.push({ ...base, shape: "ring", size: 6 });
    else if (e.type === "wall_hit") pts.push({ ...base, shape: "square", size: e.hole ? Math.min(12, 4 + Math.sqrt(e.hole.hits)) : 5, alpha: 0.7 });
    else if (e.type === "reinforcement") pts.push({ ...base, shape: "square", size: 7, color: "#4fa8ff" });
    else if (e.type.startsWith("plant") || e.type.startsWith("disable")) pts.push({ ...base, shape: "diamond", size: 8 });
    else if (e.type.startsWith("gadget") || e.type.startsWith("drone")) pts.push({ ...base, shape: "square", size: 6 });
    else if (e.type === "damage") pts.push({ ...base, shape: "circle", size: 2.5, alpha: 0.7 });
    else if (e.type === "shot") pts.push({ ...base, shape: "circle", size: 2, alpha: 0.5 });
  }
  if (model.site) pts.push({ x: model.site.x, y: model.site.y, z: model.site.z, t: null, color: "#52b8ff", shape: "ring", size: 9, label: "site centre", tip: "Site centre = mean of the defenders' spawn positions" });
  return pts;
}

export function Viewer({ matchId, round, dataVersion, route, settings }) {
  const initialT = route.query.t !== undefined && route.query.t !== "" ? +route.query.t : null;
  return html`
    <div class="page-head"><div><div class="crumbs">Replay</div><h1>Replay Viewer</h1></div>
      <div class="actions">${matchId && round !== undefined ? html`<a class="btn" href=${href(`/review/${matchId}/${round}`)}>Round Review</a><a class="btn" href=${href(`/positions/${matchId}/${round}`)}>Positioning</a><a class="btn" href=${href(`/matches/${matchId}`)}>Match</a>` : null}</div></div>
    <${MatchRoundPicker} base="/viewer" matchId=${matchId} round=${round} dataVersion=${dataVersion} />
    ${matchId && round !== undefined
      ? html`<${RoundViewer} key=${`${matchId}/${round}`} matchId=${matchId} round=${round} dataVersion=${dataVersion} initialT=${initialT} settings=${settings} />`
      : html`<div style="margin-top:14px"><${Empty} title="Choose a round" text="Pick a match and a round above. The viewer shows the estimated movement, every event and each player's state on a 10 m grid (or on your calibrated blueprint images, see Settings)." /></div>`}`;
}

function RoundViewer({ matchId, round, dataVersion, initialT, settings }) {
  const data = useAsync(() => api.round(matchId, round), [matchId, round, dataVersion]);
  const mapNameEarly = data.data ? data.data.meta.map_name : null;
  const roomsEarly = useAsync(() => (mapNameEarly ? api.rooms(mapNameEarly) : Promise.resolve({ items: [] })), [mapNameEarly]);
  const model = useMemo(() => (data.data ? roundModel(data.data, roomsEarly.data ? roomsEarly.data.items : []) : null), [data.data, roomsEarly.data]);
  const [t, setT] = useState(initialT ?? -45);
  const [selected, setSelected] = useState(null);
  const [hidden, setHidden] = useState([]);
  const [groups, setGroups] = usePersisted("viewer.groups", { fights: true, objective: true, gadgets: true, walls: true, reinf: true, damage: false, shots: false, other: false });
  const [floor, setFloor] = useState("all");
  const [trail, setTrail] = usePersisted("viewer.trail", "until");
  const [names, setNames] = usePersisted("viewer.names", true);
  const [notes, setNotes] = useState([]);
  const [showRooms, setShowRooms] = usePersisted("viewer.rooms", true);
  const mapApi = useRef(null);
  const listRef = useRef(null);
  useEffect(() => { if (data.data) setNotes(data.data.notes || []); }, [data.data]);
  const rooms = roomsEarly.data ? roomsEarly.data.items : [];
  const types = useMemo(() => new Set(EVENT_GROUPS.filter((g) => groups[g.id]).flatMap((g) => g.types)), [groups]);
  const hiddenSet = useMemo(() => new Set(hidden), [hidden]);
  const events = useMemo(() => (model ? model.events.filter((e) => types.has(e.type) && (!selected || e.actor === selected || e.target === selected)) : []), [model, types, selected]);
  const points = useMemo(() => (model ? eventPoints(model, types, hiddenSet) : []), [model, types, hiddenSet]);
  const tracks = useMemo(() => (model ? model.tracks.map((tr) => ({ ...tr, visible: !hiddenSet.has(tr.key), highlight: selected === tr.key })) : []), [model, hiddenSet, selected]);
  const tMax = model ? Math.max(1, Math.ceil(model.tMax)) : 180;
  let currentIdx = -1;
  for (let i = 0; i < events.length; i++) if (events[i].t !== null && events[i].t <= t) currentIdx = i;
  const nextEvent = (dir) => {
    const list = events.filter((e) => e.t !== null);
    const e = dir > 0 ? list.find((x) => x.t > t + 0.01) : [...list].reverse().find((x) => x.t < t - 0.01);
    if (e) setT(e.t);
  };
  useEffect(() => {
    const onKey = (e) => {
      if (["INPUT", "TEXTAREA", "SELECT"].includes(e.target.tagName)) return;
      if (e.key === "n") nextEvent(1);
      else if (e.key === "b") nextEvent(-1);
      else if (e.key === "f" && mapApi.current) mapApi.current.fit();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });
  useEffect(() => {
    const el = listRef.current && currentIdx >= 0 ? listRef.current.children[currentIdx] : null;
    if (el && el.scrollIntoView) el.scrollIntoView({ block: "nearest" });
  }, [currentIdx]);
  if (data.error) return html`<div style="margin-top:14px"><${ErrorBox} error=${data.error} retry=${data.reload} /></div>`;
  if (data.loading || !model) return html`<${Loading} text="loading round …" />`;
  const meta = data.data.meta;
  const health = model.payload.healthEvents || [];
  const zAbs = floor === "all" ? null : (model.site ? model.site.z : 0) + +floor * 3;
  const images = imagesFor(settings && settings.map_images, meta.map_name, zAbs);
  const polygons = showRooms ? roomPolygons(rooms, zAbs) : [];
  const roomOf = (pos) => (rooms.length && pos ? roomAt(rooms, pos.x, pos.y, pos.z) : null);
  const addMarker = async () => {
    const text = window.prompt(`Marker at ${clockLabel(t)} – text:`);
    if (!text) return;
    try { const n = await api.addNote({ match_pk: +matchId, round_pk: meta.id, t, category: "key", text }); setNotes([...notes, n]); toast("Marker saved", "ok"); } catch (err) { toast(err.message, "error"); }
  };
  const removeNote = async (n) => {
    if (!confirmDialog(`Delete marker "${n.text}"?`)) return;
    try { await api.deleteNote(n.id); setNotes(notes.filter((x) => x.id !== n.id)); } catch (err) { toast(err.message, "error"); }
  };
  const noteMarkers = notes.filter((n) => n.t !== null && n.t !== undefined);
  const markers = [...model.markers, ...noteMarkers.map((n) => ({ t: n.t, type: "marker", label: n.text }))];
  const clock = model.movementClock;
  const sides = [["Attack", "Attack"], ["Defense", "Defense"], [null, "no team"]];
  const legend = html`<div>◆ kill/plant · ✕ death · ○ DBNO/site · ■ gadget/wall · ring at path start = spawn</div><div>${images.length ? "blueprint image + " : ""}10 m grid, world coordinates</div>`;
  return html`<div class="viewer" style="margin-top:14px">
    <div>
      <div class="row" style="margin-bottom:8px">
        <${Badge}>Site: ${meta.site || "?"}</${Badge}>
        ${model.winner ? html`<${Badge} kind=${model.winner.role === "Attack" ? "attack" : "defense"}>${model.winner.role === "Attack" ? "Attack" : "Defense"} wins${model.winner.winCondition ? ` (${model.winner.winCondition})` : ""}</${Badge}>` : html`<${Badge}>outcome unknown</${Badge}>`}
        <${Badge}>End: ${model.end !== null ? clockLabel(model.end) : "?"}</${Badge}>
        <${Badge} kind=${clock.usable ? "est" : "bad"} title=${clock.note || ""}>movement clock: ${clock.usable ? `estimated, ${clock.anchors} anchors` : "unusable"}</${Badge}>
        <${Badge} kind=${model.tracks.length === model.players.length ? "good" : "warn"}>${model.tracks.length}/${model.players.length} players with a path</${Badge}>
        ${(meta.quality || []).map((q, i) => html`<${Badge} key=${i} kind="warn" title=${q}>note: ${q.length > 60 ? q.slice(0, 60) + "…" : q}</${Badge}>`)}
      </div>
      <div class="row between" style="margin-bottom:8px">
        <div class="row">
          <button class="btn sm" onClick=${() => mapApi.current && mapApi.current.fit()} title="key f">⤢ Fit</button>
          <button class="btn sm" onClick=${() => mapApi.current && mapApi.current.screenshot(`round_${+round + 1}_${clockLabel(t).replace(/[^0-9a-z]+/gi, "-")}.png`)}>📷 Screenshot</button>
          <button class="btn sm" onClick=${() => mapApi.current && mapApi.current.fullscreen()}>⛶ Fullscreen</button>
          <${Select} value=${trail} options=${[{ value: "until", label: "path up to now" }, { value: "all", label: "whole path" }, { value: "none", label: "no path" }]} onChange=${setTrail} />
          <${Select} value=${floor} options=${[{ value: "all", label: "all levels" }, ...floorOptions(model)]} onChange=${setFloor} />
          <label class="chk"><input type="checkbox" checked=${names} onChange=${(e) => setNames(e.target.checked)} /> names</label>
          ${rooms.length ? html`<label class="chk"><input type="checkbox" checked=${showRooms} onChange=${(e) => setShowRooms(e.target.checked)} /> rooms (${rooms.length})</label>` : null}
        </div>
        <span class="faint small">zoom: wheel · pan: drag · double-click: fit</span>
      </div>
      <${MapCanvas} tracks=${tracks} points=${points} time=${t} trail=${trail} floor=${floorFilter(model, floor)} showNames=${names} height=${560} fitKey=${`${matchId}/${round}`} api=${mapApi} legend=${legend} images=${images} polygons=${polygons} />
      <${Timeline} t=${t} min=${-45} max=${tMax} onChange=${setT} markers=${markers} estimated=${true} extraControls=${html`
        <button class="btn" onClick=${() => nextEvent(-1)} title="previous event (b)">◀ event</button>
        <button class="btn" onClick=${() => nextEvent(1)} title="next event (n)">event ▶</button>
        <button class="btn" onClick=${addMarker} title="save a marker at the current time (note, category key moment)">＋ marker</button>`} />
      ${noteMarkers.length ? html`<div class="row" style="margin-top:8px"><span class="faint small">Markers:</span>${noteMarkers.map((n) => html`<span key=${n.id} class="chip" title=${n.text} onClick=${() => setT(n.t)}>${clockLabel(n.t)} ${n.text.length > 30 ? n.text.slice(0, 30) + "…" : n.text} <span onClick=${(e) => { e.stopPropagation(); removeNote(n); }} title="delete">✕</span></span>`)}</div>` : null}
      ${!clock.usable ? html`<div class="note-box warn" style="margin-top:10px">The movement clock of this round has too few anchors; positions cannot be placed on the time axis. Paths are shown without time.</div>` : null}
    </div>
    <div class="side-panel">
      <${Card} title="Players" hint="click = highlight">
        ${sides.map(([side, label]) => {
          const members = model.players.filter((p) => p.side === side);
          if (!members.length) return null;
          return html`<div key=${label} style="margin-bottom:8px">
            <div class="row between" style="margin-bottom:4px"><${SideBadge} side=${side} /><span class="faint small">${members.filter((p) => { const d = model.deathT[p.username]; return !(d !== null && d !== undefined && t >= d); }).length} alive</span></div>
            ${members.map((p) => {
              const st = hpAt(health, p.username, t);
              const d = model.deathT[p.username];
              const dead = (d !== null && d !== undefined && t >= d) || st.state === "dead";
              const tr = model.trackOf[p.username];
              const pos = tr ? positionAt(tr.samples, t) : null;
              return html`<div key=${p.username} class=${"player-row" + (selected === p.username ? " sel" : "") + (hiddenSet.has(p.username) ? " off" : "")} onClick=${() => setSelected(selected === p.username ? null : p.username)}>
                <span class="dot" style=${`background:${p.color}`}></span>
                <span class="name" title=${`${p.username} · ${Object.values(p.loadout).filter(Boolean).join(" / ") || "loadout unknown"}`}>${p.username}<div class="meta">${p.operator || "?"} · spawn ${p.spawn || "?"}${tr ? "" : " · no path"}</div></span>
                <span class="meta right" style="min-width:70px">${dead ? html`<b style="color:var(--bad)">dead</b>` : st.state === "dbno" ? html`<b style="color:var(--warn)">DBNO</b>` : `${st.hp} HP`}${!dead && model.magazineAt(p.username, t) ? html`<div title="rounds in the magazine of the weapon last written">mag ${model.magazineAt(p.username, t).rounds}</div>` : null}${pos && !dead ? html`<div>${roomOf(pos) ? roomOf(pos) + " · " : ""}${model.zoneOf(pos)}</div>` : null}</span>
                <button class="btn sm" title="show / hide path" onClick=${(e) => { e.stopPropagation(); setHidden(hiddenSet.has(p.username) ? hidden.filter((x) => x !== p.username) : [...hidden, p.username]); }}>${hiddenSet.has(p.username) ? "○" : "●"}</button>
              </div>`;
            })}
          </div>`;
        })}
      </${Card}>
      <${Card} title="Events" hint=${`${events.length}${selected ? ` · ${selected}` : ""}`}>
        <div class="row" style="margin-bottom:6px">${EVENT_GROUPS.map((g) => html`<label key=${g.id} class="chk small"><input type="checkbox" checked=${!!groups[g.id]} onChange=${(e) => setGroups({ ...groups, [g.id]: e.target.checked })} /> ${g.label}</label>`)}</div>
        <div class="event-list" ref=${listRef} style="max-height:420px">
          ${events.length ? events.map((e, i) => html`<div key=${i} class=${"ev" + (i === currentIdx ? " now" : "")} onClick=${() => e.t !== null && setT(e.t)} title=${EVENT_LABEL[e.type] || e.type}>
            <span class="t">${clockLabel(e.t, e.estimated)}</span><span class="dot" style=${`background:${EVENT_COLOR[e.type] || "#fff"};flex:none`}></span><span>${e.text}</span>
          </div>`) : html`<div class="muted small">no events for this selection</div>`}
        </div>
      </${Card}>
    </div>
  </div>`;
}
