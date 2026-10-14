import { html, useEffect, useMemo, useState } from "../vendor/preact-htm-standalone.module.js";
import { api } from "../lib/api.js";
import { clockLabel, fmt, pct, useAsync, usePersisted } from "../lib/util.js";
import { roundModel } from "../lib/round.js";
import { MapCanvas } from "../components/MapCanvas.js";
import { Timeline } from "../components/Timeline.js";
import { Badge, Card, Empty, ErrorBox, Loading, Select, SideBadge, Table, Tabs } from "../components/ui.js";
import { MapPicker, matchLabel } from "../components/pickers.js";
import { aggregate } from "./players.js";
import { eventPoints } from "./viewer.js";

const TABS = [{ id: "players", label: "Spieler" }, { id: "rounds", label: "Runden" }, { id: "matches", label: "Matches" }, { id: "sides", label: "Angriff vs Verteidigung" }];

export function Compare({ dataVersion, route }) {
  const [tab, setTab] = useState(route.query.tab || "players");
  useEffect(() => { if (route.query.tab) setTab(route.query.tab); }, [route.query.tab]);
  return html`
    <div class="page-head"><div><div class="crumbs">Analytics</div><h1>Vergleich</h1></div></div>
    <${Tabs} tabs=${TABS} active=${tab} onChange=${setTab} />
    ${tab === "players" ? html`<${PlayersCompare} dataVersion=${dataVersion} presetA=${route.query.a} />` : null}
    ${tab === "rounds" ? html`<${RoundsCompare} dataVersion=${dataVersion} />` : null}
    ${tab === "matches" ? html`<${MatchesCompare} dataVersion=${dataVersion} />` : null}
    ${tab === "sides" ? html`<${SidesCompare} dataVersion=${dataVersion} />` : null}`;
}

function PlayersCompare({ dataVersion, presetA }) {
  const players = useAsync(() => api.players(), [dataVersion]);
  const [a, setA] = usePersisted("compare.playerA", "");
  const [b, setB] = usePersisted("compare.playerB", "");
  useEffect(() => { if (presetA) setA(presetA); }, [presetA]);
  const da = useAsync(() => (a ? api.player(a) : Promise.resolve(null)), [a, dataVersion]);
  const db = useAsync(() => (b ? api.player(b) : Promise.resolve(null)), [b, dataVersion]);
  const A = da.data ? aggregate(da.data.rounds) : null;
  const B = db.data ? aggregate(db.data.rounds) : null;
  const per = (x, k) => (x.rounds ? x[k] / x.rounds : 0);
  const rows = A && B ? [
    ["Runden", A.rounds, B.rounds, (v) => fmt(v)], ["Matches", A.matches, B.matches, (v) => fmt(v)],
    ["Siegquote", A.winRate, B.winRate, (v) => (v === null ? "–" : pct(v, 1))],
    ["K/D", A.kd, B.kd, (v) => fmt(v, 2)], ["Kills / Runde", per(A, "kills"), per(B, "kills"), (v) => fmt(v, 2)], ["Tode / Runde", per(A, "deaths"), per(B, "deaths"), (v) => fmt(v, 2)],
    ["Überlebt", A.survived / Math.max(1, A.rounds), B.survived / Math.max(1, B.rounds), (v) => pct(v, 1)],
    ["Kopfschuss-Quote", A.hsRate, B.hsRate, (v) => (v === null ? "–" : pct(v, 1))],
    ["Schaden / Runde (wahrsch.)", per(A, "dealt"), per(B, "dealt"), (v) => fmt(v, 0)], ["erlittener Schaden / Runde", per(A, "taken"), per(B, "taken"), (v) => fmt(v, 0)],
    ["Schüsse / Runde", per(A, "shots"), per(B, "shots"), (v) => fmt(v, 1)], ["Wandtreffer / Runde", per(A, "wallHits"), per(B, "wallHits"), (v) => fmt(v, 1)],
    ["Gadgets / Runde", per(A, "gadgets"), per(B, "gadgets"), (v) => fmt(v, 2)], ["Drohnen / Runde", per(A, "drones"), per(B, "drones"), (v) => fmt(v, 2)],
    ["Weg / Runde mit Pfad", A.tracked ? A.distance / A.tracked : null, B.tracked ? B.distance / B.tracked : null, (v) => (v === null ? "–" : `~${fmt(v, 0)} m`)],
    ["Runden mit Pfad", A.tracked, B.tracked, (v) => fmt(v)],
  ] : [];
  const opts = (players.data ? players.data.items : []).map((p) => ({ value: p.username, label: `${p.username} (${p.rounds} R.)` }));
  return html`<${Card}>
    <div class="row" style="margin-bottom:12px">
      <${Select} value=${a} placeholder="Spieler A" options=${opts} onChange=${setA} />
      <span class="faint">vs</span>
      <${Select} value=${b} placeholder="Spieler B" options=${opts} onChange=${setB} />
    </div>
    ${da.error || db.error ? html`<${ErrorBox} error=${da.error || db.error} />` : (a && da.loading) || (b && db.loading) ? html`<${Loading} />` : rows.length ? html`<table class="tbl"><thead><tr><th>Kennzahl</th><th class="num">${a}</th><th class="num">${b}</th></tr></thead><tbody>
      ${rows.map(([label, va, vb, f]) => html`<tr key=${label}><td>${label}</td><td class=${"num" + (va !== null && vb !== null && va > vb ? " sorted" : "")}>${f(va)}</td><td class=${"num" + (va !== null && vb !== null && vb > va ? " sorted" : "")}>${f(vb)}</td></tr>`)}
    </tbody></table><div class="faint small" style="margin-top:6px">Hellere Zahl = höherer Wert (nicht immer „besser“, z. B. erlittener Schaden). Zahlen je Runde beziehen sich auf alle importierten Runden des Spielers.</div>` : html`<${Empty} title="Zwei Spieler wählen" text="Der Vergleich stellt die Kennzahlen beider Spieler nebeneinander." />`}
  </${Card}>`;
}

function RoundPick({ label, matches, value, onChange, dataVersion }) {
  const match = useAsync(() => (value.match ? api.match(value.match) : Promise.resolve(null)), [value.match, dataVersion]);
  const rounds = match.data ? match.data.round_list : [];
  return html`<div class="row">
    <span class="lbl" style="margin:0">${label}</span>
    <${Select} value=${value.match} placeholder="Match …" options=${matches.map((m) => ({ value: String(m.id), label: matchLabel(m) }))} onChange=${(v) => onChange({ match: v, round: "0" })} />
    ${value.match ? html`<${Select} value=${value.round} options=${rounds.map((r) => ({ value: String(r.round_number), label: `R${r.round_number + 1} · ${r.site || "?"} · ${r.winner_side === "Attack" ? "Angriff" : r.winner_side === "Defense" ? "Verteidigung" : "?"}` }))} onChange=${(v) => onChange({ ...value, round: v })} />` : null}
  </div>`;
}

const POINT_TYPES = new Set(["kill", "death", "plant_complete", "disable_complete"]);

function RoundsCompare({ dataVersion }) {
  const matches = useAsync(() => api.matches(), [dataVersion]);
  const [a, setA] = usePersisted("compare.roundA", { match: "", round: "0" });
  const [b, setB] = usePersisted("compare.roundB", { match: "", round: "0" });
  const [t, setT] = useState(-45);
  const ra = useAsync(() => (a.match ? api.round(a.match, a.round) : Promise.resolve(null)), [a.match, a.round, dataVersion]);
  const rb = useAsync(() => (b.match ? api.round(b.match, b.round) : Promise.resolve(null)), [b.match, b.round, dataVersion]);
  const ma = useMemo(() => (ra.data ? roundModel(ra.data) : null), [ra.data]);
  const mb = useMemo(() => (rb.data ? roundModel(rb.data) : null), [rb.data]);
  const tMax = Math.max(ma ? Math.ceil(ma.tMax) : 1, mb ? Math.ceil(mb.tMax) : 1, 1);
  const markers = [...(ma ? ma.markers : []), ...(mb ? mb.markers : [])];
  const items = matches.data ? matches.data.items : [];
  const panel = (m, res, sel) => {
    if (!sel.match) return html`<${Empty} title="Runde wählen" text="Match und Runde oben auswählen." />`;
    if (res.error) return html`<${ErrorBox} error=${res.error} />`;
    if (!m) return html`<${Loading} />`;
    const alive = (side) => m.players.filter((p) => p.side === side && !(m.deathT[p.username] !== null && m.deathT[p.username] !== undefined && t >= m.deathT[p.username])).length;
    const kills = m.events.filter((e) => e.type === "kill" && e.t !== null && e.t <= t).length;
    return html`<div>
      <div class="row small" style="margin-bottom:6px">
        <${Badge}>${m.meta.map_name || "?"} · R${+sel.round + 1} · ${m.meta.site || "?"}</${Badge}>
        ${m.winner ? html`<${Badge} kind=${m.winner.role === "Attack" ? "attack" : "defense"}>${m.winner.role === "Attack" ? "Angriff" : "Verteidigung"} gewinnt</${Badge}>` : null}
        <${Badge} kind="attack">${alive("Attack")} Angreifer</${Badge}><${Badge} kind="defense">${alive("Defense")} Verteidiger</${Badge}><${Badge}>${kills} Kills bis jetzt</${Badge}>
      </div>
      <${MapCanvas} tracks=${m.tracks} points=${eventPoints(m, POINT_TYPES, new Set())} time=${t} trail="until" height=${420} fitKey=${`${sel.match}/${sel.round}`} showNames=${true} />
    </div>`;
  };
  return html`<div class="stack">
    <${Card}><div class="stack"><${RoundPick} label="A" matches=${items} value=${a} onChange=${setA} dataVersion=${dataVersion} /><${RoundPick} label="B" matches=${items} value=${b} onChange=${setB} dataVersion=${dataVersion} /></div></${Card}>
    <div class="grid cols-2">${panel(ma, ra, a)}${panel(mb, rb, b)}</div>
    ${ma || mb ? html`<${Timeline} t=${t} min=${-45} max=${tMax} onChange=${setT} markers=${markers} estimated=${true} />` : null}
    <div class="note-box">Beide Runden laufen auf derselben (geschätzten) Zeitachse: Vorbereitung −0:45 bis 0:00, dann Aktion. Sites verschiedener Runden liegen an verschiedenen Koordinaten; beide Karten passen sich getrennt ein.</div>
  </div>`;
}

function MatchesCompare({ dataVersion }) {
  const matches = useAsync(() => api.matches(), [dataVersion]);
  const [a, setA] = usePersisted("compare.matchA", "");
  const [b, setB] = usePersisted("compare.matchB", "");
  const da = useAsync(() => (a ? api.match(a) : Promise.resolve(null)), [a, dataVersion]);
  const db = useAsync(() => (b ? api.match(b) : Promise.resolve(null)), [b, dataVersion]);
  const stats = (m) => {
    const r = m.round_list || [];
    const kills = r.reduce((x, y) => x + (y.kills || 0), 0);
    const dur = r.filter((x) => x.duration_seconds).map((x) => x.duration_seconds);
    return {
      map: m.map_name, rounds: r.length, score: m.final_scores ? m.final_scores.join(" : ") : "–", teams: (m.team_names || []).join(" vs "), kills, kpr: r.length ? kills / r.length : 0,
      attackWins: r.filter((x) => x.winner_side === "Attack").length, defenseWins: r.filter((x) => x.winner_side === "Defense").length, plants: r.filter((x) => x.planted).length,
      duration: dur.length ? dur.reduce((x, y) => x + y, 0) / dur.length : null, players: (m.players || []).length, quality: r.filter((x) => x.quality && x.quality.length).length, tracked: r.reduce((x, y) => x + (y.tracked_players || 0), 0), total: r.reduce((x, y) => x + (y.player_count || 0), 0),
    };
  };
  const A = da.data ? stats(da.data) : null, B = db.data ? stats(db.data) : null;
  const rows = A && B ? [
    ["Karte", A.map, B.map], ["Teams", A.teams, B.teams], ["Runden", A.rounds, B.rounds], ["Endstand", A.score, B.score],
    ["Kills gesamt", A.kills, B.kills], ["Kills / Runde", fmt(A.kpr, 2), fmt(B.kpr, 2)],
    ["Angriffssiege", `${A.attackWins} / ${A.rounds}`, `${B.attackWins} / ${B.rounds}`], ["Verteidigungssiege", `${A.defenseWins} / ${A.rounds}`, `${B.defenseWins} / ${B.rounds}`],
    ["Plants", A.plants, B.plants], ["Ø Rundenlänge", A.duration === null ? "–" : `${fmt(A.duration, 0)} s`, B.duration === null ? "–" : `${fmt(B.duration, 0)} s`],
    ["Spieler", A.players, B.players], ["Spieler-Runden mit Pfad", `${A.tracked} / ${A.total}`, `${B.tracked} / ${B.total}`], ["Runden mit Decoder-Hinweisen", A.quality, B.quality],
  ] : [];
  const items = matches.data ? matches.data.items : [];
  return html`<${Card}>
    <div class="row" style="margin-bottom:12px">
      <${Select} value=${a} placeholder="Match A" options=${items.map((m) => ({ value: String(m.id), label: matchLabel(m) }))} onChange=${setA} />
      <span class="faint">vs</span>
      <${Select} value=${b} placeholder="Match B" options=${items.map((m) => ({ value: String(m.id), label: matchLabel(m) }))} onChange=${setB} />
    </div>
    ${(a && da.loading) || (b && db.loading) ? html`<${Loading} />` : rows.length ? html`<table class="tbl"><thead><tr><th>Kennzahl</th><th>A</th><th>B</th></tr></thead><tbody>${rows.map(([l, x, y]) => html`<tr key=${l}><td>${l}</td><td>${x}</td><td>${y}</td></tr>`)}</tbody></table>` : html`<${Empty} title="Zwei Matches wählen" text="Der Vergleich stellt Verlauf und Abdeckung beider Matches nebeneinander." />`}
  </${Card}>`;
}

function SidesCompare({ dataVersion }) {
  const [map, setMap] = usePersisted("compare.sideMap", "");
  const rounds = useAsync(async () => {
    const list = map ? [map] : (await api.maps()).items.map((m) => m.map_name);
    const all = await Promise.all(list.map((name) => api.rounds(name)));
    return all.flatMap((r, i) => r.items.map((x) => ({ ...x, map_name: list[i] })));
  }, [map, dataVersion]);
  const data = rounds.data || [];
  const known = data.filter((r) => r.winner_side);
  const att = known.filter((r) => r.winner_side === "Attack").length;
  const groups = new Map();
  for (const r of known) { const k = `${r.map_name} · ${r.site || "?"}`; if (!groups.has(k)) groups.set(k, { key: k, map: r.map_name, site: r.site || "?", rounds: 0, attack: 0, defense: 0, plants: 0 }); const g = groups.get(k); g.rounds++; if (r.winner_side === "Attack") g.attack++; else g.defense++; }
  const rows = [...groups.values()].sort((a, b) => b.rounds - a.rounds);
  return html`<div class="stack">
    <${Card}>
      <div class="row" style="margin-bottom:10px"><${MapPicker} value=${map} onChange=${setMap} dataVersion=${dataVersion} allowAll=${true} /><span class="faint small">Runden mit bekanntem Ausgang: ${known.length} von ${data.length}</span></div>
      ${rounds.error ? html`<${ErrorBox} error=${rounds.error} retry=${rounds.reload} />` : rounds.loading ? html`<${Loading} />` : !known.length ? html`<${Empty} title="Keine Runden" text="Keine Runden mit Ausgang in der Auswahl." /> ` : html`
        <div class="grid cols-3" style="margin-bottom:12px">
          <div class="stat"><div class="label">Angriff gewinnt</div><div class="value" style="color:var(--attack)">${pct(att, known.length, 0)}</div><div class="sub">${att} von ${known.length} Runden</div></div>
          <div class="stat"><div class="label">Verteidigung gewinnt</div><div class="value" style="color:var(--defense)">${pct(known.length - att, known.length, 0)}</div><div class="sub">${known.length - att} von ${known.length} Runden</div></div>
          <div class="stat"><div class="label">Sites</div><div class="value">${rows.length}</div><div class="sub">${map || "alle Karten"}</div></div>
        </div>
        <${Table} dense rows=${rows} rowKey=${(r) => r.key} pageSize=${30} initialSort=${{ key: "rounds", dir: "desc" }} columns=${[
          { key: "map", label: "Karte" }, { key: "site", label: "Site" }, { key: "rounds", label: "Runden", num: true },
          { key: "attack", label: "Angriffssiege", num: true }, { key: "defense", label: "Verteidigungssiege", num: true },
          { key: "rate", label: "Angriff-Quote", num: true, sortValue: (r) => r.attack / r.rounds, format: (v, r) => pct(r.attack, r.rounds, 0) },
        ]} />`}
    </${Card}>
    <div class="note-box">Zählt jede importierte Runde einmal; Gewinner laut Rundenende der Replay-Datei. Für belastbare Site-Aussagen braucht es viele Runden pro Site.</div>
  </div>`;
}
