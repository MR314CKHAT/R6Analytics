import { html, useMemo } from "../vendor/preact-htm-standalone.module.js";
import { api } from "../lib/api.js";
import { clockLabel, elapsedLabel, fmt, href, navigate, pct, useAsync } from "../lib/util.js";
import { distance, positionAt, spread } from "../lib/geometry.js";
import { Bars, Legend, LineChart } from "../components/charts.js";
import { Card, Empty, ErrorBox, KeyValue, Loading, Select, SideBadge, Stat, Table } from "../components/ui.js";
import { matchLabel } from "../components/pickers.js";

const NEAR = 18; // metres: "nahe Site" zone of the protocol

// Pure computation over a match detail (round_list with players) and its position samples.
export function teamAnalytics(match, posData) {
  const names = match.team_names || ["Team 0", "Team 1"];
  const byRound = new Map();
  if (posData) for (const [rpk, user, t, x, y, z] of posData.samples) {
    let r = byRound.get(rpk); if (!r) { r = new Map(); byRound.set(rpk, r); }
    let s = r.get(user); if (!s) { s = []; r.set(user, s); }
    s.push({ t, x, y, z });
  }
  const mk = (i) => ({ index: i, name: names[i] || `Team ${i}`, attackRounds: 0, defenseRounds: 0, attackWins: 0, defenseWins: 0, winConditions: {}, plants: 0, plantWins: 0, firstKills: 0, firstKillWins: 0, firstDeaths: 0, kills: 0, deaths: 0, operators: {}, spawnsAttack: {}, spawnsDefense: {}, entryTimes: [], trackedAttackRounds: 0, reachedAttackers: 0, trackedAttackers: 0, roamers: [], roamRounds: 0, spreads30: [] });
  const teams = [mk(0), mk(1)];
  const perRound = [];
  const curve = { Attack: new Map(), Defense: new Map() };
  for (const r of match.round_list || []) {
    const att = r.attack_team, def = r.defense_team;
    if (att === null || att === undefined || def === null || def === undefined || !teams[att] || !teams[def]) continue;
    const A = teams[att], D = teams[def];
    A.attackRounds++; D.defenseRounds++;
    const winner = r.winner_team;
    if (winner === att) A.attackWins++; else if (winner === def) D.defenseWins++;
    if (winner !== null && winner !== undefined && teams[winner]) { const wc = r.win_condition || "?"; teams[winner].winConditions[wc] = (teams[winner].winConditions[wc] || 0) + 1; }
    if (r.planted) { A.plants++; if (winner === att) A.plantWins++; }
    const players = r.players || [];
    const withKill = players.filter((p) => p.first_kill_t !== null && p.first_kill_t !== undefined && teams[p.team_index]);
    const fk = withKill.length ? withKill.reduce((a, p) => (p.first_kill_t < a.first_kill_t ? p : a)) : null;
    if (fk) { teams[fk.team_index].firstKills++; if (winner === fk.team_index) teams[fk.team_index].firstKillWins++; }
    const withDeath = players.filter((p) => p.death_t !== null && p.death_t !== undefined && teams[p.team_index]);
    const fd = withDeath.length ? withDeath.reduce((a, p) => (p.death_t < a.death_t ? p : a)) : null;
    if (fd) teams[fd.team_index].firstDeaths++;
    for (const p of players) {
      const T = teams[p.team_index]; if (!T) continue;
      T.kills += p.kills || 0; T.deaths += p.deaths || 0;
      if (p.operator) T.operators[p.operator] = (T.operators[p.operator] || 0) + 1;
      const spawns = p.side === "Attack" ? T.spawnsAttack : T.spawnsDefense;
      if (p.spawn) spawns[p.spawn] = (spawns[p.spawn] || 0) + 1;
    }
    const site = r.site_x !== null && r.site_x !== undefined ? { x: r.site_x, y: r.site_y } : null;
    const tracks = byRound.get(r.id);
    let entry = null, reached = 0, attackersTracked = 0, roamers = null, spread30 = null;
    if (site && tracks) {
      const attackers = players.filter((p) => p.side === "Attack" && tracks.has(p.username));
      const defenders = players.filter((p) => p.side === "Defense" && tracks.has(p.username));
      attackersTracked = attackers.length;
      if (attackers.length) {
        A.trackedAttackRounds++; A.trackedAttackers += attackers.length;
        for (const p of attackers) {
          const s = tracks.get(p.username).find((q) => q.t >= 0 && distance(q, site) < NEAR);
          if (s) { reached++; if (entry === null || s.t < entry) entry = s.t; }
        }
        A.reachedAttackers += reached;
        if (entry !== null) A.entryTimes.push(entry);
        const alive = attackers.filter((p) => p.death_t === null || p.death_t === undefined || p.death_t > 30);
        spread30 = spread(alive.map((p) => positionAt(tracks.get(p.username), 30)).filter(Boolean));
        if (spread30 !== null) A.spreads30.push(spread30);
      }
      if (defenders.length) {
        D.roamRounds++;
        roamers = defenders.filter((p) => { const s = positionAt(tracks.get(p.username), 0) || tracks.get(p.username)[0]; return s && distance(s, site) > NEAR; }).length;
        D.roamers.push(roamers);
      }
      for (const [side, list] of [["Attack", attackers], ["Defense", defenders]]) {
        for (let t = 0; t <= 180; t += 10) {
          const alive = list.filter((p) => p.death_t === null || p.death_t === undefined || p.death_t > t);
          const v = spread(alive.map((p) => positionAt(tracks.get(p.username), t)).filter(Boolean));
          if (v !== null) { if (!curve[side].has(t)) curve[side].set(t, []); curve[side].get(t).push(v); }
        }
      }
    }
    perRound.push({ id: r.id, round_number: r.round_number, site: r.site, attack: A.name, defense: D.name, winner: winner !== null && winner !== undefined && teams[winner] ? teams[winner].name : "?", winner_side: r.winner_side, win_condition: r.win_condition, firstKill: fk ? `${teams[fk.team_index].name} (${fk.username})` : null, entry, reached, attackersTracked, roamers, spread30, planted: r.planted, kills: r.kills });
  }
  const mean = (xs) => (xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : null);
  const spreadSeries = ["Attack", "Defense"].map((side) => ({ label: side === "Attack" ? "Angriff" : "Verteidigung", color: side === "Attack" ? "#ff9d57" : "#4fa8ff", points: [...curve[side]].sort((a, b) => a[0] - b[0]).map(([t, vs]) => [t, mean(vs)]) })).filter((s) => s.points.length > 1);
  return { teams, perRound, names, mean, spreadSeries, truncated: !!(posData && posData.truncated) };
}

export function Teams({ matchId, dataVersion }) {
  const matches = useAsync(() => api.matches(), [dataVersion]);
  return html`
    <div class="page-head"><div><div class="crumbs">Analytics</div><h1>Team Analytics</h1></div></div>
    ${matches.error ? html`<${ErrorBox} error=${matches.error} />` : matches.loading ? html`<${Loading} />` : !matches.data.items.length ? html`<${Empty} title="Noch keine Matches" text="Importiere zuerst Replays." />` : html`<div class="row" style="margin-bottom:14px"><${Select} value=${matchId || ""} placeholder="Match wählen …" options=${matches.data.items.map((m) => ({ value: String(m.id), label: matchLabel(m) }))} onChange=${(v) => v && navigate(`/teams/${v}`)} /></div>`}
    ${matchId ? html`<${TeamAnalytics} key=${matchId} matchId=${matchId} dataVersion=${dataVersion} />` : html`<${Empty} title="Match wählen" text="Die Team-Auswertung vergleicht beide Teams eines Matches: Seiten, Siegbedingungen, erster Kill, Plants, Spawns, Operatoren und (aus den geschätzten Pfaden) Zeit bis zur Site, Roamer und Streuung." />`}`;
}

function TeamAnalytics({ matchId, dataVersion }) {
  const match = useAsync(() => api.match(matchId), [matchId, dataVersion]);
  const positions = useAsync(() => api.positions({ match: matchId }), [matchId, dataVersion]);
  const ta = useMemo(() => (match.data && !positions.loading ? teamAnalytics(match.data, positions.data) : null), [match.data, positions.data, positions.loading]);
  if (match.error) return html`<${ErrorBox} error=${match.error} retry=${match.reload} />`;
  if (positions.error) return html`<${ErrorBox} error=${positions.error} retry=${positions.reload} />`;
  if (!ta) return html`<${Loading} text="lade Match und Pfade …" />`;
  const m = match.data;
  const [T0, T1] = ta.teams;
  const statements = [];
  for (const T of ta.teams) {
    if (T.attackRounds) statements.push(`${T.name} gewann als Angriff ${T.attackWins} von ${T.attackRounds} Runden${T.plants ? `, plantete in ${T.plants} Angriffsrunden und gewann davon ${T.plantWins}` : ", ohne Plant"}.`);
    if (T.defenseRounds) statements.push(`${T.name} gewann als Verteidigung ${T.defenseWins} von ${T.defenseRounds} Runden.`);
    if (T.trackedAttackRounds) statements.push(`${T.name} (Angriff) erreichte in ${T.entryTimes.length} von ${T.trackedAttackRounds} Runden mit Pfaddaten die Site-Nähe (< ${NEAR} m); im Mittel nach ~${elapsedLabel(ta.mean(T.entryTimes) || 0)} Aktionszeit (geschätzte Uhr). ${T.reachedAttackers} von ${T.trackedAttackers} verfolgten Angreifern kamen dort an.`);
    if (T.roamRounds) statements.push(`${T.name} (Verteidigung) hatte zu Beginn der Aktionsphase im Mittel ${fmt(ta.mean(T.roamers), 1)} Spieler weiter als ${NEAR} m von der Site-Mitte entfernt (${T.roamRounds} Runden mit Pfaddaten).`);
  }
  const fkTotal = T0.firstKills + T1.firstKills;
  if (fkTotal) statements.push(`Der erste Kill ging ${T0.firstKills}× an ${T0.name} und ${T1.firstKills}× an ${T1.name}; das Team mit dem ersten Kill gewann ${T0.firstKillWins + T1.firstKillWins} von ${fkTotal} Runden.`);
  const teamCard = (T) => html`<${Card} key=${T.index} title=${T.name}>
    <div class="grid cols-3" style="margin-bottom:10px">
      <${Stat} label="Angriff" value=${`${T.attackWins}/${T.attackRounds}`} sub="Siege/Runden" />
      <${Stat} label="Verteidigung" value=${`${T.defenseWins}/${T.defenseRounds}`} sub="Siege/Runden" />
      <${Stat} label="K / D" value=${`${T.kills} / ${T.deaths}`} />
    </div>
    <${KeyValue} items=${[
      ["Siegbedingungen", Object.entries(T.winConditions).map(([k, v]) => `${k} ×${v}`).join(", ") || "–"],
      ["Plants", T.attackRounds ? `${T.plants} von ${T.attackRounds} Angriffsrunden (${T.plantWins} gewonnen)` : "–"],
      ["Erster Kill / erster Tod", `${T.firstKills} / ${T.firstDeaths} Runden`],
      ["Zeit bis Site-Nähe", T.entryTimes.length ? `~${elapsedLabel(ta.mean(T.entryTimes))} im Mittel (${T.entryTimes.length} Runden)` : "keine Pfaddaten als Angriff"],
      ["Streuung Angriff bei 2:30", T.spreads30.length ? `~${fmt(ta.mean(T.spreads30), 0)} m mittlerer Abstand (${T.spreads30.length} Runden)` : "–"],
      ["Roamer (Verteidigung)", T.roamers.length ? `Ø ${fmt(ta.mean(T.roamers), 1)} Spieler > ${NEAR} m bei Aktionsstart` : "–"],
    ]} />
    <div class="grid cols-2" style="margin-top:10px">
      <div><div class="lbl">Operatoren</div><${Bars} items=${Object.entries(T.operators).sort((a, b) => b[1] - a[1]).slice(0, 8).map(([k, v]) => ({ label: k, value: v, color: "var(--cyan)" }))} labelWidth=${110} /></div>
      <div><div class="lbl">Spawns</div><${Bars} items=${[...Object.entries(T.spawnsAttack).map(([k, v]) => ({ label: k, value: v, color: "var(--attack)" })), ...Object.entries(T.spawnsDefense).map(([k, v]) => ({ label: k, value: v, color: "var(--defense)" }))].sort((a, b) => b.value - a.value).slice(0, 8)} labelWidth=${130} /></div>
    </div>
  </${Card}>`;
  return html`<div class="stack">
    <div class="row"><a class="btn sm" href=${href(`/matches/${m.id}`)}>Match-Details</a><span class="faint small">${m.map_name} · ${fmt((m.round_list || []).length)} Runden · ${positions.data ? fmt(positions.data.count) + " Positionsproben" : "keine Pfaddaten"}</span>${ta.truncated ? html`<span class="badge warn">Positionsabfrage gekappt</span>` : null}</div>
    <${Card} title="Aussagen" hint="jede mit Nenner; Zeiten aus der geschätzten Bewegungsuhr">
      ${statements.length ? html`<ul style="margin:0;padding-left:18px">${statements.map((s, i) => html`<li key=${i} style="margin-bottom:4px">${s}</li>`)}</ul>` : html`<div class="muted small">keine Aussagen möglich (Seitenzuordnung fehlt)</div>`}
    </${Card}>
    <div class="grid cols-2">${ta.teams.map(teamCard)}</div>
    <${Card} title="Streuung im Team über die Aktionsphase" hint="mittlerer Abstand lebender Spieler, Mittel über Runden">
      ${ta.spreadSeries.length ? html`<${LineChart} series=${ta.spreadSeries} xMin=${0} xMax=${180} xFormat=${(v) => clockLabel(v)} yFormat=${(v) => `${fmt(v, 0)} m`} height=${200} /><${Legend} items=${ta.spreadSeries} />` : html`<div class="muted small">keine Pfaddaten</div>`}
    </${Card}>
    <${Card} title="Je Runde">
      <${Table} dense rows=${ta.perRound} rowKey=${(r) => r.id} pageSize=${50} onRowClick=${(r) => navigate(`/viewer/${m.id}/${r.round_number}`)} columns=${[
        { key: "round_number", label: "R", num: true, format: (v) => v + 1 }, { key: "site", label: "Site", format: (v) => v || "?" },
        { key: "attack", label: "Angriff" }, { key: "winner", label: "Sieger", format: (v, r) => html`${v} <${SideBadge} side=${r.winner_side} />` }, { key: "win_condition", label: "Bedingung", format: (v) => v || "–" },
        { key: "kills", label: "Kills", num: true }, { key: "planted", label: "Plant", format: (v) => (v ? "✓" : "–") },
        { key: "firstKill", label: "Erster Kill", format: (v) => v || "–" },
        { key: "entry", label: "Site-Nähe ab", format: (v, r) => (v === null ? html`<span class="faint">${r.attackersTracked ? "nicht erreicht" : "kein Pfad"}</span>` : `~${clockLabel(v)} (${r.reached}/${r.attackersTracked})`) },
        { key: "roamers", label: "Roamer", num: true, format: (v) => (v === null ? html`<span class="faint">–</span>` : v) },
        { key: "spread30", label: "Streuung 2:30", num: true, format: (v) => (v === null ? html`<span class="faint">–</span>` : `~${fmt(v, 0)} m`) },
      ]} />
    </${Card}>
    <div class="note-box">Definitionen: „Site-Nähe“ = Abstand zur Site-Mitte (Mittel der Verteidiger-Spawns) unter ${NEAR} m. „Roamer“ = Verteidiger, der bei Beginn der Aktionsphase weiter als ${NEAR} m von der Site-Mitte steht. „Streuung“ = mittlerer paarweiser Abstand der lebenden Spieler eines Teams. Alle Positionen und Zeiten stammen aus der geschätzten Bewegungsuhr (Median-Fehler ~1,5 s, p90 ~18 s).</div>
  </div>`;
}
