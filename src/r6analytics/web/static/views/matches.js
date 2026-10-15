import { html, useEffect, useState } from "../vendor/preact-htm-standalone.module.js";
import { api } from "../lib/api.js";
import { TAG_LABEL, fmtDate, href, navigate, useAsync, usePersisted } from "../lib/util.js";
import { Badge, Card, Empty, ErrorBox, Loading, Progress, Select, Table, confirmDialog, toast } from "../components/ui.js";

const TAG_OPTIONS = Object.entries(TAG_LABEL).map(([value, label]) => ({ value, label }));

function FolderBrowser({ onSelect, selected }) {
  const [path, setPath] = useState(null);
  const listing = useAsync(() => api.browse(path), [path]);
  if (listing.error) return html`<${ErrorBox} error=${listing.error} retry=${listing.reload} />`;
  if (listing.loading) return html`<${Loading} text="reading folder …" />`;
  const data = listing.data;
  return html`<div>
    <div class="row small muted" style="margin-bottom:6px">
      ${data.roots ? "Allowed replay roots (add more under Settings):" : html`<button class="btn sm" onClick=${() => setPath(null)}>⌂ roots</button> <button class="btn sm" onClick=${() => setPath(data.parent)}>↑ up</button> <span class="mono" title=${data.path}>${data.path}</span>`}
    </div>
    ${!data.roots && data.this.is_match ? html`<div class="folder"><input type="checkbox" checked=${selected.has(data.path)} onChange=${() => onSelect(data.path)} /><span class="n">this folder (${data.this.rec_files} replays)</span></div>` : null}
    ${data.entries.length ? data.entries.map((e) => html`<div key=${e.path} class="folder">
      <input type="checkbox" checked=${selected.has(e.path)} onChange=${() => onSelect(e.path)} title="mark for import" />
      <span class="n" title=${e.path}>${e.name}</span>
      ${e.is_match ? html`<${Badge} kind=${e.imported_files >= e.rec_files ? "good" : e.imported_files ? "warn" : ""}>${e.rec_files} replays${e.imported_files ? ` · ${e.imported_files} imported` : ""}</${Badge}>` : html`<span class="faint small">${e.subfolders} subfolders</span>`}
      ${e.subfolders || !e.is_match ? html`<button class="btn sm" onClick=${() => setPath(e.path)}>open ›</button>` : null}
    </div>`) : html`<div class="muted small">no subfolders</div>`}
  </div>`;
}

export function ImportPanel({ importState, onClose }) {
  const [selected, setSelected] = useState(new Set());
  const [force, setForce] = useState(false);
  const [busy, setBusy] = useState(false);
  const running = importState && importState.status === "running";
  const toggle = (p) => setSelected((s) => { const n = new Set(s); n.has(p) ? n.delete(p) : n.add(p); return n; });
  const start = async () => {
    setBusy(true);
    try {
      const r = await api.startImport([...selected], force);
      toast(`Import started: ${r.matches} match folders`, "ok");
      setSelected(new Set());
    } catch (err) { toast(err.message, "error"); }
    setBusy(false);
  };
  const cancel = async () => { try { await api.cancelImport(); toast("Cancel requested"); } catch (err) { toast(err.message, "error"); } };
  return html`<${Card} title="Import replays" hint="folders with .rec files, local only" actions=${onClose ? html`<button class="btn sm" onClick=${onClose}>close</button>` : null}>
    <div class="grid cols-2">
      <div><${FolderBrowser} selected=${selected} onSelect=${toggle} /></div>
      <div class="stack">
        <div><span class="lbl">Selected (${selected.size})</span>${[...selected].map((p) => html`<div key=${p} class="mono small" title=${p}>${p.split(/[\\/]/).slice(-2).join("/")}</div>`)}</div>
        <label class="chk"><input type="checkbox" checked=${force} onChange=${(e) => setForce(e.target.checked)} /> re-decode files that were imported before (after decoder updates)</label>
        <div class="row">
          <button class="btn primary" disabled=${!selected.size || running || busy} onClick=${start}>${busy ? "…" : "Start import"}</button>
          ${running ? html`<button class="btn danger" onClick=${cancel}>cancel</button>` : null}
        </div>
        ${importState && importState.status !== "idle" ? html`<div class="stack">
          <div class="small">Status: <b>${importState.status}</b> ${importState.current_folder ? html`· <span class="mono">${importState.current_folder.split(/[\\/]/).slice(-1)[0]}</span>` : ""} ${importState.current_file ? html`· ${importState.current_file}` : ""}</div>
          <${Progress} value=${importState.files_done || 0} max=${importState.files_total || 0} />
          <div class="small muted">${importState.files_done || 0} / ${importState.files_total || 0} files · ${importState.files_skipped || 0} skipped (unchanged) · ${importState.matches_done || 0} matches done</div>
          ${importState.errors && importState.errors.length ? html`<div class="note-box bad"><b>${importState.errors.length} errors</b><div class="mono small" style="max-height:120px;overflow:auto">${importState.errors.map((e, i) => html`<div key=${i}>${e}</div>`)}</div></div>` : null}
        </div>` : null}
        <div class="note-box small">One round takes 5–15 s depending on the machine (decoding the movement section). A broken replay is logged and skipped. Files that were imported before and did not change are skipped. New matches get a tag from their playlist (Ranked → ranked, everything else → other); change it in the list below.</div>
      </div>
    </div>
  </${Card}>`;
}

export function TagSelect({ match, onChanged }) {
  const [busy, setBusy] = useState(false);
  const change = async (tag) => {
    if (!tag || tag === match.tag) return;
    setBusy(true);
    try { await api.setTag(match.id, tag); toast(`Tagged as ${TAG_LABEL[tag] || tag}`, "ok"); onChanged && onChanged(tag); } catch (err) { toast(err.message, "error"); }
    setBusy(false);
  };
  return html`<${Select} value=${match.tag || ""} placeholder="untagged" options=${TAG_OPTIONS} onChange=${change} disabled=${busy} style="padding:2px 6px;font-size:12px" />`;
}

export function Matches({ route, dataVersion, importState, bump }) {
  const [filters, setFilters] = usePersisted("matches.filters", { q: "", map: "", type: "", tag: "" });
  const [showImport, setShowImport] = useState(!!route.query.import);
  useEffect(() => { if (route.query.import) setShowImport(true); }, [route.query.import]);
  const matches = useAsync(() => api.matches({ q: filters.q, map: filters.map, type: filters.type, tag: filters.tag || "" }), [dataVersion, filters.q, filters.map, filters.type, filters.tag]);
  const maps = useAsync(() => api.maps(), [dataVersion]);
  const remove = async (m) => {
    if (!confirmDialog(`Remove match ${m.match_id} (${m.map_name}, ${m.rounds} rounds) from the database? The replay files stay untouched.`)) return;
    try { await api.deleteMatch(m.id); toast("Match removed", "ok"); bump(); } catch (err) { toast(err.message, "error"); }
  };
  const reanalyze = async (m) => {
    try { const r = await api.reanalyze(m.id); toast(r.started ? "Re-decoding started" : (r.error ? "Analysis failed: " + r.error : "Analysis rebuilt from stored data"), r.error ? "error" : "ok"); if (!r.started) bump(); } catch (err) { toast(err.message, "error"); }
  };
  const types = matches.data ? [...new Set(matches.data.items.map((m) => m.match_type).filter(Boolean))] : [];
  const reset = { q: "", map: "", type: "", tag: "" };
  const filtered = filters.q || filters.map || filters.type || filters.tag;
  return html`
    <div class="page-head"><h1>Matches</h1><div class="actions"><button class="btn primary" onClick=${() => setShowImport(!showImport)}>${showImport ? "Hide import" : "Import replays"}</button></div></div>
    ${showImport ? html`<div style="margin-bottom:14px"><${ImportPanel} importState=${importState} onClose=${() => setShowImport(false)} /></div>` : null}
    <${Card}>
      <div class="row" style="margin-bottom:10px">
        <input class="input" placeholder="Search: map, player, match id, folder" value=${filters.q} onInput=${(e) => setFilters({ ...filters, q: e.target.value })} style="min-width:280px" />
        <${Select} value=${filters.map} placeholder="all maps" options=${(maps.data ? maps.data.items : []).map((m) => ({ value: m.map_name, label: m.map_name }))} onChange=${(v) => setFilters({ ...filters, map: v })} />
        <${Select} value=${filters.type} placeholder="all playlists" options=${types.map((t) => ({ value: t, label: t }))} onChange=${(v) => setFilters({ ...filters, type: v })} />
        <${Select} value=${filters.tag} placeholder="all tags" options=${TAG_OPTIONS} onChange=${(v) => setFilters({ ...filters, tag: v })} />
        <button class="btn sm" onClick=${() => setFilters(reset)}>reset filters</button>
      </div>
      ${matches.error ? html`<${ErrorBox} error=${matches.error} retry=${matches.reload} />` : matches.loading ? html`<${Loading} />` : !matches.data.items.length ? html`<${Empty} title="No matches" text=${filtered ? "No match fits the filters." : "Nothing imported yet."} action=${!filtered ? html`<button class="btn primary" onClick=${() => setShowImport(true)}>Import replays</button>` : null} />` : html`<${Table} rows=${matches.data.items} rowKey=${(m) => m.id} pageSize=${20} onRowClick=${(m) => navigate(`/matches/${m.id}`)} columns=${[
        { key: "first_timestamp", label: "Date", format: (v) => fmtDate(v) },
        { key: "map_name", label: "Map" },
        { key: "match_type", label: "Playlist" },
        { key: "tag", label: "Tag", title: "Which bucket the match counts for (Settings → Statistics scope)", format: (v, m) => html`<span onClick=${(e) => e.stopPropagation()}><${TagSelect} match=${m} onChanged=${() => bump()} /></span>` },
        { key: "team_names", label: "Teams", format: (v) => v ? `${v[0]} vs ${v[1]}` : "–" },
        { key: "final_scores", label: "Score", format: (v) => v ? v.join(" : ") : "–" },
        { key: "rounds", label: "Rounds", num: true },
        { key: "players", label: "Players", format: (v) => html`<span title=${v.join(", ")}>${v.slice(0, 4).join(", ")}${v.length > 4 ? ` +${v.length - 4}` : ""}</span>` },
        { key: "quality_notes", label: "Notes", num: true, format: (v) => v ? html`<${Badge} kind="warn">${v} rounds</${Badge}>` : html`<${Badge} kind="good">ok</${Badge}>` },
        { key: "has_analysis", label: "Analysis", format: (v, m) => v ? html`<${Badge} kind="good">yes</${Badge}>` : html`<${Badge} kind="bad" title=${m.analysis_error || ""}>missing</${Badge}>` },
        { key: "id", label: "", format: (v, m) => html`<span class="row" onClick=${(e) => e.stopPropagation()}>
          <a class="btn sm" href=${href(`/viewer/${m.id}/0`)} title="Replay viewer, round 1">▶</a>
          <button class="btn sm" onClick=${() => reanalyze(m)} title="re-analyse (decoder update)">↻</button>
          <button class="btn sm danger" onClick=${() => remove(m)} title="remove from database">✕</button></span>` },
      ]} />`}
    </${Card}>`;
}
