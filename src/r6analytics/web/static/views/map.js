import { html, useMemo, useRef, useState } from "../vendor/preact-htm-standalone.module.js";
import { api } from "../lib/api.js";
import { EVENT_COLOR, EVENT_LABEL, clockLabel, fmt, useAsync, usePersisted } from "../lib/util.js";
import { SelectionControls, floorLabelRel, useRoundSelection } from "../lib/selection.js";
import { MapCanvas } from "../components/MapCanvas.js";
import { Card, Empty, ErrorBox, Loading, Select, Stat } from "../components/ui.js";

const EVENT_TYPES = "kill,death,plant_complete,disable_complete";

export function TacticalMap({ dataVersion }) {
  const sel = useRoundSelection("map", dataVersion);
  const [floor, setFloor] = useState("all");
  const [showEvents, setShowEvents] = usePersisted("map.events", true);
  const [showSpawns, setShowSpawns] = usePersisted("map.spawns", true);
  const [trail, setTrail] = usePersisted("map.trail", "all");
  const [highlight, setHighlight] = useState(null);
  const mapApi = useRef(null);
  const events = useAsync(() => (sel.key && showEvents ? api.events({ rounds: sel.key, types: EVENT_TYPES, limit: 5000 }) : Promise.resolve(null)), [sel.key, showEvents, dataVersion]);
  const points = useMemo(() => {
    const pts = [...sel.sitePoints];
    if (events.data) {
      for (const e of events.data.items) {
        if (e.x === null || e.x === undefined) continue;
        if (sel.side !== "both") { const sides = (sel.positions.data && sel.positions.data.sides[String(e.round_pk)]) || {}; const who = e.actor || e.target; if (sides[who] && sides[who] !== sel.side) continue; }
        if (sel.players.length && !sel.players.includes(e.actor) && !sel.players.includes(e.target)) continue;
        const r = sel.roundById.get(e.round_pk);
        const z = r && r.site_z !== null && r.site_z !== undefined ? e.z - r.site_z : e.z;
        const text = e.type === "kill" ? `${e.actor} tötet ${e.target}` : e.type === "death" ? `${e.actor} stirbt${e.target ? ` durch ${e.target}` : ""}` : `${e.actor} ${EVENT_LABEL[e.type] || e.type}`;
        pts.push({ x: e.x, y: e.y, z, t: null, color: EVENT_COLOR[e.type] || "#fff", shape: e.type === "death" ? "x" : "diamond", size: e.type === "kill" || e.type === "death" ? 5 : 7, tip: `R${e.round_number + 1} ${clockLabel(e.t, !!e.estimated)} ${text}` });
      }
    }
    return pts;
  }, [events.data, sel.sitePoints, sel.side, sel.players, sel.roundById, sel.positions.data]);
  const tracks = useMemo(() => sel.tracks.map((tr) => ({ ...tr, showSpawn: showSpawns, highlight: highlight === tr.key })), [sel.tracks, showSpawns, highlight]);
  const floorFn = floor === "all" ? null : (z) => Math.round(z / 3) === +floor;
  const sampleCount = sel.positions.data ? sel.positions.data.count : 0;
  const legend = html`<div>Orange = Angriff · Blau = Verteidigung · Ring = Spawn / Site-Mitte · ◆ Kill/Plant/Defuse · ✕ Tod</div><div>Raster 10 m · Ebenen relativ zur Site-Ebene (3 m)</div>`;
  return html`
    <div class="page-head"><div><div class="crumbs">Replay</div><h1>Tactical Map</h1></div>
      <div class="actions">
        <button class="btn" onClick=${() => mapApi.current && mapApi.current.fit()}>⤢ Einpassen</button>
        <button class="btn" onClick=${() => mapApi.current && mapApi.current.screenshot(`tactical_${sel.map || "map"}.png`)}>📷 Screenshot</button>
        <button class="btn" onClick=${() => mapApi.current && mapApi.current.fullscreen()}>⛶ Vollbild</button>
      </div></div>
    <div class="viewer">
      <div>
        <${Card} style="margin-bottom:12px">
          <${SelectionControls} sel=${sel} dataVersion=${dataVersion}>
            <${Select} value=${floor} options=${[{ value: "all", label: "alle Ebenen" }, ...sel.floors.map((b) => ({ value: String(b), label: floorLabelRel(b) }))]} onChange=${setFloor} />
            <${Select} value=${trail} options=${[{ value: "all", label: "Pfade zeigen" }, { value: "none", label: "nur Endpunkte" }]} onChange=${setTrail} />
            <label class="chk"><input type="checkbox" checked=${showEvents} onChange=${(e) => setShowEvents(e.target.checked)} /> Kills/Plants</label>
            <label class="chk"><input type="checkbox" checked=${showSpawns} onChange=${(e) => setShowSpawns(e.target.checked)} /> Spawns</label>
          </${SelectionControls}>
        </${Card}>
        ${!sel.map ? html`<${Empty} title="Karte wählen" text="Die Tactical Map legt die geschätzten Pfade mehrerer Runden derselben Karte übereinander." />`
          : sel.positions.error ? html`<${ErrorBox} error=${sel.positions.error} retry=${sel.positions.reload} />`
          : sel.positions.loading ? html`<${Loading} text="lade Positionen …" />`
          : !sel.selected.length ? html`<${Empty} title="Keine Runde gewählt" text="Runden oben anklicken." />`
          : html`<${MapCanvas} tracks=${tracks} points=${points} time=${null} trail=${trail} floor=${floorFn} showNames=${false} height=${600} fitKey=${sel.key} api=${mapApi} legend=${legend} lineWidth=${1} />`}
        ${sel.positions.data && sel.positions.data.truncated ? html`<div class="note-box warn" style="margin-top:8px">Die Positionsabfrage wurde bei ${fmt(sampleCount)} Proben gekappt. Weniger Runden oder Spieler wählen.</div>` : null}
      </div>
      <div class="side-panel">
        <div class="grid cols-2">
          <${Stat} label="Runden" value=${sel.selected.length} />
          <${Stat} label="Pfade" value=${tracks.length} />
          <${Stat} label="Proben" value=${fmt(sampleCount)} sub="~1 pro Sekunde" />
          <${Stat} label="Ereignisse" value=${events.data ? events.data.items.length : 0} />
        </div>
        <${Card} title="Pfade" hint="Klick = hervorheben">
          <div class="event-list" style="max-height:480px">
            ${tracks.length ? tracks.map((tr) => html`<div key=${tr.key} class=${"ev" + (highlight === tr.key ? " now" : "")} onClick=${() => setHighlight(highlight === tr.key ? null : tr.key)}>
              <span class="dot" style=${`background:${tr.color};flex:none`}></span><span style="flex:1">${tr.label} <span class="faint">${tr.sublabel}${tr.round && tr.round.site ? " · " + tr.round.site.split(",")[0] : ""}</span></span><span class="faint">${tr.samples.length}</span>
            </div>`) : html`<div class="muted small">keine Pfade</div>`}
          </div>
        </${Card}>
        <div class="note-box">Kein Kartenbild: Das Projekt enthält keine Karten-Blueprints, deshalb ist der Hintergrund ein 10-m-Raster in Spielkoordinaten. Die Site-Mitte (Mittel der Verteidiger-Spawns) ist als blauer Ring markiert. Zeiten entlang der Pfade sind geschätzt.</div>
      </div>
    </div>`;
}
