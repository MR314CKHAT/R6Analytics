import { html } from "../vendor/preact-htm-standalone.module.js";
import { api } from "../lib/api.js";
import { fmtDate, useAsync, usePersisted } from "../lib/util.js";
import { Card, Empty, ErrorBox, Loading, Select, Table, toast } from "../components/ui.js";
import { matchLabel } from "../components/pickers.js";

export function Reports({ dataVersion }) {
  const matches = useAsync(() => api.matches(), [dataVersion]);
  const [sel, setSel] = usePersisted("reports.match", "");
  const match = useAsync(() => (sel ? api.match(sel) : Promise.resolve(null)), [sel, dataVersion]);
  const report = useAsync(() => (sel ? api.get(`/api/export/matches/${sel}/report`) : Promise.resolve(null)), [sel, dataVersion]);
  const copy = async () => { try { await navigator.clipboard.writeText(report.data || ""); toast("Report copied to the clipboard", "ok"); } catch (err) { toast("Copy failed: " + err.message, "error"); } };
  const base = sel ? `/api/export/matches/${sel}` : "";
  const items = matches.data ? matches.data.items : [];
  return html`
    <div class="page-head"><div><div class="crumbs">Output</div><h1>Reports & exports</h1></div><div class="actions"><a class="btn" href="/api/export/players.csv">All players (CSV, scope applied)</a><a class="btn" href="/api/export/players.csv?scope=all">All players (CSV, every match)</a></div></div>
    ${matches.error ? html`<${ErrorBox} error=${matches.error} retry=${matches.reload} />` : matches.loading ? html`<${Loading} />` : !items.length ? html`<${Empty} title="No matches yet" text="Import replays first." />` : html`<div class="stack">
      <${Card} title="Match report" hint="text, generated locally" actions=${html`<${Select} value=${sel} placeholder="Choose a match …" options=${items.map((m) => ({ value: String(m.id), label: matchLabel(m) }))} onChange=${setSel} />`}>
        ${!sel ? html`<div class="muted small">Choose a match: the report summarises rounds, outcomes, player totals and notes.</div>` : html`
          <div class="row" style="margin-bottom:8px">
            <a class="btn" href=${`${base}/report`}>Report .txt</a>
            <a class="btn" href=${`${base}/protocol`}>Text protocol .txt</a>
            <a class="btn" href=${`${base}/csv`}>Player rounds .csv</a>
            <a class="btn" href=${`${base}/json`}>Match .json (incl. notes, analysis)</a>
            <button class="btn" onClick=${copy} disabled=${!report.data}>copy to clipboard</button>
          </div>
          ${report.error ? html`<${ErrorBox} error=${report.error} retry=${report.reload} />` : report.loading ? html`<${Loading} />` : html`<div class="protocol" style="max-height:50vh">${String(report.data || "").split("\n").map((l, i) => html`<div key=${i}>${l || " "}</div>`)}</div>`}`}
      </${Card}>
      ${match.data ? html`<${Card} title="Exports per round">
        <${Table} dense rows=${match.data.round_list} rowKey=${(r) => r.id} pageSize=${50} columns=${[
          { key: "round_number", label: "R", num: true, format: (v) => v + 1 }, { key: "site", label: "Site", format: (v) => v || "?" },
          { key: "winner_side", label: "Winner", format: (v) => v || "?" },
          { key: "id", label: "Export", format: (v, r) => html`<span class="row">
            <a class="btn sm" href=${`${base}/rounds/${r.round_number}/protocol`}>Protocol</a>
            <a class="btn sm" href=${`${base}/rounds/${r.round_number}/report`}>Report</a>
            <a class="btn sm" href=${`${base}/rounds/${r.round_number}/csv`}>Events CSV</a>
            <a class="btn sm" href=${`${base}/rounds/${r.round_number}/json`}>JSON</a></span>` },
        ]} />
      </${Card}>` : null}
      <${Card} title="All matches">
        <${Table} dense rows=${items} rowKey=${(m) => m.id} pageSize=${30} columns=${[
          { key: "first_timestamp", label: "Date", format: (v) => fmtDate(v) }, { key: "map_name", label: "Map" }, { key: "tag", label: "Tag" }, { key: "rounds", label: "Rounds", num: true },
          { key: "id", label: "Export", format: (v) => html`<span class="row">
            <a class="btn sm" href=${`/api/export/matches/${v}/report`}>Report</a>
            <a class="btn sm" href=${`/api/export/matches/${v}/protocol`}>Protocol</a>
            <a class="btn sm" href=${`/api/export/matches/${v}/csv`}>CSV</a>
            <a class="btn sm" href=${`/api/export/matches/${v}/json`}>JSON</a></span>` },
        ]} />
      </${Card}>
      <div class="note-box">Images: the Replay Viewer, Tactical Map and Heatmaps have a screenshot button (PNG of the canvas). There is no PDF export; the text reports can be processed in any editor. Every export is produced locally from the database.</div>
    </div>`}`;
}
