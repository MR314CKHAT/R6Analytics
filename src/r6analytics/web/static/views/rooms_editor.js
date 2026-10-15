// Settings -> Rooms: draw room polygons on the calibrated map image (or the grid) by
// clicking vertices; rooms are stored per map in the database and used everywhere.
import { html, useEffect, useMemo, useRef, useState } from "../vendor/preact-htm-standalone.module.js";
import { api } from "../lib/api.js";
import { download, useAsync } from "../lib/util.js";
import { buildTracks } from "../lib/selection.js";
import { roomPolygons } from "../lib/rooms.js";
import { MapCanvas, imagesFor } from "../components/MapCanvas.js";
import { Card, Loading, Select, Table, confirmDialog, toast } from "../components/ui.js";
import { MapPicker } from "../components/pickers.js";

export function RoomEditor({ settings, dataVersion }) {
  const [map, setMap] = useState("");
  const roomsQ = useAsync(() => (map ? api.rooms(map) : Promise.resolve({ items: [] })), [map, dataVersion]);
  const [rooms, setRooms] = useState([]);
  const [dirty, setDirty] = useState(false);
  useEffect(() => { if (roomsQ.data) { setRooms(roomsQ.data.items); setDirty(false); } }, [roomsQ.data]);
  const [draft, setDraft] = useState({ name: "", z_min: "", z_max: "", points: [] });
  const [zView, setZView] = useState("");
  const [selected, setSelected] = useState(null);
  const rounds = useAsync(() => (map ? api.rounds(map) : Promise.resolve({ items: [] })), [map, dataVersion]);
  const [roundPk, setRoundPk] = useState("");
  const previewRound = rounds.data && rounds.data.items.length ? (rounds.data.items.find((r) => String(r.id) === roundPk) || rounds.data.items[rounds.data.items.length - 1]) : null;
  const positions = useAsync(() => (previewRound ? api.positions({ rounds: String(previewRound.id) }) : Promise.resolve(null)), [previewRound && previewRound.id]);
  const tracks = useMemo(() => (positions.data && previewRound ? buildTracks(positions.data.samples, positions.data.sides, new Map([[previewRound.id, previewRound]])).map((tr) => ({ ...tr, samples: tr.samples.map((s) => ({ ...s, z: s.z + (previewRound.site_z ?? 0) })) })) : []), [positions.data, previewRound]);
  const mapApi = useRef(null);
  const zAbs = zView === "" ? null : +zView;
  const images = imagesFor(settings.map_images, map, zAbs);
  const floorFn = zAbs === null ? null : (z) => Math.abs(z - zAbs) <= 1.6;
  const polygons = [
    ...roomPolygons(rooms, zAbs).map((pg) => ({ ...pg, active: pg.label === selected })),
    ...(draft.points.length ? [{ points: draft.points, label: draft.name || "(new room)", color: "#5fd38d", active: true, closed: draft.points.length > 2 }] : []),
  ];
  const addPoint = (x, y) => setDraft({ ...draft, points: [...draft.points, [Math.round(x * 100) / 100, Math.round(y * 100) / 100]] });
  const num = (v) => (v === "" || v === null || v === undefined ? undefined : +v);
  const finish = () => {
    if (!draft.name.trim()) { toast("Give the room a name", "error"); return; }
    if (draft.points.length < 3) { toast("A room needs at least 3 points", "error"); return; }
    const entry = { map, name: draft.name.trim(), points: draft.points };
    if (num(draft.z_min) !== undefined) entry.z_min = num(draft.z_min);
    if (num(draft.z_max) !== undefined) entry.z_max = num(draft.z_max);
    setRooms([...rooms.filter((r) => r.name !== entry.name), entry]);
    setDraft({ name: "", z_min: draft.z_min, z_max: draft.z_max, points: [] });
    setDirty(true);
  };
  const remove = (name) => { setRooms(rooms.filter((r) => r.name !== name)); setDirty(true); if (selected === name) setSelected(null); };
  const save = async () => {
    try { const r = await api.saveRooms(map, rooms); setRooms(r.items); setDirty(false); toast(`${r.items.length} rooms saved for ${map}`, "ok"); } catch (err) { toast(err.message, "error"); }
  };
  const exportJson = () => download(`rooms_${map || "all"}.json`, JSON.stringify(rooms, null, 1), "application/json");
  const coverage = useAsync(() => (map && !dirty ? api.roomCoverage(map) : Promise.resolve(null)), [map, dirty, roomsQ.data]);
  const cov = coverage.data && coverage.data.items.length ? coverage.data.items[0] : null;
  const publish = async () => {
    try { const r = await api.publishRooms(map); toast(`${r.rooms} rooms written to ${r.written}`, "ok"); } catch (err) { toast(err.message, "error"); }
  };
  const importJson = (file) => {
    const reader = new FileReader();
    reader.onload = () => {
      try {
        const data = JSON.parse(String(reader.result));
        const list = (Array.isArray(data) ? data : data.items || []).filter((r) => r && r.points).map((r) => ({ ...r, map }));
        if (!list.length) throw new Error("no rooms in the file");
        setRooms([...rooms.filter((r) => !list.some((x) => x.name === r.name)), ...list]); setDirty(true); toast(`${list.length} rooms loaded (not saved yet)`, "ok");
      } catch (err) { toast("Import failed: " + err.message, "error"); }
    };
    reader.readAsText(file);
  };
  return html`<${Card} title="Rooms (polygons)" hint="draw once per map, used in protocol, viewer, positioning and event timeline">
    <div class="small muted" style="margin-bottom:8px">Pick a map, optionally a level (absolute z in metres, e.g. the z shown in the viewer tooltip), then click the vertices of a room on the canvas (the paths of one round and your calibrated image help). Name it, set its z range if the map has several floors at that spot, and press "finish room". Rooms are stored when you press "save". Export/import as JSON to share them with teammates.</div>
    <div class="row" style="margin-bottom:8px">
      <${MapPicker} value=${map} onChange=${(v) => { setMap(v); setDraft({ name: "", z_min: "", z_max: "", points: [] }); setSelected(null); }} dataVersion=${dataVersion} allowAll=${true} />
      ${map ? html`<input class="input" style="width:150px" type="number" step="0.5" placeholder="level z (m), empty = all" value=${zView} onInput=${(e) => setZView(e.target.value)} title="show only paths, images and rooms near this absolute z" />` : null}
      ${rounds.data && rounds.data.items.length ? html`<${Select} value=${roundPk} placeholder="preview round (latest)" options=${rounds.data.items.map((r) => ({ value: String(r.id), label: `R${r.round_number + 1} · ${r.site || "?"} · ${r.timestamp ? r.timestamp.slice(0, 10) : ""}` }))} onChange=${setRoundPk} />` : null}
      ${map ? html`<button class="btn sm" onClick=${() => mapApi.current && mapApi.current.fit()}>⤢ fit</button>` : null}
    </div>
    ${!map ? html`<div class="muted small">choose a map</div>` : roomsQ.loading ? html`<${Loading} />` : html`
      <div class="viewer" style="grid-template-columns:minmax(0,1fr) 340px">
        <div>
          <${MapCanvas} tracks=${tracks} points=${previewRound && previewRound.site_x !== null ? [{ x: previewRound.site_x, y: previewRound.site_y, z: previewRound.site_z ?? 0, t: null, color: "#52b8ff", shape: "ring", size: 8, tip: "site centre" }] : []} time=${null} trail="all" floor=${floorFn} showNames=${true} height=${520} fitKey=${`${map}|${previewRound && previewRound.id}`} api=${mapApi} images=${images} imageAlpha=${0.6} lineWidth=${0.8} polygons=${polygons} onClick=${addPoint} />
          <div class="faint small" style="margin-top:6px">click = add a vertex to the new room · ${tracks.length} paths of the preview round · ${images.length} image(s)</div>
        </div>
        <div class="stack">
          <div class="stack" style="border:1px solid var(--line-strong);border-radius:6px;padding:10px">
            <div class="lbl">New room (${draft.points.length} points)</div>
            <input class="input" placeholder="name, e.g. Kitchen" value=${draft.name} onInput=${(e) => setDraft({ ...draft, name: e.target.value })} />
            <div class="row"><input class="input" style="width:110px" type="number" step="0.5" placeholder="z min (m)" value=${draft.z_min} onInput=${(e) => setDraft({ ...draft, z_min: e.target.value })} /><input class="input" style="width:110px" type="number" step="0.5" placeholder="z max (m)" value=${draft.z_max} onInput=${(e) => setDraft({ ...draft, z_max: e.target.value })} /></div>
            <div class="row">
              <button class="btn primary" onClick=${finish} disabled=${draft.points.length < 3 || !draft.name.trim()}>finish room</button>
              <button class="btn sm" onClick=${() => setDraft({ ...draft, points: draft.points.slice(0, -1) })} disabled=${!draft.points.length}>undo point</button>
              <button class="btn sm" onClick=${() => setDraft({ ...draft, points: [] })} disabled=${!draft.points.length}>clear</button>
            </div>
          </div>
          <div class="row between">
            <span class="lbl" style="margin:0">Rooms on ${map} (${rooms.length})${dirty ? html` <span style="color:var(--warn)">· unsaved</span>` : ""}</span>
            <span class="row"><button class="btn primary sm" onClick=${save} disabled=${!dirty}>save</button><button class="btn sm" onClick=${exportJson} disabled=${!rooms.length}>export JSON</button><button class="btn sm" onClick=${publish} disabled=${!rooms.length || dirty} title="write config/rooms/<map>.json so the whole team gets these rooms">publish to config</button><label class="btn sm">import JSON<input type="file" accept="application/json,.json" style="display:none" onChange=${(e) => e.target.files[0] && importJson(e.target.files[0])} /></label></span>
          </div>
          ${cov && cov.rooms ? html`<div class="note-box small">Coverage: ${cov.pct}% of ${cov.samples.toLocaleString("en-US")} stored position samples on ${map} fall into a room.${cov.rounds.length && cov.rounds[0].pct !== null && cov.rounds[0].pct < 80 ? ` Lowest rounds: ${cov.rounds.slice(0, 3).map((r) => `R${r.round_number + 1} (match ${r.match_pk}) ${r.pct}%`).join(", ")} – open them in the viewer to see which area is missing.` : ""}</div>` : null}
          <${Table} dense rows=${rooms} rowKey=${(r) => r.name} pageSize=${40} onRowClick=${(r) => setSelected(selected === r.name ? null : r.name)} selectedKey=${selected || undefined} columns=${[
            { key: "name", label: "Room" },
            { key: "z_min", label: "z", format: (v, r) => (r.z_min === undefined && r.z_max === undefined ? "all" : `${r.z_min ?? "−∞"} … ${r.z_max ?? "∞"}`) },
            { key: "points", label: "Pts", num: true, format: (v) => v.length },
            { key: "source", label: "Source", format: (v) => (v === "database" || !v ? "db" : html`<span title=${v}>file</span>`) },
            { key: "name", label: "", format: (v) => html`<button class="btn sm danger" onClick=${(e) => { e.stopPropagation(); if (confirmDialog(`Delete room ${v}?`)) remove(v); }}>✕</button>` },
          ]} emptyText="no rooms yet" />
        </div>
      </div>`}
  </${Card}>`;
}
