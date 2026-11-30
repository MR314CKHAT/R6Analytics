"""HTTP API and static frontend (``http.server``, standard library only).

Security boundaries (local tool):

* binds to 127.0.0.1 unless told otherwise; nothing is uploaded anywhere;
* replay folders can only be browsed and imported under the allowed roots
  (configured replay roots, roots added in the settings, folders of matches
  already imported); every path is resolved and checked;
* JSON bodies are limited to 1 MB; unknown routes answer 404 with JSON;
* the frontend is served from the package's ``static`` directory only.
"""

from __future__ import annotations

import json
import mimetypes
import os
import re
import threading
import tomllib
import traceback
from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlsplit

from .. import __version__
from ..config.models import Config
from ..ingest.capabilities import resolve_capabilities
from .exports import PLAYER_ROUND_COLUMNS, csv_text, match_player_rows, match_protocol, match_report, round_report
from .importer import ImportJob, analysis_document, match_folders
from ..derive.holes import cluster_holes, rooms_around
from .rooms import RoomIndex, clean_rooms
from .store import TAGS, Store
from ..io.protocol_report import render_round

STATIC_DIR = Path(__file__).resolve().parent / "static"
MAX_BODY = 1_000_000
#: Map images (blueprints) the user drops in; served read-only under /mapimg/<file>.
#: R6A_MAP_IMAGE_DIR moves it out of the code folder (the single-file launcher sets it
#: to its data folder so the images survive an update of the exe).
MAP_IMAGE_DIR = Path(os.environ.get("R6A_MAP_IMAGE_DIR") or Path(__file__).resolve().parents[3] / "config" / "map_images")
#: Room polygons shipped with the project (one JSON list per map); the database can add/override.
ROOMS_DIR = Path(__file__).resolve().parents[3] / "config" / "rooms"
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".svg")


@dataclass
class Response:
    status: int
    body: bytes
    content_type: str = "application/json; charset=utf-8"
    headers: dict[str, str] | None = None


def json_response(data: Any, status: int = 200) -> Response:
    return Response(status, json.dumps(data, ensure_ascii=False).encode("utf-8"))


def text_response(text: str, status: int = 200, filename: str | None = None, content_type: str = "text/plain; charset=utf-8") -> Response:
    headers = {"Content-Disposition": f'attachment; filename="{filename}"'} if filename else None
    return Response(status, text.encode("utf-8"), content_type, headers)


def error(status: int, message: str) -> Response:
    return json_response({"error": message}, status)


class ApiError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


class AppState:
    """Everything the request handlers share: store, config, the running import job."""

    def __init__(self, store: Store, config: Config, data_dir: Path) -> None:
        self.store = store
        self.config = config
        self.data_dir = data_dir
        self.job: ImportJob | None = None
        self.lock = threading.Lock()

    # --- allowed roots -------------------------------------------------------------
    def legacy_root(self) -> str | None:
        """``paths.legacy_replay_root`` of the config file (not part of the typed config)."""
        try:
            with open(self.config.source_path, "rb") as fh:
                return tomllib.load(fh).get("paths", {}).get("legacy_replay_root")
        except (OSError, ValueError):
            return None

    def latest_code_version(self) -> int:
        with self.store.connect() as conn:
            row = conn.execute("SELECT code_version FROM matches WHERE code_version IS NOT NULL ORDER BY COALESCE(first_timestamp, imported_at) DESC LIMIT 1").fetchone()
        return int(row[0]) if row and row[0] else 9918362  # the current build measured in docs/REPLAY_FORMAT.md 13

    def configured_roots(self) -> list[Path]:
        roots: list[Path] = []
        for value in (self.config.paths.replay_root, self.legacy_root()):
            if value:
                roots.append(Path(value))
        raw = self.store.get_setting("extra_roots", "[]") or "[]"
        try:
            for value in json.loads(raw):
                roots.append(Path(str(value)))
        except (ValueError, TypeError):
            pass
        return roots

    def allowed_roots(self) -> list[Path]:
        roots = self.configured_roots()
        with self.store.connect() as conn:
            for row in conn.execute("SELECT DISTINCT folder FROM matches").fetchall():
                roots.append(Path(row[0]))
        out: list[Path] = []
        for root in roots:
            try:
                resolved = root.resolve()
            except OSError:
                continue
            if resolved not in out:
                out.append(resolved)
        return out

    def map_images(self) -> list[dict[str, Any]]:
        """Images in config/map_images with their saved calibration (settings)."""
        raw = self.store.get_setting("map_images", "[]") or "[]"
        try:
            saved = {str(i.get("file")): i for i in json.loads(raw) if isinstance(i, dict)}
        except (ValueError, TypeError):
            saved = {}
        out: list[dict[str, Any]] = []
        if MAP_IMAGE_DIR.is_dir():
            for f in sorted(MAP_IMAGE_DIR.iterdir()):
                if f.suffix.lower() in IMAGE_SUFFIXES and f.is_file():
                    entry = {"file": f.name, "map": "", "floor": "", "url": f"/mapimg/{f.name}"}
                    entry.update(saved.get(f.name, {}))
                    entry["url"] = f"/mapimg/{f.name}"
                    entry["calibrated"] = all(k in entry for k in ("x_left", "x_right", "y_top", "y_bottom"))
                    out.append(entry)
        return out

    def file_rooms(self) -> list[dict[str, Any]]:
        """Rooms from config/rooms/*.json (team-shared baseline)."""
        out: list[dict[str, Any]] = []
        if ROOMS_DIR.is_dir():
            for f in sorted(ROOMS_DIR.glob("*.json")):
                try:
                    data = json.loads(f.read_text(encoding="utf-8"))
                    for r in clean_rooms(data if isinstance(data, list) else data.get("items", [])):
                        r["source"] = f.name
                        out.append(r)
                except (OSError, ValueError, TypeError, AttributeError):
                    continue
        return out

    def all_rooms(self) -> list[dict[str, Any]]:
        """File rooms plus database rooms; a database room replaces a file room of the same map and name."""
        try:
            db = clean_rooms(json.loads(self.store.get_setting("rooms", "[]") or "[]"))
        except (ValueError, TypeError):
            db = []
        for r in db:
            r["source"] = "database"
        keys = {(r["map"].lower(), r["name"].lower()) for r in db}
        return [r for r in self.file_rooms() if (r["map"].lower(), r["name"].lower()) not in keys] + db

    def rooms(self) -> RoomIndex:
        return RoomIndex(self.all_rooms())

    def check_path(self, raw: str) -> Path:
        """Resolve a user-supplied folder and make sure it lies under an allowed root."""
        if not raw or "\x00" in raw:
            raise ApiError(400, "path missing")
        try:
            path = Path(raw).expanduser().resolve()
        except (OSError, RuntimeError) as exc:
            raise ApiError(400, f"invalid path: {exc}") from exc
        if not path.is_dir():
            raise ApiError(404, f"not a folder: {path}")
        for root in self.allowed_roots():
            if path == root or root in path.parents:
                return path
        raise ApiError(403, "folder is outside the allowed replay roots (add it under Settings first)")


Handler = Callable[["AppState", dict[str, str], dict[str, str], Any], Response]
_ROUTES: list[tuple[str, re.Pattern[str], Handler]] = []


def route(method: str, pattern: str) -> Callable[[Handler], Handler]:
    compiled = re.compile("^" + pattern + "$")

    def register(func: Handler) -> Handler:
        _ROUTES.append((method, compiled, func))
        return func

    return register


def _int(value: str | None, default: int | None = None, *, lo: int | None = None, hi: int | None = None) -> int | None:
    if value is None or value == "":
        return default
    try:
        number = int(value)
    except ValueError as exc:
        raise ApiError(400, f"not an integer: {value!r}") from exc
    if lo is not None:
        number = max(lo, number)
    if hi is not None:
        number = min(hi, number)
    return number


def _float(value: str | None) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except ValueError as exc:
        raise ApiError(400, f"not a number: {value!r}") from exc


# --- status / settings --------------------------------------------------------------


@route("GET", "/api/status")
def api_status(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    status = app.store.status()
    status["version"] = __version__
    status["import"] = app.job.progress.to_dict() if app.job else {"status": "idle"}
    status["import_running"] = bool(app.job and app.job.is_alive())
    status["event_types"] = app.store.event_type_counts()
    status["replay_roots"] = [str(r) for r in app.configured_roots()]
    return json_response(status)


@route("GET", "/api/settings")
def api_settings(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    code = app.latest_code_version()
    caps = resolve_capabilities(code, parser_kind="own").to_dict()
    return json_response(
        {
            "replay_root": app.config.paths.replay_root,
            "legacy_replay_root": app.legacy_root(),
            "code_version": code,
            "extra_roots": json.loads(app.store.get_setting("extra_roots", "[]") or "[]"),
            "allowed_roots": [str(r) for r in app.allowed_roots()],
            "data_dir": str(app.data_dir),
            "database": str(app.store.path),
            "version": __version__,
            "capabilities": caps["capabilities"],
            "build_note": caps.get("build_note"),
            "port_note": "The server binds to 127.0.0.1; replays are read locally only.",
            "tags": list(TAGS),
            "stats_tags": app.store.stats_tags(),
            "stats_matches": app.store.stats_matches(),
            "tracked_players": app.store.tracked_players(),
            "map_images": app.map_images(),
        }
    )


@route("PUT", "/api/settings")
def api_settings_put(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    if not isinstance(body, dict):
        raise ApiError(400, "object body expected")
    roots = body.get("extra_roots")
    if roots is not None:
        if not isinstance(roots, list) or not all(isinstance(r, str) for r in roots):
            raise ApiError(400, "extra_roots must be a list of folder paths")
        cleaned = []
        for raw in roots:
            path = Path(raw).expanduser()
            if not path.is_dir():
                raise ApiError(400, f"not a folder: {raw}")
            cleaned.append(str(path.resolve()))
        app.store.set_setting("extra_roots", json.dumps(cleaned))
    if "stats_tags" in body:
        tags = body["stats_tags"]
        if tags is not None and (not isinstance(tags, list) or not all(isinstance(t, str) and t in TAGS for t in tags)):
            raise ApiError(400, f"stats_tags must be a list of {', '.join(TAGS)} or null")
        app.store.set_setting("stats_tags", json.dumps(tags) if tags else "")
    if "stats_matches" in body:
        ids = body["stats_matches"]
        if ids is not None and (not isinstance(ids, list) or not all(isinstance(i, int) and not isinstance(i, bool) and i > 0 for i in ids)):
            raise ApiError(400, "stats_matches must be a list of match ids or null")
        app.store.set_setting("stats_matches", json.dumps(sorted(set(ids))) if ids else "")
    if "tracked_players" in body:
        names = body["tracked_players"]
        if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
            raise ApiError(400, "tracked_players must be a list of usernames")
        app.store.set_setting("tracked_players", json.dumps([n.strip()[:80] for n in names if n.strip()]))
    return api_settings(app, params, query, None)


# --- browse / import ----------------------------------------------------------------


def _folder_entry(path: Path) -> dict[str, Any]:
    recs = list(path.glob("*.rec"))
    try:
        subfolders = sum(1 for p in path.iterdir() if p.is_dir())
    except OSError:
        subfolders = 0
    return {"path": str(path), "name": path.name, "rec_files": len(recs), "subfolders": subfolders, "is_match": bool(recs)}


@route("GET", "/api/browse")
def api_browse(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    raw = query.get("path")
    if not raw:
        roots = [_folder_entry(r) for r in app.allowed_roots() if r.is_dir()]
        return json_response({"path": None, "entries": roots, "roots": True})
    path = app.check_path(raw)
    entries = []
    try:
        for child in sorted(path.iterdir()):
            if child.is_dir():
                entries.append(_folder_entry(child))
    except OSError as exc:
        raise ApiError(400, f"cannot list folder: {exc}") from exc
    known = app.store.existing_files()
    for entry in entries:
        if entry["is_match"]:
            files = list(Path(entry["path"]).glob("*.rec"))
            entry["imported_files"] = sum(1 for f in files if str(f) in known)
    return json_response({"path": str(path), "parent": str(path.parent), "entries": entries, "this": _folder_entry(path), "roots": False})


@route("POST", "/api/import")
def api_import(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    if not isinstance(body, dict) or not isinstance(body.get("folders"), list) or not body["folders"]:
        raise ApiError(400, "body must be {folders: [path, ...]}")
    folders = [app.check_path(str(raw)) for raw in body["folders"]]
    with app.lock:
        if app.job and app.job.is_alive():
            raise ApiError(409, "an import is already running")
        app.job = ImportJob(app.store, app.config, folders, force=bool(body.get("force")))
        app.job.start()
    return json_response({"started": True, "folders": [str(f) for f in folders], "matches": sum(len(match_folders(f)) for f in folders)}, 202)


@route("GET", "/api/import/status")
def api_import_status(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    if app.job is None:
        return json_response({"status": "idle", "running": False})
    data = app.job.progress.to_dict()
    data["running"] = app.job.is_alive()
    return json_response(data)


@route("POST", "/api/import/cancel")
def api_import_cancel(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    if app.job and app.job.is_alive():
        app.job.cancel()
        return json_response({"cancelled": True})
    return json_response({"cancelled": False, "reason": "no import running"})


# --- matches ---------------------------------------------------------------------


@route("GET", "/api/matches")
def api_matches(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    return json_response({"items": app.store.list_matches(map_name=query.get("map") or None, player=query.get("player") or None, q=query.get("q") or None, match_type=query.get("type") or None, tag=query.get("tag") or None)})


def _match(app: AppState, params: dict[str, str]) -> dict[str, Any]:
    match = app.store.get_match(int(params["id"]))
    if match is None:
        raise ApiError(404, "match not found")
    return match


@route("GET", r"/api/matches/(?P<id>\d+)")
def api_match(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    match = _match(app, params)
    match["notes"] = app.store.list_notes(match_pk=match["id"])
    match["event_types"] = app.store.event_type_counts(match["id"])
    return json_response(match)


@route("PATCH", r"/api/matches/(?P<id>\d+)")
def api_match_patch(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    match = _match(app, params)
    if not isinstance(body, dict) or not isinstance(body.get("tag"), str) or body["tag"] not in TAGS:
        raise ApiError(400, f"body must be {{tag: one of {', '.join(TAGS)}}}")
    app.store.set_tag(match["id"], body["tag"])
    return json_response({"id": match["id"], "tag": body["tag"]})


@route("DELETE", r"/api/matches/(?P<id>\d+)")
def api_match_delete(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    if app.job and app.job.is_alive():
        raise ApiError(409, "wait for the running import to finish")
    return json_response({"deleted": app.store.delete_match(int(params["id"]))})


@route("POST", r"/api/matches/(?P<id>\d+)/reanalyze")
def api_match_reanalyze(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    match = _match(app, params)
    folder = Path(match["folder"])
    if folder.is_dir() and any(folder.glob("*.rec")):
        with app.lock:
            if app.job and app.job.is_alive():
                raise ApiError(409, "an import is already running")
            app.job = ImportJob(app.store, app.config, [folder], force=True)
            app.job.start()
        return json_response({"started": True, "mode": "re-decode"}, 202)
    document, err = analysis_document(app.store, match["id"], app.config, folder)
    app.store.set_analysis(match["id"], document, err)
    return json_response({"started": False, "mode": "analysis-from-store", "error": err})


@route("GET", r"/api/matches/(?P<id>\d+)/analysis")
def api_match_analysis(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    match = _match(app, params)
    document = app.store.get_analysis(match["id"])
    if document is None:
        return json_response({"available": False, "error": match.get("analysis_error")})
    return json_response({"available": True, "document": document})


@route("GET", r"/api/matches/(?P<id>\d+)/protocol")
def api_match_protocol(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    match = _match(app, params)
    payloads = [p for p, _, _ in app.store.match_payloads(match["id"])]
    room_of = app.rooms().resolver(match.get("map_name"))
    return text_response(match_protocol(payloads, room_of), filename=f"protocol_{match['match_id']}.txt" if query.get("download") else None)


def _round_payload(app: AppState, params: dict[str, str]) -> tuple[dict[str, Any], dict[str, Any]]:
    match_pk, number = int(params["id"]), int(params["n"])
    payload = app.store.get_round_payload(match_pk, number)
    meta = app.store.get_round_meta(match_pk, number)
    if payload is None or meta is None:
        raise ApiError(404, "round not found")
    return payload, meta


@route("GET", r"/api/matches/(?P<id>\d+)/rounds/(?P<n>\d+)")
def api_round(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    payload, meta = _round_payload(app, params)
    if query.get("light"):
        payload = {k: v for k, v in payload.items() if k not in ("playerPositions", "destructionEvents", "shotEvents")}
    return json_response({"meta": meta, "payload": payload, "notes": app.store.list_notes(round_pk=meta["id"])})


@route("GET", r"/api/matches/(?P<id>\d+)/rounds/(?P<n>\d+)/protocol")
def api_round_protocol(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    payload, meta = _round_payload(app, params)
    room_of = app.rooms().resolver(meta.get("map_name"))
    if query.get("json"):
        return json_response({"lines": render_round(payload, room_of)})
    return text_response("\n".join(render_round(payload, room_of)) + "\n")


@route("GET", r"/api/matches/(?P<id>\d+)/rounds/(?P<n>\d+)/events")
def api_round_events(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    types = [t for t in (query.get("types") or "").split(",") if t]
    return json_response(app.store.events(match_pk=int(params["id"]), round_number=int(params["n"]), types=types or None, actor=query.get("actor") or None, limit=_int(query.get("limit"), 20000, lo=1, hi=50000), offset=0))


# --- events / players / maps --------------------------------------------------------


@route("GET", "/api/events")
def api_events(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    types = [t for t in (query.get("types") or "").split(",") if t]
    round_pks = [int(x) for x in (query.get("rounds") or "").split(",") if x.strip().isdigit()]
    result = app.store.events(
        match_pk=_int(query.get("match")), round_number=_int(query.get("round")), types=types or None, actor=query.get("actor") or None,
        limit=_int(query.get("limit"), 200, lo=1, hi=50000), offset=_int(query.get("offset"), 0, lo=0),
        map_name=query.get("map") or None, round_pks=round_pks or None,
    )
    rooms = app.rooms()
    if rooms:
        for e in result["items"]:
            e["room"] = rooms.at(e.get("map_name"), e["x"], e["y"], e.get("z")) if e.get("x") is not None else None
    return json_response(result)


# --- rooms (user-drawn polygons) -------------------------------------------------------


@route("GET", "/api/rooms")
def api_rooms(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    rooms = app.all_rooms()
    map_name = query.get("map")
    if map_name:
        rooms = [r for r in rooms if r["map"].lower() == map_name.lower()]
    return json_response({"items": rooms, "maps": sorted({r["map"] for r in app.all_rooms()}), "folder": str(ROOMS_DIR)})


@route("PUT", "/api/rooms")
def api_rooms_put(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    """Replace the rooms of one map (``{map, rooms: [...]}``) or the whole list (``{rooms: [...]}``)."""
    if not isinstance(body, dict) or not isinstance(body.get("rooms"), list):
        raise ApiError(400, "body must be {map?, rooms: [{name, points, z_min?, z_max?}]}")
    try:
        incoming = clean_rooms([{**r, "map": body.get("map") or r.get("map")} for r in body["rooms"] if isinstance(r, dict)])
    except ValueError as exc:
        raise ApiError(400, str(exc)) from exc
    try:
        current = clean_rooms(json.loads(app.store.get_setting("rooms", "[]") or "[]"))
    except (ValueError, TypeError):
        current = []
    kept = [] if not body.get("map") else [r for r in current if r["map"].lower() != str(body["map"]).lower()]
    merged = kept + incoming
    if len(merged) > 2000:
        raise ApiError(400, "too many rooms")
    app.store.set_setting("rooms", json.dumps(merged, ensure_ascii=False))
    return api_rooms(app, params, {"map": body.get("map") or ""}, None)


@route("POST", "/api/rooms/publish")
def api_rooms_publish(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    """Write the rooms of one map to config/rooms/<map>.json so the team can share them."""
    if not isinstance(body, dict) or not isinstance(body.get("map"), str) or not body["map"].strip():
        raise ApiError(400, "body must be {map}")
    map_name = body["map"].strip()
    rooms = [{k: v for k, v in r.items() if k != "source"} for r in app.all_rooms() if r["map"].lower() == map_name.lower()]
    if not rooms:
        raise ApiError(404, f"no rooms for {map_name}")
    slug = "".join(ch for ch in map_name.lower() if ch.isalnum() or ch in "-_") or "map"
    ROOMS_DIR.mkdir(parents=True, exist_ok=True)
    target = ROOMS_DIR / f"{slug}.json"
    target.write_text(json.dumps(rooms, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return json_response({"written": str(target), "rooms": len(rooms)})


@route("GET", "/api/rooms/coverage")
def api_rooms_coverage(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    """Share of stored position samples that fall into a room, per map (and per round)."""
    index = app.rooms()
    wanted = query.get("map")
    maps = [wanted] if wanted else sorted({r["map"] for r in app.all_rooms()})
    out = []
    with app.store.connect() as conn:
        for map_name in maps:
            if not index.rooms_for(map_name):
                out.append({"map": map_name, "rooms": 0, "samples": 0, "inside": 0, "pct": None, "rounds": []})
                continue
            rows = conn.execute(
                "SELECT p.round_pk, r.round_number, r.match_pk, p.x, p.y, p.z FROM positions p JOIN rounds r ON r.id = p.round_pk WHERE r.map_name = ? COLLATE NOCASE",
                (map_name,),
            ).fetchall()
            per_round: dict[int, list[int]] = {}
            inside = 0
            for rpk, number, mpk, x, y, z in rows:
                hit = index.at(map_name, x, y, z) is not None
                inside += hit
                cell = per_round.setdefault(rpk, [0, 0, number, mpk])
                cell[0] += hit
                cell[1] += 1
            rounds = sorted(({"round_pk": k, "round_number": v[2], "match_pk": v[3], "samples": v[1], "pct": round(100 * v[0] / v[1], 1) if v[1] else None} for k, v in per_round.items()), key=lambda r: (r["pct"] if r["pct"] is not None else -1))
            out.append({"map": map_name, "rooms": len(index.rooms_for(map_name)), "samples": len(rows), "inside": inside, "pct": round(100 * inside / len(rows), 1) if rows else None, "rounds": rounds[:15]})
    return json_response({"items": out})


# --- holes: wall hits -> hole events (derive/holes.py) ------------------------------------


def _holes_for(app: AppState, round_pks: list[int], limit: int = 20000) -> list[dict[str, Any]]:
    rooms = app.rooms()
    out: list[dict[str, Any]] = []
    with app.store.connect() as conn:
        for pk in round_pks:
            meta = conn.execute("SELECT r.round_number, r.match_pk, r.map_name FROM rounds r WHERE r.id = ?", (pk,)).fetchone()
            if meta is None:
                continue
            rows = conn.execute("SELECT t, x, y, z, actor, detail_json FROM events WHERE round_pk = ? AND type = 'wall_hit' AND actor IS NOT NULL AND t IS NOT NULL LIMIT ?", (pk, limit)).fetchall()
            hits = [{"t": r["t"], "x": r["x"], "y": r["y"], "z": r["z"], "username": r["actor"], "large": bool(json.loads(r["detail_json"] or "{}").get("large"))} for r in rows if r["x"] is not None]
            room_of = rooms.resolver(meta["map_name"])
            for hole in cluster_holes(hits):
                hole.update({"round_pk": pk, "round_number": meta["round_number"], "match_pk": meta["match_pk"], "map_name": meta["map_name"]})
                hole["rooms"] = rooms_around(room_of, hole["x"], hole["y"], hole["z"]) if room_of else []
                out.append(hole)
    return out


@route("GET", r"/api/matches/(?P<id>\d+)/rounds/(?P<n>\d+)/holes")
def api_round_holes(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    pk = app.store.round_pk(int(params["id"]), int(params["n"]))
    if pk is None:
        raise ApiError(404, "round not found")
    return json_response({"items": _holes_for(app, [pk])})


@route("GET", "/api/holes")
def api_holes(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    round_pks = [int(x) for x in (query.get("rounds") or "").split(",") if x.strip().isdigit()][:400]
    if not round_pks:
        raise ApiError(400, "rounds parameter required")
    return json_response({"items": _holes_for(app, round_pks)})


@route("GET", "/api/players")
def api_players(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    """Totals per player. ``scope=all`` ignores the statistics scope (tags and selected
    matches, Settings), ``tracked=1`` limits the list to the tracked players."""
    tags = None if query.get("scope") == "all" else app.store.stats_tags()
    match_ids = None if query.get("scope") == "all" else app.store.stats_matches()
    tracked = app.store.tracked_players()
    names = tracked if query.get("tracked") == "1" and tracked else None
    items = app.store.players(q=query.get("q") or None, tags=tags, match_ids=match_ids, usernames=names)
    for it in items:
        it["tracked"] = it["username"] in tracked
    return json_response({"items": items, "scope_tags": tags, "scope_matches": match_ids, "tracked_players": tracked})


@route("GET", r"/api/players/(?P<name>[^/]+)")
def api_player(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    from urllib.parse import unquote

    detail = app.store.player_detail(unquote(params["name"]))
    if detail is None:
        raise ApiError(404, "player not found")
    return json_response(detail)


@route("GET", "/api/mapimages")
def api_mapimages(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    return json_response({"items": app.map_images(), "folder": str(MAP_IMAGE_DIR)})


@route("PUT", "/api/mapimages")
def api_mapimages_put(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    """Save the calibration of one image (world coordinates of its edges)."""
    if not isinstance(body, dict) or not isinstance(body.get("file"), str):
        raise ApiError(400, "body must be {file, map, floor, x_left, x_right, y_top, y_bottom, z_min, z_max}")
    name = Path(body["file"]).name
    if Path(name).suffix.lower() not in IMAGE_SUFFIXES or not (MAP_IMAGE_DIR / name).is_file():
        raise ApiError(404, f"no such image in {MAP_IMAGE_DIR}: {name}")
    entry: dict[str, Any] = {"file": name, "map": str(body.get("map") or ""), "floor": str(body.get("floor") or "")}
    for key in ("x_left", "x_right", "y_top", "y_bottom", "z_min", "z_max"):
        value = body.get(key)
        if value is None or value == "":
            continue
        if not isinstance(value, (int, float)):
            raise ApiError(400, f"{key} must be a number")
        entry[key] = float(value)
    images = [i for i in app.map_images() if i["file"] != name]
    if body.get("delete"):
        app.store.set_setting("map_images", json.dumps(images))
    else:
        images.append(entry)
        app.store.set_setting("map_images", json.dumps(images))
    return json_response({"items": app.map_images()})


@route("GET", "/api/maps")
def api_maps(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    with app.store.connect() as conn:
        rows = conn.execute(
            "SELECT map_name, COUNT(*) AS rounds, COUNT(DISTINCT match_pk) AS matches, SUM(tracked_players) AS tracked, MIN(timestamp) AS first_ts, MAX(timestamp) AS last_ts FROM rounds WHERE map_name IS NOT NULL GROUP BY map_name ORDER BY rounds DESC"
        ).fetchall()
    return json_response({"items": [dict(r) for r in rows]})


@route("GET", "/api/rounds")
def api_rounds(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    map_name = query.get("map")
    if not map_name:
        raise ApiError(400, "map parameter required")
    rounds = app.store.rounds_for_map(map_name)
    with app.store.connect() as conn:
        for r in rounds:
            r["players"] = [dict(p) for p in conn.execute("SELECT username, side, operator FROM player_rounds WHERE round_pk = ? ORDER BY team_index, username", (r["id"],)).fetchall()]
            r["match_id"] = conn.execute("SELECT match_id FROM matches WHERE id = ?", (r["match_pk"],)).fetchone()[0]
    return json_response({"items": rounds})


@route("GET", "/api/positions")
def api_positions(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    round_pks = [int(x) for x in (query.get("rounds") or "").split(",") if x.strip().isdigit()]
    usernames = [u for u in (query.get("players") or "").split("|") if u]
    match_pk = _int(query.get("match"))
    if not round_pks and match_pk is None:
        raise ApiError(400, "rounds or match parameter required")
    t_min, t_max = _float(query.get("t_min")), _float(query.get("t_max"))
    limit = _int(query.get("limit"), 150000, lo=1, hi=400000)
    out: list[tuple[int, str, float, float, float, float]] = []
    if round_pks:
        for pk in round_pks[:400]:
            out.extend(app.store.positions(round_pk=pk, usernames=usernames or None, t_min=t_min, t_max=t_max, limit=limit - len(out)))
            if len(out) >= limit:
                break
    else:
        out = app.store.positions(match_pk=match_pk, usernames=usernames or None, t_min=t_min, t_max=t_max, limit=limit)
    sides: dict[int, dict[str, str | None]] = {}
    for pk in {row[0] for row in out}:
        sides[pk] = app.store.round_sides(pk)
    return json_response({"count": len(out), "truncated": len(out) >= limit, "samples": out, "sides": {str(k): v for k, v in sides.items()}})


# --- notes ----------------------------------------------------------------------------


@route("GET", "/api/notes")
def api_notes(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    notes = app.store.list_notes(match_pk=_int(query.get("match")), round_pk=_int(query.get("round_pk")))
    return json_response({"items": notes})


@route("POST", "/api/notes")
def api_notes_post(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    if not isinstance(body, dict) or not isinstance(body.get("text"), str) or not body["text"].strip():
        raise ApiError(400, "text required")
    match_pk = body.get("match_pk")
    if not isinstance(match_pk, int):
        raise ApiError(400, "match_pk required")
    round_pk = body.get("round_pk")
    if round_pk is not None and not isinstance(round_pk, int):
        raise ApiError(400, "round_pk must be an integer")
    category = str(body.get("category") or "note")[:40]
    note = app.store.add_note(match_pk, round_pk, body.get("t"), body.get("t_end"), body.get("username"), category, body["text"].strip()[:4000])
    return json_response(note, 201)


@route("PATCH", r"/api/notes/(?P<id>\d+)")
def api_notes_patch(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    if not isinstance(body, dict):
        raise ApiError(400, "object body expected")
    note = app.store.update_note(int(params["id"]), body)
    if note is None:
        raise ApiError(404, "note not found")
    return json_response(note)


@route("DELETE", r"/api/notes/(?P<id>\d+)")
def api_notes_delete(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    return json_response({"deleted": app.store.delete_note(int(params["id"]))})


# --- exports ----------------------------------------------------------------------------


@route("GET", r"/api/export/matches/(?P<id>\d+)/(?P<kind>json|csv|protocol|report)")
def api_export_match(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    match = _match(app, params)
    kind = params["kind"]
    stem = f"match_{match['match_id']}"
    if kind == "json":
        match["notes"] = app.store.list_notes(match_pk=match["id"])
        match["analysis"] = app.store.get_analysis(match["id"])
        return Response(200, json.dumps(match, ensure_ascii=False, indent=1).encode("utf-8"), headers={"Content-Disposition": f'attachment; filename="{stem}.json"'})
    if kind == "csv":
        return text_response(csv_text(match_player_rows(match), PLAYER_ROUND_COLUMNS), filename=f"{stem}_players.csv", content_type="text/csv; charset=utf-8")
    if kind == "protocol":
        return text_response(match_protocol([p for p, _, _ in app.store.match_payloads(match["id"])], app.rooms().resolver(match.get("map_name"))), filename=f"{stem}_protocol.txt")
    notes = app.store.list_notes(match_pk=match["id"])
    numbers = {r["id"]: r["round_number"] for r in match.get("round_list") or []}
    for n in notes:
        n["round_number"] = numbers.get(n.get("round_pk"))
    return text_response(match_report(match, notes), filename=f"{stem}_report.txt")


@route("GET", r"/api/export/matches/(?P<id>\d+)/rounds/(?P<n>\d+)/(?P<kind>json|csv|protocol|report)")
def api_export_round(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    payload, meta = _round_payload(app, params)
    kind = params["kind"]
    stem = f"round_{params['id']}_{int(params['n']) + 1}"
    if kind == "json":
        return Response(200, json.dumps({"meta": meta, "payload": payload}, ensure_ascii=False, indent=1).encode("utf-8"), headers={"Content-Disposition": f'attachment; filename="{stem}.json"'})
    if kind == "csv":
        events = app.store.events(match_pk=int(params["id"]), round_number=int(params["n"]), limit=50000)["items"]
        return text_response(csv_text(events, ["t", "seconds_remaining", "phase", "type", "actor", "target", "x", "y", "z", "value", "estimated", "detail"]), filename=f"{stem}_events.csv", content_type="text/csv; charset=utf-8")
    room_of = app.rooms().resolver(meta.get("map_name"))
    if kind == "protocol":
        return text_response("\n".join(render_round(payload, room_of)) + "\n", filename=f"{stem}_protocol.txt")
    return text_response(round_report(payload, app.store.list_notes(round_pk=meta["id"]), room_of), filename=f"{stem}_report.txt")


@route("GET", "/api/export/players.csv")
def api_export_players(app: AppState, params: dict[str, str], query: dict[str, str], body: Any) -> Response:
    tags = None if query.get("scope") == "all" else app.store.stats_tags()
    match_ids = None if query.get("scope") == "all" else app.store.stats_matches()
    return text_response(csv_text(app.store.players(tags=tags, match_ids=match_ids)), filename="players.csv", content_type="text/csv; charset=utf-8")


# --- server -----------------------------------------------------------------------------


class RequestHandler(BaseHTTPRequestHandler):
    app: AppState  # set on the class by `make_server`
    server_version = f"r6analytics/{__version__}"
    verbose = False

    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: D401 - quiet by default
        if self.verbose or (args and str(args[1:2] and args[1]).startswith(("4", "5"))):
            super().log_message(fmt, *args)

    def do_GET(self) -> None:  # noqa: N802
        self._handle("GET")

    def do_POST(self) -> None:  # noqa: N802
        self._handle("POST")

    def do_PUT(self) -> None:  # noqa: N802
        self._handle("PUT")

    def do_PATCH(self) -> None:  # noqa: N802
        self._handle("PATCH")

    def do_DELETE(self) -> None:  # noqa: N802
        self._handle("DELETE")

    def _read_body(self) -> Any:
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            raise ApiError(413, "body too large")
        if length == 0:
            return None
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise ApiError(400, f"invalid JSON body: {exc}") from exc

    def _handle(self, method: str) -> None:
        parts = urlsplit(self.path)
        path = parts.path
        query = {k: v[-1] for k, v in parse_qs(parts.query, keep_blank_values=True).items()}
        try:
            if path.startswith("/api/"):
                response = self._dispatch(method, path, query)
            elif method == "GET" and path.startswith("/mapimg/"):
                response = self._map_image(path[len("/mapimg/"):])
            elif method == "GET":
                response = self._static(path)
            else:
                response = error(405, "method not allowed")
        except ApiError as exc:
            response = error(exc.status, str(exc))
        except Exception as exc:  # noqa: BLE001 - never leak a traceback to a crash, report it
            traceback.print_exc()
            response = error(500, f"{type(exc).__name__}: {exc}")
        self._send(response)

    def _dispatch(self, method: str, path: str, query: dict[str, str]) -> Response:
        for route_method, pattern, handler in _ROUTES:
            match = pattern.match(path)
            if match and route_method == method:
                body = self._read_body() if method in ("POST", "PUT", "PATCH") else None
                return handler(self.app, match.groupdict(), query, body)
        for route_method, pattern, _ in _ROUTES:
            if pattern.match(path):
                return error(405, "method not allowed")
        return error(404, "unknown API route")

    def _map_image(self, name: str) -> Response:
        target = (MAP_IMAGE_DIR / Path(name).name).resolve()
        if not MAP_IMAGE_DIR.is_dir() or MAP_IMAGE_DIR.resolve() not in target.parents or not target.is_file() or target.suffix.lower() not in IMAGE_SUFFIXES:
            return error(404, "not found")
        return Response(200, target.read_bytes(), mimetypes.guess_type(str(target))[0] or "application/octet-stream", {"Cache-Control": "no-cache"})

    def _static(self, path: str) -> Response:
        rel = path.lstrip("/") or "index.html"
        target = (STATIC_DIR / rel).resolve()
        if STATIC_DIR.resolve() not in target.parents and target != STATIC_DIR.resolve():
            return error(404, "not found")
        if target.is_dir():
            target = target / "index.html"
        if not target.is_file():
            return error(404, "not found")
        content_type = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        if target.suffix in (".js", ".mjs"):
            content_type = "text/javascript; charset=utf-8"
        elif target.suffix == ".css":
            content_type = "text/css; charset=utf-8"
        elif target.suffix == ".html":
            content_type = "text/html; charset=utf-8"
        return Response(200, target.read_bytes(), content_type, {"Cache-Control": "no-cache"})

    def _send(self, response: Response) -> None:
        try:
            self.send_response(response.status)
            self.send_header("Content-Type", response.content_type)
            self.send_header("Content-Length", str(len(response.body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            for key, value in (response.headers or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(response.body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass  # the browser gave up on a long response (navigation); nothing to do


def make_server(app: AppState, host: str = "127.0.0.1", port: int = 8766, *, verbose: bool = False) -> ThreadingHTTPServer:
    mimetypes.add_type("text/javascript", ".js")
    handler = type("BoundHandler", (RequestHandler,), {"app": app, "verbose": verbose})
    server = ThreadingHTTPServer((host, port), handler)
    server.daemon_threads = True
    return server


__all__ = ["AppState", "make_server", "HTTPStatus"]
