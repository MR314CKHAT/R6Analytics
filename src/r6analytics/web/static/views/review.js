import { html, useEffect, useMemo, useState } from "../vendor/preact-htm-standalone.module.js";
import { api } from "../lib/api.js";
import { ACTION_CLOCK, EVENT_COLOR, PREP_CLOCK, clockLabel, fmt, href, useAsync } from "../lib/util.js";
import { Badge, Card, Empty, ErrorBox, Loading, Select, SideBadge, Table, confirmDialog, toast } from "../components/ui.js";
import { MatchRoundPicker } from "../components/pickers.js";

export const CATEGORIES = [
  { id: "note", label: "Note" },
  { id: "mistake", label: "Mistake" },
  { id: "good", label: "Well played" },
  { id: "key", label: "Key moment" },
  { id: "clip", label: "Clip / segment" },
];

export function lineClass(line) {
  if (line.startsWith("=== ")) return "h1";
  if (/^ {4}(Times|Locations|Wall hits)/.test(line)) return "est";
  if (/^ {2}[A-Z]/.test(line)) return "h2";
  if (/^ {4}\S.* - spawn /.test(line)) return "p";
  if (/^ {6}(Preparation|Action):/.test(line)) return "phase";
  if (/^ {6}Total:/.test(line)) return "sum";
  if (/^ {8}~/.test(line)) return "est";
  return "";
}

// Group protocol lines into blocks so the player filter can hide whole player sections.
export function protocolBlocks(lines) {
  const blocks = [];
  let current = { type: "head", lines: [] };
  for (const line of lines) {
    const cls = lineClass(line);
    if (cls === "h2") { blocks.push(current); current = { type: "team", lines: [line] }; }
    else if (cls === "p") { blocks.push(current); current = { type: "player", name: line.trim().split(" (")[0], lines: [line] }; }
    else current.lines.push(line);
  }
  blocks.push(current);
  return blocks.filter((b) => b.lines.length);
}

// "2:14" in a phase -> elapsed seconds on the protocol axis
export function toElapsed(phase, clock) {
  const m = /^(\d+):(\d{1,2})$/.exec((clock || "").trim());
  if (!m) return null;
  const secs = +m[1] * 60 + +m[2];
  if (phase === "preparation") return -secs;
  if (phase === "post_plant") return ACTION_CLOCK + PREP_CLOCK - secs;
  return ACTION_CLOCK - secs;
}

export function fromElapsed(t) {
  if (t === null || t === undefined) return { phase: "action", clock: "" };
  const phase = t < 0 ? "preparation" : t > ACTION_CLOCK ? "post_plant" : "action";
  const secs = Math.max(0, Math.round(t < 0 ? -t : t > ACTION_CLOCK ? ACTION_CLOCK + PREP_CLOCK - t : ACTION_CLOCK - t));
  return { phase, clock: `${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, "0")}` };
}

export function Review({ matchId, round, dataVersion }) {
  return html`
    <div class="page-head"><div><div class="crumbs">Replay</div><h1>Round Review</h1></div>
      <div class="actions">${matchId && round !== undefined ? html`<a class="btn" href=${href(`/viewer/${matchId}/${round}`)}>▶ Replay Viewer</a><a class="btn" href=${href(`/matches/${matchId}`)}>Match</a>` : null}</div></div>
    <${MatchRoundPicker} base="/review" matchId=${matchId} round=${round} dataVersion=${dataVersion} />
    ${matchId && round !== undefined
      ? html`<${RoundReview} key=${`${matchId}/${round}`} matchId=${matchId} round=${round} dataVersion=${dataVersion} />`
      : html`<div style="margin-top:14px"><${Empty} title="Choose a round" text="The round review shows the scoreboard, the full text protocol (who did what, when) and takes notes, markers and segments for the round." /></div>`}`;
}

function NoteForm({ initial, players, onSave, onCancel }) {
  const start = fromElapsed(initial.t);
  const end = fromElapsed(initial.t_end);
  const [f, setF] = useState({ text: initial.text || "", category: initial.category || "note", username: initial.username || "", phase: start.phase, clock: start.clock, endClock: initial.t_end !== null && initial.t_end !== undefined ? end.clock : "" });
  useEffect(() => { const s = fromElapsed(initial.t); setF((x) => ({ ...x, phase: s.phase, clock: s.clock, username: initial.username || x.username })); }, [initial.t, initial.username]);
  const submit = () => {
    if (!f.text.trim()) { toast("Text missing", "error"); return; }
    const t = f.clock ? toElapsed(f.phase, f.clock) : null;
    if (f.clock && t === null) { toast("Enter the clock as m:ss", "error"); return; }
    const t_end = f.endClock ? toElapsed(f.phase, f.endClock) : null;
    if (f.endClock && t_end === null) { toast("Enter the end clock as m:ss", "error"); return; }
    onSave({ text: f.text.trim(), category: f.category, username: f.username || null, t, t_end });
  };
  return html`<div class="stack" style="border:1px solid var(--line-strong);border-radius:6px;padding:10px">
    <textarea class="input" placeholder="Observation, mistake, praise, clip idea …" value=${f.text} onInput=${(e) => setF({ ...f, text: e.target.value })}></textarea>
    <div class="row">
      <${Select} value=${f.category} options=${CATEGORIES.map((c) => ({ value: c.id, label: c.label }))} onChange=${(v) => setF({ ...f, category: v })} />
      <${Select} value=${f.username} placeholder="Player (optional)" options=${players.map((p) => ({ value: p, label: p }))} onChange=${(v) => setF({ ...f, username: v })} />
    </div>
    <div class="row">
      <${Select} value=${f.phase} options=${[{ value: "preparation", label: "Preparation" }, { value: "action", label: "Action" }, { value: "post_plant", label: "Post-plant" }]} onChange=${(v) => setF({ ...f, phase: v })} />
      <input class="input" style="width:90px" placeholder="clock m:ss" value=${f.clock} onInput=${(e) => setF({ ...f, clock: e.target.value })} title="Time left on the round clock, e.g. 2:14" />
      <span class="faint">to</span>
      <input class="input" style="width:90px" placeholder="end m:ss" value=${f.endClock} onInput=${(e) => setF({ ...f, endClock: e.target.value })} title="optional: end of the segment (same phase)" />
    </div>
    <div class="row"><button class="btn primary" onClick=${submit}>save</button>${onCancel ? html`<button class="btn" onClick=${onCancel}>cancel</button>` : null}</div>
  </div>`;
}

function RoundReview({ matchId, round, dataVersion }) {
  const data = useAsync(() => api.round(matchId, round, true), [matchId, round, dataVersion]);
  const match = useAsync(() => api.match(matchId), [matchId, dataVersion]);
  const proto = useAsync(() => api.roundProtocol(matchId, round), [matchId, round, dataVersion]);
  const keyEvents = useAsync(() => api.events({ match: matchId, round, types: "kill,death,downed,revived,plant_complete,disable_complete", limit: 500 }), [matchId, round, dataVersion]);
  const holes = useAsync(() => api.roundHoles(matchId, round), [matchId, round, dataVersion]);
  const [notes, setNotes] = useState([]);
  const [filter, setFilter] = useState("");
  const [player, setPlayer] = useState("");
  const [draft, setDraft] = useState({ t: null, t_end: null, text: "", category: "note", username: "" });
  const [editing, setEditing] = useState(null);
  useEffect(() => { if (data.data) setNotes(data.data.notes || []); }, [data.data]);
  const blocks = useMemo(() => (proto.data ? protocolBlocks(proto.data.lines) : []), [proto.data]);
  if (data.error) return html`<div style="margin-top:14px"><${ErrorBox} error=${data.error} retry=${data.reload} /></div>`;
  if (data.loading || !data.data) return html`<${Loading} text="loading round …" />`;
  const meta = data.data.meta;
  const payload = data.data.payload;
  const players = (payload.players || []).map((p) => p.username).filter(Boolean);
  const roundRow = match.data ? match.data.round_list.find((r) => r.round_number === +round) : null;
  const scoreboard = roundRow ? roundRow.players : [];
  const needle = filter.trim().toLowerCase();
  const visible = blocks.filter((b) => !player || b.type !== "player" || b.name === player).map((b) => ({
    ...b,
    lines: needle ? b.lines.filter((l, i) => i === 0 || l.toLowerCase().includes(needle)) : b.lines,
  })).filter((b) => !needle || b.lines.length > 1 || b.lines[0].toLowerCase().includes(needle));
  const save = async (fields) => {
    try {
      if (editing) { const n = await api.updateNote(editing.id, fields); setNotes(notes.map((x) => (x.id === n.id ? n : x))); setEditing(null); toast("Note updated", "ok"); }
      else { const n = await api.addNote({ match_pk: +matchId, round_pk: meta.id, ...fields }); setNotes([...notes, n]); setDraft({ t: null, t_end: null, text: "", category: "note", username: "" }); toast("Note saved", "ok"); }
    } catch (err) { toast(err.message, "error"); }
  };
  const remove = async (n) => {
    if (!confirmDialog("Delete this note?")) return;
    try { await api.deleteNote(n.id); setNotes(notes.filter((x) => x.id !== n.id)); } catch (err) { toast(err.message, "error"); }
  };
  const counts = CATEGORIES.map((c) => [c, notes.filter((n) => n.category === c.id).length]).filter(([, n]) => n);
  const exp = (kind) => `/api/export/matches/${matchId}/rounds/${round}/${kind}`;
  return html`<div class="viewer" style="margin-top:14px;grid-template-columns:minmax(0,1fr) 380px">
    <div>
      <div class="row" style="margin-bottom:8px">
        <${Badge}>Site: ${meta.site || "?"}</${Badge}>
        <${Badge} kind=${meta.winner_side === "Attack" ? "attack" : meta.winner_side === "Defense" ? "defense" : ""}>${meta.winner_side === "Attack" ? "Attack wins" : meta.winner_side === "Defense" ? "Defense wins" : "outcome unknown"}${meta.win_condition ? ` (${meta.win_condition})` : ""}</${Badge}>
        <${Badge}>End ${meta.end_elapsed !== null && meta.end_elapsed !== undefined ? clockLabel(meta.end_elapsed) : "?"}</${Badge}>
        ${meta.planted ? html`<${Badge} kind="warn">plant</${Badge}>` : null}
        ${(meta.quality || []).map((q, i) => html`<${Badge} key=${i} kind="warn" title=${q}>note: ${q.length > 70 ? q.slice(0, 70) + "…" : q}</${Badge}>`)}
      </div>
      <${Card} title="Scoreboard" hint="kills / deaths / assists from the replay; damage = probable attribution" style="margin-bottom:12px">
        ${match.loading ? html`<${Loading} />` : html`<${Table} dense rows=${scoreboard} rowKey=${(p) => p.username} initialSort=${{ key: "kills", dir: "desc" }} onRowClick=${(p) => setPlayer(player === p.username ? "" : p.username)} selectedKey=${player || undefined} columns=${[
          { key: "username", label: "Player" },
          { key: "side", label: "Side", format: (v) => html`<${SideBadge} side=${v} />` },
          { key: "operator", label: "Operator", format: (v) => v || "?" },
          { key: "kills", label: "K", num: true }, { key: "deaths", label: "D", num: true },
          { key: "assists", label: "A", num: true, format: (v) => (v === null || v === undefined ? "–" : v) },
          { key: "headshots", label: "HS", num: true },
          { key: "damage_dealt", label: "Dmg", num: true, format: (v, p) => html`${v}${p.damage_dealt_ambiguous ? html`<span class="faint"> +${p.damage_dealt_ambiguous}?</span>` : null}` },
          { key: "damage_taken", label: "Taken", num: true },
          { key: "score", label: "Score", num: true, format: (v) => (v === null || v === undefined ? "–" : v) },
          { key: "shots", label: "Shots", num: true }, { key: "wall_hits", label: "Walls", num: true },
          { key: "gadgets_placed", label: "Gadgets", num: true },
          { key: "survived", label: "Alive", format: (v, p) => (v ? html`<span style="color:var(--good)">yes</span>` : clockLabel(p.death_t)) },
        ]} />`}
      </${Card}>
      <div class="row" style="margin-bottom:8px">
        <input class="input" placeholder="Search the protocol (e.g. shot, plant, player name)" value=${filter} onInput=${(e) => setFilter(e.target.value)} style="min-width:300px" />
        <${Select} value=${player} placeholder="all players" options=${players.map((p) => ({ value: p, label: p }))} onChange=${setPlayer} />
        <span class="row" style="margin-left:auto">
          <a class="btn sm" href=${exp("protocol")}>Protocol .txt</a>
          <a class="btn sm" href=${exp("report")}>Report .txt</a>
          <a class="btn sm" href=${exp("csv")}>Events .csv</a>
          <a class="btn sm" href=${exp("json")}>Round .json</a>
        </span>
      </div>
      ${proto.error ? html`<${ErrorBox} error=${proto.error} retry=${proto.reload} />` : proto.loading ? html`<${Loading} text="building protocol …" />` : html`<div class="protocol" style="max-height:none">${visible.map((b, bi) => b.lines.map((l, i) => html`<div key=${`${bi}-${i}`} class=${lineClass(l)}>${l || " "}</div>`))}${!visible.length ? html`<div class="muted">no line matches the filter</div>` : null}</div>`}
    </div>
    <div class="side-panel">
      <${Card} title=${editing ? "Edit note" : "New note"} hint="stored in the local database">
        <${NoteForm} key=${editing ? "edit-" + editing.id : "new"} initial=${editing || draft} players=${players} onSave=${save} onCancel=${editing ? () => setEditing(null) : null} />
      </${Card}>
      <${Card} title="Notes" hint=${counts.map(([c, n]) => `${n} ${c.label}`).join(" · ") || "none"}>
        <div class="notes">
          ${notes.length ? notes.map((n) => html`<div key=${n.id} class="note">
            <div class="head">
              <span class=${"cat " + n.category}>${(CATEGORIES.find((c) => c.id === n.category) || {}).label || n.category}</span>
              ${n.t !== null && n.t !== undefined ? html`<a href=${href(`/viewer/${matchId}/${round}`, { t: n.t })} title="open in the viewer">${clockLabel(n.t)}${n.t_end !== null && n.t_end !== undefined ? ` – ${clockLabel(n.t_end)}` : ""}</a>` : html`<span class="faint">no time</span>`}
              ${n.username ? html`<span>${n.username}</span>` : null}
              <span style="margin-left:auto" class="row"><button class="btn sm" onClick=${() => setEditing(n)}>✎</button><button class="btn sm danger" onClick=${() => remove(n)}>✕</button></span>
            </div>
            <div>${n.text}</div>
          </div>`) : html`<div class="muted small">No notes for this round yet. Clicking an event below copies its time into the new note.</div>`}
        </div>
      </${Card}>
      <${Card} title="Holes and rotates" hint="estimated from wall hits (2 m / 5 s clusters)">
        <div class="event-list" style="max-height:220px">
          ${holes.data ? (holes.data.items.length ? holes.data.items.map((h, i) => html`<div key=${i} class="ev" onClick=${() => { setEditing(null); setDraft({ ...draft, t: h.t, username: h.username }); }}>
            <span class="t">~${clockLabel(h.t)}</span><span class="dot" style="background:#a2abb8;flex:none"></span>
            <span>${h.username}: ${h.kind}${h.rooms && h.rooms.length >= 2 ? ` between ${h.rooms[0]} and ${h.rooms[1]}` : h.rooms && h.rooms.length ? ` in ${h.rooms[0]}` : ""}, ${h.hits} ${h.hits === 1 ? "hit" : "hits"}${h.tool ? ", " + h.tool : ""}</span>
          </div>`) : html`<div class="muted small">no wall hits with a player in this round</div>`) : html`<${Loading} />`}
        </div>
      </${Card}>
      <${Card} title="Key events" hint="click = use the time">
        <div class="event-list" style="max-height:260px">
          ${keyEvents.data ? keyEvents.data.items.map((e) => html`<div key=${e.id} class="ev" onClick=${() => { setEditing(null); setDraft({ ...draft, t: e.t, username: e.actor || "" }); }}>
            <span class="t">${clockLabel(e.t, !!e.estimated)}</span><span class="dot" style=${`background:${EVENT_COLOR[e.type] || "#fff"};flex:none`}></span>
            <span>${e.type === "kill" ? `${e.actor} kills ${e.target}${e.detail && e.detail.headshot ? " (headshot)" : ""}` : e.type === "death" ? `${e.actor} dies${e.target ? ` to ${e.target}` : ""}` : `${e.actor || ""} ${e.type}`}</span>
          </div>`) : html`<${Loading} />`}
        </div>
      </${Card}>
    </div>
  </div>`;
}
