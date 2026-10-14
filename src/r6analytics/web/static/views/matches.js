import { html, useEffect, useState } from "../vendor/preact-htm-standalone.module.js";
import { api } from "../lib/api.js";
import { fmtDate, href, navigate, useAsync, usePersisted } from "../lib/util.js";
import { Badge, Card, Empty, ErrorBox, Loading, Progress, Select, Table, confirmDialog, toast } from "../components/ui.js";

function FolderBrowser({ onSelect, selected }) {
  const [path, setPath] = useState(null);
  const listing = useAsync(() => api.browse(path), [path]);
  if (listing.error) return html`<${ErrorBox} error=${listing.error} retry=${listing.reload} />`;
  if (listing.loading) return html`<${Loading} text="lese Ordner …" />`;
  const data = listing.data;
  return html`<div>
    <div class="row small muted" style="margin-bottom:6px">
      ${data.roots ? "Erlaubte Replay-Ordner (weitere unter Einstellungen):" : html`<button class="btn sm" onClick=${() => setPath(null)}>⌂ Wurzeln</button> <button class="btn sm" onClick=${() => setPath(data.parent)}>↑ übergeordnet</button> <span class="mono" title=${data.path}>${data.path}</span>`}
    </div>
    ${!data.roots && data.this.is_match ? html`<div class="folder"><input type="checkbox" checked=${selected.has(data.path)} onChange=${() => onSelect(data.path)} /><span class="n">dieser Ordner (${data.this.rec_files} Replays)</span></div>` : null}
    ${data.entries.length ? data.entries.map((e) => html`<div key=${e.path} class="folder">
      <input type="checkbox" checked=${selected.has(e.path)} onChange=${() => onSelect(e.path)} title="zum Import markieren" />
      <span class="n" title=${e.path}>${e.name}</span>
      ${e.is_match ? html`<${Badge} kind=${e.imported_files >= e.rec_files ? "good" : e.imported_files ? "warn" : ""}>${e.rec_files} Replays${e.imported_files ? ` · ${e.imported_files} importiert` : ""}</${Badge}>` : html`<span class="faint small">${e.subfolders} Unterordner</span>`}
      ${e.subfolders || !e.is_match ? html`<button class="btn sm" onClick=${() => setPath(e.path)}>öffnen ›</button>` : null}
    </div>`) : html`<div class="muted small">keine Unterordner</div>`}
  </div>`;
}

export function ImportPanel({ importState, onClose }) {
  const [selected, setSelected] = useState(new Set());
  const [force, setForce] = useState(false);
  const [busy, setBusy] = useState(false);
  const running = importState && importState.status === "running";
  const toggle = (p) => setSelected((s) => { const n = new Set(s); n.has(p) ? n.delete(p) : n.add(p); return n; });
  const start = async () => {
    setBusy(true);
    try {
      const r = await api.startImport([...selected], force);
      toast(`Import gestartet: ${r.matches} Match-Ordner`, "ok");
      setSelected(new Set());
    } catch (err) { toast(err.message, "error"); }
    setBusy(false);
  };
  const cancel = async () => { try { await api.cancelImport(); toast("Abbruch angefordert"); } catch (err) { toast(err.message, "error"); } };
  return html`<${Card} title="Replays importieren" hint="Ordner mit .rec-Dateien, lokal" actions=${onClose ? html`<button class="btn sm" onClick=${onClose}>schließen</button>` : null}>
    <div class="grid cols-2">
      <div><${FolderBrowser} selected=${selected} onSelect=${toggle} /></div>
      <div class="stack">
        <div><span class="lbl">Ausgewählt (${selected.size})</span>${[...selected].map((p) => html`<div key=${p} class="mono small" title=${p}>${p.split(/[\\/]/).slice(-2).join("/")}</div>`)}</div>
        <label class="chk"><input type="checkbox" checked=${force} onChange=${(e) => setForce(e.target.checked)} /> bereits importierte Dateien erneut dekodieren (nach Decoder-Updates)</label>
        <div class="row">
          <button class="btn primary" disabled=${!selected.size || running || busy} onClick=${start}>${busy ? "…" : "Import starten"}</button>
          ${running ? html`<button class="btn danger" onClick=${cancel}>abbrechen</button>` : null}
        </div>
        ${importState && importState.status !== "idle" ? html`<div class="stack">
          <div class="small">Status: <b>${importState.status}</b> ${importState.current_folder ? html`· <span class="mono">${importState.current_folder.split(/[\\/]/).slice(-1)[0]}</span>` : ""} ${importState.current_file ? html`· ${importState.current_file}` : ""}</div>
          <${Progress} value=${importState.files_done || 0} max=${importState.files_total || 0} />
          <div class="small muted">${importState.files_done || 0} / ${importState.files_total || 0} Dateien · ${importState.files_skipped || 0} übersprungen (unverändert) · ${importState.matches_done || 0} Matches fertig</div>
          ${importState.errors && importState.errors.length ? html`<div class="note-box bad"><b>${importState.errors.length} Fehler</b><div class="mono small" style="max-height:120px;overflow:auto">${importState.errors.map((e, i) => html`<div key=${i}>${e}</div>`)}</div></div>` : null}
        </div>` : null}
        <div class="note-box small">Eine Runde braucht je nach Rechner 5 bis 15 Sekunden (Dekodierung des Bewegungsteils). Ein fehlerhaftes Replay wird protokolliert und übersprungen. Schon importierte, unveränderte Dateien werden ausgelassen.</div>
      </div>
    </div>
  </${Card}>`;
}

export function Matches({ route, dataVersion, importState, bump }) {
  const [filters, setFilters] = usePersisted("matches.filters", { q: "", map: "", type: "" });
  const [showImport, setShowImport] = useState(!!route.query.import);
  useEffect(() => { if (route.query.import) setShowImport(true); }, [route.query.import]);
  const matches = useAsync(() => api.matches({ q: filters.q, map: filters.map, type: filters.type }), [dataVersion, filters.q, filters.map, filters.type]);
  const maps = useAsync(() => api.maps(), [dataVersion]);
  const remove = async (m) => {
    if (!confirmDialog(`Match ${m.match_id} (${m.map_name}, ${m.rounds} Runden) aus der Datenbank entfernen? Die Replay-Dateien bleiben unberührt.`)) return;
    try { await api.deleteMatch(m.id); toast("Match entfernt", "ok"); bump(); } catch (err) { toast(err.message, "error"); }
  };
  const reanalyze = async (m) => {
    try { const r = await api.reanalyze(m.id); toast(r.started ? "Neu-Dekodierung gestartet" : (r.error ? "Analyse fehlgeschlagen: " + r.error : "Analyse aus gespeicherten Daten erneuert"), r.error ? "error" : "ok"); if (!r.started) bump(); } catch (err) { toast(err.message, "error"); }
  };
  const types = matches.data ? [...new Set(matches.data.items.map((m) => m.match_type).filter(Boolean))] : [];
  return html`
    <div class="page-head"><h1>Matches</h1><div class="actions"><button class="btn primary" onClick=${() => setShowImport(!showImport)}>${showImport ? "Import ausblenden" : "Replays importieren"}</button></div></div>
    ${showImport ? html`<div style="margin-bottom:14px"><${ImportPanel} importState=${importState} onClose=${() => setShowImport(false)} /></div>` : null}
    <${Card}>
      <div class="row" style="margin-bottom:10px">
        <input class="input" placeholder="Suche: Karte, Spieler, Match-ID, Ordner" value=${filters.q} onInput=${(e) => setFilters({ ...filters, q: e.target.value })} style="min-width:280px" />
        <${Select} value=${filters.map} placeholder="alle Karten" options=${(maps.data ? maps.data.items : []).map((m) => ({ value: m.map_name, label: m.map_name }))} onChange=${(v) => setFilters({ ...filters, map: v })} />
        <${Select} value=${filters.type} placeholder="alle Typen" options=${types.map((t) => ({ value: t, label: t }))} onChange=${(v) => setFilters({ ...filters, type: v })} />
        <button class="btn sm" onClick=${() => setFilters({ q: "", map: "", type: "" })}>Filter zurücksetzen</button>
      </div>
      ${matches.error ? html`<${ErrorBox} error=${matches.error} retry=${matches.reload} />` : matches.loading ? html`<${Loading} />` : !matches.data.items.length ? html`<${Empty} title="Keine Matches" text=${filters.q || filters.map || filters.type ? "Kein Match passt zu den Filtern." : "Noch nichts importiert."} action=${!(filters.q || filters.map || filters.type) ? html`<button class="btn primary" onClick=${() => setShowImport(true)}>Replays importieren</button>` : null} />` : html`<${Table} rows=${matches.data.items} rowKey=${(m) => m.id} pageSize=${20} onRowClick=${(m) => navigate(`/matches/${m.id}`)} columns=${[
        { key: "first_timestamp", label: "Datum", format: (v) => fmtDate(v) },
        { key: "map_name", label: "Karte" },
        { key: "match_type", label: "Typ" },
        { key: "team_names", label: "Teams", format: (v, m) => v ? `${v[0]} vs ${v[1]}` : "–" },
        { key: "final_scores", label: "Stand", format: (v) => v ? v.join(" : ") : "–" },
        { key: "rounds", label: "Runden", num: true },
        { key: "players", label: "Spieler", format: (v) => html`<span title=${v.join(", ")}>${v.slice(0, 4).join(", ")}${v.length > 4 ? ` +${v.length - 4}` : ""}</span>` },
        { key: "quality_notes", label: "Hinweise", num: true, format: (v) => v ? html`<${Badge} kind="warn">${v} Runden</${Badge}>` : html`<${Badge} kind="good">ok</${Badge}>` },
        { key: "has_analysis", label: "Analyse", format: (v, m) => v ? html`<${Badge} kind="good">ja</${Badge}>` : html`<${Badge} kind="bad" title=${m.analysis_error || ""}>fehlt</${Badge}>` },
        { key: "id", label: "", format: (v, m) => html`<span class="row" onClick=${(e) => e.stopPropagation()}>
          <a class="btn sm" href=${href(`/viewer/${m.id}/0`)} title="Replay Viewer, Runde 1">▶</a>
          <button class="btn sm" onClick=${() => reanalyze(m)} title="neu analysieren (Decoder-Update)">↻</button>
          <button class="btn sm danger" onClick=${() => remove(m)} title="aus Datenbank entfernen">✕</button></span>` },
      ]} />`}
    </${Card}>`;
}
