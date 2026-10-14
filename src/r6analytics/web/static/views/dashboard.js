import { html } from "../vendor/preact-htm-standalone.module.js";
import { api } from "../lib/api.js";
import { EVENT_LABEL, fmt, fmtDate, href, ratio, useAsync } from "../lib/util.js";
import { Bars } from "../components/charts.js";
import { Card, Empty, ErrorBox, Loading, Stat, Table } from "../components/ui.js";
import { matchLabel } from "../components/pickers.js";

export function Dashboard({ dataVersion, importState }) {
  const status = useAsync(() => api.status(), [dataVersion]);
  const matches = useAsync(() => api.matches(), [dataVersion]);
  const players = useAsync(() => api.players(), [dataVersion]);
  const maps = useAsync(() => api.maps(), [dataVersion]);
  if (status.error) return html`<${ErrorBox} error=${status.error} retry=${status.reload} />`;
  if (status.loading || !status.data) return html`<${Loading} />`;
  const s = status.data;
  if (!s.matches) {
    return html`<div class="page-head"><h1>Dashboard</h1></div>
      <${Empty} title="Noch keine Daten" text="Importiere Replay-Ordner aus dem MatchReplay-Verzeichnis des Spiels. Die Analyse läuft komplett lokal." action=${html`<a class="btn primary" href="#/matches?import=1">Replays importieren</a>`} />`;
  }
  const recent = (matches.data ? matches.data.items : []).slice(0, 8);
  const topPlayers = (players.data ? players.data.items : []).slice(0, 10);
  const quality = (matches.data ? matches.data.items : []).reduce((a, m) => a + (m.quality_notes || 0), 0);
  const noAnalysis = (matches.data ? matches.data.items : []).filter((m) => !m.has_analysis).length;
  const eventItems = Object.entries(s.event_types || {}).sort((a, b) => b[1] - a[1]).slice(0, 12).map(([k, v]) => ({ label: EVENT_LABEL[k] || k, value: v, color: "var(--cyan)" }));
  const imp = importState && importState.status === "running" ? importState : null;
  return html`
    <div class="page-head"><div><div class="crumbs">lokale Datenbank · ${s.database}</div><h1>Dashboard</h1></div>
      <div class="actions"><a class="btn primary" href="#/matches?import=1">Replays importieren</a></div></div>
    <div class="grid cols-6">
      <${Stat} label="Matches" value=${fmt(s.matches)} />
      <${Stat} label="Runden" value=${fmt(s.rounds)} />
      <${Stat} label="Spieler" value=${fmt(s.players)} sub="eindeutige Namen" />
      <${Stat} label="Karten" value=${fmt(s.maps)} />
      <${Stat} label="Ereignisse" value=${fmt(s.events)} sub="dekodiert" />
      <${Stat} label="Positionen" value=${fmt(s.positions)} sub="Samples (~1/s, Zeit geschätzt)" />
    </div>
    ${imp ? html`<div class="note-box" style="margin-top:14px">Import läuft: ${imp.files_done}/${imp.files_total} Dateien, ${imp.matches_done} Matches fertig · ${imp.current_file || ""}</div>` : null}
    <div class="grid cols-2" style="margin-top:14px">
      <${Card} title="Letzte Matches" hint="nach Spielzeit">
        ${matches.loading ? html`<${Loading} />` : html`<${Table} dense rows=${recent} rowKey=${(m) => m.id} onRowClick=${(m) => (location.hash = `#/matches/${m.id}`)} columns=${[
          { key: "first_timestamp", label: "Datum", format: (v) => fmtDate(v) },
          { key: "map_name", label: "Karte" },
          { key: "match_type", label: "Typ" },
          { key: "final_scores", label: "Stand", format: (v, m) => v ? `${(m.team_names || []).join(" vs ")} ${v.join(":")}` : "–" },
          { key: "rounds", label: "Runden", num: true },
          { key: "players", label: "Spieler", num: true, format: (v) => v.length },
        ]} />`}
      </${Card}>
      <${Card} title="Datenqualität" hint="was fehlt, steht hier">
        <div class="stack">
          <div>Runden mit Decoder-Hinweisen: <b>${fmt(quality)}</b> von ${fmt(s.rounds)} <span class="faint">(Reconnects, fehlende Header-Zeilen, Site nicht bestimmt)</span></div>
          <div>Matches ohne Analyse-Dokument: <b>${fmt(noAnalysis)}</b></div>
          <div>Notizen: <b>${fmt(s.notes)}</b></div>
          <div class="note-box">Bewegungszeiten sind geschätzt (Anker: Spawn, Tode, Rundenende). Schadensquelle ist „wahrscheinlich“ (nächster gegnerischer Schuss). Raumnamen zeichnet das aktuelle Spiel nicht auf; Orte sind Abstand zur Site und Ebene. Details unter Einstellungen → Fähigkeiten.</div>
        </div>
      </${Card}>
      <${Card} title="Ereignistypen" hint="gesamte Datenbank"><${Bars} items=${eventItems} /></${Card}>
      <${Card} title="Letzte Importe">
        ${(s.recent_imports || []).length ? html`<${Table} dense rows=${s.recent_imports} rowKey=${(r) => r.id} columns=${[
          { key: "started_at", label: "Start", format: (v) => fmtDate(v) },
          { key: "folder", label: "Ordner", format: (v) => html`<span title=${v}>${v.split(/[\\/]/).slice(-1)[0]}</span>` },
          { key: "status", label: "Status" },
          { key: "files_done", label: "Dateien", num: true, format: (v, r) => `${v}/${r.files_total}${r.files_skipped ? ` (${r.files_skipped} übersprungen)` : ""}` },
          { key: "errors_json", label: "Fehler", num: true, format: (v) => { try { return JSON.parse(v || "[]").length; } catch { return "?"; } } },
        ]} />` : html`<div class="muted">noch keine Importe</div>`}
      </${Card}>
      <${Card} title="Karten">
        ${maps.data ? html`<${Bars} items=${maps.data.items.map((m) => ({ label: m.map_name, value: m.rounds, sub: `${m.matches} M.`, color: "var(--accent)" }))} format=${(v) => `${v} R.`} />` : html`<${Loading} />`}
      </${Card}>
      <${Card} title="Spieler mit den meisten Runden" hint="K/D aus dem Killfeed">
        ${players.loading ? html`<${Loading} />` : html`<${Table} dense rows=${topPlayers} rowKey=${(p) => p.username} onRowClick=${(p) => (location.hash = href(`/players/${encodeURIComponent(p.username)}`))} columns=${[
          { key: "username", label: "Spieler" }, { key: "rounds", label: "Runden", num: true }, { key: "kills", label: "K", num: true }, { key: "deaths", label: "D", num: true },
          { key: "kd", label: "K/D", num: true, sortValue: (p) => p.deaths ? p.kills / p.deaths : p.kills, format: (v, p) => ratio(p.kills, p.deaths) },
          { key: "survived", label: "Überlebt", num: true, format: (v, p) => `${v}/${p.rounds}` },
        ]} />`}
      </${Card}>
    </div>`;
}
