// Round payload -> view model shared by viewer, review, positions, compare, teams.
import { ACTION_CLOCK, PREP_CLOCK, SIDE_COLOR, clockLabel, floorBand, zoneLabel } from "./util.js";
import { distance, positionAt } from "./geometry.js";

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

export function roundModel({ meta, payload, notes = [] }) {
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
      push(t, "kill", e.username, e.target, `${e.username} tötet ${e.target}${e.headshot ? " (Kopfschuss)" : ""}${dist !== null ? ` · Abstand ~${dist.toFixed(0)} m` : ""}`, { pos: a, distance: dist, headshot: !!e.headshot });
      push(t, "death", e.target, e.username, `${e.target} stirbt durch ${e.username}`, { pos: v });
    } else if (kind === "Death") push(t, "death", e.username, null, `${e.username} stirbt ohne Gegner (Sturz/eigenes Gadget)`, { pos: posOf(e.username, t) });
    else if (kind === "Downed") push(t, "downed", e.username, null, `${e.username} wird DBNO`, { pos: posOf(e.username, t) });
    else if (kind === "Revived") push(t, "revived", e.username, null, `${e.username} wird wiederbelebt`, { pos: posOf(e.username, t) });
    else if (kind === "OperatorSwap") push(t, "operator_swap", e.username, null, `${e.username} wechselt auf ${(e.operator || {}).name}`);
    else if (kind === "DefuserPlantStart") push(t, "plant_start", e.username, null, `${e.username} beginnt zu planten`, { pos: posOf(e.username, t) });
    else if (kind === "DefuserPlantComplete") push(t, "plant_complete", e.username, null, `${e.username} plantet den Defuser`, { pos: posOf(e.username, t) });
    else if (kind === "DefuserDisableStart") push(t, "disable_start", e.username, null, `${e.username} beginnt zu entschärfen`, { pos: posOf(e.username, t) });
    else if (kind === "DefuserDisableComplete") push(t, "disable_complete", e.username, null, `${e.username} entschärft den Defuser`, { pos: posOf(e.username, t) });
  }
  for (const h of health) {
    const t = elapsedOf(h);
    if (h.kind === "damage") {
      const conf = h.attribution === "probable" ? "wahrscheinlich" : h.attribution === "ambiguous" ? "unklar" : null;
      const src = h.attacker ? ` von ${h.attacker} (${conf})` : " (Quelle unbekannt)";
      push(t, "damage", h.attacker, h.username, `${h.username} nimmt ${h.amount} Schaden${src}, ${h.hpAfter} HP`, { pos: posOf(h.username, t), amount: h.amount, attribution: h.attribution });
    } else if (h.kind === "heal" && (t === null || t >= 0)) push(t, "heal", h.username, null, `${h.username} heilt ${h.amount} auf ${h.hpAfter} HP`);
  }
  const swapTimes = {};
  for (const e of feedback) if (e.type && e.type.name === "OperatorSwap") { const t = elapsedOf(e); if (t !== null) (swapTimes[e.username] ||= []).push(t); }
  for (const d of payload.deployableEvents || []) {
    const t = elapsedOf(d);
    const slot = d.slot || d.kind;
    if (slot === "drone" && t !== null && t < 0 && (t > -2 || (swapTimes[d.username] || []).some((ts) => Math.abs(t - ts) <= 1.5))) continue;
    const item = (slot === "secondary_gadget" || slot === "operator_gadget") && byName[d.username] ? byName[d.username].loadout[slot] : null;
    const what = item || { drone: "Drohne", secondary_gadget: "Sekundär-Gadget", operator_gadget: "Operator-Gadget" }[slot] || slot;
    const deployed = d.event === "deployed";
    push(t, d.kind === "drone" ? (deployed ? "drone_deployed" : "drone_removed") : (deployed ? "gadget_deployed" : "gadget_removed"), d.username, null, `${d.username} ${deployed ? "setzt" : "verliert"} ${what}`, { pos: posOf(d.username, t) });
  }
  // shots: bursts within 2 s
  const shotsBy = {};
  for (const s of payload.shotEvents || []) { const t = elapsedOf(s); if (t !== null) (shotsBy[s.username] ||= []).push([t, s.rounds || 1]); }
  for (const [name, list] of Object.entries(shotsBy)) {
    list.sort((a, b) => a[0] - b[0]);
    let start = null, n = 0, last = null;
    for (const [t, rounds] of [...list, [Infinity, 0]]) {
      if (start !== null && t - last > 2) { push(start, "shot", name, null, `${name} schießt (${n} Schuss)`, { rounds: n, pos: posOf(name, start) }); start = null; n = 0; }
      if (t === Infinity) break;
      if (start === null) start = t;
      n += rounds; last = t;
    }
  }
  const hitsBy = {};
  for (const d of payload.destructionEvents || []) if (d.username && d.t !== null && d.t !== undefined) (hitsBy[d.username] ||= []).push([d.t, !!d.large, d.panel]);
  for (const [name, list] of Object.entries(hitsBy)) {
    list.sort((a, b) => a[0] - b[0]);
    let start = null, n = 0, large = 0, last = null, panel = null;
    for (const [t, big, pnl] of [...list, [Infinity, false, null]]) {
      if (start !== null && t - last > 5) { push(start, "wall_hit", name, null, `${name} macht ${n} Wandtreffer${large ? " (Breach/Shotgun)" : ""}`, { estimated: true, count: n, large, pos: panel }); start = null; n = 0; large = 0; }
      if (t === Infinity) break;
      if (start === null) { start = t; panel = pnl; }
      n += 1; large += big ? 1 : 0; last = t;
    }
  }
  const pool = payload.reinforcements || {};
  for (const c of pool.changes || []) push(elapsedOf(c), "reinforcement", null, null, `Verstärkung gesetzt (Team, ${c.remaining} übrig)`, { remaining: c.remaining });
  events.sort((a, b) => (a.t ?? Infinity) - (b.t ?? Infinity));
  const end = payload.roundEnd ? elapsedOf(payload.roundEnd) : null;
  const maxSample = Math.max(0, ...tracks.flatMap((tr) => tr.samples.map((s) => s.t ?? 0)));
  const tMax = Math.max(end ?? 0, maxSample, 1);
  const site = meta && meta.site_x !== null && meta.site_x !== undefined ? { x: meta.site_x, y: meta.site_y, z: meta.site_z } : null;
  const floors = [...new Set(tracks.flatMap((tr) => tr.samples.map((s) => floorBand(s.z, site ? site.z : null))))].sort((a, b) => a - b);
  const teams = (payload.teams || []).map((t, i) => ({ ...t, index: i }));
  const winner = teams.find((t) => t.won) || null;
  return {
    meta, payload, notes, players, byName, tracks, trackOf, events, deathT, tMax, end, site, floors, teams, winner,
    markers: events.filter((e) => ["kill", "death", "downed", "revived", "plant_complete", "disable_complete", "plant_start", "disable_start"].includes(e.type) && e.t !== null).map((e) => ({ t: e.t, type: e.type, label: e.text })),
    movementClock: payload.movementClock || {},
    zoneOf(sample) { return site ? zoneLabel(distance(sample, site)) : "?"; },
    distToSite(sample) { return site ? distance(sample, site) : null; },
  };
}

export function sideColor(side) { return SIDE_COLOR[side] || "#9aa3b2"; }
export { clockLabel };
