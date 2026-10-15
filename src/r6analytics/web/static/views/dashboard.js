import { html } from "../vendor/preact-htm-standalone.module.js";
import { api } from "../lib/api.js";
import { EVENT_LABEL, TAG_LABEL, fmt, fmtDate, href, ratio, useAsync } from "../lib/util.js";
import { Bars } from "../components/charts.js";
import { Badge, Card, Empty, ErrorBox, Loading, Stat, Table } from "../components/ui.js";

export function Dashboard({ dataVersion, importState, settings }) {
  const status = useAsync(() => api.status(), [dataVersion]);
  const matches = useAsync(() => api.matches(), [dataVersion]);
  const players = useAsync(() => api.players({ tracked: settings && settings.tracked_players && settings.tracked_players.length ? "1" : "" }), [dataVersion, settings && settings.tracked_players && settings.tracked_players.length]);
  const maps = useAsync(() => api.maps(), [dataVersion]);
  if (status.error) return html`<${ErrorBox} error=${status.error} retry=${status.reload} />`;
  if (status.loading || !status.data) return html`<${Loading} />`;
  const s = status.data;
  if (!s.matches) {
    return html`<div class="page-head"><h1>Dashboard</h1></div>
      <${Empty} title="No data yet" text="Import replay folders from the game's MatchReplay directory. Everything is analysed locally." action=${html`<a class="btn primary" href="#/matches?import=1">Import replays</a>`} />`;
  }
  const recent = (matches.data ? matches.data.items : []).slice(0, 8);
  const topPlayers = (players.data ? players.data.items : []).slice(0, 10);
  const quality = (matches.data ? matches.data.items : []).reduce((a, m) => a + (m.quality_notes || 0), 0);
  const noAnalysis = (matches.data ? matches.data.items : []).filter((m) => !m.has_analysis).length;
  const eventItems = Object.entries(s.event_types || {}).sort((a, b) => b[1] - a[1]).slice(0, 12).map(([k, v]) => ({ label: EVENT_LABEL[k] || k, value: v, color: "var(--cyan)" }));
  const imp = importState && importState.status === "running" ? importState : null;
  const scope = players.data && players.data.scope_tags && players.data.scope_tags.length ? players.data.scope_tags.map((t) => TAG_LABEL[t] || t).join(", ") : "all matches";
  const trackedOnly = players.data && players.data.tracked_players && players.data.tracked_players.length;
  return html`
    <div class="page-head"><div><div class="crumbs">local database · ${s.database}</div><h1>Dashboard</h1></div>
      <div class="actions"><a class="btn primary" href="#/matches?import=1">Import replays</a></div></div>
    <div class="grid cols-6">
      <${Stat} label="Matches" value=${fmt(s.matches)} />
      <${Stat} label="Rounds" value=${fmt(s.rounds)} />
      <${Stat} label="Players" value=${fmt(s.players)} sub="distinct names" />
      <${Stat} label="Maps" value=${fmt(s.maps)} />
      <${Stat} label="Events" value=${fmt(s.events)} sub="decoded" />
      <${Stat} label="Positions" value=${fmt(s.positions)} sub="samples (~1/s, estimated time)" />
    </div>
    ${imp ? html`<div class="note-box" style="margin-top:14px">Import running: ${imp.files_done}/${imp.files_total} files, ${imp.matches_done} matches done · ${imp.current_file || ""}</div>` : null}
    <div class="grid cols-2" style="margin-top:14px">
      <${Card} title="Recent matches" hint="by play time">
        ${matches.loading ? html`<${Loading} />` : html`<${Table} dense rows=${recent} rowKey=${(m) => m.id} onRowClick=${(m) => (location.hash = `#/matches/${m.id}`)} columns=${[
          { key: "first_timestamp", label: "Date", format: (v) => fmtDate(v) },
          { key: "map_name", label: "Map" },
          { key: "tag", label: "Tag", format: (v) => html`<${Badge}>${TAG_LABEL[v] || v || "–"}</${Badge}>` },
          { key: "final_scores", label: "Score", format: (v, m) => v ? `${(m.team_names || []).join(" vs ")} ${v.join(":")}` : "–" },
          { key: "rounds", label: "Rounds", num: true },
          { key: "players", label: "Players", num: true, format: (v) => v.length },
        ]} />`}
      </${Card}>
      <${Card} title="Data quality" hint="what is missing is listed here">
        <div class="stack">
          <div>Rounds with decoder notes: <b>${fmt(quality)}</b> of ${fmt(s.rounds)} <span class="faint">(reconnects, missing header rows, site not resolved)</span></div>
          <div>Matches without an analysis document: <b>${fmt(noAnalysis)}</b></div>
          <div>Notes: <b>${fmt(s.notes)}</b></div>
          <div class="note-box">Movement times are estimated (anchors: spawns, deaths, round end). The damage source is "probable" (nearest enemy shot; 85% of fatal hits match the kill feed, 95% when only one enemy was shooting). The current build does not record room names; locations are distance to the site and floor. Details under Settings → Capabilities.</div>
        </div>
      </${Card}>
      <${Card} title="Event types" hint="whole database"><${Bars} items=${eventItems} /></${Card}>
      <${Card} title="Recent imports">
        ${(s.recent_imports || []).length ? html`<${Table} dense rows=${s.recent_imports} rowKey=${(r) => r.id} columns=${[
          { key: "started_at", label: "Start", format: (v) => fmtDate(v) },
          { key: "folder", label: "Folder", format: (v) => html`<span title=${v}>${v.split(/[\\/]/).slice(-1)[0]}</span>` },
          { key: "status", label: "Status" },
          { key: "files_done", label: "Files", num: true, format: (v, r) => `${v}/${r.files_total}${r.files_skipped ? ` (${r.files_skipped} skipped)` : ""}` },
          { key: "errors_json", label: "Errors", num: true, format: (v) => { try { return JSON.parse(v || "[]").length; } catch { return "?"; } } },
        ]} />` : html`<div class="muted">no imports yet</div>`}
      </${Card}>
      <${Card} title="Maps">
        ${maps.data ? html`<${Bars} items=${maps.data.items.map((m) => ({ label: m.map_name, value: m.rounds, sub: `${m.matches} M`, color: "var(--accent)" }))} format=${(v) => `${v} R`} />` : html`<${Loading} />`}
      </${Card}>
      <${Card} title=${trackedOnly ? "Tracked players" : "Players with the most rounds"} hint=${`scope: ${scope}`}>
        ${players.loading ? html`<${Loading} />` : html`<${Table} dense rows=${topPlayers} rowKey=${(p) => p.username} onRowClick=${(p) => (location.hash = href(`/players/${encodeURIComponent(p.username)}`))} columns=${[
          { key: "username", label: "Player" }, { key: "rounds", label: "Rounds", num: true }, { key: "kills", label: "K", num: true }, { key: "deaths", label: "D", num: true },
          { key: "kd", label: "K/D", num: true, sortValue: (p) => p.deaths ? p.kills / p.deaths : p.kills, format: (v, p) => ratio(p.kills, p.deaths) },
          { key: "kost", label: "KOST", num: true, format: (v, p) => `${Math.round((100 * v) / Math.max(1, p.rounds))}%` },
          { key: "survived", label: "Survived", num: true, format: (v, p) => `${v}/${p.rounds}` },
        ]} />`}
      </${Card}>
    </div>`;
}
