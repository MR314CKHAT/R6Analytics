import { html, useEffect, useMemo, useState } from "../vendor/preact-htm-standalone.module.js";
import { api } from "../lib/api.js";
import { ACTION_CLOCK, EVENT_COLOR, PREP_CLOCK, clockLabel, href, useAsync } from "../lib/util.js";
import { Badge, Card, Empty, ErrorBox, Loading, Select, confirmDialog, toast } from "../components/ui.js";
import { MatchRoundPicker } from "../components/pickers.js";

export const CATEGORIES = [
  { id: "note", label: "Notiz" },
  { id: "mistake", label: "Fehler" },
  { id: "good", label: "Gut gemacht" },
  { id: "key", label: "Schlüsselmoment" },
  { id: "clip", label: "Clip / Segment" },
];

export function lineClass(line) {
  if (line.startsWith("=== ")) return "h1";
  if (/^ {4}(Zeiten|Orte|Wandtreffer)/.test(line)) return "est";
  if (/^ {2}[A-ZÄÖÜ]/.test(line)) return "h2";
  if (/^ {4}\S.* - Spawn /.test(line)) return "p";
  if (/^ {6}(Vorbereitung|Aktion):/.test(line)) return "phase";
  if (/^ {6}Summe:/.test(line)) return "sum";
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
    <div class="page-head"><div><div class="crumbs">Replay</div><h1>Rundenanalyse</h1></div>
      <div class="actions">${matchId && round !== undefined ? html`<a class="btn" href=${href(`/viewer/${matchId}/${round}`)}>▶ Replay Viewer</a><a class="btn" href=${href(`/matches/${matchId}`)}>Match</a>` : null}</div></div>
    <${MatchRoundPicker} base="/review" matchId=${matchId} round=${round} dataVersion=${dataVersion} />
    ${matchId && round !== undefined
      ? html`<${RoundReview} key=${`${matchId}/${round}`} matchId=${matchId} round=${round} dataVersion=${dataVersion} />`
      : html`<div style="margin-top:14px"><${Empty} title="Runde wählen" text="Die Rundenanalyse zeigt das vollständige Textprotokoll (wer hat wann was gemacht) und nimmt Notizen, Marker und Segmente zur Runde auf." /></div>`}`;
}

function NoteForm({ initial, players, onSave, onCancel }) {
  const start = fromElapsed(initial.t);
  const end = fromElapsed(initial.t_end);
  const [f, setF] = useState({ text: initial.text || "", category: initial.category || "note", username: initial.username || "", phase: start.phase, clock: start.clock, endClock: initial.t_end !== null && initial.t_end !== undefined ? end.clock : "" });
  useEffect(() => { const s = fromElapsed(initial.t); setF((x) => ({ ...x, phase: s.phase, clock: s.clock, username: initial.username || x.username })); }, [initial.t, initial.username]);
  const submit = () => {
    if (!f.text.trim()) { toast("Text fehlt", "error"); return; }
    const t = f.clock ? toElapsed(f.phase, f.clock) : null;
    if (f.clock && t === null) { toast("Zeit bitte als m:ss angeben", "error"); return; }
    const t_end = f.endClock ? toElapsed(f.phase, f.endClock) : null;
    if (f.endClock && t_end === null) { toast("Endzeit bitte als m:ss angeben", "error"); return; }
    onSave({ text: f.text.trim(), category: f.category, username: f.username || null, t, t_end });
  };
  return html`<div class="stack" style="border:1px solid var(--line-strong);border-radius:6px;padding:10px">
    <textarea class="input" placeholder="Beobachtung, Fehler, Lob, Clip-Idee …" value=${f.text} onInput=${(e) => setF({ ...f, text: e.target.value })}></textarea>
    <div class="row">
      <${Select} value=${f.category} options=${CATEGORIES.map((c) => ({ value: c.id, label: c.label }))} onChange=${(v) => setF({ ...f, category: v })} />
      <${Select} value=${f.username} placeholder="Spieler (optional)" options=${players.map((p) => ({ value: p, label: p }))} onChange=${(v) => setF({ ...f, username: v })} />
    </div>
    <div class="row">
      <${Select} value=${f.phase} options=${[{ value: "preparation", label: "Vorbereitung" }, { value: "action", label: "Aktion" }, { value: "post_plant", label: "Post-Plant" }]} onChange=${(v) => setF({ ...f, phase: v })} />
      <input class="input" style="width:90px" placeholder="Uhr m:ss" value=${f.clock} onInput=${(e) => setF({ ...f, clock: e.target.value })} title="Restzeit auf der Runden-Uhr, z. B. 2:14" />
      <span class="faint">bis</span>
      <input class="input" style="width:90px" placeholder="Ende m:ss" value=${f.endClock} onInput=${(e) => setF({ ...f, endClock: e.target.value })} title="optional: Ende des Segments (gleiche Phase)" />
    </div>
    <div class="row"><button class="btn primary" onClick=${submit}>speichern</button>${onCancel ? html`<button class="btn" onClick=${onCancel}>abbrechen</button>` : null}</div>
  </div>`;
}

function RoundReview({ matchId, round, dataVersion }) {
  const data = useAsync(() => api.round(matchId, round, true), [matchId, round, dataVersion]);
  const proto = useAsync(() => api.roundProtocol(matchId, round), [matchId, round, dataVersion]);
  const keyEvents = useAsync(() => api.events({ match: matchId, round, types: "kill,death,downed,revived,plant_complete,disable_complete", limit: 500 }), [matchId, round, dataVersion]);
  const [notes, setNotes] = useState([]);
  const [filter, setFilter] = useState("");
  const [player, setPlayer] = useState("");
  const [draft, setDraft] = useState({ t: null, t_end: null, text: "", category: "note", username: "" });
  const [editing, setEditing] = useState(null);
  useEffect(() => { if (data.data) setNotes(data.data.notes || []); }, [data.data]);
  const blocks = useMemo(() => (proto.data ? protocolBlocks(proto.data.lines) : []), [proto.data]);
  if (data.error) return html`<div style="margin-top:14px"><${ErrorBox} error=${data.error} retry=${data.reload} /></div>`;
  if (data.loading || !data.data) return html`<${Loading} text="lade Runde …" />`;
  const meta = data.data.meta;
  const payload = data.data.payload;
  const players = (payload.players || []).map((p) => p.username).filter(Boolean);
  const needle = filter.trim().toLowerCase();
  const visible = blocks.filter((b) => !player || b.type !== "player" || b.name === player).map((b) => ({
    ...b,
    lines: needle ? b.lines.filter((l, i) => i === 0 || l.toLowerCase().includes(needle)) : b.lines,
  })).filter((b) => !needle || b.lines.length > 1 || b.lines[0].toLowerCase().includes(needle));
  const save = async (fields) => {
    try {
      if (editing) { const n = await api.updateNote(editing.id, fields); setNotes(notes.map((x) => (x.id === n.id ? n : x))); setEditing(null); toast("Notiz aktualisiert", "ok"); }
      else { const n = await api.addNote({ match_pk: +matchId, round_pk: meta.id, ...fields }); setNotes([...notes, n]); setDraft({ t: null, t_end: null, text: "", category: "note", username: "" }); toast("Notiz gespeichert", "ok"); }
    } catch (err) { toast(err.message, "error"); }
  };
  const remove = async (n) => {
    if (!confirmDialog("Notiz löschen?")) return;
    try { await api.deleteNote(n.id); setNotes(notes.filter((x) => x.id !== n.id)); } catch (err) { toast(err.message, "error"); }
  };
  const counts = CATEGORIES.map((c) => [c, notes.filter((n) => n.category === c.id).length]).filter(([, n]) => n);
  const exp = (kind) => `/api/export/matches/${matchId}/rounds/${round}/${kind}`;
  return html`<div class="viewer" style="margin-top:14px;grid-template-columns:minmax(0,1fr) 380px">
    <div>
      <div class="row" style="margin-bottom:8px">
        <${Badge}>Site: ${meta.site || "?"}</${Badge}>
        <${Badge} kind=${meta.winner_side === "Attack" ? "attack" : meta.winner_side === "Defense" ? "defense" : ""}>${meta.winner_side === "Attack" ? "Angriff gewinnt" : meta.winner_side === "Defense" ? "Verteidigung gewinnt" : "Ausgang unbekannt"}${meta.win_condition ? ` (${meta.win_condition})` : ""}</${Badge}>
        <${Badge}>Ende ${meta.end_elapsed !== null && meta.end_elapsed !== undefined ? clockLabel(meta.end_elapsed) : "?"}</${Badge}>
        ${meta.planted ? html`<${Badge} kind="warn">Plant</${Badge}>` : null}
        ${(meta.quality || []).map((q, i) => html`<${Badge} key=${i} kind="warn" title=${q}>Hinweis: ${q.length > 70 ? q.slice(0, 70) + "…" : q}</${Badge}>`)}
      </div>
      <div class="row" style="margin-bottom:8px">
        <input class="input" placeholder="Protokoll durchsuchen (z. B. Schuss, Plant, Spielername)" value=${filter} onInput=${(e) => setFilter(e.target.value)} style="min-width:300px" />
        <${Select} value=${player} placeholder="alle Spieler" options=${players.map((p) => ({ value: p, label: p }))} onChange=${setPlayer} />
        <span class="row" style="margin-left:auto">
          <a class="btn sm" href=${exp("protocol")}>Protokoll .txt</a>
          <a class="btn sm" href=${exp("report")}>Report .txt</a>
          <a class="btn sm" href=${exp("csv")}>Ereignisse .csv</a>
          <a class="btn sm" href=${exp("json")}>Runde .json</a>
        </span>
      </div>
      ${proto.error ? html`<${ErrorBox} error=${proto.error} retry=${proto.reload} />` : proto.loading ? html`<${Loading} text="erzeuge Protokoll …" />` : html`<div class="protocol" style="max-height:none">${visible.map((b, bi) => b.lines.map((l, i) => html`<div key=${`${bi}-${i}`} class=${lineClass(l)}>${l || " "}</div>`))}${!visible.length ? html`<div class="muted">keine Zeile passt zum Filter</div>` : null}</div>`}
    </div>
    <div class="side-panel">
      <${Card} title=${editing ? "Notiz bearbeiten" : "Neue Notiz"} hint="lokal in der Datenbank">
        <${NoteForm} key=${editing ? "edit-" + editing.id : "new"} initial=${editing || draft} players=${players} onSave=${save} onCancel=${editing ? () => setEditing(null) : null} />
      </${Card}>
      <${Card} title="Notizen" hint=${counts.map(([c, n]) => `${n} ${c.label}`).join(" · ") || "keine"}>
        <div class="notes">
          ${notes.length ? notes.map((n) => html`<div key=${n.id} class="note">
            <div class="head">
              <span class=${"cat " + n.category}>${(CATEGORIES.find((c) => c.id === n.category) || {}).label || n.category}</span>
              ${n.t !== null && n.t !== undefined ? html`<a href=${href(`/viewer/${matchId}/${round}`, { t: n.t })} title="im Viewer öffnen">${clockLabel(n.t)}${n.t_end !== null && n.t_end !== undefined ? ` – ${clockLabel(n.t_end)}` : ""}</a>` : html`<span class="faint">ohne Zeit</span>`}
              ${n.username ? html`<span>${n.username}</span>` : null}
              <span style="margin-left:auto" class="row"><button class="btn sm" onClick=${() => setEditing(n)}>✎</button><button class="btn sm danger" onClick=${() => remove(n)}>✕</button></span>
            </div>
            <div>${n.text}</div>
          </div>`) : html`<div class="muted small">Noch keine Notizen zu dieser Runde. Klick auf ein Ereignis rechts unten übernimmt dessen Zeit in die neue Notiz.</div>`}
        </div>
      </${Card}>
      <${Card} title="Schlüsselereignisse" hint="Klick = Zeit übernehmen">
        <div class="event-list" style="max-height:260px">
          ${keyEvents.data ? keyEvents.data.items.map((e) => html`<div key=${e.id} class="ev" onClick=${() => { setEditing(null); setDraft({ ...draft, t: e.t, username: e.actor || "" }); }}>
            <span class="t">${clockLabel(e.t, !!e.estimated)}</span><span class="dot" style=${`background:${EVENT_COLOR[e.type] || "#fff"};flex:none`}></span>
            <span>${e.type === "kill" ? `${e.actor} tötet ${e.target}${e.detail && e.detail.headshot ? " (Kopfschuss)" : ""}` : e.type === "death" ? `${e.actor} stirbt${e.target ? ` durch ${e.target}` : ""}` : `${e.actor || ""} ${e.type}`}</span>
          </div>`) : html`<${Loading} />`}
        </div>
      </${Card}>
    </div>
  </div>`;
}
