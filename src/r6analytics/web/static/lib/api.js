// Thin fetch layer over the local API. Every call throws an Error with the server's message.
const cache = new Map();

async function request(method, url, body) {
  const init = { method, headers: {} };
  if (body !== undefined) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(body);
  }
  let resp;
  try {
    resp = await fetch(url, init);
  } catch (err) {
    throw new Error(`Server nicht erreichbar (${err.message})`);
  }
  const type = resp.headers.get("Content-Type") || "";
  const data = type.includes("application/json") ? await resp.json() : await resp.text();
  if (!resp.ok) {
    const msg = typeof data === "object" && data && data.error ? data.error : `${resp.status} ${resp.statusText}`;
    const error = new Error(msg);
    error.status = resp.status;
    throw error;
  }
  return data;
}

export const api = {
  get: (url) => request("GET", url),
  post: (url, body) => request("POST", url, body),
  put: (url, body) => request("PUT", url, body),
  patch: (url, body) => request("PATCH", url, body),
  del: (url) => request("DELETE", url),
  // cached GET for data that changes only on import
  cached: async (url, ttlMs = 15000) => {
    const hit = cache.get(url);
    if (hit && Date.now() - hit.at < ttlMs) return hit.data;
    const data = await request("GET", url);
    cache.set(url, { at: Date.now(), data });
    return data;
  },
  invalidate: () => cache.clear(),
  status: () => request("GET", "/api/status"),
  matches: (params = {}) => request("GET", "/api/matches?" + new URLSearchParams(params)),
  match: (id) => request("GET", `/api/matches/${id}`),
  round: (id, n, light = false) => request("GET", `/api/matches/${id}/rounds/${n}${light ? "?light=1" : ""}`),
  roundProtocol: (id, n) => request("GET", `/api/matches/${id}/rounds/${n}/protocol?json=1`),
  matchProtocol: (id) => request("GET", `/api/matches/${id}/protocol`),
  analysis: (id) => request("GET", `/api/matches/${id}/analysis`),
  events: (params = {}) => request("GET", "/api/events?" + new URLSearchParams(params)),
  players: (params = {}) => request("GET", "/api/players?" + new URLSearchParams(typeof params === "string" ? { q: params } : params)),
  setTag: (id, tag) => request("PATCH", `/api/matches/${id}`, { tag }),
  mapImages: () => request("GET", "/api/mapimages"),
  rooms: (map) => request("GET", "/api/rooms" + (map ? "?map=" + encodeURIComponent(map) : "")),
  saveRooms: (map, rooms) => request("PUT", "/api/rooms", { map, rooms }),
  publishRooms: (map) => request("POST", "/api/rooms/publish", { map }),
  roomCoverage: (map) => request("GET", "/api/rooms/coverage" + (map ? "?map=" + encodeURIComponent(map) : "")),
  roundHoles: (id, n) => request("GET", `/api/matches/${id}/rounds/${n}/holes`),
  holes: (rounds) => request("GET", "/api/holes?rounds=" + rounds),
  saveMapImage: (entry) => request("PUT", "/api/mapimages", entry),
  player: (name) => request("GET", `/api/players/${encodeURIComponent(name)}`),
  maps: () => request("GET", "/api/maps"),
  rounds: (map) => request("GET", "/api/rounds?map=" + encodeURIComponent(map)),
  positions: (params = {}) => request("GET", "/api/positions?" + new URLSearchParams(params)),
  notes: (params = {}) => request("GET", "/api/notes?" + new URLSearchParams(params)),
  addNote: (note) => request("POST", "/api/notes", note),
  updateNote: (id, fields) => request("PATCH", `/api/notes/${id}`, fields),
  deleteNote: (id) => request("DELETE", `/api/notes/${id}`),
  settings: () => request("GET", "/api/settings"),
  saveSettings: (body) => request("PUT", "/api/settings", body),
  browse: (path) => request("GET", "/api/browse" + (path ? "?path=" + encodeURIComponent(path) : "")),
  startImport: (folders, force) => request("POST", "/api/import", { folders, force: !!force }),
  importStatus: () => request("GET", "/api/import/status"),
  cancelImport: () => request("POST", "/api/import/cancel", {}),
  deleteMatch: (id) => request("DELETE", `/api/matches/${id}`),
  reanalyze: (id) => request("POST", `/api/matches/${id}/reanalyze`, {}),
};
