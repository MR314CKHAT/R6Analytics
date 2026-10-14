import { html, useState } from "../vendor/preact-htm-standalone.module.js";
import { api } from "../lib/api.js";
import { fmtDate, useAsync } from "../lib/util.js";
import { Badge, Card, ErrorBox, KeyValue, Loading, Table, confirmDialog, toast } from "../components/ui.js";

const SHORTCUTS = [
  ["Leertaste", "Replay abspielen / anhalten (Viewer, Vergleich)"], ["← / →", "1 s zurück / vor"], ["Shift + ← / →", "5 s zurück / vor"], ["Pos1 / Ende", "Anfang / Ende der Runde"],
  ["n / b", "nächstes / voriges Ereignis (Viewer)"], ["f", "Karte einpassen (Viewer)"], ["Mausrad / Ziehen / Doppelklick", "Karte zoomen / verschieben / einpassen"],
];

function capKind(status) {
  const s = String(status || "").toLowerCase();
  if (s.includes("unavailable") || s.includes("missing") || s.includes("none")) return "bad";
  if (s.includes("available") || s.includes("full") || s.includes("ok")) return "good";
  if (s.includes("partial") || s.includes("derived") || s.includes("estimated")) return "warn";
  return "";
}

export function Settings({ dataVersion, bump }) {
  const settings = useAsync(() => api.settings(), [dataVersion]);
  const status = useAsync(() => api.status(), [dataVersion]);
  const [newRoot, setNewRoot] = useState("");
  const [saving, setSaving] = useState(false);
  const save = async (roots) => {
    setSaving(true);
    try { await api.saveSettings({ extra_roots: roots }); toast("Replay-Ordner gespeichert", "ok"); setNewRoot(""); settings.reload(); } catch (err) { toast(err.message, "error"); }
    setSaving(false);
  };
  const resetLocal = () => {
    if (!confirmDialog("Gemerkte Ansichts-Einstellungen (Filter, Karten-Auswahl, Vergleiche) in diesem Browser zurücksetzen?")) return;
    try { for (const k of Object.keys(localStorage)) if (k.startsWith("r6a:")) localStorage.removeItem(k); toast("Ansichts-Einstellungen zurückgesetzt", "ok"); } catch (err) { toast(err.message, "error"); }
  };
  if (settings.error) return html`<${ErrorBox} error=${settings.error} retry=${settings.reload} />`;
  if (settings.loading || !settings.data) return html`<${Loading} />`;
  const s = settings.data;
  const caps = Object.entries(s.capabilities || {}).map(([name, c]) => ({ name, status: c.status, note: c.note }));
  return html`
    <div class="page-head"><div><div class="crumbs">Ausgabe</div><h1>Einstellungen</h1></div></div>
    <div class="grid cols-2">
      <${Card} title="Server & Datenbank">
        <${KeyValue} items=${[
          ["Version", `r6analytics ${s.version}`],
          ["Bindung", "127.0.0.1 (nur dieser Rechner); keine Übertragung von Replays"],
          ["Datenbank", html`<span class="mono">${s.database}</span>`],
          ["Datenverzeichnis", html`<span class="mono">${s.data_dir}</span>`],
          ["Schema", status.data ? `v${status.data.schema_version}` : "…"],
          ["Inhalt", status.data ? `${status.data.matches} Matches · ${status.data.rounds} Runden · ${status.data.events} Ereignisse · ${status.data.positions} Positionsproben · ${status.data.notes} Notizen` : "…"],
        ]} />
        <div class="row" style="margin-top:10px"><button class="btn sm" onClick=${resetLocal}>Ansichts-Einstellungen dieses Browsers zurücksetzen</button></div>
      </${Card}>
      <${Card} title="Replay-Ordner" hint="nur diese Ordner dürfen gelesen werden">
        <${KeyValue} items=${[
          ["Konfiguriert (config/default.toml)", html`<span class="mono">${s.replay_root || "–"}</span>`],
          ["Alt-Korpus (nur Tests)", html`<span class="mono">${s.legacy_replay_root || "–"}</span>`],
        ]} />
        <div class="lbl" style="margin-top:10px">Zusätzliche Ordner</div>
        ${(s.extra_roots || []).length ? (s.extra_roots || []).map((r) => html`<div key=${r} class="folder"><span class="n mono" title=${r}>${r}</span><button class="btn sm danger" disabled=${saving} onClick=${() => save(s.extra_roots.filter((x) => x !== r))}>entfernen</button></div>`) : html`<div class="muted small">keine</div>`}
        <div class="row" style="margin-top:8px">
          <input class="input" style="flex:1" placeholder="C:\\Pfad\\zu\\MatchReplay" value=${newRoot} onInput=${(e) => setNewRoot(e.target.value)} />
          <button class="btn primary" disabled=${!newRoot.trim() || saving} onClick=${() => save([...(s.extra_roots || []), newRoot.trim()])}>hinzufügen</button>
        </div>
        <div class="lbl" style="margin-top:10px">Erlaubte Wurzeln insgesamt</div>
        <div class="mono small" style="max-height:120px;overflow:auto">${(s.allowed_roots || []).map((r) => html`<div key=${r}>${r}</div>`)}</div>
      </${Card}>
      <${Card} title="Fähigkeiten des aktuellen Builds" hint=${`codeVersion ${s.code_version}`}>
        ${s.build_note ? html`<div class="note-box" style="margin-bottom:8px">${s.build_note}</div>` : null}
        <${Table} dense rows=${caps} rowKey=${(c) => c.name} pageSize=${100} columns=${[
          { key: "name", label: "Fähigkeit" },
          { key: "status", label: "Status", format: (v) => html`<${Badge} kind=${capKind(v)}>${v}</${Badge}>` },
          { key: "note", label: "Hinweis", format: (v) => v || "–" },
        ]} />
      </${Card}>
      <${Card} title="Tastenkürzel"><${KeyValue} items=${SHORTCUTS.map(([k, v]) => [html`<kbd>${k}</kbd>`, v])} /></${Card}>
      <${Card} title="Importprotokoll" hint="letzte Läufe">
        ${status.data && status.data.recent_imports.length ? html`<${Table} dense rows=${status.data.recent_imports} rowKey=${(r) => r.id} columns=${[
          { key: "started_at", label: "Start", format: (v) => fmtDate(v) }, { key: "finished_at", label: "Ende", format: (v) => fmtDate(v) },
          { key: "folder", label: "Ordner", format: (v) => html`<span class="mono" title=${v}>${v.split(/[\\/]/).slice(-1)[0]}</span>` }, { key: "status", label: "Status" },
          { key: "files_done", label: "Dateien", num: true, format: (v, r) => `${v}/${r.files_total}` }, { key: "files_skipped", label: "übersprungen", num: true },
          { key: "errors_json", label: "Fehler", format: (v) => { let errs = []; try { errs = JSON.parse(v || "[]"); } catch { /* ignore */ } return errs.length ? html`<span title=${errs.join("\n")} style="color:var(--bad)">${errs.length}</span>` : "0"; } },
        ]} />` : html`<div class="muted small">noch keine Importe</div>`}
      </${Card}>
      <${Card} title="Sicherheitsgrenzen">
        <ul class="small muted" style="margin:0;padding-left:18px">
          <li>Der Server bindet an 127.0.0.1 und ist nur von diesem Rechner erreichbar; es gibt keine Anmeldung, also den Port nicht nach außen freigeben.</li>
          <li>Replays werden nur gelesen, nie hochgeladen; keine externen Dienste, keine KI-Aufrufe.</li>
          <li>Gelesen werden dürfen nur Ordner unter den erlaubten Wurzeln (oben); jeder Pfad wird aufgelöst und geprüft.</li>
          <li>Das Frontend kann keine Befehle ausführen; die API nimmt nur JSON bis 1 MB an und validiert Zahlen, Pfade und Listen.</li>
          <li>Replay-Inhalte werden als Daten behandelt (Namen, Zahlen), nie als Code.</li>
          <li>Die Datenbank liegt in <span class="mono">out/web/</span> und enthält Spielernamen aus den Replays; nicht in die Versionsverwaltung aufnehmen.</li>
        </ul>
      </${Card}>
    </div>`;
}
