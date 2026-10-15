import { html, useMemo, useState } from "../vendor/preact-htm-standalone.module.js";
import { api } from "../lib/api.js";
import { TAG_LABEL, scopeLabel, clockLabel, download, fmt, fmtDateShort, href, navigate, pct, ratio, useAsync, usePersisted } from "../lib/util.js";
import { Bars, Columns } from "../components/charts.js";
import { Badge, Card, Empty, ErrorBox, KeyValue, Loading, SideBadge, Stat, Table, toast } from "../components/ui.js";

export const TIME_BUCKETS = [[-45, 0, "Prep"], [0, 30, "3:00–2:30"], [30, 60, "2:30–2:00"], [60, 90, "2:00–1:30"], [90, 120, "1:30–1:00"], [120, 150, "1:00–0:30"], [150, 180, "0:30–0:00"], [180, 226, "Post-plant"]];

export function bucketCounts(times, color) {
  return TIME_BUCKETS.map(([a, b, label]) => ({ label, value: times.filter((t) => t >= a && t < b).length, color }));
}

export function groupBy(rows, keyFn) {
  const out = new Map();
  for (const r of rows) { const k = keyFn(r); if (k === null || k === undefined) continue; if (!out.has(k)) out.set(k, []); out.get(k).push(r); }
  return out;
}

// Totals of player-round rows (what /api/players/{name} returns) with explicit denominators.
export function aggregate(rounds) {
  const sum = (k) => rounds.reduce((a, r) => a + (r[k] || 0), 0);
  const known = rounds.filter((r) => r.winner_side);
  const wins = known.filter((r) => r.winner_side === r.side).length;
  const tracked = rounds.filter((r) => r.has_track);
  const kills = sum("kills"), deaths = sum("deaths"), headshots = sum("headshots");
  return {
    rounds: rounds.length, matches: new Set(rounds.map((r) => r.match_pk)).size, kills, deaths, headshots,
    kd: deaths ? kills / deaths : kills, hsRate: kills ? headshots / kills : null,
    survived: sum("survived"), wins, known: known.length, winRate: known.length ? wins / known.length : null,
    dealt: sum("damage_dealt"), dealtAmb: sum("damage_dealt_ambiguous"), taken: sum("damage_taken"), shots: sum("shots"),
    wallHits: sum("wall_hits"), wallLarge: sum("wall_hits_large"), gadgets: sum("gadgets_placed"), drones: sum("drones_deployed"),
    downs: sum("downs"), revives: sum("revives"), assists: sum("assists"), score: sum("score"),
    tracked: tracked.length, distance: tracked.reduce((a, r) => a + (r.distance || 0), 0),
    firstKills: rounds.map((r) => r.first_kill_t).filter((t) => t !== null && t !== undefined),
    deathTimes: rounds.map((r) => r.death_t).filter((t) => t !== null && t !== undefined),
  };
}

const COLUMNS = [
  { key: "username", label: "Player", format: (v, p) => html`${v}${p.tracked ? html` <${Badge} kind="good" title="tracked player (Settings)">●</${Badge}>` : null}` },
  { key: "matches", label: "M", num: true, title: "matches" }, { key: "rounds", label: "R", num: true, title: "rounds" },
  { key: "wins", label: "Win%", num: true, title: "rounds won / rounds with a known result", sortValue: (p) => (p.rounds_with_result ? p.wins / p.rounds_with_result : 0), format: (v, p) => pct(v, p.rounds_with_result) },
  { key: "kills", label: "K", num: true }, { key: "deaths", label: "D", num: true }, { key: "assists", label: "A", num: true, title: "assists (scoreboard)" },
  { key: "kd", label: "K/D", num: true, sortValue: (p) => (p.deaths ? p.kills / p.deaths : p.kills), format: (v, p) => ratio(p.kills, p.deaths) },
  { key: "diff", label: "+/−", num: true, sortValue: (p) => p.kills - p.deaths, format: (v, p) => (p.kills - p.deaths > 0 ? "+" : "") + (p.kills - p.deaths) },
  { key: "kpr", label: "K/R", num: true, title: "kills per round", sortValue: (p) => p.kills / Math.max(1, p.rounds), format: (v, p) => fmt(p.kills / Math.max(1, p.rounds), 2) },
  { key: "headshots", label: "HS%", num: true, title: "headshot kills / kills", sortValue: (p) => (p.kills ? p.headshots / p.kills : 0), format: (v, p) => pct(v, p.kills) },
  { key: "kost", label: "KOST", num: true, title: "rounds with a Kill, Objective (plant/defuse), Survival or Traded death / rounds", sortValue: (p) => p.kost / Math.max(1, p.rounds), format: (v, p) => pct(v, p.rounds) },
  { key: "survived", label: "SRV", num: true, title: "survival rate", sortValue: (p) => p.survived / Math.max(1, p.rounds), format: (v, p) => pct(v, p.rounds) },
  { key: "entry_kills", label: "Entry K", num: true, title: "rounds with the first kill of the round" },
  { key: "entry_deaths", label: "Entry D", num: true, title: "rounds with the first death of the round" },
  { key: "traded", label: "Traded", num: true, title: "deaths answered by a teammate within 5 s" },
  { key: "plants", label: "Plants", num: true }, { key: "defuses", label: "Defuses", num: true },
  { key: "reinforcements_est", label: "Reinf.", num: true, title: "reinforcements attributed to this player alone (probable: own interaction end right after the pool drop); ambiguous ones appear only in the round events", format: (v)=> (v === null || v === undefined ? "–" : v) },
  { key: "damage_dealt", label: "Dmg/R", num: true, title: "probable damage dealt per round", sortValue: (p) => p.damage_dealt / Math.max(1, p.rounds), format: (v, p) => fmt(v / Math.max(1, p.rounds), 0) },
  { key: "damage_taken", label: "Taken/R", num: true, sortValue: (p) => p.damage_taken / Math.max(1, p.rounds), format: (v, p) => fmt(v / Math.max(1, p.rounds), 0) },
  { key: "shots", label: "Shots/R", num: true, sortValue: (p) => p.shots / Math.max(1, p.rounds), format: (v, p) => fmt(v / Math.max(1, p.rounds), 1) },
  { key: "wall_hits", label: "Walls/R", num: true, sortValue: (p) => p.wall_hits / Math.max(1, p.rounds), format: (v, p) => fmt(v / Math.max(1, p.rounds), 1) },
  { key: "tracked_rounds", label: "Paths", num: true, title: "rounds with a position track", format: (v, p) => `${v}/${p.rounds}` },
  { key: "operators", label: "Operators", format: (v) => html`<span title=${v}>${(v || "").split(",").slice(0, 3).join(", ")}${(v || "").split(",").length > 3 ? " …" : ""}</span>` },
];

export function Players({ dataVersion, settings, bump }) {
  const [q, setQ] = useState("");
  const [scope, setScope] = usePersisted("players.scope", "setting");
  const hasTracked = !!(settings && settings.tracked_players && settings.tracked_players.length);
  const [trackedOnly, setTrackedOnly] = usePersisted("players.trackedOnly", true);
  const params = { q, scope: scope === "all" ? "all" : "", tracked: hasTracked && trackedOnly ? "1" : "" };
  const players = useAsync(() => api.players(params), [q, scope, hasTracked && trackedOnly, dataVersion]);
  const rows = players.data ? players.data.items : [];
  const scopeTags = players.data && players.data.scope_tags;
  const scopeMatches = players.data && players.data.scope_matches;
  const exportCsv = () => {
    const cols = ["username", "matches", "rounds", "wins", "rounds_with_result", "kills", "deaths", "assists", "headshots", "kost", "survived", "entry_kills", "entry_deaths", "traded", "plants", "defuses", "damage_dealt", "damage_dealt_ambiguous", "damage_taken", "shots", "wall_hits", "gadgets_placed", "drones_deployed", "tracked_rounds", "operators"];
    const esc = (v) => { const s = v === null || v === undefined ? "" : String(v); return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; };
    download("players_stats.csv", [cols.join(","), ...rows.map((r) => cols.map((c) => esc(r[c])).join(","))].join("\n"), "text/csv");
  };
  const track = async (name, on) => {
    const list = settings ? settings.tracked_players || [] : [];
    const next = on ? [...new Set([...list, name])] : list.filter((x) => x !== name);
    try { await api.saveSettings({ tracked_players: next }); toast(on ? `${name} is now tracked` : `${name} removed from tracked players`, "ok"); bump(); } catch (err) { toast(err.message, "error"); }
  };
  return html`
    <div class="page-head"><div><div class="crumbs">Analytics</div><h1>Players</h1></div>
      <div class="actions"><button class="btn" onClick=${exportCsv} disabled=${!rows.length}>Table as CSV</button><a class="btn" href="#/settings">Tracked players & scope</a></div></div>
    <${Card}>
      <div class="row" style="margin-bottom:10px">
        <input class="input" placeholder="Search players" value=${q} onInput=${(e) => setQ(e.target.value)} style="min-width:220px" />
        ${hasTracked ? html`<label class="chk"><input type="checkbox" checked=${trackedOnly} onChange=${(e) => setTrackedOnly(e.target.checked)} /> tracked players only (${settings.tracked_players.length})</label>` : html`<span class="faint small">no tracked players yet → add your team under Settings to hide randoms</span>`}
        <label class="chk"><input type="checkbox" checked=${scope === "all"} onChange=${(e) => setScope(e.target.checked ? "all" : "setting")} /> ignore the statistics scope (count every match)</label>
        <span class="faint small">scope: ${scopeLabel(scopeTags, scopeMatches)} · damage = probable attribution</span>
      </div>
      ${players.error ? html`<${ErrorBox} error=${players.error} retry=${players.reload} />` : players.loading ? html`<${Loading} />` : !rows.length ? html`<${Empty} title="No players" text=${q ? "No name matches." : hasTracked && trackedOnly ? "None of the tracked players appears in the matches in scope." : "No rounds in the current scope."} />` : html`<${Table} rows=${rows} rowKey=${(p) => p.username} pageSize=${30} initialSort=${{ key: "rounds", dir: "desc" }} onRowClick=${(p) => navigate(`/players/${encodeURIComponent(p.username)}`)} columns=${[...COLUMNS, { key: "tracked", label: "", format: (v, p) => html`<button class="btn sm" onClick=${(e) => { e.stopPropagation(); track(p.username, !v); }} title=${v ? "stop tracking" : "track this player"}>${v ? "untrack" : "track"}</button>` }]} />`}
    </${Card}>
    <div class="note-box" style="margin-top:12px">Definitions: KOST = share of rounds with a kill, a completed plant/defuse, survival or a traded death (teammate killed the killer within 5 s on the kill-feed clock). Entry K/D = the round's first kill. Win% uses rounds with a known result. Damage is the probable attribution (nearest enemy shot; measured 85% of fatal hits correct).</div>`;
}

export function PlayerProfile({ name, dataVersion, settings, bump }) {
  const detail = useAsync(() => api.player(name), [name, dataVersion]);
  const [scope, setScope] = usePersisted("players.scope", "setting");
  const scopeTags = settings && settings.stats_tags && settings.stats_tags.length ? settings.stats_tags : null;
  const scopeMatches = settings && settings.stats_matches && settings.stats_matches.length ? settings.stats_matches : null;
  const allRounds = detail.data ? detail.data.rounds : [];
  const rounds = useMemo(
    () => (scope === "all" || (!scopeTags && !scopeMatches) ? allRounds : allRounds.filter((r) => (!scopeTags || scopeTags.includes(r.tag)) && (!scopeMatches || scopeMatches.includes(r.match_pk)))),
    [allRounds, scope, scopeTags, scopeMatches],
  );
  const agg = useMemo(() => aggregate(rounds), [rounds]);
  if (detail.error) return html`<${ErrorBox} error=${detail.error} retry=${detail.reload} />`;
  if (detail.loading || !detail.data) return html`<${Loading} />`;
  const tracked = !!(settings && (settings.tracked_players || []).includes(name));
  const track = async (on) => {
    const list = settings ? settings.tracked_players || [] : [];
    const next = on ? [...new Set([...list, name])] : list.filter((x) => x !== name);
    try { await api.saveSettings({ tracked_players: next }); toast(on ? `${name} is now tracked` : `${name} removed from tracked players`, "ok"); bump(); } catch (err) { toast(err.message, "error"); }
  };
  const sideRows = ["Attack", "Defense"].map((s) => ({ side: s, ...aggregate(rounds.filter((r) => r.side === s)) })).filter((r) => r.rounds);
  const opRows = [...groupBy(rounds, (r) => r.operator)].map(([op, rs]) => ({ operator: op, ...aggregate(rs) })).sort((a, b) => b.rounds - a.rounds);
  const mapRows = [...groupBy(rounds, (r) => r.map_name)].map(([mp, rs]) => ({ map: mp, ...aggregate(rs) })).sort((a, b) => b.rounds - a.rounds);
  const spawnItems = (side) => [...groupBy(rounds.filter((r) => r.side === side && r.spawn), (r) => r.spawn)].map(([sp, rs]) => ({ label: sp, value: rs.length, color: side === "Attack" ? "var(--attack)" : "var(--defense)" })).sort((a, b) => b.value - a.value);
  const loadoutItems = (slot) => [...groupBy(rounds.filter((r) => r.loadout && r.loadout[slot]), (r) => r.loadout[slot])].map(([it, rs]) => ({ label: it, value: rs.length, color: "var(--cyan)" })).sort((a, b) => b.value - a.value).slice(0, 6);
  return html`
    <div class="page-head"><div><div class="crumbs"><a href="#/players">Players</a> › ${name}</div><h1>${name} ${tracked ? html`<${Badge} kind="good">tracked</${Badge}>` : null}</h1></div>
      <div class="actions">
        <button class="btn" onClick=${() => track(!tracked)}>${tracked ? "untrack" : "track this player"}</button>
        <a class="btn" href=${href("/compare", { tab: "players", a: name })}>Compare</a>
        <a class="btn" href=${href("/events", {})} onClick=${() => { try { localStorage.setItem("r6a:events.filters", JSON.stringify({ match: "", round: "", types: [], actor: name, map: "" })); } catch { /* ignore */ } }}>Events</a>
      </div></div>
    <div class="row" style="margin-bottom:12px">
      <label class="chk"><input type="checkbox" checked=${scope === "all"} onChange=${(e) => setScope(e.target.checked ? "all" : "setting")} /> ignore the statistics scope</label>
      <span class="faint small">${rounds.length} of ${allRounds.length} rounds in scope (${scope !== "all" ? scopeLabel(scopeTags, scopeMatches) : "all matches"})</span>
    </div>
    <div class="grid cols-6" style="margin-bottom:14px">
      <${Stat} label="Rounds" value=${agg.rounds} sub=${`${agg.matches} matches`} />
      <${Stat} label="K/D" value=${fmt(agg.kd, 2)} sub=${`${agg.kills} K · ${agg.deaths} D · ${agg.assists} A`} />
      <${Stat} label="Win rate" value=${agg.winRate === null ? "–" : pct(agg.winRate, 1)} sub=${`${agg.wins} of ${agg.known} rounds with a result`} />
      <${Stat} label="Survival" value=${pct(agg.survived, agg.rounds)} sub=${`${agg.survived} rounds`} />
      <${Stat} label="Damage / round" value=${fmt(agg.dealt / Math.max(1, agg.rounds), 0)} sub=${`probable · +${agg.dealtAmb} ambiguous in total`} />
      <${Stat} label="Headshots" value=${agg.hsRate === null ? "–" : pct(agg.hsRate, 1)} sub=${`${agg.headshots} of ${agg.kills} kills`} />
    </div>
    <div class="grid cols-3" style="margin-bottom:14px">
      <${Card} title="By side">
        <${Table} dense rows=${sideRows} rowKey=${(r) => r.side} columns=${[
          { key: "side", label: "Side", format: (v) => html`<${SideBadge} side=${v} />` }, { key: "rounds", label: "R", num: true },
          { key: "winRate", label: "Wins", num: true, format: (v, r) => (v === null ? "–" : `${r.wins}/${r.known}`) },
          { key: "kills", label: "K", num: true }, { key: "deaths", label: "D", num: true }, { key: "kd", label: "K/D", num: true, format: (v) => fmt(v, 2) },
          { key: "dealt", label: "Dmg/R", num: true, format: (v, r) => fmt(v / r.rounds, 0) }, { key: "survived", label: "Survival", num: true, format: (v, r) => pct(v, r.rounds) },
        ]} />
      </${Card}>
      <${Card} title="More totals">
        <${KeyValue} items=${[
          ["Damage taken", `${fmt(agg.taken)} (${fmt(agg.taken / Math.max(1, agg.rounds), 0)} / round)`],
          ["Shots", `${fmt(agg.shots)} (${fmt(agg.shots / Math.max(1, agg.rounds), 1)} / round)`],
          ["Wall hits", `${fmt(agg.wallHits)} (${agg.wallLarge} large)`],
          ["Gadgets / drones placed", `${agg.gadgets} / ${agg.drones}`],
          ["DBNO / revived", `${agg.downs} / ${agg.revives}`],
          ["Assists / score", `${fmt(agg.assists)} / ${fmt(agg.score)} (scoreboard)`],
          ["Distance", agg.tracked ? `~${fmt(agg.distance / agg.tracked, 0)} m / round (${agg.tracked} rounds with a path)` : "no path"],
        ]} />
      </${Card}>
      <${Card} title="Coverage" hint="what the numbers rest on">
        <ul class="small muted" style="margin:0;padding-left:18px">
          <li>Kills, deaths, headshots: kill feed, ${agg.rounds} rounds. Assists and score: in-game scoreboard.</li>
          <li>Win rate: ${agg.known} of ${agg.rounds} rounds with a known result.</li>
          <li>Damage: health changes; source = nearest enemy shot (probable), ${agg.dealtAmb} points ambiguous.</li>
          <li>Paths, kill/death times on the movement clock: ${agg.tracked} of ${agg.rounds} rounds with a path (estimated clock).</li>
          <li>The current build has no room names; locations are distance to the site and floor.</li>
        </ul>
      </${Card}>
    </div>
    <div class="grid cols-2" style="margin-bottom:14px">
      <${Card} title="Operators">
        <${Table} dense rows=${opRows} rowKey=${(r) => r.operator} pageSize=${12} columns=${[
          { key: "operator", label: "Operator" }, { key: "rounds", label: "R", num: true },
          { key: "winRate", label: "Wins", num: true, format: (v, r) => (v === null ? "–" : `${r.wins}/${r.known}`) },
          { key: "kills", label: "K", num: true }, { key: "deaths", label: "D", num: true }, { key: "kd", label: "K/D", num: true, format: (v) => fmt(v, 2) },
          { key: "dealt", label: "Dmg/R", num: true, format: (v, r) => fmt(v / r.rounds, 0) },
        ]} />
      </${Card}>
      <${Card} title="Maps">
        <${Table} dense rows=${mapRows} rowKey=${(r) => r.map} pageSize=${12} columns=${[
          { key: "map", label: "Map" }, { key: "rounds", label: "R", num: true },
          { key: "winRate", label: "Wins", num: true, format: (v, r) => (v === null ? "–" : `${r.wins}/${r.known} (${pct(v, 0)})`) },
          { key: "kd", label: "K/D", num: true, format: (v) => fmt(v, 2) }, { key: "survived", label: "Survival", num: true, format: (v, r) => pct(v, r.rounds) },
        ]} />
      </${Card}>
      <${Card} title="First kill (time)" hint=${`${agg.firstKills.length} rounds with a kill`}><${Columns} items=${bucketCounts(agg.firstKills, "var(--good)")} /></${Card}>
      <${Card} title="Death (time)" hint=${`${agg.deathTimes.length} deaths with a time`}><${Columns} items=${bucketCounts(agg.deathTimes, "var(--bad)")} /></${Card}>
      <${Card} title="Attack spawns"><${Bars} items=${spawnItems("Attack")} labelWidth=${170} /></${Card}>
      <${Card} title="Defense spawns"><${Bars} items=${spawnItems("Defense")} labelWidth=${170} /></${Card}>
      <${Card} title="Primary weapons"><${Bars} items=${loadoutItems("primary_weapon")} /></${Card}>
      <${Card} title="Secondary gadgets"><${Bars} items=${loadoutItems("secondary_gadget")} /></${Card}>
    </div>
    <${Card} title="Rounds" hint="click opens the viewer">
      <${Table} dense rows=${[...rounds].reverse()} rowKey=${(r) => r.round_pk} pageSize=${25} onRowClick=${(r) => navigate(`/viewer/${r.match_pk}/${r.round_number}`)} columns=${[
        { key: "timestamp", label: "Date", format: (v) => fmtDateShort(v) }, { key: "map_name", label: "Map" }, { key: "tag", label: "Tag", format: (v) => TAG_LABEL[v] || v || "–" }, { key: "round_number", label: "R", num: true, format: (v) => v + 1 },
        { key: "site", label: "Site", format: (v) => v || "?" }, { key: "side", label: "Side", format: (v) => html`<${SideBadge} side=${v} />` }, { key: "operator", label: "Operator", format: (v) => v || "?" },
        { key: "winner_side", label: "Result", format: (v, r) => (!v ? "?" : v === r.side ? html`<span style="color:var(--good)">win</span>` : html`<span style="color:var(--bad)">loss</span>`) },
        { key: "kills", label: "K", num: true }, { key: "deaths", label: "D", num: true }, { key: "assists", label: "A", num: true, format: (v) => (v === null || v === undefined ? "–" : v) }, { key: "damage_dealt", label: "Dmg", num: true }, { key: "damage_taken", label: "Taken", num: true },
        { key: "death_t", label: "Death", format: (v) => (v === null || v === undefined ? html`<span style="color:var(--good)">–</span>` : clockLabel(v)) },
        { key: "has_track", label: "Path", format: (v) => (v ? "✓" : html`<span class="faint">–</span>`) },
      ]} />
    </${Card}>`;
}
