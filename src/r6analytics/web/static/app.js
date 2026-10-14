import { html, render, useEffect, useState } from "./vendor/preact-htm-standalone.module.js";
import { api } from "./lib/api.js";
import { useRoute } from "./lib/util.js";
import { Toasts, toast } from "./components/ui.js";
import { Dashboard } from "./views/dashboard.js";
import { Matches } from "./views/matches.js";
import { MatchDetail } from "./views/match.js";
import { Viewer } from "./views/viewer.js";
import { TacticalMap } from "./views/map.js";
import { Review } from "./views/review.js";
import { Players, PlayerProfile } from "./views/players.js";
import { Teams } from "./views/teams.js";
import { Heatmaps } from "./views/heatmaps.js";
import { Positions } from "./views/positions.js";
import { Events } from "./views/events.js";
import { Compare } from "./views/compare.js";
import { Reports } from "./views/reports.js";
import { Settings } from "./views/settings.js";

const NAV = [
  { group: "Übersicht" },
  { path: "/", label: "Dashboard", ico: "◉" },
  { path: "/matches", label: "Matches", ico: "▤" },
  { group: "Replay" },
  { path: "/viewer", label: "Replay Viewer", ico: "▶" },
  { path: "/map", label: "Tactical Map", ico: "⌖" },
  { path: "/review", label: "Rundenanalyse", ico: "✎" },
  { group: "Analytics" },
  { path: "/players", label: "Spieleranalyse", ico: "☺" },
  { path: "/teams", label: "Team Analytics", ico: "⚑" },
  { path: "/heatmaps", label: "Heatmaps", ico: "▦" },
  { path: "/positions", label: "Positionsanalyse", ico: "⇄" },
  { path: "/events", label: "Event Timeline", ico: "≡" },
  { path: "/compare", label: "Vergleich", ico: "⇔" },
  { group: "Ausgabe" },
  { path: "/reports", label: "Reports", ico: "⬇" },
  { path: "/settings", label: "Einstellungen", ico: "⚙" },
];

function isActive(path, route) {
  if (path === "/") return route.path === "/";
  return route.path === path || route.path.startsWith(path + "/");
}

function ImportChip({ status }) {
  if (!status || status.status !== "running") return null;
  const pct = status.files_total ? Math.round((100 * status.files_done) / status.files_total) : 0;
  return html`<div class="import-chip">
    <div><span class="spinner"></span> Import ${status.files_done}/${status.files_total}</div>
    <div class="faint" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${status.current_file || ""}</div>
    <div class="bar"><i style=${`width:${pct}%`}></i></div>
  </div>`;
}

function App() {
  const route = useRoute();
  const [status, setStatus] = useState(null);
  const [importState, setImportState] = useState(null);
  const [dataVersion, setDataVersion] = useState(0);
  // poll the import; bump dataVersion when it finishes
  useEffect(() => {
    let timer;
    let wasRunning = false;
    const poll = async () => {
      try {
        const s = await api.importStatus();
        setImportState(s);
        if (s.running) wasRunning = true;
        else if (wasRunning) {
          wasRunning = false;
          api.invalidate();
          setDataVersion((v) => v + 1);
          toast(s.status === "done" ? `Import abgeschlossen: ${s.files_done} Dateien${s.errors && s.errors.length ? `, ${s.errors.length} Fehler` : ""}` : `Import ${s.status}`, s.errors && s.errors.length ? "error" : "ok");
        }
        timer = setTimeout(poll, s.running ? 1000 : 4000);
      } catch (err) {
        setImportState({ status: "offline", error: err.message });
        timer = setTimeout(poll, 5000);
      }
    };
    poll();
    return () => clearTimeout(timer);
  }, []);
  useEffect(() => { api.status().then(setStatus).catch(() => setStatus(null)); }, [dataVersion]);
  const parts = route.parts;
  let view;
  const common = { route, dataVersion, importState, bump: () => { api.invalidate(); setDataVersion((v) => v + 1); } };
  switch (parts[0] || "") {
    case "": view = html`<${Dashboard} ...${common} status=${status} />`; break;
    case "matches": view = parts[1] ? html`<${MatchDetail} ...${common} id=${parts[1]} />` : html`<${Matches} ...${common} />`; break;
    case "viewer": view = html`<${Viewer} ...${common} matchId=${parts[1]} round=${parts[2]} />`; break;
    case "map": view = html`<${TacticalMap} ...${common} />`; break;
    case "review": view = html`<${Review} ...${common} matchId=${parts[1]} round=${parts[2]} />`; break;
    case "players": view = parts[1] ? html`<${PlayerProfile} ...${common} name=${decodeURIComponent(parts[1])} />` : html`<${Players} ...${common} />`; break;
    case "teams": view = html`<${Teams} ...${common} matchId=${parts[1]} />`; break;
    case "heatmaps": view = html`<${Heatmaps} ...${common} />`; break;
    case "positions": view = html`<${Positions} ...${common} matchId=${parts[1]} round=${parts[2]} />`; break;
    case "events": view = html`<${Events} ...${common} />`; break;
    case "compare": view = html`<${Compare} ...${common} />`; break;
    case "reports": view = html`<${Reports} ...${common} />`; break;
    case "settings": view = html`<${Settings} ...${common} />`; break;
    default: view = html`<div class="empty"><h3>Seite nicht gefunden</h3><a href="#/">zum Dashboard</a></div>`;
  }
  return html`<div class="shell">
    <nav class="sidebar">
      <div class="brand"><div class="logo"></div><div><div class="name">R6 Analytics</div><div class="sub">lokal · ${status ? "v" + status.version : "…"}</div></div></div>
      <div class="nav">${NAV.map((n, i) => n.group ? html`<div key=${i} class="group">${n.group}</div>` : html`<a key=${n.path} href=${"#" + n.path} class=${isActive(n.path, route) ? "active" : ""}><span class="ico">${n.ico}</span>${n.label}</a>`)}</div>
      <${ImportChip} status=${importState} />
      <div class="foot">${status ? `${status.matches} Matches · ${status.rounds} Runden · ${status.players} Spieler` : "Server …"}${importState && importState.status === "offline" ? html`<div style="color:var(--bad)">Server nicht erreichbar</div>` : null}</div>
    </nav>
    <main>${view}</main>
    <${Toasts} />
  </div>`;
}

render(html`<${App} />`, document.getElementById("app"));
