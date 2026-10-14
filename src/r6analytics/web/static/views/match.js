import { html, useEffect, useMemo, useState } from "../vendor/preact-htm-standalone.module.js";
import { api } from "../lib/api.js";
import { clockLabel, fmt, fmtDate, href, navigate, pct, ratio, useAsync } from "../lib/util.js";
import { Columns } from "../components/charts.js";
import { Badge, Card, Empty, ErrorBox, KeyValue, Loading, Select, SideBadge, Stat, Table, Tabs, confirmDialog, toast } from "../components/ui.js";
import { CATEGORIES, lineClass } from "./review.js";

const TABS = [
  { id: "rounds", label: "Runden" }, { id: "players", label: "Spieler" }, { id: "flow", label: "Verlauf" }, { id: "analysis", label: "Analyse" },
  { id: "protocol", label: "Protokoll" }, { id: "notes", label: "Notizen" }, { id: "quality", label: "Datenqualität" }, { id: "exports", label: "Exporte" },
];

export function MatchDetail({ id, dataVersion, bump, route }) {
  const match = useAsync(() => api.match(id), [id, dataVersion]);
  const [tab, setTab] = useState(route.query.tab || "rounds");
  useEffect(() => { if (route.query.tab) setTab(route.query.tab); }, [route.query.tab]);
  if (match.error) return html`<${ErrorBox} error=${match.error} retry=${match.reload} />`;
  if (match.loading || !match.data) return html`<${Loading} />`;
  const m = match.data;
  const rounds = m.round_list || [];
  const names = m.team_names || ["Team 0", "Team 1"];
  const kills = rounds.reduce((a, r) => a + (r.kills || 0), 0);
  const plants = rounds.filter((r) => r.planted).length;
  const tracked = rounds.reduce((a, r) => a + (r.tracked_players || 0), 0);
  const total = rounds.reduce((a, r) => a + (r.player_count || 0), 0);
  const remove = async () => {
    if (!confirmDialog(`Match ${m.match_id} (${m.map_name}, ${rounds.length} Runden) aus der Datenbank entfernen? Die Replay-Dateien bleiben unberührt.`)) return;
    try { await api.deleteMatch(m.id); toast("Match entfernt", "ok"); bump(); navigate("/matches"); } catch (err) { toast(err.message, "error"); }
  };
  const reanalyze = async () => {
    try { const r = await api.reanalyze(m.id); toast(r.started ? "Neu-Dekodierung gestartet (läuft im Hintergrund)" : (r.error ? "Analyse fehlgeschlagen: " + r.error : "Analyse aus gespeicherten Daten erneuert"), r.error ? "error" : "ok"); if (!r.started) bump(); } catch (err) { toast(err.message, "error"); }
  };
  return html`
    <div class="page-head"><div><div class="crumbs"><a href="#/matches">Matches</a> › ${m.match_id} · ${fmtDate(m.first_timestamp)}</div><h1>${m.map_name || "?"} · ${names[0]} vs ${names[1]}${m.final_scores ? ` · ${m.final_scores.join(":")}` : ""}</h1></div>
      <div class="actions">
        <a class="btn primary" href=${href(`/viewer/${m.id}/0`)}>▶ Replay Viewer</a>
        <a class="btn" href=${href(`/review/${m.id}/0`)}>Rundenanalyse</a>
        <a class="btn" href=${href(`/teams/${m.id}`)}>Team Analytics</a>
        <button class="btn" onClick=${reanalyze} title="Replays erneut dekodieren (wenn der Ordner noch existiert) oder Analyse aus der Datenbank neu bauen">↻ neu analysieren</button>
        <button class="btn danger" onClick=${remove}>✕ entfernen</button>
      </div></div>
    <div class="grid cols-6" style="margin-bottom:14px">
      <${Stat} label="Runden" value=${rounds.length} sub=${m.match_type || ""} />
      <${Stat} label="Endstand" value=${m.final_scores ? m.final_scores.join(" : ") : "–"} sub=${`${names[0]} : ${names[1]}`} />
      <${Stat} label="Kills" value=${kills} sub=${rounds.length ? `${fmt(kills / rounds.length, 1)} pro Runde` : ""} />
      <${Stat} label="Plants" value=${plants} sub=${`${rounds.filter((r) => r.disabled).length} entschärft`} />
      <${Stat} label="Spieler" value=${(m.players || []).length} />
      <${Stat} label="Pfade" value=${pct(tracked, total)} sub=${`${tracked}/${total} Spieler-Runden`} />
    </div>
    <${Tabs} tabs=${TABS} active=${tab} onChange=${setTab} />
    ${tab === "rounds" ? html`<${RoundsTab} m=${m} />` : null}
    ${tab === "players" ? html`<${PlayersTab} m=${m} />` : null}
    ${tab === "flow" ? html`<${FlowTab} m=${m} />` : null}
    ${tab === "analysis" ? html`<${AnalysisTab} m=${m} dataVersion=${dataVersion} />` : null}
    ${tab === "protocol" ? html`<${ProtocolTab} m=${m} dataVersion=${dataVersion} />` : null}
    ${tab === "notes" ? html`<${NotesTab} m=${m} />` : null}
    ${tab === "quality" ? html`<${QualityTab} m=${m} />` : null}
    ${tab === "exports" ? html`<${ExportsTab} m=${m} />` : null}`;
}

function RoundsTab({ m }) {
  const names = m.team_names || [];
  return html`<${Card}><${Table} rows=${m.round_list} rowKey=${(r) => r.id} pageSize=${50} onRowClick=${(r) => navigate(`/viewer/${m.id}/${r.round_number}`)} columns=${[
    { key: "round_number", label: "R", num: true, format: (v) => v + 1 },
    { key: "site", label: "Site", format: (v) => v || "?" },
    { key: "attack_team", label: "Angriff", format: (v) => (v !== null && v !== undefined ? names[v] || `Team ${v}` : "?") },
    { key: "winner_side", label: "Sieger", format: (v, r) => html`<${SideBadge} side=${v} /> <span class="faint">${r.winner_team !== null && r.winner_team !== undefined ? names[r.winner_team] || "" : ""}</span>` },
    { key: "win_condition", label: "Bedingung", format: (v) => v || "–" },
    { key: "scores", label: "Stand", format: (v) => (v ? v.join(" : ") : "–") },
    { key: "end_elapsed", label: "Ende", format: (v) => (v !== null && v !== undefined ? clockLabel(v) : "?") },
    { key: "kills", label: "Kills", num: true },
    { key: "planted", label: "Plant", format: (v, r) => (v ? (r.disabled ? "✓ entschärft" : "✓") : "–") },
    { key: "tracked_players", label: "Pfade", num: true, format: (v, r) => `${v}/${r.player_count}` },
    { key: "movement_clock_anchors", label: "Uhr-Anker", num: true, format: (v, r) => (r.movement_clock_usable ? v : html`<span class="faint">${v} (unbrauchbar)</span>`) },
    { key: "quality", label: "Hinweise", format: (v) => (v && v.length ? html`<${Badge} kind="warn" title=${v.join("\n")}>${v.length}</${Badge}>` : html`<span class="faint">–</span>`) },
    { key: "id", label: "", format: (v, r) => html`<span class="row" onClick=${(e) => e.stopPropagation()}><a class="btn sm" title="Viewer" href=${href(`/viewer/${m.id}/${r.round_number}`)}>▶</a><a class="btn sm" title="Rundenanalyse" href=${href(`/review/${m.id}/${r.round_number}`)}>✎</a><a class="btn sm" title="Positionsanalyse" href=${href(`/positions/${m.id}/${r.round_number}`)}>⇄</a></span>` },
  ]} /></${Card}>`;
}

function PlayersTab({ m }) {
  const [round, setRound] = useState("");
  const r = m.round_list.find((x) => String(x.round_number) === round);
  return html`<div class="stack">
    <${Card} title="Gesamt über das Match" hint="Schaden = wahrscheinliche Zuordnung">
      <${Table} rows=${m.players} rowKey=${(p) => p.username} onRowClick=${(p) => navigate(`/players/${encodeURIComponent(p.username)}`)} columns=${[
        { key: "username", label: "Spieler" },
        { key: "sides", label: "Seiten", format: (v) => (v || "").split(",").map((s) => (s === "Attack" ? "A" : s === "Defense" ? "V" : s)).join("/") },
        { key: "operators", label: "Operatoren", format: (v) => html`<span title=${v}>${(v || "").split(",").slice(0, 3).join(", ")}${(v || "").split(",").length > 3 ? " …" : ""}</span>` },
        { key: "rounds", label: "Runden", num: true },
        { key: "kills", label: "K", num: true }, { key: "deaths", label: "D", num: true },
        { key: "kd", label: "K/D", num: true, sortValue: (p) => (p.deaths ? p.kills / p.deaths : p.kills), format: (v, p) => ratio(p.kills, p.deaths) },
        { key: "headshots", label: "HS", num: true },
        { key: "damage_dealt", label: "Schaden", num: true }, { key: "damage_taken", label: "erlitten", num: true },
        { key: "shots", label: "Schüsse", num: true }, { key: "wall_hits", label: "Wandtreffer", num: true },
        { key: "survived", label: "überlebt", num: true, format: (v, p) => `${v}/${p.rounds}` },
      ]} />
    </${Card}>
    <${Card} title="Scoreboard einer Runde" actions=${html`<${Select} value=${round} placeholder="Runde wählen …" options=${m.round_list.map((x) => ({ value: String(x.round_number), label: `R${x.round_number + 1} · ${x.site || "?"}` }))} onChange=${setRound} />`}>
      ${r ? html`<${Table} dense rows=${r.players} rowKey=${(p) => p.username} columns=${[
        { key: "username", label: "Spieler" },
        { key: "side", label: "Seite", format: (v) => html`<${SideBadge} side=${v} />` },
        { key: "operator", label: "Operator", format: (v) => v || "?" },
        { key: "spawn", label: "Spawn", format: (v) => v || "?" },
        { key: "loadout", label: "Loadout", format: (v) => html`<span class="small" title=${Object.entries(v || {}).map(([k, x]) => `${k}: ${x}`).join("\n")}>${[v.primary_weapon, v.secondary_weapon, v.operator_gadget, v.secondary_gadget].filter(Boolean).join(" / ") || "unbekannt"}</span>` },
        { key: "kills", label: "K", num: true }, { key: "deaths", label: "D", num: true }, { key: "headshots", label: "HS", num: true },
        { key: "damage_dealt", label: "Schaden", num: true, format: (v, p) => html`${v}${p.damage_dealt_ambiguous ? html`<span class="faint"> +${p.damage_dealt_ambiguous}?</span>` : null}` },
        { key: "damage_taken", label: "erlitten", num: true }, { key: "shots", label: "Schüsse", num: true }, { key: "wall_hits", label: "Wand", num: true },
        { key: "gadgets_placed", label: "Gadgets", num: true }, { key: "drones_deployed", label: "Drohnen", num: true },
        { key: "distance", label: "Weg", num: true, format: (v) => (v === null || v === undefined ? html`<span class="faint">kein Pfad</span>` : `~${fmt(v)} m`) },
        { key: "death_t", label: "Tod", format: (v) => (v === null || v === undefined ? html`<span style="color:var(--good)">überlebt</span>` : clockLabel(v)) },
        { key: "first_kill_t", label: "1. Kill", format: (v) => (v === null || v === undefined ? "–" : clockLabel(v)) },
      ]} />` : html`<div class="muted small">Runde wählen, um das Scoreboard mit Loadout und Zeiten zu sehen.</div>`}
    </${Card}>
  </div>`;
}

function FlowTab({ m }) {
  const names = m.team_names || ["Team 0", "Team 1"];
  const rounds = m.round_list;
  const streaks = [0, 1].map((ti) => { let best = 0, cur = 0; for (const r of rounds) { if (r.winner_team === ti) { cur++; best = Math.max(best, cur); } else cur = 0; } return best; });
  const sideWins = (ti, side) => rounds.filter((r) => (side === "Attack" ? r.attack_team : r.defense_team) === ti);
  return html`<div class="stack">
    <div class="grid cols-2">
      <${Card} title="Kills je Runde"><${Columns} items=${rounds.map((r) => ({ label: `R${r.round_number + 1}`, value: r.kills || 0, color: r.winner_side === "Attack" ? "var(--attack)" : r.winner_side === "Defense" ? "var(--defense)" : "var(--line-strong)" }))} /><div class="faint small" style="margin-top:4px">Farbe = Siegerseite (orange Angriff, blau Verteidigung)</div></${Card}>
      <${Card} title="Rundenlänge (s ab Prep-Start)"><${Columns} items=${rounds.map((r) => ({ label: `R${r.round_number + 1}`, value: Math.round(r.duration_seconds || 0), color: r.planted ? "var(--warn)" : "var(--cyan)" }))} /><div class="faint small" style="margin-top:4px">gelb = Plant in der Runde</div></${Card}>
    </div>
    <div class="grid cols-2">
      ${[0, 1].map((ti) => html`<${Card} key=${ti} title=${names[ti] || `Team ${ti}`}>
        <${KeyValue} items=${[
          ["Angriffsrunden", `${sideWins(ti, "Attack").filter((r) => r.winner_team === ti).length} von ${sideWins(ti, "Attack").length} gewonnen`],
          ["Verteidigungsrunden", `${sideWins(ti, "Defense").filter((r) => r.winner_team === ti).length} von ${sideWins(ti, "Defense").length} gewonnen`],
          ["Längste Siegesserie", `${streaks[ti]} Runden`],
          ["Siegbedingungen", Object.entries(rounds.filter((r) => r.winner_team === ti).reduce((a, r) => { const k = r.win_condition || "?"; a[k] = (a[k] || 0) + 1; return a; }, {})).map(([k, v]) => `${k} ×${v}`).join(", ") || "–"],
        ]} />
      </${Card}>`)}
    </div>
    <${Card} title="Rundenverlauf">
      <${Table} dense rows=${rounds} rowKey=${(r) => r.id} pageSize=${50} onRowClick=${(r) => navigate(`/viewer/${m.id}/${r.round_number}`)} columns=${[
        { key: "round_number", label: "R", num: true, format: (v) => v + 1 },
        { key: "attack_team", label: "Angriff", format: (v) => (v !== null && v !== undefined ? names[v] : "?") },
        { key: "defense_team", label: "Verteidigung", format: (v) => (v !== null && v !== undefined ? names[v] : "?") },
        { key: "site", label: "Site", format: (v) => v || "?" },
        { key: "winner_team", label: "Sieger", format: (v, r) => html`${v !== null && v !== undefined ? names[v] : "?"} <${SideBadge} side=${r.winner_side} />` },
        { key: "win_condition", label: "Bedingung", format: (v) => v || "–" },
        { key: "scores", label: "Stand danach", format: (v) => (v ? v.join(" : ") : "–") },
        { key: "end_elapsed", label: "Ende", format: (v) => (v !== null && v !== undefined ? clockLabel(v) : "?") },
      ]} />
    </${Card}>
  </div>`;
}

function AnalysisTab({ m, dataVersion }) {
  const a = useAsync(() => api.analysis(m.id), [m.id, dataVersion]);
  if (a.error) return html`<${ErrorBox} error=${a.error} retry=${a.reload} />`;
  if (a.loading || !a.data) return html`<${Loading} />`;
  if (!a.data.available) return html`<${Empty} title="Kein Analyse-Dokument" text=${`Die Analyse (Rollen, abgeleitete Fakten, Metriken) fehlt für dieses Match${a.data.error ? ": " + a.data.error : "."} Über „neu analysieren“ lässt sie sich aus den gespeicherten Runden neu bauen.`} />`;
  const doc = a.data.document;
  const nameOf = (pid) => { const p = (doc.players || []).find((x) => x.player_id === pid); return p ? p.usernames.join(" / ") : pid; };
  const roundNo = (rid) => { const r = (doc.rounds || []).find((x) => x.round_id === rid); return r ? `R${r.round_number + 1}` : rid || "–"; };
  const facts = (doc.rounds || []).flatMap((r) => (r.derived_facts || []).map((f) => ({ ...f, round: `R${r.round_number + 1}` })));
  const roles = (doc.rounds || []).flatMap((r) => (r.role_assignments || []).map((x) => ({ ...x, round: `R${r.round_number + 1}` })));
  const metrics = (doc.rounds || []).flatMap((r) => (r.metrics || []).map((x) => ({ ...x, round: `R${r.round_number + 1}` })));
  const implemented = metrics.filter((x) => String(x.status).toLowerCase().includes("implemented") && !String(x.status).toLowerCase().includes("unimplemented"));
  const unimplemented = []; const seen = new Set();
  for (const x of metrics) if (!(String(x.status).toLowerCase().includes("implemented") && !String(x.status).toLowerCase().includes("unimplemented")) && !seen.has(x.name)) { seen.add(x.name); unimplemented.push(x); }
  const prov = doc.provenance || {};
  const parser = prov.parser || {};
  const val = (v) => (v === null || v === undefined ? "–" : typeof v === "number" ? fmt(v, Number.isInteger(v) ? 0 : 2) : typeof v === "object" ? JSON.stringify(v) : String(v));
  return html`<div class="stack">
    <div class="note-box">Das Analyse-Dokument trennt Messungen (events, metrics), abgeleitete Fakten (mit Regel und Schwellen) und Interpretationen (findings). Unimplementierte Metriken nennen den Grund und die fehlende Fähigkeit statt eines Werts.</div>
    <div class="grid cols-2">
      <${Card} title="Herkunft">
        <${KeyValue} items=${[
          ["Decoder", `${parser.name || "?"} ${parser.version || ""} (${parser.kind || "?"})`],
          ["Dokument", `Schema ${doc.schema_version} · erzeugt ${fmtDate(doc.generated_at)}`],
          ["Build", `${doc.match && doc.match.code_version || "?"} · ${doc.match && doc.match.game_version || "?"}`],
          ["Metriken", `${(doc.metric_summary || {}).implemented || 0} umgesetzt, ${(doc.metric_summary || {}).unimplemented || 0} ohne Wert`],
          ["Qualität", `${(prov.quality || {}).issue_count ?? 0} Hinweise · schlimmste Stufe ${(prov.quality || {}).worst_severity || "–"} · ${((prov.quality || {}).codes || []).join(", ") || "–"}`],
        ]} />
      </${Card}>
      <${Card} title="Rollen (Zusammenfassung)"><div class="mono small" style="white-space:pre-wrap">${typeof doc.roles === "string" ? doc.roles : JSON.stringify(doc.roles, null, 1)}</div></${Card}>
    </div>
    <${Card} title="Interpretationen (findings)" hint=${`${(doc.findings || []).length}`}>
      ${(doc.findings || []).length ? (doc.findings || []).map((f) => html`<div key=${f.interpretation_id} class="note" style="border:1px solid var(--line);border-radius:6px;padding:8px 10px;margin-bottom:6px">
        <div class="row small muted" style="margin-bottom:4px"><${Badge}>${f.kind}</${Badge}><${Badge} kind=${String(f.confidence).toLowerCase().includes("high") ? "good" : "warn"}>${f.confidence}</${Badge}>${f.round_id ? html`<span>${roundNo(f.round_id)}</span>` : null}<span class="faint">${(f.supporting || []).length} Belege</span></div>
        <div>${f.statement}</div>
        ${(f.caveats || []).length ? html`<ul class="small muted" style="margin:4px 0 0;padding-left:18px">${f.caveats.map((c, i) => html`<li key=${i}>${c}</li>`)}</ul>` : null}
      </div>`) : html`<div class="muted small">keine Interpretationen (die Finder brauchen umgesetzte Metriken)</div>`}
    </${Card}>
    <${Card} title="Abgeleitete Fakten" hint=${`${facts.length} · Regel und Schwellen je Zeile`}>
      <${Table} dense rows=${facts} rowKey=${(f) => f.derived_id} pageSize=${30} columns=${[
        { key: "round", label: "R" }, { key: "kind", label: "Art" },
        { key: "value", label: "Wert", format: (v, f) => `${val(v)}${f.unit ? " " + f.unit : ""}` },
        { key: "method", label: "Regel", format: (v) => html`<span title=${JSON.stringify(v.thresholds || {})}>${v.rule_id}: ${v.description}</span>` },
        { key: "confidence", label: "Konfidenz" }, { key: "capability", label: "Fähigkeit" },
        { key: "detail", label: "Detail", format: (v) => (v ? html`<span class="mono small">${JSON.stringify(v)}</span>` : "–") },
      ]} emptyText="keine abgeleiteten Fakten" />
    </${Card}>
    <${Card} title="Rollenzuordnung" hint=${`${roles.length}`}>
      <${Table} dense rows=${roles} rowKey=${(r, i) => `${r.round}-${r.player_id}-${r.role}`} pageSize=${30} columns=${[
        { key: "round", label: "R" }, { key: "player_id", label: "Spieler", format: (v) => nameOf(v) }, { key: "role", label: "Rolle" },
        { key: "side", label: "Seite", format: (v) => html`<${SideBadge} side=${v} />` }, { key: "confidence", label: "Konfidenz" },
        { key: "provisional", label: "vorläufig", format: (v) => (v ? "ja (nur Operator-Prior)" : "nein") },
        { key: "note", label: "Hinweis", format: (v) => v || "–" },
      ]} emptyText="keine Rollenzuordnung" />
    </${Card}>
    <div class="grid cols-2">
      <${Card} title="Metriken mit Wert" hint=${`${implemented.length}`}>
        <${Table} dense rows=${implemented} rowKey=${(x, i) => `${x.round}-${x.name}-${i}`} pageSize=${30} columns=${[
          { key: "round", label: "R" }, { key: "name", label: "Metrik", format: (v, x) => html`<span title=${x.definition || ""}>${v}</span>` },
          { key: "value", label: "Wert", format: (v, x) => `${val(v)}${x.unit ? " " + x.unit : ""}` }, { key: "confidence", label: "Konfidenz", format: (v) => v || "–" },
        ]} emptyText="keine umgesetzte Metrik" />
      </${Card}>
      <${Card} title="Metriken ohne Wert" hint="Grund statt Zahl">
        <${Table} dense rows=${unimplemented} rowKey=${(x) => x.name} pageSize=${30} columns=${[
          { key: "name", label: "Metrik", format: (v, x) => html`<span title=${x.definition || ""}>${v}</span>` },
          { key: "reason", label: "Grund", format: (v) => v || "–" },
          { key: "missing_capabilities", label: "fehlt", format: (v, x) => (v || x.requires || []).join(", ") || "–" },
        ]} emptyText="alle Metriken haben einen Wert" />
      </${Card}>
    </div>
    <${Card} title="Qualitätshinweise der Analyse" hint=${`${((prov.quality || {}).issues || []).length}`}>
      <${Table} dense rows=${(prov.quality || {}).issues || []} rowKey=${(x, i) => i} pageSize=${25} columns=${[
        { key: "scope", label: "Runde", format: (v) => (v ? String(v).split(":").slice(-1)[0] : "–") },
        { key: "severity", label: "Stufe", format: (v) => html`<${Badge} kind=${v === "warning" ? "warn" : v === "error" ? "bad" : ""}>${v}</${Badge}>` },
        { key: "code", label: "Code" }, { key: "message", label: "Meldung" },
      ]} emptyText="keine Hinweise" />
    </${Card}>
    <${Card} title="Hinweise im Dokument"><ul class="small muted" style="margin:0;padding-left:18px">${(doc.notes || []).map((n, i) => html`<li key=${i}>${n}</li>`)}</ul></${Card}>
  </div>`;
}

function ProtocolTab({ m, dataVersion }) {
  const text = useAsync(() => api.matchProtocol(m.id), [m.id, dataVersion]);
  const [q, setQ] = useState("");
  const lines = useMemo(() => (typeof text.data === "string" ? text.data.split("\n") : []), [text.data]);
  const needle = q.trim().toLowerCase();
  const shown = needle ? lines.filter((l) => l.toLowerCase().includes(needle) || lineClass(l) === "h1" || lineClass(l) === "p") : lines;
  return html`<${Card} title="Textprotokoll aller Runden" hint="wer hat wann was gemacht" actions=${html`<input class="input" placeholder="Zeilen filtern" value=${q} onInput=${(e) => setQ(e.target.value)} /><a class="btn sm" href=${`/api/export/matches/${m.id}/protocol`}>Download .txt</a>`}>
    ${text.error ? html`<${ErrorBox} error=${text.error} retry=${text.reload} />` : text.loading ? html`<${Loading} text="erzeuge Protokoll …" />` : html`<div class="protocol">${shown.map((l, i) => html`<div key=${i} class=${lineClass(l)}>${l || " "}</div>`)}</div>`}
  </${Card}>`;
}

function NotesTab({ m }) {
  const numbers = Object.fromEntries(m.round_list.map((r) => [r.id, r.round_number]));
  const notes = m.notes || [];
  return html`<${Card} title="Notizen zu diesem Match" hint=${`${notes.length}`}>
    ${notes.length ? html`<div class="notes">${notes.map((n) => html`<div key=${n.id} class="note">
      <div class="head">
        <span class=${"cat " + n.category}>${(CATEGORIES.find((c) => c.id === n.category) || {}).label || n.category}</span>
        ${n.round_pk !== null && n.round_pk !== undefined && numbers[n.round_pk] !== undefined ? html`<a href=${href(`/review/${m.id}/${numbers[n.round_pk]}`)}>R${numbers[n.round_pk] + 1}</a>` : html`<span class="faint">Match</span>`}
        ${n.t !== null && n.t !== undefined ? html`<a href=${href(`/viewer/${m.id}/${numbers[n.round_pk] ?? 0}`, { t: n.t })}>${clockLabel(n.t)}${n.t_end !== null && n.t_end !== undefined ? ` – ${clockLabel(n.t_end)}` : ""}</a>` : null}
        ${n.username ? html`<span>${n.username}</span>` : null}
        <span class="faint" style="margin-left:auto">${fmtDate(n.updated_at)}</span>
      </div>
      <div>${n.text}</div>
    </div>`)}</div>` : html`<div class="muted small">Noch keine Notizen. Notizen entstehen in der Rundenanalyse oder als Marker im Viewer.</div>`}
  </${Card}>`;
}

function QualityTab({ m }) {
  const rounds = m.round_list;
  const usable = rounds.filter((r) => r.movement_clock_usable).length;
  const withNotes = rounds.filter((r) => r.quality && r.quality.length);
  return html`<div class="stack">
    <div class="grid cols-2">
      <${Card} title="Quelle">
        <${KeyValue} items=${[
          ["Replay-Ordner", html`<span class="mono">${m.folder}</span>`],
          ["Decoder", m.decoder || "?"], ["Spielversion", m.game_version || "?"], ["Build (codeVersion)", m.code_version || "?"],
          ["Importiert", fmtDate(m.imported_at)], ["Analyse", m.analysis_error ? html`<span style="color:var(--bad)">fehlgeschlagen: ${m.analysis_error}</span>` : m.has_analysis ? fmtDate(m.analysis_at) : "fehlt"],
        ]} />
      </${Card}>
      <${Card} title="Abdeckung">
        <${KeyValue} items=${[
          ["Bewegungsuhr nutzbar", `${usable} von ${rounds.length} Runden`],
          ["Spieler mit Pfad", `${rounds.reduce((a, r) => a + (r.tracked_players || 0), 0)} von ${rounds.reduce((a, r) => a + (r.player_count || 0), 0)} Spieler-Runden`],
          ["Site-Mitte bestimmt", `${rounds.filter((r) => r.site_x !== null && r.site_x !== undefined).length} von ${rounds.length} Runden`],
          ["Runden mit Hinweisen", `${withNotes.length}`],
        ]} />
      </${Card}>
    </div>
    <${Card} title="Hinweise je Runde">
      ${withNotes.length ? withNotes.map((r) => html`<div key=${r.id} style="margin-bottom:6px"><b>R${r.round_number + 1}</b> <span class="faint">${r.filename}</span><ul class="small muted" style="margin:2px 0 0;padding-left:18px">${r.quality.map((q, i) => html`<li key=${i}>${q}</li>`)}</ul></div>`) : html`<div class="muted small">keine Decoder-Hinweise</div>`}
    </${Card}>
    <div class="note-box">Was grundsätzlich fehlt: Raumnamen (im aktuellen Build nicht aufgezeichnet), exakte Bewegungszeit (geschätzt über Anker), Schadensquelle (nur wahrscheinlich über den nächsten gegnerischen Schuss), wer eine Verstärkung gesetzt hat (nur Team-Zähler). Details: Einstellungen → Fähigkeiten.</div>
  </div>`;
}

function ExportsTab({ m }) {
  const base = `/api/export/matches/${m.id}`;
  return html`<div class="grid cols-2">
    <${Card} title="Match">
      <div class="stack">
        <a class="btn" href=${`${base}/json`}>Match als JSON (Runden, Spieler, Notizen, Analyse)</a>
        <a class="btn" href=${`${base}/csv`}>Spieler-Runden als CSV</a>
        <a class="btn" href=${`${base}/protocol`}>Textprotokoll aller Runden (.txt)</a>
        <a class="btn" href=${`${base}/report`}>Match-Report (.txt)</a>
      </div>
    </${Card}>
    <${Card} title="Je Runde">
      <${Table} dense rows=${m.round_list} rowKey=${(r) => r.id} pageSize=${50} columns=${[
        { key: "round_number", label: "R", num: true, format: (v) => v + 1 },
        { key: "site", label: "Site", format: (v) => v || "?" },
        { key: "id", label: "Export", format: (v, r) => html`<span class="row">
          <a class="btn sm" href=${`${base}/rounds/${r.round_number}/protocol`}>Protokoll</a>
          <a class="btn sm" href=${`${base}/rounds/${r.round_number}/report`}>Report</a>
          <a class="btn sm" href=${`${base}/rounds/${r.round_number}/csv`}>Ereignisse CSV</a>
          <a class="btn sm" href=${`${base}/rounds/${r.round_number}/json`}>JSON</a></span>` },
      ]} />
    </${Card}>
  </div>`;
}
