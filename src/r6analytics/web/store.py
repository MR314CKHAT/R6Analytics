"""Local SQLite store for imported rounds (schema version 1).

One connection per request/thread (``Store.connect``), WAL journal, foreign keys
on. Round payloads are kept complete (gzip JSON) so the viewer, the protocol and
re-analysis never touch the replay file again; the normalized tables exist for
queries across matches (players, events, positions).
"""

from __future__ import annotations

import gzip
import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

SCHEMA_VERSION = 3

_SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS matches (
    id INTEGER PRIMARY KEY,
    match_id TEXT NOT NULL UNIQUE,
    folder TEXT NOT NULL,
    map_name TEXT, map_id INTEGER, match_type TEXT, game_version TEXT, code_version INTEGER,
    first_timestamp TEXT, last_timestamp TEXT,
    rounds INTEGER NOT NULL DEFAULT 0,
    team_names_json TEXT, final_scores_json TEXT,
    imported_at TEXT NOT NULL, decoder TEXT,
    analysis_json BLOB, analysis_error TEXT, analysis_at TEXT,
    tag TEXT
);
CREATE TABLE IF NOT EXISTS rounds (
    id INTEGER PRIMARY KEY,
    match_pk INTEGER NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    round_number INTEGER NOT NULL,
    filename TEXT NOT NULL, path TEXT NOT NULL, file_size INTEGER, file_mtime REAL,
    map_name TEXT, site TEXT, winner_team INTEGER, winner_side TEXT, win_condition TEXT,
    attack_team INTEGER, defense_team INTEGER,
    team_names_json TEXT, scores_json TEXT, starting_scores_json TEXT,
    end_seconds INTEGER, end_phase TEXT, end_elapsed REAL, duration_seconds REAL,
    kills INTEGER, planted INTEGER, disabled INTEGER, players INTEGER, tracked_players INTEGER,
    movement_clock_anchors INTEGER, movement_clock_usable INTEGER,
    site_x REAL, site_y REAL, site_z REAL,
    timestamp TEXT, quality_json TEXT, payload BLOB NOT NULL, decoded_at TEXT NOT NULL,
    UNIQUE(match_pk, round_number, filename)
);
CREATE TABLE IF NOT EXISTS player_rounds (
    id INTEGER PRIMARY KEY,
    round_pk INTEGER NOT NULL REFERENCES rounds(id) ON DELETE CASCADE,
    match_pk INTEGER NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    round_number INTEGER NOT NULL,
    username TEXT, profile_id TEXT, player_id TEXT, team_index INTEGER, side TEXT, operator TEXT,
    loadout_json TEXT, spawn TEXT, spawn_x REAL, spawn_y REAL, spawn_z REAL,
    kills INTEGER, deaths INTEGER, headshots INTEGER, assists INTEGER, score INTEGER,
    damage_dealt INTEGER, damage_dealt_ambiguous INTEGER, damage_taken INTEGER,
    shots INTEGER, wall_hits INTEGER, wall_hits_large INTEGER, gadgets_placed INTEGER, drones_deployed INTEGER,
    distance REAL, survived INTEGER, first_kill_t REAL, death_t REAL, downs INTEGER, revives INTEGER,
    sample_count INTEGER, has_track INTEGER, reinforcements_est INTEGER
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    round_pk INTEGER NOT NULL REFERENCES rounds(id) ON DELETE CASCADE,
    match_pk INTEGER NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    round_number INTEGER NOT NULL,
    t REAL, seconds_remaining INTEGER, phase TEXT, type TEXT NOT NULL,
    actor TEXT, target TEXT, x REAL, y REAL, z REAL, value REAL, estimated INTEGER NOT NULL DEFAULT 0,
    detail_json TEXT
);
CREATE TABLE IF NOT EXISTS positions (
    round_pk INTEGER NOT NULL REFERENCES rounds(id) ON DELETE CASCADE,
    match_pk INTEGER NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    username TEXT NOT NULL, t REAL NOT NULL, x REAL NOT NULL, y REAL NOT NULL, z REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY,
    match_pk INTEGER NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    round_pk INTEGER REFERENCES rounds(id) ON DELETE CASCADE,
    t REAL, t_end REAL, username TEXT, category TEXT NOT NULL DEFAULT 'note',
    text TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS imports (
    id INTEGER PRIMARY KEY,
    started_at TEXT NOT NULL, finished_at TEXT, folder TEXT NOT NULL, status TEXT NOT NULL,
    files_total INTEGER NOT NULL DEFAULT 0, files_done INTEGER NOT NULL DEFAULT 0,
    files_skipped INTEGER NOT NULL DEFAULT 0, errors_json TEXT NOT NULL DEFAULT '[]'
);
CREATE INDEX IF NOT EXISTS idx_rounds_match ON rounds(match_pk, round_number);
CREATE INDEX IF NOT EXISTS idx_player_rounds_user ON player_rounds(username);
CREATE INDEX IF NOT EXISTS idx_player_rounds_round ON player_rounds(round_pk);
CREATE INDEX IF NOT EXISTS idx_events_round ON events(round_pk, type);
CREATE INDEX IF NOT EXISTS idx_events_match ON events(match_pk, type);
CREATE INDEX IF NOT EXISTS idx_events_actor ON events(actor, type);
CREATE INDEX IF NOT EXISTS idx_positions_round ON positions(round_pk, username, t);
CREATE INDEX IF NOT EXISTS idx_notes_round ON notes(round_pk);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def pack(obj: Any) -> bytes:
    return gzip.compress(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), compresslevel=6)


def unpack(blob: bytes | None) -> Any:
    if blob is None:
        return None
    return json.loads(gzip.decompress(blob).decode("utf-8"))


TAGS = ("ranked", "scrim", "official", "custom", "casual", "other")


def default_tag(match_type: str | None) -> str:
    """Tag a match gets at import from its playlist (the user can change it)."""
    name = (match_type or "").lower()
    if "ranked" in name:
        return "ranked"
    if "custom" in name:
        return "custom"
    if name in ("standard", "quickmatch", "quick match", "casual", "unranked"):
        return "casual"
    return "other"


TRADE_WINDOW = 5.0  # seconds, the owner's rule (docs/DATA_MODEL.md)


def player_totals(rows: list[dict[str, Any]], kills: dict[int, list[dict[str, Any]]], objective: dict[int, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Aggregate player-round rows into per-player totals.

    Besides the plain sums, every round contributes: entry kill / entry death
    (the round's first kill), plants and defuses (completed), traded deaths (a
    teammate killed the killer within TRADE_WINDOW seconds, kill-feed clock) and
    KOST (round with a kill, an objective, survival or a traded death).
    """
    by_round: dict[int, list[dict[str, Any]]] = {}
    for r in rows:
        by_round.setdefault(r["round_pk"], []).append(r)
    totals: dict[str, dict[str, Any]] = {}
    sums = ("kills", "deaths", "headshots", "assists", "score", "damage_dealt", "damage_dealt_ambiguous", "damage_taken", "shots", "wall_hits", "gadgets_placed", "drones_deployed", "survived", "has_track", "distance", "downs", "revives", "reinforcements_est")

    def bucket(name: str, profile_id: str | None) -> dict[str, Any]:
        t = totals.get(name)
        if t is None:
            t = {"username": name, "profile_id": profile_id, "rounds": 0, "matches": set(), "wins": 0, "rounds_with_result": 0, "entry_kills": 0, "entry_deaths": 0, "plants": 0, "defuses": 0, "traded": 0, "kost": 0, "operators": {}, "sides": {}}
            t.update({k: 0 for k in sums})
            totals[name] = t
        if profile_id and not t["profile_id"]:
            t["profile_id"] = profile_id
        return t

    for round_pk, members in by_round.items():
        feed = kills.get(round_pk, [])
        first = feed[0] if feed else None
        team_of = {m["username"]: m["team_index"] for m in members}
        killer_of: dict[str, tuple[str | None, float | None]] = {}
        for k in feed:
            if k["target"]:
                killer_of.setdefault(k["target"], (k["actor"], k["t"]))
        traded: set[str] = set()
        for victim, (killer, t_death) in killer_of.items():
            if killer is None or t_death is None:
                continue
            for k in feed:
                if k["target"] == killer and k["t"] is not None and 0 <= k["t"] - t_death <= TRADE_WINDOW and team_of.get(k["actor"]) == team_of.get(victim) and k["actor"] != victim:
                    traded.add(victim)
                    break
        obj = objective.get(round_pk, [])
        for m in members:
            name = m["username"]
            t = bucket(name, m.get("profile_id"))
            t["rounds"] += 1
            t["matches"].add(m["match_pk"])
            for k in sums:
                t[k] += m.get(k) or 0
            if m.get("winner_side"):
                t["rounds_with_result"] += 1
                if m["winner_side"] == m.get("side"):
                    t["wins"] += 1
            if first is not None:
                if first["actor"] == name:
                    t["entry_kills"] += 1
                if first["target"] == name:
                    t["entry_deaths"] += 1
            plants = sum(1 for o in obj if o["actor"] == name and o["type"] == "plant_complete")
            defuses = sum(1 for o in obj if o["actor"] == name and o["type"] == "disable_complete")
            t["plants"] += plants
            t["defuses"] += defuses
            was_traded = name in traded
            if was_traded:
                t["traded"] += 1
            if (m.get("kills") or 0) > 0 or plants or defuses or (m.get("survived") or 0) or was_traded:
                t["kost"] += 1
            if m.get("operator"):
                t["operators"][m["operator"]] = t["operators"].get(m["operator"], 0) + 1
            if m.get("side"):
                t["sides"][m["side"]] = t["sides"].get(m["side"], 0) + 1
    out = []
    for t in totals.values():
        t["matches"] = len(t["matches"])
        t["tracked_rounds"] = t.pop("has_track")
        t["operators"] = ",".join(k for k, _ in sorted(t["operators"].items(), key=lambda kv: -kv[1]))
        t["sides"] = ",".join(sorted(t["sides"]))
        out.append(t)
    out.sort(key=lambda t: (-t["rounds"], -t["kills"]))
    return out


class Store:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._write_lock = threading.Lock()
        with self.connect() as conn:
            conn.executescript(_SCHEMA)
            row = conn.execute("SELECT version FROM schema_version").fetchone()
            if row is None:
                conn.execute("INSERT INTO schema_version(version) VALUES (?)", (SCHEMA_VERSION,))
            elif row[0] < SCHEMA_VERSION:
                self._migrate(conn, int(row[0]))
            elif row[0] > SCHEMA_VERSION:
                raise RuntimeError(f"database schema {row[0]} is newer than this build ({SCHEMA_VERSION}): {self.path}")

    def _migrate(self, conn: sqlite3.Connection, version: int) -> None:
        """Forward-only migrations; each step is idempotent on a half-applied schema."""
        if version < 2:
            cols = {r[1] for r in conn.execute("PRAGMA table_info(matches)").fetchall()}
            if "tag" not in cols:
                conn.execute("ALTER TABLE matches ADD COLUMN tag TEXT")
            for row in conn.execute("SELECT id, match_type FROM matches WHERE tag IS NULL").fetchall():
                conn.execute("UPDATE matches SET tag = ? WHERE id = ?", (default_tag(row[1]), row[0]))
        if version < 3:
            cols = {r[1] for r in conn.execute("PRAGMA table_info(player_rounds)").fetchall()}
            if "reinforcements_est" not in cols:
                conn.execute("ALTER TABLE player_rounds ADD COLUMN reinforcements_est INTEGER")
        conn.execute("UPDATE schema_version SET version = ?", (SCHEMA_VERSION,))

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=60, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    # --- settings ----------------------------------------------------------------
    def get_setting(self, key: str, default: str | None = None) -> str | None:
        with self.connect() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row[0] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self._write_lock, self.connect() as conn:
            conn.execute("INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))

    # --- matches / rounds ----------------------------------------------------------
    def existing_files(self) -> dict[str, tuple[int | None, float | None]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT path, file_size, file_mtime FROM rounds").fetchall()
        return {r["path"]: (r["file_size"], r["file_mtime"]) for r in rows}

    def upsert_match(self, conn: sqlite3.Connection, match_id: str, folder: str, summary: dict[str, Any], decoder: str) -> int:
        row = conn.execute("SELECT id FROM matches WHERE match_id = ?", (match_id,)).fetchone()
        if row:
            conn.execute(
                "UPDATE matches SET folder = ?, map_name = COALESCE(map_name, ?), map_id = COALESCE(map_id, ?), match_type = COALESCE(match_type, ?), "
                "game_version = COALESCE(game_version, ?), code_version = COALESCE(code_version, ?), decoder = ? WHERE id = ?",
                (folder, summary.get("map_name"), summary.get("map_id"), summary.get("match_type"), summary.get("game_version"), summary.get("code_version"), decoder, row["id"]),
            )
            return int(row["id"])
        cur = conn.execute(
            "INSERT INTO matches(match_id, folder, map_name, map_id, match_type, game_version, code_version, imported_at, decoder, team_names_json, tag) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (match_id, folder, summary.get("map_name"), summary.get("map_id"), summary.get("match_type"), summary.get("game_version"),
             summary.get("code_version"), now_iso(), decoder, json.dumps(summary.get("team_names")), default_tag(summary.get("match_type"))),
        )
        return int(cur.lastrowid)

    def set_tag(self, match_pk: int, tag: str) -> bool:
        with self._write_lock, self.connect() as conn:
            return conn.execute("UPDATE matches SET tag = ? WHERE id = ?", (tag, match_pk)).rowcount > 0

    # --- scope: which matches count for the aggregate statistics -----------------
    def stats_tags(self) -> list[str] | None:
        """Tags included in the aggregate statistics (None = every match)."""
        raw = self.get_setting("stats_tags")
        if not raw:
            return None
        try:
            tags = [str(t) for t in json.loads(raw)]
        except (ValueError, TypeError):
            return None
        return tags or None

    def stats_matches(self) -> list[int] | None:
        """Match ids the aggregate statistics are limited to (None = no limit)."""
        raw = self.get_setting("stats_matches")
        if not raw:
            return None
        try:
            ids = [int(i) for i in json.loads(raw)]
        except (ValueError, TypeError):
            return None
        return ids or None

    def tracked_players(self) -> list[str]:
        raw = self.get_setting("tracked_players", "[]") or "[]"
        try:
            return [str(u) for u in json.loads(raw)]
        except (ValueError, TypeError):
            return []

    def _scope_clause(self, tags: list[str] | None, match_ids: list[int] | None = None, alias: str = "m") -> tuple[str, list[Any]]:
        """Both filters apply: the match's tag must be in *tags* (if any) AND its id in *match_ids* (if any)."""
        clause, args = "", []
        if tags:
            clause += f" AND {alias}.tag IN (" + ",".join("?" * len(tags)) + ")"
            args.extend(tags)
        if match_ids:
            clause += f" AND {alias}.id IN (" + ",".join("?" * len(match_ids)) + ")"
            args.extend(int(i) for i in match_ids)
        return clause, args

    def replace_round(
        self,
        conn: sqlite3.Connection,
        match_pk: int,
        summary: dict[str, Any],
        payload: dict[str, Any],
        *,
        path: str,
        filename: str,
        file_size: int | None,
        file_mtime: float | None,
        quality: Iterable[str],
        player_rows: list[dict[str, Any]],
        event_rows: list[dict[str, Any]],
        position_rows: list[tuple[str, float, float, float, float]],
    ) -> int:
        old = conn.execute("SELECT id FROM rounds WHERE match_pk = ? AND round_number = ? AND filename = ?", (match_pk, summary["round_number"], filename)).fetchone()
        saved_notes = []
        if old is not None:
            # a re-decode must not lose the user's notes and markers (ON DELETE CASCADE)
            saved_notes = [dict(r) for r in conn.execute("SELECT t, t_end, username, category, text, created_at, updated_at FROM notes WHERE round_pk = ?", (old["id"],)).fetchall()]
        conn.execute("DELETE FROM rounds WHERE match_pk = ? AND round_number = ? AND filename = ?", (match_pk, summary["round_number"], filename))
        cur = conn.execute(
            "INSERT INTO rounds(match_pk, round_number, filename, path, file_size, file_mtime, map_name, site, winner_team, winner_side, win_condition, "
            "attack_team, defense_team, team_names_json, scores_json, starting_scores_json, end_seconds, end_phase, end_elapsed, duration_seconds, "
            "kills, planted, disabled, players, tracked_players, movement_clock_anchors, movement_clock_usable, site_x, site_y, site_z, timestamp, quality_json, payload, decoded_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                match_pk, summary["round_number"], filename, path, file_size, file_mtime, summary.get("map_name"), summary.get("site"),
                summary.get("winner_team"), summary.get("winner_side"), summary.get("win_condition"), summary.get("attack_team"), summary.get("defense_team"),
                json.dumps(summary.get("team_names")), json.dumps(summary.get("scores")), json.dumps(summary.get("starting_scores")),
                summary.get("end_seconds"), summary.get("end_phase"), summary.get("end_elapsed"), summary.get("duration_seconds"),
                summary.get("kills"), int(bool(summary.get("planted"))), int(bool(summary.get("disabled"))), summary.get("players"), summary.get("tracked_players"),
                summary.get("movement_clock_anchors"), int(bool(summary.get("movement_clock_usable"))), summary.get("site_x"), summary.get("site_y"), summary.get("site_z"),
                summary.get("timestamp"), json.dumps(list(quality), ensure_ascii=False), pack(payload), now_iso(),
            ),
        )
        round_pk = int(cur.lastrowid)
        number = summary["round_number"]
        for n in saved_notes:
            conn.execute(
                "INSERT INTO notes(match_pk, round_pk, t, t_end, username, category, text, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (match_pk, round_pk, n["t"], n["t_end"], n["username"], n["category"], n["text"], n["created_at"], n["updated_at"]),
            )
        conn.executemany(
            "INSERT INTO player_rounds(round_pk, match_pk, round_number, username, profile_id, player_id, team_index, side, operator, loadout_json, spawn, spawn_x, spawn_y, spawn_z, "
            "kills, deaths, headshots, assists, score, damage_dealt, damage_dealt_ambiguous, damage_taken, shots, wall_hits, wall_hits_large, gadgets_placed, drones_deployed, "
            "distance, survived, first_kill_t, death_t, downs, revives, sample_count, has_track, reinforcements_est) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [
                (
                    round_pk, match_pk, number, r["username"], r["profile_id"], r["player_id"], r["team_index"], r["side"], r["operator"], r["loadout_json"], r["spawn"],
                    r["spawn_x"], r["spawn_y"], r["spawn_z"], r["kills"], r["deaths"], r["headshots"], r["assists"], r["score"], r["damage_dealt"], r["damage_dealt_ambiguous"],
                    r["damage_taken"], r["shots"], r["wall_hits"], r["wall_hits_large"], r["gadgets_placed"], r["drones_deployed"], r["distance"], r["survived"],
                    r["first_kill_t"], r["death_t"], r["downs"], r["revives"], r["sample_count"], r["has_track"], r.get("reinforcements_est"),
                )
                for r in player_rows
            ],
        )
        conn.executemany(
            "INSERT INTO events(round_pk, match_pk, round_number, t, seconds_remaining, phase, type, actor, target, x, y, z, value, estimated, detail_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [
                (round_pk, match_pk, number, e["t"], e["seconds_remaining"], e["phase"], e["type"], e["actor"], e["target"], e["x"], e["y"], e["z"], e["value"], e["estimated"], e["detail_json"])
                for e in event_rows
            ],
        )
        conn.executemany(
            "INSERT INTO positions(round_pk, match_pk, username, t, x, y, z) VALUES (?,?,?,?,?,?,?)",
            [(round_pk, match_pk, u, t, x, y, z) for u, t, x, y, z in position_rows],
        )
        return round_pk

    def finish_match(self, conn: sqlite3.Connection, match_pk: int) -> None:
        rows = conn.execute("SELECT timestamp, team_names_json, scores_json FROM rounds WHERE match_pk = ? ORDER BY round_number", (match_pk,)).fetchall()
        stamps = [r["timestamp"] for r in rows if r["timestamp"]]
        final_scores = rows[-1]["scores_json"] if rows else None
        names = rows[0]["team_names_json"] if rows else None
        conn.execute(
            "UPDATE matches SET rounds = ?, first_timestamp = ?, last_timestamp = ?, final_scores_json = ?, team_names_json = COALESCE(?, team_names_json) WHERE id = ?",
            (len(rows), min(stamps) if stamps else None, max(stamps) if stamps else None, final_scores, names, match_pk),
        )

    def set_analysis(self, match_pk: int, document: dict[str, Any] | None, error: str | None) -> None:
        with self._write_lock, self.connect() as conn:
            conn.execute(
                "UPDATE matches SET analysis_json = ?, analysis_error = ?, analysis_at = ? WHERE id = ?",
                (pack(document) if document is not None else None, error, now_iso(), match_pk),
            )

    def delete_match(self, match_pk: int) -> bool:
        with self._write_lock, self.connect() as conn:
            cur = conn.execute("DELETE FROM matches WHERE id = ?", (match_pk,))
            return cur.rowcount > 0

    # --- queries --------------------------------------------------------------------
    def status(self) -> dict[str, Any]:
        with self.connect() as conn:
            matches = conn.execute("SELECT COUNT(*) FROM matches").fetchone()[0]
            rounds = conn.execute("SELECT COUNT(*) FROM rounds").fetchone()[0]
            players = conn.execute("SELECT COUNT(DISTINCT username) FROM player_rounds WHERE username IS NOT NULL").fetchone()[0]
            maps = conn.execute("SELECT COUNT(DISTINCT map_name) FROM rounds WHERE map_name IS NOT NULL").fetchone()[0]
            events = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
            positions = conn.execute("SELECT COUNT(*) FROM positions").fetchone()[0]
            notes = conn.execute("SELECT COUNT(*) FROM notes").fetchone()[0]
            last = conn.execute("SELECT * FROM imports ORDER BY id DESC LIMIT 5").fetchall()
        return {
            "matches": matches, "rounds": rounds, "players": players, "maps": maps, "events": events, "positions": positions, "notes": notes,
            "recent_imports": [dict(r) for r in last], "database": str(self.path), "schema_version": SCHEMA_VERSION,
        }

    def list_matches(self, *, map_name: str | None = None, player: str | None = None, q: str | None = None, match_type: str | None = None, tag: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT m.id, m.match_id, m.folder, m.map_name, m.match_type, m.game_version, m.rounds, m.first_timestamp, m.last_timestamp, m.team_names_json, m.final_scores_json, m.imported_at, m.analysis_error, m.tag, (m.analysis_json IS NOT NULL) AS has_analysis FROM matches m"
        where: list[str] = []
        args: list[Any] = []
        if map_name:
            where.append("m.map_name = ?")
            args.append(map_name)
        if match_type:
            where.append("m.match_type = ?")
            args.append(match_type)
        if tag:
            where.append("m.tag = ?")
            args.append(tag)
        if player:
            where.append("m.id IN (SELECT match_pk FROM player_rounds WHERE username LIKE ?)")
            args.append(f"%{player}%")
        if q:
            where.append("(m.map_name LIKE ? OR m.folder LIKE ? OR m.match_id LIKE ? OR m.id IN (SELECT match_pk FROM player_rounds WHERE username LIKE ?))")
            args.extend([f"%{q}%"] * 4)
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY COALESCE(m.first_timestamp, m.imported_at) DESC"
        with self.connect() as conn:
            rows = conn.execute(sql, args).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["team_names"] = json.loads(d.pop("team_names_json") or "null")
                d["final_scores"] = json.loads(d.pop("final_scores_json") or "null")
                d["players"] = [x[0] for x in conn.execute("SELECT DISTINCT username FROM player_rounds WHERE match_pk = ? AND username IS NOT NULL ORDER BY username", (r["id"],)).fetchall()]
                d["quality_notes"] = conn.execute("SELECT COUNT(*) FROM rounds WHERE match_pk = ? AND quality_json != '[]'", (r["id"],)).fetchone()[0]
                out.append(d)
        return out

    def get_match(self, match_pk: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            m = conn.execute("SELECT id, match_id, folder, map_name, map_id, match_type, game_version, code_version, rounds, first_timestamp, last_timestamp, team_names_json, final_scores_json, imported_at, decoder, analysis_error, analysis_at, tag, (analysis_json IS NOT NULL) AS has_analysis FROM matches WHERE id = ?", (match_pk,)).fetchone()
            if m is None:
                return None
            out = dict(m)
            out["team_names"] = json.loads(out.pop("team_names_json") or "null")
            out["final_scores"] = json.loads(out.pop("final_scores_json") or "null")
            rounds = conn.execute(
                "SELECT id, round_number, filename, map_name, site, winner_team, winner_side, win_condition, attack_team, defense_team, team_names_json, scores_json, starting_scores_json, end_seconds, end_phase, end_elapsed, duration_seconds, kills, planted, disabled, players AS player_count, tracked_players, movement_clock_anchors, movement_clock_usable, site_x, site_y, site_z, timestamp, quality_json, decoded_at FROM rounds WHERE match_pk = ? ORDER BY round_number, filename",
                (match_pk,),
            ).fetchall()
            out["round_list"] = []
            for r in rounds:
                d = dict(r)
                for key in ("team_names_json", "scores_json", "starting_scores_json", "quality_json"):
                    d[key[:-5]] = json.loads(d.pop(key) or "null")
                d["players"] = [dict(p) for p in conn.execute("SELECT username, profile_id, team_index, side, operator, loadout_json, spawn, kills, deaths, headshots, assists, score, damage_dealt, damage_dealt_ambiguous, damage_taken, shots, wall_hits, wall_hits_large, gadgets_placed, drones_deployed, distance, survived, first_kill_t, death_t, downs, revives, sample_count, has_track, reinforcements_est FROM player_rounds WHERE round_pk = ? ORDER BY team_index, username", (r["id"],)).fetchall()]
                for p in d["players"]:
                    p["loadout"] = json.loads(p.pop("loadout_json") or "{}")
                out["round_list"].append(d)
            out["players"] = [dict(p) for p in conn.execute(
                "SELECT username, MAX(profile_id) AS profile_id, COUNT(*) AS rounds, SUM(kills) AS kills, SUM(deaths) AS deaths, SUM(headshots) AS headshots, SUM(damage_dealt) AS damage_dealt, SUM(damage_taken) AS damage_taken, SUM(shots) AS shots, SUM(wall_hits) AS wall_hits, SUM(survived) AS survived, GROUP_CONCAT(DISTINCT operator) AS operators, GROUP_CONCAT(DISTINCT side) AS sides "
                "FROM player_rounds WHERE match_pk = ? AND username IS NOT NULL GROUP BY username ORDER BY kills DESC", (match_pk,)).fetchall()]
        return out

    def round_pk(self, match_pk: int, round_number: int) -> int | None:
        with self.connect() as conn:
            row = conn.execute("SELECT id FROM rounds WHERE match_pk = ? AND round_number = ? ORDER BY id LIMIT 1", (match_pk, round_number)).fetchone()
        return int(row[0]) if row else None

    def get_round_payload(self, match_pk: int, round_number: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT payload FROM rounds WHERE match_pk = ? AND round_number = ? ORDER BY id LIMIT 1", (match_pk, round_number)).fetchone()
        return unpack(row[0]) if row else None

    def get_round_meta(self, match_pk: int, round_number: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT id, round_number, filename, path, map_name, site, winner_side, win_condition, attack_team, defense_team, end_elapsed, duration_seconds, planted, site_x, site_y, site_z, quality_json FROM rounds WHERE match_pk = ? AND round_number = ? ORDER BY id LIMIT 1", (match_pk, round_number)).fetchone()
        if row is None:
            return None
        d = dict(row)
        d["quality"] = json.loads(d.pop("quality_json") or "[]")
        return d

    def match_payloads(self, match_pk: int) -> list[tuple[dict[str, Any], str, tuple[str, ...]]]:
        """(payload, path, quality) of every round, in round order."""
        with self.connect() as conn:
            rows = conn.execute("SELECT payload, path, quality_json FROM rounds WHERE match_pk = ? ORDER BY round_number, filename", (match_pk,)).fetchall()
        return [(unpack(r["payload"]), r["path"], tuple(json.loads(r["quality_json"] or "[]"))) for r in rows]

    def get_analysis(self, match_pk: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT analysis_json FROM matches WHERE id = ?", (match_pk,)).fetchone()
        return unpack(row[0]) if row and row[0] is not None else None

    def events(
        self, *, match_pk: int | None = None, round_number: int | None = None, types: list[str] | None = None,
        actor: str | None = None, limit: int = 500, offset: int = 0, map_name: str | None = None, round_pks: list[int] | None = None,
    ) -> dict[str, Any]:
        where: list[str] = []
        args: list[Any] = []
        if match_pk is not None:
            where.append("e.match_pk = ?")
            args.append(match_pk)
        if round_number is not None:
            where.append("e.round_number = ?")
            args.append(round_number)
        if map_name:
            where.append("e.round_pk IN (SELECT id FROM rounds WHERE map_name = ?)")
            args.append(map_name)
        if round_pks:
            where.append("e.round_pk IN (" + ",".join("?" * len(round_pks)) + ")")
            args.extend(round_pks)
        if types:
            where.append("e.type IN (" + ",".join("?" * len(types)) + ")")
            args.extend(types)
        if actor:
            where.append("(e.actor = ? OR e.target = ?)")
            args.extend([actor, actor])
        clause = (" WHERE " + " AND ".join(where)) if where else ""
        with self.connect() as conn:
            total = conn.execute(f"SELECT COUNT(*) FROM events e{clause}", args).fetchone()[0]
            rows = conn.execute(
                f"SELECT e.id, e.match_pk, e.round_pk, e.round_number, e.t, e.seconds_remaining, e.phase, e.type, e.actor, e.target, e.x, e.y, e.z, e.value, e.estimated, e.detail_json, m.map_name FROM events e JOIN matches m ON m.id = e.match_pk{clause} ORDER BY e.match_pk, e.round_number, CASE WHEN e.t IS NULL THEN 1 ELSE 0 END, e.t, e.id LIMIT ? OFFSET ?",
                args + [limit, offset],
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["detail"] = json.loads(d.pop("detail_json") or "{}")
            out.append(d)
        return {"total": total, "items": out, "limit": limit, "offset": offset}

    def event_type_counts(self, match_pk: int | None = None) -> dict[str, int]:
        with self.connect() as conn:
            if match_pk is None:
                rows = conn.execute("SELECT type, COUNT(*) FROM events GROUP BY type").fetchall()
            else:
                rows = conn.execute("SELECT type, COUNT(*) FROM events WHERE match_pk = ? GROUP BY type", (match_pk,)).fetchall()
        return {r[0]: r[1] for r in rows}

    def players(
        self, *, q: str | None = None, tags: list[str] | None = None, match_ids: list[int] | None = None, usernames: list[str] | None = None
    ) -> list[dict[str, Any]]:
        """Totals per username over the matches in scope (see ``player_totals``)."""
        clause, args = self._scope_clause(tags, match_ids)
        sql = (
            "SELECT pr.*, r.winner_side, r.planted, r.disabled FROM player_rounds pr JOIN matches m ON m.id = pr.match_pk "
            "JOIN rounds r ON r.id = pr.round_pk WHERE pr.username IS NOT NULL" + clause
        )
        if q:
            sql += " AND pr.username LIKE ?"
            args.append(f"%{q}%")
        if usernames:
            sql += " AND pr.username IN (" + ",".join("?" * len(usernames)) + ")"
            args.extend(usernames)
        with self.connect() as conn:
            rows = [dict(r) for r in conn.execute(sql, args).fetchall()]
            round_pks = sorted({r["round_pk"] for r in rows})
            kills = self._kill_rows(conn, round_pks)
            objective = self._objective_rows(conn, round_pks)
        return player_totals(rows, kills, objective)

    def _kill_rows(self, conn: sqlite3.Connection, round_pks: list[int]) -> dict[int, list[dict[str, Any]]]:
        out: dict[int, list[dict[str, Any]]] = {}
        for chunk in (round_pks[i:i + 500] for i in range(0, len(round_pks), 500)):
            q = "SELECT round_pk, t, actor, target FROM events WHERE type = 'kill' AND round_pk IN (" + ",".join("?" * len(chunk)) + ") ORDER BY round_pk, CASE WHEN t IS NULL THEN 1 ELSE 0 END, t, id"
            for r in conn.execute(q, chunk).fetchall():
                out.setdefault(r["round_pk"], []).append(dict(r))
        return out

    def _objective_rows(self, conn: sqlite3.Connection, round_pks: list[int]) -> dict[int, list[dict[str, Any]]]:
        out: dict[int, list[dict[str, Any]]] = {}
        for chunk in (round_pks[i:i + 500] for i in range(0, len(round_pks), 500)):
            q = "SELECT round_pk, type, actor FROM events WHERE type IN ('plant_complete', 'disable_complete') AND round_pk IN (" + ",".join("?" * len(chunk)) + ")"
            for r in conn.execute(q, chunk).fetchall():
                out.setdefault(r["round_pk"], []).append(dict(r))
        return out

    def player_detail(self, username: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT pr.*, r.map_name, r.site, r.winner_side, r.win_condition, r.timestamp, m.match_id, m.folder, m.tag FROM player_rounds pr JOIN rounds r ON r.id = pr.round_pk JOIN matches m ON m.id = pr.match_pk WHERE pr.username = ? ORDER BY r.timestamp, pr.round_number",
                (username,),
            ).fetchall()
        if not rows:
            return None
        out = []
        for r in rows:
            d = dict(r)
            d["loadout"] = json.loads(d.pop("loadout_json") or "{}")
            out.append(d)
        return {"username": username, "rounds": out}

    def positions(self, *, round_pk: int | None = None, match_pk: int | None = None, usernames: list[str] | None = None, t_min: float | None = None, t_max: float | None = None, limit: int = 200000) -> list[tuple[int, str, float, float, float, float]]:
        where: list[str] = []
        args: list[Any] = []
        if round_pk is not None:
            where.append("round_pk = ?")
            args.append(round_pk)
        if match_pk is not None:
            where.append("match_pk = ?")
            args.append(match_pk)
        if usernames:
            where.append("username IN (" + ",".join("?" * len(usernames)) + ")")
            args.extend(usernames)
        if t_min is not None:
            where.append("t >= ?")
            args.append(t_min)
        if t_max is not None:
            where.append("t <= ?")
            args.append(t_max)
        clause = (" WHERE " + " AND ".join(where)) if where else ""
        with self.connect() as conn:
            rows = conn.execute(f"SELECT round_pk, username, t, x, y, z FROM positions{clause} ORDER BY round_pk, username, t LIMIT ?", args + [limit]).fetchall()
        return [tuple(r) for r in rows]

    def rounds_for_map(self, map_name: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT r.id, r.match_pk, r.round_number, r.site, r.winner_side, r.attack_team, r.defense_team, r.site_x, r.site_y, r.site_z, r.timestamp FROM rounds r WHERE r.map_name = ? ORDER BY r.timestamp, r.round_number", (map_name,)).fetchall()
        return [dict(r) for r in rows]

    def round_sides(self, round_pk: int) -> dict[str, str | None]:
        with self.connect() as conn:
            rows = conn.execute("SELECT username, side, operator FROM player_rounds WHERE round_pk = ?", (round_pk,)).fetchall()
        return {r["username"]: r["side"] for r in rows}

    # --- notes -------------------------------------------------------------------------
    def list_notes(self, match_pk: int | None = None, round_pk: int | None = None) -> list[dict[str, Any]]:
        where: list[str] = []
        args: list[Any] = []
        if match_pk is not None:
            where.append("match_pk = ?")
            args.append(match_pk)
        if round_pk is not None:
            where.append("round_pk = ?")
            args.append(round_pk)
        clause = (" WHERE " + " AND ".join(where)) if where else ""
        with self.connect() as conn:
            return [dict(r) for r in conn.execute(f"SELECT * FROM notes{clause} ORDER BY CASE WHEN t IS NULL THEN 1 ELSE 0 END, t, id", args).fetchall()]

    def add_note(self, match_pk: int, round_pk: int | None, t: float | None, t_end: float | None, username: str | None, category: str, text: str) -> dict[str, Any]:
        stamp = now_iso()
        with self._write_lock, self.connect() as conn:
            cur = conn.execute(
                "INSERT INTO notes(match_pk, round_pk, t, t_end, username, category, text, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (match_pk, round_pk, t, t_end, username, category, text, stamp, stamp),
            )
            row = conn.execute("SELECT * FROM notes WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)

    def update_note(self, note_id: int, fields: dict[str, Any]) -> dict[str, Any] | None:
        allowed = {"t", "t_end", "username", "category", "text"}
        sets = {k: v for k, v in fields.items() if k in allowed}
        with self._write_lock, self.connect() as conn:
            if sets:
                conn.execute(
                    "UPDATE notes SET " + ", ".join(f"{k} = ?" for k in sets) + ", updated_at = ? WHERE id = ?",
                    [*sets.values(), now_iso(), note_id],
                )
            row = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
        return dict(row) if row else None

    def delete_note(self, note_id: int) -> bool:
        with self._write_lock, self.connect() as conn:
            return conn.execute("DELETE FROM notes WHERE id = ?", (note_id,)).rowcount > 0

    # --- imports log -----------------------------------------------------------------
    def log_import_start(self, folder: str, files_total: int) -> int:
        with self._write_lock, self.connect() as conn:
            cur = conn.execute("INSERT INTO imports(started_at, folder, status, files_total) VALUES (?,?,?,?)", (now_iso(), folder, "running", files_total))
            return int(cur.lastrowid)

    def log_import_update(self, import_id: int, *, status: str | None = None, files_done: int | None = None, files_skipped: int | None = None, errors: list[str] | None = None, finished: bool = False) -> None:
        sets: list[str] = []
        args: list[Any] = []
        if status is not None:
            sets.append("status = ?")
            args.append(status)
        if files_done is not None:
            sets.append("files_done = ?")
            args.append(files_done)
        if files_skipped is not None:
            sets.append("files_skipped = ?")
            args.append(files_skipped)
        if errors is not None:
            sets.append("errors_json = ?")
            args.append(json.dumps(errors, ensure_ascii=False))
        if finished:
            sets.append("finished_at = ?")
            args.append(now_iso())
        if not sets:
            return
        with self._write_lock, self.connect() as conn:
            conn.execute("UPDATE imports SET " + ", ".join(sets) + " WHERE id = ?", args + [import_id])

    def write_lock(self) -> threading.Lock:
        return self._write_lock
