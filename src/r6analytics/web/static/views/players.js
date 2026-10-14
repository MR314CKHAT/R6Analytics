import { html, useMemo, useState } from "../vendor/preact-htm-standalone.module.js";
import { api } from "../lib/api.js";
import { SIDE_LABEL, clockLabel, fmt, fmtDateShort, href, navigate, pct, ratio, useAsync } from "../lib/util.js";
import { Bars, Columns } from "../components/charts.js";
import { Card, Empty, ErrorBox, KeyValue, Loading, SideBadge, Stat, Table } from "../components/ui.js";

export const TIME_BUCKETS = [[-45, 0, "Prep"], [0, 30, "3:00–2:30"], [30, 60, "2:30–2:00"], [60, 90, "2:00–1:30"], [90, 120, "1:30–1:00"], [120, 150, "1:00–0:30"], [150, 180, "0:30–0:00"], [180, 226, "Post-Plant"]];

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

export function Players({ dataVersion }) {
  const [q, setQ] = useState("");
  const players = useAsync(() => api.players(q), [q, dataVersion]);
  return html`
    <div class="page-head"><div><div class="crumbs">Analytics</div><h1>Spieleranalyse</h1></div><div class="actions"><a class="btn" href="/api/export/players.csv">Alle Spieler als CSV</a></div></div>
    <${Card}>
      <div class="row" style="margin-bottom:10px"><input class="input" placeholder="Spieler suchen" value=${q} onInput=${(e) => setQ(e.target.value)} style="min-width:260px" /><span class="faint small">Summen über alle importierten Runden · Schaden = wahrscheinliche Zuordnung</span></div>
      ${players.error ? html`<${ErrorBox} error=${players.error} retry=${players.reload} />` : players.loading ? html`<${Loading} />` : !players.data.items.length ? html`<${Empty} title="Keine Spieler" text=${q ? "Kein Name passt." : "Noch keine Runden importiert."} />` : html`<${Table} rows=${players.data.items} rowKey=${(p) => p.username} pageSize=${30} initialSort=${{ key: "rounds", dir: "desc" }} onRowClick=${(p) => navigate(`/players/${encodeURIComponent(p.username)}`)} columns=${[
        { key: "username", label: "Spieler" },
        { key: "matches", label: "Matches", num: true }, { key: "rounds", label: "Runden", num: true },
        { key: "kills", label: "K", num: true }, { key: "deaths", label: "D", num: true },
        { key: "kd", label: "K/D", num: true, sortValue: (p) => (p.deaths ? p.kills / p.deaths : p.kills), format: (v, p) => ratio(p.kills, p.deaths) },
        { key: "headshots", label: "HS %", num: true, sortValue: (p) => (p.kills ? p.headshots / p.kills : 0), format: (v, p) => pct(v, p.kills) },
        { key: "survived", label: "überlebt", num: true, sortValue: (p) => p.survived / p.rounds, format: (v, p) => pct(v, p.rounds) },
        { key: "damage_dealt", label: "Schaden/R", num: true, sortValue: (p) => p.damage_dealt / p.rounds, format: (v, p) => fmt(v / p.rounds, 0) },
        { key: "damage_taken", label: "erlitten/R", num: true, sortValue: (p) => p.damage_taken / p.rounds, format: (v, p) => fmt(v / p.rounds, 0) },
        { key: "shots", label: "Schüsse/R", num: true, sortValue: (p) => p.shots / p.rounds, format: (v, p) => fmt(v / p.rounds, 1) },
        { key: "wall_hits", label: "Wand/R", num: true, sortValue: (p) => p.wall_hits / p.rounds, format: (v, p) => fmt(v / p.rounds, 1) },
        { key: "tracked_rounds", label: "Pfade", num: true, format: (v, p) => `${v}/${p.rounds}` },
        { key: "operators", label: "Operatoren", format: (v) => html`<span title=${v}>${(v || "").split(",").slice(0, 3).join(", ")}${(v || "").split(",").length > 3 ? " …" : ""}</span>` },
      ]} />`}
    </${Card}>`;
}

export function PlayerProfile({ name, dataVersion }) {
  const detail = useAsync(() => api.player(name), [name, dataVersion]);
  const rounds = detail.data ? detail.data.rounds : [];
  const agg = useMemo(() => aggregate(rounds), [rounds]);
  if (detail.error) return html`<${ErrorBox} error=${detail.error} retry=${detail.reload} />`;
  if (detail.loading || !detail.data) return html`<${Loading} />`;
  const sideRows = ["Attack", "Defense"].map((s) => ({ side: s, ...aggregate(rounds.filter((r) => r.side === s)) })).filter((r) => r.rounds);
  const opRows = [...groupBy(rounds, (r) => r.operator)].map(([op, rs]) => ({ operator: op, ...aggregate(rs) })).sort((a, b) => b.rounds - a.rounds);
  const mapRows = [...groupBy(rounds, (r) => r.map_name)].map(([mp, rs]) => ({ map: mp, ...aggregate(rs) })).sort((a, b) => b.rounds - a.rounds);
  const spawnItems = (side) => [...groupBy(rounds.filter((r) => r.side === side && r.spawn), (r) => r.spawn)].map(([sp, rs]) => ({ label: sp, value: rs.length, color: side === "Attack" ? "var(--attack)" : "var(--defense)" })).sort((a, b) => b.value - a.value);
  const loadoutItems = (slot) => [...groupBy(rounds.filter((r) => r.loadout && r.loadout[slot]), (r) => r.loadout[slot])].map(([it, rs]) => ({ label: it, value: rs.length, color: "var(--cyan)" })).sort((a, b) => b.value - a.value).slice(0, 6);
  const weaponRounds = rounds.filter((r) => r.shots !== null && r.shots !== undefined);
  return html`
    <div class="page-head"><div><div class="crumbs"><a href="#/players">Spieleranalyse</a> › ${name}</div><h1>${name}</h1></div>
      <div class="actions"><a class="btn" href=${href("/compare", { tab: "players", a: name })}>Vergleichen</a><a class="btn" href=${href("/events", {})} onClick=${() => { try { localStorage.setItem("r6a:events.filters", JSON.stringify({ match: "", round: "", types: [], actor: name, map: "" })); } catch { /* ignore */ } }}>Ereignisse</a></div></div>
    <div class="grid cols-6" style="margin-bottom:14px">
      <${Stat} label="Runden" value=${agg.rounds} sub=${`${agg.matches} Matches`} />
      <${Stat} label="K/D" value=${fmt(agg.kd, 2)} sub=${`${agg.kills} K · ${agg.deaths} D`} />
      <${Stat} label="Siegquote" value=${agg.winRate === null ? "–" : pct(agg.winRate, 1)} sub=${`${agg.wins} von ${agg.known} Runden mit Ausgang`} />
      <${Stat} label="Überlebt" value=${pct(agg.survived, agg.rounds)} sub=${`${agg.survived} Runden`} />
      <${Stat} label="Schaden / Runde" value=${fmt(agg.dealt / Math.max(1, agg.rounds), 0)} sub=${`wahrscheinlich · +${agg.dealtAmb} unklar gesamt`} />
      <${Stat} label="Kopfschüsse" value=${agg.hsRate === null ? "–" : pct(agg.hsRate, 1)} sub=${`${agg.headshots} von ${agg.kills} Kills`} />
    </div>
    <div class="grid cols-3" style="margin-bottom:14px">
      <${Card} title="Nach Seite">
        <${Table} dense rows=${sideRows} rowKey=${(r) => r.side} columns=${[
          { key: "side", label: "Seite", format: (v) => html`<${SideBadge} side=${v} />` }, { key: "rounds", label: "R", num: true },
          { key: "winRate", label: "Siege", num: true, format: (v, r) => (v === null ? "–" : `${r.wins}/${r.known}`) },
          { key: "kills", label: "K", num: true }, { key: "deaths", label: "D", num: true }, { key: "kd", label: "K/D", num: true, format: (v) => fmt(v, 2) },
          { key: "dealt", label: "Schaden/R", num: true, format: (v, r) => fmt(v / r.rounds, 0) }, { key: "survived", label: "überlebt", num: true, format: (v, r) => pct(v, r.rounds) },
        ]} />
      </${Card}>
      <${Card} title="Weitere Summen">
        <${KeyValue} items=${[
          ["Erlittener Schaden", `${fmt(agg.taken)} (${fmt(agg.taken / Math.max(1, agg.rounds), 0)} / Runde)`],
          ["Schüsse", `${fmt(agg.shots)} (${fmt(agg.shots / Math.max(1, weaponRounds.length), 1)} / Runde)`],
          ["Wandtreffer", `${fmt(agg.wallHits)} (${agg.wallLarge} groß)`],
          ["Gadgets / Drohnen gesetzt", `${agg.gadgets} / ${agg.drones}`],
          ["DBNO / wiederbelebt", `${agg.downs} / ${agg.revives}`],
          ["Assists / Score", `${fmt(agg.assists)} / ${fmt(agg.score)} (Scoreboard)`],
          ["Weg", agg.tracked ? `~${fmt(agg.distance / agg.tracked, 0)} m / Runde (${agg.tracked} Runden mit Pfad)` : "kein Pfad"],
        ]} />
      </${Card}>
      <${Card} title="Abdeckung" hint="worauf die Zahlen beruhen">
        <ul class="small muted" style="margin:0;padding-left:18px">
          <li>Kills, Tode, Kopfschüsse: Killfeed, ${agg.rounds} Runden.</li>
          <li>Siegquote: ${agg.known} von ${agg.rounds} Runden mit bekanntem Ausgang.</li>
          <li>Schaden: Health-Änderungen; Quelle = nächster gegnerischer Schuss (wahrscheinlich), ${agg.dealtAmb} Punkte unklar.</li>
          <li>Wege, Zeiten von Kills und Toden auf der Bewegungsuhr: ${agg.tracked} von ${agg.rounds} Runden mit Pfad (geschätzte Uhr).</li>
          <li>Raumnamen gibt es im aktuellen Build nicht; Orte sind Abstand zur Site und Ebene.</li>
        </ul>
      </${Card}>
    </div>
    <div class="grid cols-2" style="margin-bottom:14px">
      <${Card} title="Operatoren">
        <${Table} dense rows=${opRows} rowKey=${(r) => r.operator} pageSize=${12} columns=${[
          { key: "operator", label: "Operator" }, { key: "rounds", label: "R", num: true },
          { key: "winRate", label: "Siege", num: true, format: (v, r) => (v === null ? "–" : `${r.wins}/${r.known}`) },
          { key: "kills", label: "K", num: true }, { key: "deaths", label: "D", num: true }, { key: "kd", label: "K/D", num: true, format: (v) => fmt(v, 2) },
          { key: "dealt", label: "Schaden/R", num: true, format: (v, r) => fmt(v / r.rounds, 0) },
        ]} />
      </${Card}>
      <${Card} title="Karten">
        <${Table} dense rows=${mapRows} rowKey=${(r) => r.map} pageSize=${12} columns=${[
          { key: "map", label: "Karte" }, { key: "rounds", label: "R", num: true },
          { key: "winRate", label: "Siege", num: true, format: (v, r) => (v === null ? "–" : `${r.wins}/${r.known} (${pct(v, 0)})`) },
          { key: "kd", label: "K/D", num: true, format: (v) => fmt(v, 2) }, { key: "survived", label: "überlebt", num: true, format: (v, r) => pct(v, r.rounds) },
        ]} />
      </${Card}>
      <${Card} title="Erster Kill (Zeit)" hint=${`${agg.firstKills.length} Runden mit Kill`}><${Columns} items=${bucketCounts(agg.firstKills, "var(--good)")} /></${Card}>
      <${Card} title="Tod (Zeit)" hint=${`${agg.deathTimes.length} Tode mit Zeit`}><${Columns} items=${bucketCounts(agg.deathTimes, "var(--bad)")} /></${Card}>
      <${Card} title="Spawns Angriff"><${Bars} items=${spawnItems("Attack")} labelWidth=${170} /></${Card}>
      <${Card} title="Spawns Verteidigung"><${Bars} items=${spawnItems("Defense")} labelWidth=${170} /></${Card}>
      <${Card} title="Primärwaffen"><${Bars} items=${loadoutItems("primary_weapon")} /></${Card}>
      <${Card} title="Sekundär-Gadgets"><${Bars} items=${loadoutItems("secondary_gadget")} /></${Card}>
    </div>
    <${Card} title="Runden" hint="Klick öffnet den Viewer">
      <${Table} dense rows=${[...rounds].reverse()} rowKey=${(r) => r.round_pk} pageSize=${25} onRowClick=${(r) => navigate(`/viewer/${r.match_pk}/${r.round_number}`)} columns=${[
        { key: "timestamp", label: "Datum", format: (v) => fmtDateShort(v) }, { key: "map_name", label: "Karte" }, { key: "round_number", label: "R", num: true, format: (v) => v + 1 },
        { key: "site", label: "Site", format: (v) => v || "?" }, { key: "side", label: "Seite", format: (v) => html`<${SideBadge} side=${v} />` }, { key: "operator", label: "Operator", format: (v) => v || "?" },
        { key: "winner_side", label: "Ergebnis", format: (v, r) => (!v ? "?" : v === r.side ? html`<span style="color:var(--good)">Sieg</span>` : html`<span style="color:var(--bad)">Niederlage</span>`) },
        { key: "kills", label: "K", num: true }, { key: "deaths", label: "D", num: true }, { key: "damage_dealt", label: "Schaden", num: true }, { key: "damage_taken", label: "erlitten", num: true },
        { key: "death_t", label: "Tod", format: (v) => (v === null || v === undefined ? html`<span style="color:var(--good)">–</span>` : clockLabel(v)) },
        { key: "has_track", label: "Pfad", format: (v) => (v ? "✓" : html`<span class="faint">–</span>`) },
      ]} />
    </${Card}>`;
}
