import { html, useEffect, useMemo, useState } from "../vendor/preact-htm-standalone.module.js";
import { api } from "../lib/api.js";
import { TAG_LABEL, clockLabel, fmt, fmtDate, href, navigate, pct, ratio, useAsync } from "../lib/util.js";
import { Columns } from "../components/charts.js";
import { Badge, Card, Empty, ErrorBox, KeyValue, Loading, Select, SideBadge, Stat, Table, Tabs, confirmDialog, toast } from "../components/ui.js";
import { CATEGORIES, lineClass } from "./review.js";
import { TagSelect } from "./matches.js";

const TABS = [
  { id: "rounds", label: "Rounds" }, { id: "players", label: "Players" }, { id: "flow", label: "Flow" }, { id: "analysis", label: "Analysis" },
  { id: "protocol", label: "Protocol" }, { id: "notes", label: "Notes" }, { id: "quality", label: "Data quality" }, { id: "exports", label: "Exports" },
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
    if (!confirmDialog(`Remove match ${m.match_id} (${m.map_name}, ${rounds.length} rounds) from the database? The replay files stay untouched.`)) return;
    try { await api.deleteMatch(m.id); toast("Match removed", "ok"); bump(); navigate("/matches"); } catch (err) { toast(err.message, "error"); }
  };
  const reanalyze = async () => {
    try { const r = await api.reanalyze(m.id); toast(r.started ? "Re-decoding started (runs in the background)" : (r.error ? "Analysis failed: " + r.error : "Analysis rebuilt from stored data"), r.error ? "error" : "ok"); if (!r.started) bump(); } catch (err) { toast(err.message, "error"); }
  };
  return html`
    <div class="page-head"><div><div class="crumbs"><a href="#/matches">Matches</a> › ${m.match_id} · ${fmtDate(m.first_timestamp)}</div><h1>${m.map_name || "?"} · ${names[0]} vs ${names[1]}${m.final_scores ? ` · ${m.final_scores.join(":")}` : ""}</h1></div>
      <div class="actions">
        <span class="row small"><span class="faint">tag</span><${TagSelect} match=${m} onChanged=${() => bump()} /></span>
        <a class="btn primary" href=${href(`/viewer/${m.id}/0`)}>▶ Replay Viewer</a>
        <a class="btn" href=${href(`/review/${m.id}/0`)}>Round Review</a>
        <a class="btn" href=${href(`/teams/${m.id}`)}>Team Analytics</a>
        <button class="btn" onClick=${reanalyze} title="re-decode the replays (if the folder still exists) or rebuild the analysis from the database">↻ re-analyse</button>
        <button class="btn danger" onClick=${remove}>✕ remove</button>
      </div></div>
    <div class="grid cols-6" style="margin-bottom:14px">
      <${Stat} label="Rounds" value=${rounds.length} sub=${`${m.match_type || ""} · ${TAG_LABEL[m.tag] || m.tag || "untagged"}`} />
      <${Stat} label="Final score" value=${m.final_scores ? m.final_scores.join(" : ") : "–"} sub=${`${names[0]} : ${names[1]}`} />
      <${Stat} label="Kills" value=${kills} sub=${rounds.length ? `${fmt(kills / rounds.length, 1)} per round` : ""} />
      <${Stat} label="Plants" value=${plants} sub=${`${rounds.filter((r) => r.disabled).length} defused`} />
      <${Stat} label="Players" value=${(m.players || []).length} />
      <${Stat} label="Paths" value=${pct(tracked, total)} sub=${`${tracked}/${total} player rounds`} />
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
    { key: "attack_team", label: "Attack", format: (v) => (v !== null && v !== undefined ? names[v] || `Team ${v}` : "?") },
    { key: "winner_side", label: "Winner", format: (v, r) => html`<${SideBadge} side=${v} /> <span class="faint">${r.winner_team !== null && r.winner_team !== undefined ? names[r.winner_team] || "" : ""}</span>` },
    { key: "win_condition", label: "Condition", format: (v) => v || "–" },
    { key: "scores", label: "Score", format: (v) => (v ? v.join(" : ") : "–") },
    { key: "end_elapsed", label: "End", format: (v) => (v !== null && v !== undefined ? clockLabel(v) : "?") },
    { key: "kills", label: "Kills", num: true },
    { key: "planted", label: "Plant", format: (v, r) => (v ? (r.disabled ? "✓ defused" : "✓") : "–") },
    { key: "tracked_players", label: "Paths", num: true, format: (v, r) => `${v}/${r.player_count}` },
    { key: "movement_clock_anchors", label: "Clock anchors", num: true, format: (v, r) => (r.movement_clock_usable ? v : html`<span class="faint">${v} (unusable)</span>`) },
    { key: "quality", label: "Notes", format: (v) => (v && v.length ? html`<${Badge} kind="warn" title=${v.join("\n")}>${v.length}</${Badge}>` : html`<span class="faint">–</span>`) },
    { key: "id", label: "", format: (v, r) => html`<span class="row" onClick=${(e) => e.stopPropagation()}><a class="btn sm" title="Viewer" href=${href(`/viewer/${m.id}/${r.round_number}`)}>▶</a><a class="btn sm" title="Round Review" href=${href(`/review/${m.id}/${r.round_number}`)}>✎</a><a class="btn sm" title="Positioning" href=${href(`/positions/${m.id}/${r.round_number}`)}>⇄</a></span>` },
  ]} /></${Card}>`;
}

function PlayersTab({ m }) {
  const [round, setRound] = useState("");
  const r = m.round_list.find((x) => String(x.round_number) === round);
  return html`<div class="stack">
    <${Card} title="Totals over this match" hint="damage = probable attribution">
      <${Table} rows=${m.players} rowKey=${(p) => p.username} onRowClick=${(p) => navigate(`/players/${encodeURIComponent(p.username)}`)} columns=${[
        { key: "username", label: "Player" },
        { key: "sides", label: "Sides", format: (v) => (v || "").split(",").map((s) => (s === "Attack" ? "A" : s === "Defense" ? "D" : s)).join("/") },
        { key: "operators", label: "Operators", format: (v) => html`<span title=${v}>${(v || "").split(",").slice(0, 3).join(", ")}${(v || "").split(",").length > 3 ? " …" : ""}</span>` },
        { key: "rounds", label: "Rounds", num: true },
        { key: "kills", label: "K", num: true }, { key: "deaths", label: "D", num: true },
        { key: "kd", label: "K/D", num: true, sortValue: (p) => (p.deaths ? p.kills / p.deaths : p.kills), format: (v, p) => ratio(p.kills, p.deaths) },
        { key: "headshots", label: "HS", num: true },
        { key: "damage_dealt", label: "Damage", num: true }, { key: "damage_taken", label: "Taken", num: true },
        { key: "shots", label: "Shots", num: true }, { key: "wall_hits", label: "Wall hits", num: true },
        { key: "survived", label: "Survived", num: true, format: (v, p) => `${v}/${p.rounds}` },
      ]} />
    </${Card}>
    <${Card} title="Scoreboard of one round" actions=${html`<${Select} value=${round} placeholder="Choose a round …" options=${m.round_list.map((x) => ({ value: String(x.round_number), label: `R${x.round_number + 1} · ${x.site || "?"}` }))} onChange=${setRound} />`}>
      ${r ? html`<${Table} dense rows=${r.players} rowKey=${(p) => p.username} columns=${[
        { key: "username", label: "Player" },
        { key: "side", label: "Side", format: (v) => html`<${SideBadge} side=${v} />` },
        { key: "operator", label: "Operator", format: (v) => v || "?" },
        { key: "spawn", label: "Spawn", format: (v) => v || "?" },
        { key: "loadout", label: "Loadout", format: (v) => html`<span class="small" title=${Object.entries(v || {}).map(([k, x]) => `${k}: ${x}`).join("\n")}>${[v.primary_weapon, v.secondary_weapon, v.operator_gadget, v.secondary_gadget].filter(Boolean).join(" / ") || "unknown"}</span>` },
        { key: "kills", label: "K", num: true }, { key: "deaths", label: "D", num: true }, { key: "assists", label: "A", num: true, format: (v) => (v === null || v === undefined ? "–" : v) }, { key: "headshots", label: "HS", num: true },
        { key: "damage_dealt", label: "Damage", num: true, format: (v, p) => html`${v}${p.damage_dealt_ambiguous ? html`<span class="faint"> +${p.damage_dealt_ambiguous}?</span>` : null}` },
        { key: "damage_taken", label: "Taken", num: true }, { key: "shots", label: "Shots", num: true }, { key: "wall_hits", label: "Walls", num: true },
        { key: "gadgets_placed", label: "Gadgets", num: true }, { key: "drones_deployed", label: "Drones", num: true },
        { key: "distance", label: "Distance", num: true, format: (v) => (v === null || v === undefined ? html`<span class="faint">no path</span>` : `~${fmt(v)} m`) },
        { key: "death_t", label: "Death", format: (v) => (v === null || v === undefined ? html`<span style="color:var(--good)">survived</span>` : clockLabel(v)) },
        { key: "first_kill_t", label: "1st kill", format: (v) => (v === null || v === undefined ? "–" : clockLabel(v)) },
      ]} />` : html`<div class="muted small">Choose a round to see its scoreboard with loadouts and times.</div>`}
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
      <${Card} title="Kills per round"><${Columns} items=${rounds.map((r) => ({ label: `R${r.round_number + 1}`, value: r.kills || 0, color: r.winner_side === "Attack" ? "var(--attack)" : r.winner_side === "Defense" ? "var(--defense)" : "var(--line-strong)" }))} /><div class="faint small" style="margin-top:4px">colour = winning side (orange attack, blue defense)</div></${Card}>
      <${Card} title="Round length (s from prep start)"><${Columns} items=${rounds.map((r) => ({ label: `R${r.round_number + 1}`, value: Math.round(r.duration_seconds || 0), color: r.planted ? "var(--warn)" : "var(--cyan)" }))} /><div class="faint small" style="margin-top:4px">yellow = plant in the round</div></${Card}>
    </div>
    <div class="grid cols-2">
      ${[0, 1].map((ti) => html`<${Card} key=${ti} title=${names[ti] || `Team ${ti}`}>
        <${KeyValue} items=${[
          ["Attack rounds", `${sideWins(ti, "Attack").filter((r) => r.winner_team === ti).length} of ${sideWins(ti, "Attack").length} won`],
          ["Defense rounds", `${sideWins(ti, "Defense").filter((r) => r.winner_team === ti).length} of ${sideWins(ti, "Defense").length} won`],
          ["Longest win streak", `${streaks[ti]} rounds`],
          ["Win conditions", Object.entries(rounds.filter((r) => r.winner_team === ti).reduce((a, r) => { const k = r.win_condition || "?"; a[k] = (a[k] || 0) + 1; return a; }, {})).map(([k, v]) => `${k} ×${v}`).join(", ") || "–"],
        ]} />
      </${Card}>`)}
    </div>
    <${Card} title="Round by round">
      <${Table} dense rows=${rounds} rowKey=${(r) => r.id} pageSize=${50} onRowClick=${(r) => navigate(`/viewer/${m.id}/${r.round_number}`)} columns=${[
        { key: "round_number", label: "R", num: true, format: (v) => v + 1 },
        { key: "attack_team", label: "Attack", format: (v) => (v !== null && v !== undefined ? names[v] : "?") },
        { key: "defense_team", label: "Defense", format: (v) => (v !== null && v !== undefined ? names[v] : "?") },
        { key: "site", label: "Site", format: (v) => v || "?" },
        { key: "winner_team", label: "Winner", format: (v, r) => html`${v !== null && v !== undefined ? names[v] : "?"} <${SideBadge} side=${r.winner_side} />` },
        { key: "win_condition", label: "Condition", format: (v) => v || "–" },
        { key: "scores", label: "Score after", format: (v) => (v ? v.join(" : ") : "–") },
        { key: "end_elapsed", label: "End", format: (v) => (v !== null && v !== undefined ? clockLabel(v) : "?") },
      ]} />
    </${Card}>
  </div>`;
}

function AnalysisTab({ m, dataVersion }) {
  const a = useAsync(() => api.analysis(m.id), [m.id, dataVersion]);
  if (a.error) return html`<${ErrorBox} error=${a.error} retry=${a.reload} />`;
  if (a.loading || !a.data) return html`<${Loading} />`;
  if (!a.data.available) return html`<${Empty} title="No analysis document" text=${`The analysis (roles, derived facts, metrics) is missing for this match${a.data.error ? ": " + a.data.error : "."} "Re-analyse" rebuilds it from the stored rounds.`} />`;
  const doc = a.data.document;
  const nameOf = (pid) => { const p = (doc.players || []).find((x) => x.player_id === pid); return p ? p.usernames.join(" / ") : pid; };
  const roundNo = (rid) => { const r = (doc.rounds || []).find((x) => x.round_id === rid); return r ? `R${r.round_number + 1}` : rid || "–"; };
  const facts = (doc.rounds || []).flatMap((r) => (r.derived_facts || []).map((f) => ({ ...f, round: `R${r.round_number + 1}` })));
  const roles = (doc.rounds || []).flatMap((r) => (r.role_assignments || []).map((x) => ({ ...x, round: `R${r.round_number + 1}` })));
  const metrics = (doc.rounds || []).flatMap((r) => (r.metrics || []).map((x) => ({ ...x, round: `R${r.round_number + 1}` })));
  const isImpl = (x) => String(x.status).toLowerCase().includes("implemented") && !String(x.status).toLowerCase().includes("unimplemented");
  const implemented = metrics.filter(isImpl);
  const unimplemented = []; const seen = new Set();
  for (const x of metrics) if (!isImpl(x) && !seen.has(x.name)) { seen.add(x.name); unimplemented.push(x); }
  const prov = doc.provenance || {};
  const parser = prov.parser || {};
  const val = (v) => (v === null || v === undefined ? "–" : typeof v === "number" ? fmt(v, Number.isInteger(v) ? 0 : 2) : typeof v === "object" ? JSON.stringify(v) : String(v));
  return html`<div class="stack">
    <div class="note-box">The analysis document separates measurements (events, metrics), derived facts (with rule and thresholds) and interpretations (findings). Unimplemented metrics state the reason and the missing capability instead of a value.</div>
    <div class="grid cols-2">
      <${Card} title="Provenance">
        <${KeyValue} items=${[
          ["Decoder", `${parser.name || "?"} ${parser.version || ""} (${parser.kind || "?"})`],
          ["Document", `schema ${doc.schema_version} · generated ${fmtDate(doc.generated_at)}`],
          ["Build", `${doc.match && doc.match.code_version || "?"} · ${doc.match && doc.match.game_version || "?"}`],
          ["Metrics", `${(doc.metric_summary || {}).implemented || 0} implemented, ${(doc.metric_summary || {}).unimplemented || 0} without a value`],
          ["Quality", `${(prov.quality || {}).issue_count ?? 0} notes · worst severity ${(prov.quality || {}).worst_severity || "–"} · ${((prov.quality || {}).codes || []).join(", ") || "–"}`],
        ]} />
      </${Card}>
      <${Card} title="Roles (summary)"><div class="mono small" style="white-space:pre-wrap">${typeof doc.roles === "string" ? doc.roles : JSON.stringify(doc.roles, null, 1)}</div></${Card}>
    </div>
    <${Card} title="Interpretations (findings)" hint=${`${(doc.findings || []).length}`}>
      ${(doc.findings || []).length ? (doc.findings || []).map((f) => html`<div key=${f.interpretation_id} class="note" style="border:1px solid var(--line);border-radius:6px;padding:8px 10px;margin-bottom:6px">
        <div class="row small muted" style="margin-bottom:4px"><${Badge}>${f.kind}</${Badge}><${Badge} kind=${String(f.confidence).toLowerCase().includes("high") ? "good" : "warn"}>${f.confidence}</${Badge}>${f.round_id ? html`<span>${roundNo(f.round_id)}</span>` : null}<span class="faint">${(f.supporting || []).length} supporting facts</span></div>
        <div>${f.statement}</div>
        ${(f.caveats || []).length ? html`<ul class="small muted" style="margin:4px 0 0;padding-left:18px">${f.caveats.map((c, i) => html`<li key=${i}>${c}</li>`)}</ul>` : null}
      </div>`) : html`<div class="muted small">no interpretations (the finders need implemented metrics)</div>`}
    </${Card}>
    <${Card} title="Derived facts" hint=${`${facts.length} · rule and thresholds per row`}>
      <${Table} dense rows=${facts} rowKey=${(f) => f.derived_id} pageSize=${30} columns=${[
        { key: "round", label: "R" }, { key: "kind", label: "Kind" },
        { key: "value", label: "Value", format: (v, f) => `${val(v)}${f.unit ? " " + f.unit : ""}` },
        { key: "method", label: "Rule", format: (v) => html`<span title=${JSON.stringify(v.thresholds || {})}>${v.rule_id}: ${v.description}</span>` },
        { key: "confidence", label: "Confidence" }, { key: "capability", label: "Capability" },
        { key: "detail", label: "Detail", format: (v) => (v ? html`<span class="mono small">${JSON.stringify(v)}</span>` : "–") },
      ]} emptyText="no derived facts" />
    </${Card}>
    <${Card} title="Role assignments" hint=${`${roles.length}`}>
      <${Table} dense rows=${roles} rowKey=${(r) => `${r.round}-${r.player_id}-${r.role}`} pageSize=${30} columns=${[
        { key: "round", label: "R" }, { key: "player_id", label: "Player", format: (v) => nameOf(v) }, { key: "role", label: "Role" },
        { key: "side", label: "Side", format: (v) => html`<${SideBadge} side=${v} />` }, { key: "confidence", label: "Confidence" },
        { key: "provisional", label: "Provisional", format: (v) => (v ? "yes (operator prior only)" : "no") },
        { key: "note", label: "Note", format: (v) => v || "–" },
      ]} emptyText="no role assignments" />
    </${Card}>
    <div class="grid cols-2">
      <${Card} title="Metrics with a value" hint=${`${implemented.length}`}>
        <${Table} dense rows=${implemented} rowKey=${(x, i) => `${x.round}-${x.name}-${i}`} pageSize=${30} columns=${[
          { key: "round", label: "R" }, { key: "name", label: "Metric", format: (v, x) => html`<span title=${x.definition || ""}>${v}</span>` },
          { key: "value", label: "Value", format: (v, x) => `${val(v)}${x.unit ? " " + x.unit : ""}` }, { key: "confidence", label: "Confidence", format: (v) => v || "–" },
        ]} emptyText="no implemented metric" />
      </${Card}>
      <${Card} title="Metrics without a value" hint="reason instead of a number">
        <${Table} dense rows=${unimplemented} rowKey=${(x) => x.name} pageSize=${30} columns=${[
          { key: "name", label: "Metric", format: (v, x) => html`<span title=${x.definition || ""}>${v}</span>` },
          { key: "reason", label: "Reason", format: (v) => v || "–" },
          { key: "missing_capabilities", label: "Missing", format: (v, x) => (v || x.requires || []).join(", ") || "–" },
        ]} emptyText="every metric has a value" />
      </${Card}>
    </div>
    <${Card} title="Quality notes of the analysis" hint=${`${((prov.quality || {}).issues || []).length}`}>
      <${Table} dense rows=${(prov.quality || {}).issues || []} rowKey=${(x, i) => i} pageSize=${25} columns=${[
        { key: "scope", label: "Round", format: (v) => (v ? String(v).split(":").slice(-1)[0] : "–") },
        { key: "severity", label: "Severity", format: (v) => html`<${Badge} kind=${v === "warning" ? "warn" : v === "error" ? "bad" : ""}>${v}</${Badge}>` },
        { key: "code", label: "Code" }, { key: "message", label: "Message" },
      ]} emptyText="no notes" />
    </${Card}>
    <${Card} title="Notes in the document"><ul class="small muted" style="margin:0;padding-left:18px">${(doc.notes || []).map((n, i) => html`<li key=${i}>${n}</li>`)}</ul></${Card}>
  </div>`;
}

function ProtocolTab({ m, dataVersion }) {
  const text = useAsync(() => api.matchProtocol(m.id), [m.id, dataVersion]);
  const [q, setQ] = useState("");
  const lines = useMemo(() => (typeof text.data === "string" ? text.data.split("\n") : []), [text.data]);
  const needle = q.trim().toLowerCase();
  const shown = needle ? lines.filter((l) => l.toLowerCase().includes(needle) || lineClass(l) === "h1" || lineClass(l) === "p") : lines;
  return html`<${Card} title="Text protocol of every round" hint="who did what, when" actions=${html`<input class="input" placeholder="filter lines" value=${q} onInput=${(e) => setQ(e.target.value)} /><a class="btn sm" href=${`/api/export/matches/${m.id}/protocol`}>Download .txt</a>`}>
    ${text.error ? html`<${ErrorBox} error=${text.error} retry=${text.reload} />` : text.loading ? html`<${Loading} text="building protocol …" />` : html`<div class="protocol">${shown.map((l, i) => html`<div key=${i} class=${lineClass(l)}>${l || " "}</div>`)}</div>`}
  </${Card}>`;
}

function NotesTab({ m }) {
  const numbers = Object.fromEntries(m.round_list.map((r) => [r.id, r.round_number]));
  const notes = m.notes || [];
  return html`<${Card} title="Notes on this match" hint=${`${notes.length}`}>
    ${notes.length ? html`<div class="notes">${notes.map((n) => html`<div key=${n.id} class="note">
      <div class="head">
        <span class=${"cat " + n.category}>${(CATEGORIES.find((c) => c.id === n.category) || {}).label || n.category}</span>
        ${n.round_pk !== null && n.round_pk !== undefined && numbers[n.round_pk] !== undefined ? html`<a href=${href(`/review/${m.id}/${numbers[n.round_pk]}`)}>R${numbers[n.round_pk] + 1}</a>` : html`<span class="faint">match</span>`}
        ${n.t !== null && n.t !== undefined ? html`<a href=${href(`/viewer/${m.id}/${numbers[n.round_pk] ?? 0}`, { t: n.t })}>${clockLabel(n.t)}${n.t_end !== null && n.t_end !== undefined ? ` – ${clockLabel(n.t_end)}` : ""}</a>` : null}
        ${n.username ? html`<span>${n.username}</span>` : null}
        <span class="faint" style="margin-left:auto">${fmtDate(n.updated_at)}</span>
      </div>
      <div>${n.text}</div>
    </div>`)}</div>` : html`<div class="muted small">No notes yet. Notes are created in the Round Review or as markers in the viewer.</div>`}
  </${Card}>`;
}

function QualityTab({ m }) {
  const rounds = m.round_list;
  const usable = rounds.filter((r) => r.movement_clock_usable).length;
  const withNotes = rounds.filter((r) => r.quality && r.quality.length);
  return html`<div class="stack">
    <div class="grid cols-2">
      <${Card} title="Source">
        <${KeyValue} items=${[
          ["Replay folder", html`<span class="mono">${m.folder}</span>`],
          ["Decoder", m.decoder || "?"], ["Game version", m.game_version || "?"], ["Build (codeVersion)", m.code_version || "?"],
          ["Imported", fmtDate(m.imported_at)], ["Analysis", m.analysis_error ? html`<span style="color:var(--bad)">failed: ${m.analysis_error}</span>` : m.has_analysis ? fmtDate(m.analysis_at) : "missing"],
        ]} />
      </${Card}>
      <${Card} title="Coverage">
        <${KeyValue} items=${[
          ["Movement clock usable", `${usable} of ${rounds.length} rounds`],
          ["Players with a path", `${rounds.reduce((a, r) => a + (r.tracked_players || 0), 0)} of ${rounds.reduce((a, r) => a + (r.player_count || 0), 0)} player rounds`],
          ["Site centre resolved", `${rounds.filter((r) => r.site_x !== null && r.site_x !== undefined).length} of ${rounds.length} rounds`],
          ["Rounds with notes", `${withNotes.length}`],
        ]} />
      </${Card}>
    </div>
    <${Card} title="Notes per round">
      ${withNotes.length ? withNotes.map((r) => html`<div key=${r.id} style="margin-bottom:6px"><b>R${r.round_number + 1}</b> <span class="faint">${r.filename}</span><ul class="small muted" style="margin:2px 0 0;padding-left:18px">${r.quality.map((q, i) => html`<li key=${i}>${q}</li>`)}</ul></div>`) : html`<div class="muted small">no decoder notes</div>`}
    </${Card}>
    <div class="note-box">What is missing in general: room names (not recorded by the current build), exact movement time (estimated via anchors), damage source (probable only, via the nearest enemy shot), who placed a reinforcement (team counter only). Details: Settings → Capabilities.</div>
  </div>`;
}

function ExportsTab({ m }) {
  const base = `/api/export/matches/${m.id}`;
  return html`<div class="grid cols-2">
    <${Card} title="Match">
      <div class="stack">
        <a class="btn" href=${`${base}/json`}>Match as JSON (rounds, players, notes, analysis)</a>
        <a class="btn" href=${`${base}/csv`}>Player rounds as CSV</a>
        <a class="btn" href=${`${base}/protocol`}>Text protocol of every round (.txt)</a>
        <a class="btn" href=${`${base}/report`}>Match report (.txt)</a>
      </div>
    </${Card}>
    <${Card} title="Per round">
      <${Table} dense rows=${m.round_list} rowKey=${(r) => r.id} pageSize=${50} columns=${[
        { key: "round_number", label: "R", num: true, format: (v) => v + 1 },
        { key: "site", label: "Site", format: (v) => v || "?" },
        { key: "id", label: "Export", format: (v, r) => html`<span class="row">
          <a class="btn sm" href=${`${base}/rounds/${r.round_number}/protocol`}>Protocol</a>
          <a class="btn sm" href=${`${base}/rounds/${r.round_number}/report`}>Report</a>
          <a class="btn sm" href=${`${base}/rounds/${r.round_number}/csv`}>Events CSV</a>
          <a class="btn sm" href=${`${base}/rounds/${r.round_number}/json`}>JSON</a></span>` },
      ]} />
    </${Card}>
  </div>`;
}
