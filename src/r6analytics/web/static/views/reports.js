import { html, useState } from "../vendor/preact-htm-standalone.module.js";
import { api } from "../lib/api.js";
import { fmtDate, useAsync, usePersisted } from "../lib/util.js";
import { Card, Empty, ErrorBox, Loading, Select, Table, toast } from "../components/ui.js";
import { matchLabel } from "../components/pickers.js";

export function Reports({ dataVersion }) {
  const matches = useAsync(() => api.matches(), [dataVersion]);
  const [sel, setSel] = usePersisted("reports.match", "");
  const match = useAsync(() => (sel ? api.match(sel) : Promise.resolve(null)), [sel, dataVersion]);
  const report = useAsync(() => (sel ? api.get(`/api/export/matches/${sel}/report`) : Promise.resolve(null)), [sel, dataVersion]);
  const copy = async () => { try { await navigator.clipboard.writeText(report.data || ""); toast("Report in die Zwischenablage kopiert", "ok"); } catch (err) { toast("Kopieren nicht möglich: " + err.message, "error"); } };
  const base = sel ? `/api/export/matches/${sel}` : "";
  const items = matches.data ? matches.data.items : [];
  return html`
    <div class="page-head"><div><div class="crumbs">Ausgabe</div><h1>Reports & Exporte</h1></div><div class="actions"><a class="btn" href="/api/export/players.csv">Spieler-Gesamttabelle (CSV)</a></div></div>
    ${matches.error ? html`<${ErrorBox} error=${matches.error} retry=${matches.reload} />` : matches.loading ? html`<${Loading} />` : !items.length ? html`<${Empty} title="Noch keine Matches" text="Importiere zuerst Replays." />` : html`<div class="stack">
      <${Card} title="Match-Report" hint="Text, lokal erzeugt" actions=${html`<${Select} value=${sel} placeholder="Match wählen …" options=${items.map((m) => ({ value: String(m.id), label: matchLabel(m) }))} onChange=${setSel} />`}>
        ${!sel ? html`<div class="muted small">Match wählen: Der Report fasst Runden, Ausgänge, Spieler-Summen und Notizen zusammen.</div>` : html`
          <div class="row" style="margin-bottom:8px">
            <a class="btn" href=${`${base}/report`}>Report .txt</a>
            <a class="btn" href=${`${base}/protocol`}>Textprotokoll .txt</a>
            <a class="btn" href=${`${base}/csv`}>Spieler-Runden .csv</a>
            <a class="btn" href=${`${base}/json`}>Match .json (inkl. Notizen, Analyse)</a>
            <button class="btn" onClick=${copy} disabled=${!report.data}>in Zwischenablage</button>
          </div>
          ${report.error ? html`<${ErrorBox} error=${report.error} retry=${report.reload} />` : report.loading ? html`<${Loading} />` : html`<div class="protocol" style="max-height:50vh">${String(report.data || "").split("\n").map((l, i) => html`<div key=${i}>${l || " "}</div>`)}</div>`}`}
      </${Card}>
      ${match.data ? html`<${Card} title="Exporte je Runde">
        <${Table} dense rows=${match.data.round_list} rowKey=${(r) => r.id} pageSize=${50} columns=${[
          { key: "round_number", label: "R", num: true, format: (v) => v + 1 }, { key: "site", label: "Site", format: (v) => v || "?" },
          { key: "winner_side", label: "Sieger", format: (v) => (v === "Attack" ? "Angriff" : v === "Defense" ? "Verteidigung" : "?") },
          { key: "id", label: "Export", format: (v, r) => html`<span class="row">
            <a class="btn sm" href=${`${base}/rounds/${r.round_number}/protocol`}>Protokoll</a>
            <a class="btn sm" href=${`${base}/rounds/${r.round_number}/report`}>Report</a>
            <a class="btn sm" href=${`${base}/rounds/${r.round_number}/csv`}>Ereignisse CSV</a>
            <a class="btn sm" href=${`${base}/rounds/${r.round_number}/json`}>JSON</a></span>` },
        ]} />
      </${Card}>` : null}
      <${Card} title="Alle Matches">
        <${Table} dense rows=${items} rowKey=${(m) => m.id} pageSize=${30} columns=${[
          { key: "first_timestamp", label: "Datum", format: (v) => fmtDate(v) }, { key: "map_name", label: "Karte" }, { key: "rounds", label: "Runden", num: true },
          { key: "id", label: "Export", format: (v) => html`<span class="row">
            <a class="btn sm" href=${`/api/export/matches/${v}/report`}>Report</a>
            <a class="btn sm" href=${`/api/export/matches/${v}/protocol`}>Protokoll</a>
            <a class="btn sm" href=${`/api/export/matches/${v}/csv`}>CSV</a>
            <a class="btn sm" href=${`/api/export/matches/${v}/json`}>JSON</a></span>` },
        ]} />
      </${Card}>
      <div class="note-box">Bilder: Replay Viewer, Tactical Map und Heatmaps haben einen Screenshot-Knopf (PNG der Karte). PDF-Export gibt es nicht; die Textreports lassen sich in jedem Editor weiterverarbeiten. Alle Exporte entstehen lokal aus der Datenbank.</div>
    </div>`}`;
}
