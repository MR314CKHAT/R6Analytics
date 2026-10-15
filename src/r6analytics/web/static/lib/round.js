// Round payload -> view model shared by viewer, review, positions, compare, teams.
import { ACTION_CLOCK, PREP_CLOCK, SIDE_COLOR, clockLabel, floorBand, zoneLabel } from "./util.js";
import { distance, positionAt } from "./geometry.js";
import { holeKind, holeWhere, roomAt } from "./rooms.js";

const ATTACK = ["#ff9d57", "#ffbe8a", "#ff7a45", "#f6c97f", "#ff8e75"];
const DEFENSE = ["#4fa8ff", "#8ccbff", "#52b8ff", "#6f8fff", "#9fdcff"];

export function elapsedOf(e) {
  const s = e.timeInSeconds, phase = e.phase;
  if (s === null || s === undefined) return null;
  if (phase === "preparation") return -s;
  if (phase === "action") return ACTION_CLOCK - s;
  if (phase === "post_plant") return ACTION_CLOCK + PREP_CLOCK - s;
  return null;
}

export function roundModel({ meta, payload, notes = [] }, rooms = []) {
  const roles = Object.fromEntries((payload.teams || []).map((t, i) => [i, t.role]));
  const counters = { Attack: 0, Defense: 0 };
  const players = (payload.players || []).map((p) => {
    const side = roles[p.teamIndex] || null;
    const palette = side === "Attack" ? ATTACK : DEFENSE;
    const color = side ? palette[counters[side]++ % palette.length] : "#9aa3b2";
    return {
      username: p.username, side, teamIndex: p.teamIndex, operator: (p.operator || {}).name || null,
      loadout: Object.fromEntries(Object.entries(p.loadout || {}).map(([k, v]) => [k, v && v.name])),
      spawn: p.spawn, spawnPosition: p.spawnPosition || null, color,
    };
  });
  const byName = Object.fromEntries(players.map((p) => [p.username, p]));
  const feedback = payload.matchFeedback || [];
  const health = payload.healthEvents || [];
  const deathT = {};
  for (const h of health) if (h.kind === "dead" && deathT[h.username] === undefined) deathT[h.username] = elapsedOf(h);
  for (const e of feedback) if (e.type && e.type.name === "Kill" && deathT[e.target] === undefined) deathT[e.target] = elapsedOf(e);
  const tracks = (payload.playerPositions || []).map((tr) => {
    const p = byName[tr.username] || {};
    return { key: tr.username, label: tr.username, sublabel: p.operator || "", color: p.color || "#aab", samples: tr.samples || [], sampleCount: tr.sampleCount, deathT: deathT[tr.username] ?? null, side: p.side };
  });
  const trackOf = Object.fromEntries(tracks.map((t) => [t.key, t]));
  const posOf = (name, t) => (trackOf[name] ? positionAt(trackOf[name].samples, t) : null);
  // unified events
  const events = [];
  const push = (t, type, actor, target, text, extra = {}) => events.push({ t, type, actor, target, text, estimated: false, ...extra });
  for (const e of feedback) {
    const t = elapsedOf(e);
    const kind = e.type && e.type.name;
    if (kind === "Kill") {
      const a = posOf(e.username, t), v = posOf(e.target, t);
      const dist = a && v ? distance(a, v) : null;
      push(t, "kill", e.username, e.target, `${e.username} kills ${e.target}${e.headshot ? " (headshot)" : ""}${dist !== null ? ` · distance ~${dist.toFixed(0)} m` : ""}`, { pos: a, distance: dist, headshot: !!e.headshot });
      push(t, "death", e.target, e.username, `${e.target} dies to ${e.username}`, { pos: v });
    } else if (kind === "Death") push(t, "death", e.username, null, `${e.username} dies without a killer (fall / own gadget)`, { pos: posOf(e.username, t) });
    else if (kind === "Downed") push(t, "downed", e.username, null, `${e.username} is downed (DBNO)`, { pos: posOf(e.username, t) });
    else if (kind === "Revived") push(t, "revived", e.username, null, `${e.username} is revived`, { pos: posOf(e.username, t) });
    else if (kind === "OperatorSwap") push(t, "operator_swap", e.username, null, `${e.username} swaps to ${(e.operator || {}).name}`);
    else if (kind === "DefuserPlantStart") push(t, "plant_start", e.username, null, `${e.username} starts planting`, { pos: posOf(e.username, t) });
    else if (kind === "DefuserPlantComplete") push(t, "plant_complete", e.username, null, `${e.username} plants the defuser`, { pos: posOf(e.username, t) });
    else if (kind === "DefuserDisableStart") push(t, "disable_start", e.username, null, `${e.username} starts defusing`, { pos: posOf(e.username, t) });
    else if (kind === "DefuserDisableComplete") push(t, "disable_complete", e.username, null, `${e.username} defuses`, { pos: posOf(e.username, t) });
  }
  for (const h of health) {
    const t = elapsedOf(h);
    if (h.kind === "damage") {
      const conf = h.attribution === "probable" ? "probable" : h.attribution === "ambiguous" ? "ambiguous" : null;
      const cands = h.attackerCandidates && h.attackerCandidates.length > 1 ? h.attackerCandidates.join(" or ") : h.attacker;
      const src = h.attacker ? ` from ${conf === "ambiguous" && cands ? cands : h.attacker} (${conf})` : " (source unknown)";
      push(t, "damage", h.attacker, h.username, `${h.username} takes ${h.amount} damage${src}, ${h.hpAfter} HP left`, { pos: posOf(h.username, t), amount: h.amount, attribution: h.attribution });
    } else if (h.kind === "heal" && (t === null || t >= 0)) push(t, "heal", h.username, null, `${h.username} heals ${h.amount} to ${h.hpAfter} HP`);
  }
  const swapTimes = {};
  for (const e of feedback) if (e.type && e.type.name === "OperatorSwap") { const t = elapsedOf(e); if (t !== null) (swapTimes[e.username] ||= []).push(t); }
  for (const d of payload.deployableEvents || []) {
    const t = elapsedOf(d);
    const slot = d.slot || d.kind;
    if (slot === "drone" && t !== null && t < 0 && (t > -2 || (swapTimes[d.username] || []).some((ts) => Math.abs(t - ts) <= 1.5))) continue;
    const item = (slot === "secondary_gadget" || slot === "operator_gadget") && byName[d.username] ? byName[d.username].loadout[slot] : null;
    const what = item || { drone: "drone", secondary_gadget: "secondary gadget", operator_gadget: "operator gadget" }[slot] || slot;
    const deployed = d.event === "deployed";
    push(t, d.kind === "drone" ? (deployed ? "drone_deployed" : "drone_removed") : (deployed ? "gadget_deployed" : "gadget_removed"), d.username, null, `${d.username} ${deployed ? "places" : "loses"} ${what}`, { pos: posOf(d.username, t) });
  }
  // shots: bursts within 2 s
  const shotsBy = {};
  for (const s of payload.shotEvents || []) { const t = elapsedOf(s); if (t !== null) (shotsBy[s.username] ||= []).push([t, s.rounds || 1]); }
  for (const [name, list] of Object.entries(shotsBy)) {
    list.sort((a, b) => a[0] - b[0]);
    let start = null, n = 0, last = null;
    for (const [t, rounds] of [...list, [Infinity, 0]]) {
      if (start !== null && t - last > 2) { push(start, "shot", name, null, `${name} fires (${n} rounds)`, { rounds: n, pos: posOf(name, start) }); start = null; n = 0; }
      if (t === Infinity) break;
      if (start === null) start = t;
      n += rounds; last = t;
    }
  }
  // wall hits -> hole events: same clustering as derive/holes.py (2 m, 5 s), kind ESTIMATED from the hit count
  const hitsBy = {};
  for (const d of payload.destructionEvents || []) if (d.username && d.t !== null && d.t !== undefined && d.panel) (hitsBy[d.username] ||= []).push(d);
  const holes = [];
  for (const [name, list] of Object.entries(hitsBy)) {
    list.sort((a, b) => a.t - b.t);
    const clusters = [];
    for (const d of list) {
      const c = clusters.find((k) => d.t - k.tLast <= 5 && Math.hypot(d.panel.x - k.x, d.panel.y - k.y) <= 2 && Math.abs(d.panel.z - k.z) <= 2.5);
      if (c) { const n = c.hits; c.x = (c.x * n + d.panel.x) / (n + 1); c.y = (c.y * n + d.panel.y) / (n + 1); c.z = (c.z * n + d.panel.z) / (n + 1); c.hits = n + 1; c.large += d.large ? 1 : 0; c.tLast = d.t; }
      else clusters.push({ username: name, t: d.t, tLast: d.t, x: d.panel.x, y: d.panel.y, z: d.panel.z, hits: 1, large: d.large ? 1 : 0 });
    }
    for (const c of clusters) {
      c.kind = holeKind(c.hits);
      const tool = c.large ? ", breach / shotgun" : "";
      holes.push(c);
      push(c.t, "wall_hit", name, null, `${name} makes ${c.kind}${holeWhere(rooms, c)}, ${c.hits} ${c.hits === 1 ? "hit" : "hits"}${tool}`, { estimated: true, count: c.hits, large: c.large, pos: { x: c.x, y: c.y, z: c.z }, hole: c });
    }
  }
  const magazines = {};
  const openReloads = {};
  for (const m of payload.magazineEvents || []) {
    const t = elapsedOf(m);
    if (t === null) continue;
    (magazines[m.username] ||= []).push({ t, weapon: m.weapon, rounds: m.rounds, reload: !!m.reload });
    if (m.reload) {
      const key = `${m.username}|${m.weapon}`;
      const cur = openReloads[key];
      if (cur && t - cur.last <= 3) { cur.last = t; cur.ev.rounds = m.rounds; cur.ev.text = `${m.username} reloads weapon ${m.weapon} to ${m.rounds} rounds`; }
      else { const ev = { t, type: "reload", actor: m.username, target: null, text: `${m.username} reloads weapon ${m.weapon} to ${m.rounds} rounds`, estimated: false, rounds: m.rounds }; events.push(ev); openReloads[key] = { last: t, ev }; }
    }
  }
  const reinforcementEvents = payload.reinforcementEvents || null;
  if (reinforcementEvents) {
    for (const r of reinforcementEvents) {
      const t = elapsedOf(r);
      const room = r.position && rooms.length ? roomAt(rooms, r.position.x, r.position.y, r.position.z) : null;
      if (r.username) {
        const others = (r.candidates || []).filter((c) => c !== r.username);
        const how = `${r.confidence || "probable"}: interaction ended at the pool drop, ${r.remaining} left${others.length ? "; also possible: " + others.join(", ") : ""}`;
        push(t, "reinforcement", r.username, null, `${r.username} reinforces a wall${room ? " in " + room : ""} (${how})`, { estimated: r.confidence === "ambiguous", remaining: r.remaining, pos: r.position, confidence: r.confidence });
      } else push(t, "reinforcement", null, null, `reinforcement placed (team, ${r.remaining} left; nobody attributable)`, { remaining: r.remaining });
    }
  } else {
    const pool = payload.reinforcements || {};
    for (const c of pool.changes || []) push(elapsedOf(c), "reinforcement", null, null, `reinforcement placed (team, ${c.remaining} left)`, { remaining: c.remaining });
  }
  events.sort((a, b) => (a.t ?? Infinity) - (b.t ?? Infinity));
  const end = payload.roundEnd ? elapsedOf(payload.roundEnd) : null;
  const maxSample = Math.max(0, ...tracks.flatMap((tr) => tr.samples.map((s) => s.t ?? 0)));
  const tMax = Math.max(end ?? 0, maxSample, 1);
  const site = meta && meta.site_x !== null && meta.site_x !== undefined ? { x: meta.site_x, y: meta.site_y, z: meta.site_z } : null;
  const floors = [...new Set(tracks.flatMap((tr) => tr.samples.map((s) => floorBand(s.z, site ? site.z : null))))].sort((a, b) => a - b);
  const teams = (payload.teams || []).map((t, i) => ({ ...t, index: i }));
  const winner = teams.find((t) => t.won) || null;
  return {
    meta, payload, notes, players, byName, tracks, trackOf, events, deathT, tMax, end, site, floors, teams, winner, holes, rooms, magazines,
    magazineAt(name, t) { const list = magazines[name]; if (!list) return null; let best = null; for (const m of list) { if (m.t <= t) best = m; else break; } return best; },
    markers: events.filter((e) => ["kill", "death", "downed", "revived", "plant_complete", "disable_complete", "plant_start", "disable_start"].includes(e.type) && e.t !== null).map((e) => ({ t: e.t, type: e.type, label: e.text })),
    movementClock: payload.movementClock || {},
    zoneOf(sample) { return site ? zoneLabel(distance(sample, site)) : "?"; },
    distToSite(sample) { return site ? distance(sample, site) : null; },
  };
}

export function sideColor(side) { return SIDE_COLOR[side] || "#9aa3b2"; }
export { clockLabel };
