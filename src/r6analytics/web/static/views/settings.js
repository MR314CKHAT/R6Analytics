import { html, useEffect, useMemo, useRef, useState } from "../vendor/preact-htm-standalone.module.js";
import { api } from "../lib/api.js";
import { TAG_LABEL, fmtDate, useAsync } from "../lib/util.js";
import { buildTracks } from "../lib/selection.js";
import { MapCanvas } from "../components/MapCanvas.js";
import { Badge, Card, ErrorBox, KeyValue, Loading, Select, Table, confirmDialog, toast } from "../components/ui.js";
import { RoomEditor } from "./rooms_editor.js";

const SHORTCUTS = [
  ["Space", "play / pause the replay (Viewer, Compare)"], ["← / →", "1 s back / forward"], ["Shift + ← / →", "5 s back / forward"], ["Home / End", "start / end of the round"],
  ["n / b", "next / previous event (Viewer)"], ["f", "fit the map (Viewer)"], ["wheel / drag / double-click", "zoom / pan / fit the map"],
];

function capKind(status) {
  const s = String(status || "").toLowerCase();
  if (s.includes("unavailable") || s.includes("missing") || s.includes("none")) return "bad";
  if (s.includes("available") || s.includes("full") || s.includes("ok") || s.includes("verified")) return "good";
  if (s.includes("partial") || s.includes("derived") || s.includes("estimated")) return "warn";
  return "";
}

function TrackedPlayers({ settings, reload }) {
  const players = useAsync(() => api.players({ scope: "all" }), [settings]);
  const [name, setName] = useState("");
  const list = settings.tracked_players || [];
  const save = async (next) => {
    try { await api.saveSettings({ tracked_players: next }); toast("Tracked players saved", "ok"); setName(""); reload(); } catch (err) { toast(err.message, "error"); }
  };
  const options = (players.data ? players.data.items : []).filter((p) => !list.includes(p.username)).map((p) => ({ value: p.username, label: `${p.username} (${p.rounds} R)` }));
  return html`<${Card} title="Tracked players" hint="your team; hides randoms in the player statistics">
    <div class="small muted" style="margin-bottom:8px">Players listed here are shown by default on the Players page and the dashboard; everybody else (randoms in ranked) is hidden unless you untick "tracked players only". Totals are still computed from every round, so the team's numbers against randoms stay correct.</div>
    ${list.length ? list.map((n) => html`<div key=${n} class="folder"><span class="n">${n}</span><button class="btn sm danger" onClick=${() => save(list.filter((x) => x !== n))}>remove</button></div>`) : html`<div class="muted small">none yet</div>`}
    <div class="row" style="margin-top:8px">
      <${Select} value=${name} placeholder="add a player from the database …" options=${options} onChange=${setName} />
      <input class="input" placeholder="or type a name" value=${name} onInput=${(e) => setName(e.target.value)} />
      <button class="btn primary" disabled=${!name.trim()} onClick=${() => save([...new Set([...list, name.trim()])])}>add</button>
    </div>
  </${Card}>`;
}

function StatsScope({ settings, reload, dataVersion }) {
  const [tags, setTags] = useState(settings.stats_tags || []);
  const [picked, setPicked] = useState(settings.stats_matches || []);
  useEffect(() => setTags(settings.stats_tags || []), [settings.stats_tags]);
  useEffect(() => setPicked(settings.stats_matches || []), [settings.stats_matches]);
  const matches = useAsync(() => api.matches(), [dataVersion]);
  const save = async (body, message) => {
    try { await api.saveSettings(body); toast(message, "ok"); reload(); } catch (err) { toast(err.message, "error"); }
  };
  const saveTags = (next) => { setTags(next); save({ stats_tags: next.length ? next : null }, next.length ? "Statistics scope: tags saved" : "Statistics scope: every tag"); };
  const savePicked = (next) => { setPicked(next); save({ stats_matches: next.length ? next : null }, next.length ? `Statistics scope: ${next.length} selected ${next.length === 1 ? "match" : "matches"}` : "Statistics scope: every match"); };
  const items = (matches.data && matches.data.items) || [];
  const visible = tags.length ? items.filter((m) => tags.includes(m.tag)) : items;
  const hidden = picked.filter((id) => !visible.some((m) => m.id === id)).length;
  const label = (m) => `${fmtDate(m.first_timestamp)} · ${m.map_name || "unknown map"} · ${(m.final_scores || []).join(":") || "–"} · ${m.rounds} R · ${TAG_LABEL[m.tag] || m.tag || "untagged"}`;
  const scopeText = (tags.length ? tags.map((t) => TAG_LABEL[t] || t).join(", ") : "every tag") + (picked.length ? ` · ${picked.length} selected ${picked.length === 1 ? "match" : "matches"}` : " · every match");
  return html`<${Card} title="Statistics scope" hint="which matches count for the player statistics">
    <div class="small muted" style="margin-bottom:8px">Two filters, and both apply. Tags: tag every match in the Matches list (ranked, scrim, official, custom, casual, other; new imports get "ranked" or "other" from the playlist) and tick the tags that count; nothing ticked = every tag. Matches: tick single matches below to limit the scope to exactly those; nothing ticked = every match with the ticked tags. The scope applies to the Players page, the dashboard and the players CSV. Match pages, the viewer and the comparisons always show all data.</div>
    <div class="row">${(settings.tags || Object.keys(TAG_LABEL)).map((t) => html`<label key=${t} class="chk"><input type="checkbox" checked=${tags.includes(t)} onChange=${(e) => saveTags(e.target.checked ? [...tags, t] : tags.filter((x) => x !== t))} /> ${TAG_LABEL[t] || t}</label>`)}</div>
    <div class="row small" style="margin-top:10px;align-items:center;gap:8px;flex-wrap:wrap">
      <b>Matches</b>
      <span class="faint">${picked.length ? `${picked.length} selected` : "none selected = every match"}</span>
      <button class="btn" disabled=${!picked.length} onClick=${() => savePicked([])}>clear selection</button>
      <button class="btn" disabled=${!visible.length} onClick=${() => savePicked(visible.map((m) => m.id))}>select all shown</button>
    </div>
    ${matches.error ? html`<div class="faint small">${matches.error.message}</div>` : null}
    <div style="max-height:260px;overflow:auto;margin-top:6px;border:1px solid var(--line, #2a3140);border-radius:6px;padding:4px 8px">
      ${visible.map((m) => html`<label key=${m.id} class="chk" style="display:flex;gap:6px;padding:2px 0"><input type="checkbox" checked=${picked.includes(m.id)} onChange=${(e) => savePicked(e.target.checked ? [...picked, m.id] : picked.filter((x) => x !== m.id))} /> <span>${label(m)}</span></label>`)}
      ${!visible.length && !matches.loading ? html`<div class="faint small">no matches with the ticked tags</div>` : null}
    </div>
    ${hidden ? html`<div class="faint small" style="margin-top:4px">${hidden} selected ${hidden === 1 ? "match is" : "matches are"} outside the ticked tags and therefore not counted.</div>` : null}
    <div class="faint small" style="margin-top:6px">current scope: ${scopeText}</div>
  </${Card}>`;
}

function MapImages({ settings, reload }) {
  const images = settings.map_images || [];
  const maps = useAsync(() => api.maps(), [settings]);
  const [file, setFile] = useState(images.length ? images[0].file : "");
  const current = images.find((i) => i.file === file) || null;
  const [form, setForm] = useState(null);
  useEffect(() => { if (current) setForm({ map: current.map || "", floor: current.floor || "", x_left: current.x_left ?? "", x_right: current.x_right ?? "", y_top: current.y_top ?? "", y_bottom: current.y_bottom ?? "", z_min: current.z_min ?? "", z_max: current.z_max ?? "" }); }, [file, settings]);
  const rounds = useAsync(() => (form && form.map ? api.rounds(form.map) : Promise.resolve({ items: [] })), [form && form.map]);
  const [roundPk, setRoundPk] = useState("");
  const previewRound = rounds.data && rounds.data.items.length ? (rounds.data.items.find((r) => String(r.id) === roundPk) || rounds.data.items[rounds.data.items.length - 1]) : null;
  const positions = useAsync(() => (previewRound ? api.positions({ rounds: String(previewRound.id) }) : Promise.resolve(null)), [previewRound && previewRound.id]);
  const tracks = useMemo(() => (positions.data && previewRound ? buildTracks(positions.data.samples, positions.data.sides, new Map([[previewRound.id, previewRound]])) : []), [positions.data, previewRound]);
  const mapApi = useRef(null);
  const num = (v) => (v === "" || v === null || v === undefined ? undefined : +v);
  const preview = form && num(form.x_left) !== undefined && num(form.x_right) !== undefined && num(form.y_top) !== undefined && num(form.y_bottom) !== undefined
    ? [{ url: current ? current.url : "", x_left: num(form.x_left), x_right: num(form.x_right), y_top: num(form.y_top), y_bottom: num(form.y_bottom) }] : [];
  const save = async (del = false) => {
    try {
      await api.saveMapImage({ file, map: form.map, floor: form.floor, x_left: num(form.x_left), x_right: num(form.x_right), y_top: num(form.y_top), y_bottom: num(form.y_bottom), z_min: num(form.z_min), z_max: num(form.z_max), delete: del });
      toast(del ? "Calibration removed" : "Calibration saved", "ok"); reload();
    } catch (err) { toast(err.message, "error"); }
  };
  const field = (key, label, step = "1") => html`<label class="field"><span class="lbl">${label}</span><input class="input" type="number" step=${step} value=${form[key]} onInput=${(e) => setForm({ ...form, [key]: e.target.value })} /></label>`;
  return html`<${Card} title="Map images (blueprints)" hint="config/map_images">
    <div class="small muted" style="margin-bottom:8px">Drop blueprint images (PNG/JPG/WEBP/SVG) into <span class="mono">config/map_images</span>, restart nothing, pick the file here and enter the world coordinates of its edges. The preview shows the paths of one round on top of the image: adjust the numbers until the paths follow the corridors. Blueprints from community sites are their authors' work; use them for yourself only (see the README in that folder).</div>
    ${!images.length ? html`<div class="muted small">no images found in the folder</div>` : html`
      <div class="row" style="margin-bottom:8px">
        <${Select} value=${file} placeholder="image …" options=${images.map((i) => ({ value: i.file, label: `${i.file}${i.calibrated ? " ✓" : ""}${i.map ? " · " + i.map : ""}` }))} onChange=${setFile} />
        ${form ? html`<${Select} value=${form.map} placeholder="map …" options=${(maps.data ? maps.data.items : []).map((m) => ({ value: m.map_name, label: m.map_name }))} onChange=${(v) => setForm({ ...form, map: v })} />` : null}
        ${form ? html`<input class="input" style="width:90px" placeholder="floor" value=${form.floor} onInput=${(e) => setForm({ ...form, floor: e.target.value })} />` : null}
      </div>
      ${form ? html`<div class="row" style="margin-bottom:8px">${field("x_left", "x left")}${field("x_right", "x right")}${field("y_top", "y top")}${field("y_bottom", "y bottom")}${field("z_min", "z min (m, absolute)", "0.5")}${field("z_max", "z max (m, absolute)", "0.5")}</div>
      <div class="row" style="margin-bottom:8px">
        <button class="btn primary" onClick=${() => save(false)} disabled=${!form.map || !preview.length}>save calibration</button>
        ${current && current.calibrated ? html`<button class="btn danger" onClick=${() => confirmDialog("Remove the calibration of this image?") && save(true)}>remove calibration</button>` : null}
        ${rounds.data && rounds.data.items.length ? html`<${Select} value=${roundPk} placeholder="preview round (latest)" options=${rounds.data.items.map((r) => ({ value: String(r.id), label: `R${r.round_number + 1} · ${r.site || "?"} · ${r.timestamp ? r.timestamp.slice(0, 10) : ""}` }))} onChange=${setRoundPk} />` : null}
        <button class="btn sm" onClick=${() => mapApi.current && mapApi.current.fit()}>⤢ fit</button>
      </div>
      <${MapCanvas} tracks=${tracks} points=${previewRound && previewRound.site_x !== null ? [{ x: previewRound.site_x, y: previewRound.site_y, z: 0, t: null, color: "#52b8ff", shape: "ring", size: 8, tip: "site centre" }] : []} time=${null} trail="all" showNames=${false} height=${420} fitKey=${`${file}|${previewRound && previewRound.id}`} api=${mapApi} images=${preview} imageAlpha=${0.7} lineWidth=${1} />
      <div class="faint small" style="margin-top:6px">${preview.length ? "image shown with the entered edges" : "enter all four edges to see the image"} · ${tracks.length ? `${tracks.length} paths of the preview round` : "no paths (choose a map with imported rounds)"}</div>` : null}`}
  </${Card}>`;
}

export function Settings({ dataVersion, bump }) {
  const settings = useAsync(() => api.settings(), [dataVersion]);
  const status = useAsync(() => api.status(), [dataVersion]);
  const [newRoot, setNewRoot] = useState("");
  const [saving, setSaving] = useState(false);
  const reload = () => { settings.reload(); bump(); };
  const save = async (roots) => {
    setSaving(true);
    try { await api.saveSettings({ extra_roots: roots }); toast("Replay folders saved", "ok"); setNewRoot(""); reload(); } catch (err) { toast(err.message, "error"); }
    setSaving(false);
  };
  const resetLocal = () => {
    if (!confirmDialog("Reset the remembered view settings (filters, map selections, comparisons) in this browser?")) return;
    try { for (const k of Object.keys(localStorage)) if (k.startsWith("r6a:")) localStorage.removeItem(k); toast("View settings reset", "ok"); } catch (err) { toast(err.message, "error"); }
  };
  if (settings.error) return html`<${ErrorBox} error=${settings.error} retry=${settings.reload} />`;
  if (settings.loading || !settings.data) return html`<${Loading} />`;
  const s = settings.data;
  const caps = Object.entries(s.capabilities || {}).map(([name, c]) => ({ name, status: c.status, note: c.note }));
  return html`
    <div class="page-head"><div><div class="crumbs">Output</div><h1>Settings</h1></div></div>
    <div class="grid cols-2">
      <${TrackedPlayers} settings=${s} reload=${reload} />
      <${StatsScope} settings=${s} reload=${reload} dataVersion=${dataVersion} />
    </div>
    <div style="margin-top:14px"><${MapImages} settings=${s} reload=${reload} /></div>
    <div style="margin-top:14px"><${RoomEditor} settings=${s} dataVersion=${dataVersion} /></div>
    <div class="grid cols-2" style="margin-top:14px">
      <${Card} title="Server & database">
        <${KeyValue} items=${[
          ["Version", `r6analytics ${s.version}`],
          ["Binding", "127.0.0.1 (this machine only); replays are never transferred"],
          ["Database", html`<span class="mono">${s.database}</span>`],
          ["Data folder", html`<span class="mono">${s.data_dir}</span>`],
          ["Schema", status.data ? `v${status.data.schema_version}` : "…"],
          ["Contents", status.data ? `${status.data.matches} matches · ${status.data.rounds} rounds · ${status.data.events} events · ${status.data.positions} position samples · ${status.data.notes} notes` : "…"],
        ]} />
        <div class="row" style="margin-top:10px"><button class="btn sm" onClick=${resetLocal}>reset this browser's view settings</button></div>
      </${Card}>
      <${Card} title="Replay folders" hint="only these folders may be read">
        <${KeyValue} items=${[
          ["Configured (config/default.toml)", html`<span class="mono">${s.replay_root || "–"}</span>`],
          ["Legacy corpus (tests only)", html`<span class="mono">${s.legacy_replay_root || "–"}</span>`],
        ]} />
        <div class="lbl" style="margin-top:10px">Additional folders</div>
        ${(s.extra_roots || []).length ? (s.extra_roots || []).map((r) => html`<div key=${r} class="folder"><span class="n mono" title=${r}>${r}</span><button class="btn sm danger" disabled=${saving} onClick=${() => save(s.extra_roots.filter((x) => x !== r))}>remove</button></div>`) : html`<div class="muted small">none</div>`}
        <div class="row" style="margin-top:8px">
          <input class="input" style="flex:1" placeholder="C:\\path\\to\\MatchReplay" value=${newRoot} onInput=${(e) => setNewRoot(e.target.value)} />
          <button class="btn primary" disabled=${!newRoot.trim() || saving} onClick=${() => save([...(s.extra_roots || []), newRoot.trim()])}>add</button>
        </div>
        <div class="lbl" style="margin-top:10px">All allowed roots</div>
        <div class="mono small" style="max-height:120px;overflow:auto">${(s.allowed_roots || []).map((r) => html`<div key=${r}>${r}</div>`)}</div>
      </${Card}>
      <${Card} title="Capabilities of the current build" hint=${`codeVersion ${s.code_version}`}>
        ${s.build_note ? html`<div class="note-box" style="margin-bottom:8px">${s.build_note}</div>` : null}
        <${Table} dense rows=${caps} rowKey=${(c) => c.name} pageSize=${100} columns=${[
          { key: "name", label: "Capability" },
          { key: "status", label: "Status", format: (v) => html`<${Badge} kind=${capKind(v)}>${v}</${Badge}>` },
          { key: "note", label: "Note", format: (v) => v || "–" },
        ]} />
      </${Card}>
      <${Card} title="Keyboard shortcuts"><${KeyValue} items=${SHORTCUTS.map(([k, v]) => [html`<kbd>${k}</kbd>`, v])} /></${Card}>
      <${Card} title="Import log" hint="recent runs">
        ${status.data && status.data.recent_imports.length ? html`<${Table} dense rows=${status.data.recent_imports} rowKey=${(r) => r.id} columns=${[
          { key: "started_at", label: "Start", format: (v) => fmtDate(v) }, { key: "finished_at", label: "End", format: (v) => fmtDate(v) },
          { key: "folder", label: "Folder", format: (v) => html`<span class="mono" title=${v}>${v.split(/[\\/]/).slice(-1)[0]}</span>` }, { key: "status", label: "Status" },
          { key: "files_done", label: "Files", num: true, format: (v, r) => `${v}/${r.files_total}` }, { key: "files_skipped", label: "Skipped", num: true },
          { key: "errors_json", label: "Errors", format: (v) => { let errs = []; try { errs = JSON.parse(v || "[]"); } catch { /* ignore */ } return errs.length ? html`<span title=${errs.join("\n")} style="color:var(--bad)">${errs.length}</span>` : "0"; } },
        ]} />` : html`<div class="muted small">no imports yet</div>`}
      </${Card}>
      <${Card} title="Security boundaries">
        <ul class="small muted" style="margin:0;padding-left:18px">
          <li>The server binds to 127.0.0.1 and is reachable from this machine only; there is no login, so do not expose the port.</li>
          <li>Replays are only read, never uploaded; no external services, no AI calls.</li>
          <li>Only folders under the allowed roots (above) may be read; every path is resolved and checked.</li>
          <li>The frontend cannot run commands; the API accepts JSON up to 1 MB and validates numbers, paths and lists.</li>
          <li>Replay contents are treated as data (names, numbers), never as code.</li>
          <li>The database lives in <span class="mono">out/web/</span> and contains player names from the replays; keep it out of version control.</li>
        </ul>
      </${Card}>
    </div>`;
}
