import { html, useMemo, useRef, useState } from "../vendor/preact-htm-standalone.module.js";
import { api } from "../lib/api.js";
import { EVENT_LABEL, fmt, useAsync, usePersisted } from "../lib/util.js";
import { heatGrid } from "../lib/geometry.js";
import { SelectionControls, floorLabelRel, useRoundSelection } from "../lib/selection.js";
import { MapCanvas } from "../components/MapCanvas.js";
import { Card, Empty, ErrorBox, Loading, Select, Stat } from "../components/ui.js";

const MODES = [
  { id: "samples", label: "Positionsproben", text: "Zählt Positionsproben pro Zelle (etwa eine Probe pro Sekunde und Spieler). Zeigt, wo sich Spieler aufgehalten haben; längere Aufenthalte liefern mehr Proben und wiegen deshalb schwerer." },
  { id: "dwell", label: "Aufenthaltsdauer", text: "Summiert je Probe die geschätzte Zeit bis zur nächsten Probe desselben Spielers (gekappt bei 3 s) in der Zelle. Ergebnis in Sekunden. Die Zeitachse stammt aus der geschätzten Bewegungsuhr (Fehler im Median ~1,5 s)." },
  { id: "events", label: "Ereignisse", text: "Zählt Ereignisse pro Zelle an der geschätzten Position des Akteurs (Kill: Schütze; Tod: Opfer). Positionen werden aus dem Pfad zur Ereigniszeit abgeleitet." },
];
const EVENT_CHOICES = ["kill", "death", "downed", "plant_complete", "disable_complete", "gadget_deployed", "drone_deployed", "wall_hit"];

export function Heatmaps({ dataVersion }) {
  const sel = useRoundSelection("heat", dataVersion);
  const [mode, setMode] = usePersisted("heat.mode", "samples");
  const [cell, setCell] = usePersisted("heat.cell", 2);
  const [floor, setFloor] = useState("all");
  const [eventTypes, setEventTypes] = usePersisted("heat.types", ["kill", "death"]);
  const [showPaths, setShowPaths] = usePersisted("heat.paths", false);
  const mapApi = useRef(null);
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
  const unit = mode === "dwell" ? "s" : mode === "events" ? "Ereignisse" : "Proben";
  const tracks = useMemo(() => (showPaths ? sel.tracks.map((tr) => ({ ...tr, color: "#ffffff", showSpawn: false })) : []), [sel.tracks, showPaths]);
  const legend = html`<div class="heat-legend"><span>wenig</span><span class="ramp"></span><span>viel (max ${fmt(heat.max, mode === "dwell" ? 1 : 0)} ${unit})</span></div>`;
  return html`
    <div class="page-head"><div><div class="crumbs">Analytics</div><h1>Heatmaps</h1></div>
      <div class="actions">
        <button class="btn" onClick=${() => mapApi.current && mapApi.current.fit()}>⤢ Einpassen</button>
        <button class="btn" onClick=${() => mapApi.current && mapApi.current.screenshot(`heatmap_${sel.map || "map"}_${mode}.png`)}>📷 Screenshot</button>
        <button class="btn" onClick=${() => mapApi.current && mapApi.current.fullscreen()}>⛶ Vollbild</button>
      </div></div>
    <div class="viewer">
      <div>
        <${Card} style="margin-bottom:12px">
          <${SelectionControls} sel=${sel} dataVersion=${dataVersion}>
            <${Select} value=${mode} options=${MODES.map((m) => ({ value: m.id, label: m.label }))} onChange=${setMode} />
            <${Select} value=${String(cell)} options=${[1, 1.5, 2, 3, 5].map((c) => ({ value: String(c), label: `Zelle ${c} m` }))} onChange=${(v) => setCell(+v)} />
            <${Select} value=${floor} options=${[{ value: "all", label: "alle Ebenen" }, ...sel.floors.map((b) => ({ value: String(b), label: floorLabelRel(b) }))]} onChange=${setFloor} />
            <label class="chk"><input type="checkbox" checked=${showPaths} onChange=${(e) => setShowPaths(e.target.checked)} /> Pfade darüber</label>
          </${SelectionControls}>
          ${mode === "events" ? html`<div style="margin-top:8px">${EVENT_CHOICES.map((ty) => html`<span key=${ty} class=${"chip" + (eventTypes.includes(ty) ? " on" : "")} onClick=${() => setEventTypes(eventTypes.includes(ty) ? eventTypes.filter((x) => x !== ty) : [...eventTypes, ty])}>${EVENT_LABEL[ty] || ty}</span>`)}</div>` : null}
        </${Card}>
        ${!sel.map ? html`<${Empty} title="Karte wählen" text="Heatmaps fassen Positionsproben oder Ereignisse mehrerer Runden derselben Karte in einem Raster zusammen." />`
          : sel.positions.error ? html`<${ErrorBox} error=${sel.positions.error} retry=${sel.positions.reload} />`
          : sel.positions.loading || events.loading ? html`<${Loading} text="rechne Heatmap …" />`
          : !sel.selected.length ? html`<${Empty} title="Keine Runde gewählt" text="Runden oben anklicken." />`
          : heat.max === 0 ? html`<${Empty} title="Keine Daten in dieser Auswahl" text=${mode === "events" ? "Keine Ereignisse mit bekannter Position für die gewählten Typen, Spieler und das Zeitfenster." : "Keine Positionsproben für die gewählten Runden, Spieler, Seite, Ebene und das Zeitfenster."} />`
          : html`<${MapCanvas} tracks=${tracks} points=${sel.sitePoints} heat=${heat} time=${null} trail="all" floor=${zFilter} showNames=${false} height=${600} fitKey=${`${sel.key}|${mode}|${cell}`} api=${mapApi} legend=${legend} lineWidth=${0.6} />`}
      </div>
      <div class="side-panel">
        <div class="grid cols-2">
          <${Stat} label="Runden" value=${sel.selected.length} />
          <${Stat} label="Pfade" value=${sel.tracks.length} />
          <${Stat} label=${mode === "events" ? "Ereignisse" : "Proben"} value=${fmt(mode === "events" ? eventPoints.length : (sel.positions.data ? sel.positions.data.count : 0))} />
          <${Stat} label="Zellen" value=${fmt(heat.cells.size)} sub=${`Summe ${fmt(heat.total, mode === "dwell" ? 0 : 0)} ${unit}`} />
        </div>
        <${Card} title=${modeInfo.label} hint="was die Farbe bedeutet">
          <div class="small muted">${modeInfo.text}</div>
          <div class="small muted" style="margin-top:8px">Farbskala: Wurzel des Zellwerts relativ zum Maximum (dunkel = wenig, rot = Maximum). Zellen ohne Wert bleiben leer.</div>
        </${Card}>
        <${Card} title="Einschränkungen">
          <ul class="small muted" style="margin:0;padding-left:18px">
            <li>Positionen sind nur für Spieler mit Pfad vorhanden (Pawn-Zuordnung); Spieler ohne Pfad fehlen in der Heatmap.</li>
            <li>Zeitfenster und Aufenthaltsdauer beruhen auf der geschätzten Bewegungsuhr.</li>
            <li>Ebenen sind 3-m-Bänder relativ zur Site-Mitte, keine echten Stockwerke.</li>
            <li>Ereignisorte sind die Pfadposition zur Ereigniszeit, nicht die exakte Trefferposition.</li>
          </ul>
        </${Card}>
      </div>
    </div>`;
}
