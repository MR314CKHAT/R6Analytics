"""Web app: summaries, store and API on a SYNTHETIC round (no corpus, no replay file)."""

from __future__ import annotations

import json
import threading
import urllib.request
from pathlib import Path

import pytest

from r6analytics.config.loader import load_config
from r6analytics.web.server import AppState, make_server
from r6analytics.web.store import Store
from r6analytics.web.summaries import clock_label, event_rows, player_round_rows, position_rows, round_summary

from test_protocol_report import _payload


def test_summaries_of_a_synthetic_round() -> None:
    payload = _payload()
    summary = round_summary(payload)
    assert summary["round_number"] == 2 and summary["map_name"] == "Bank"
    assert summary["winner_side"] == "Attack" and summary["win_condition"] == "DefusedBomb"
    assert summary["planted"] is True and summary["kills"] == 1
    assert (summary["site_x"], summary["site_y"]) == (0, 0)  # the defender's spawn
    players = {r["username"]: r for r in player_round_rows(payload)}
    assert players["Alpha"]["kills"] == 1 and players["Alpha"]["headshots"] == 1 and players["Alpha"]["survived"] == 1
    assert players["Alpha"]["damage_dealt"] == 40 and players["Alpha"]["shots"] == 4 and players["Alpha"]["wall_hits_large"] == 1
    assert players["Bravo"]["deaths"] == 1 and players["Bravo"]["damage_taken"] == 110 and players["Bravo"]["death_t"] == 80.0
    assert players["Alpha"]["first_kill_t"] == 80.0 and players["Alpha"]["distance"] == 55.0
    events = event_rows(payload)
    kinds = [e["type"] for e in events]
    assert kinds.count("kill") == 1 and kinds.count("death") == 1 and "plant_complete" in kinds and "wall_hit" in kinds
    kill = next(e for e in events if e["type"] == "kill")
    assert kill["actor"] == "Alpha" and kill["target"] == "Bravo" and json.loads(kill["detail_json"])["distance"] == 20.0
    assert kill["x"] == 20 and kill["estimated"] == 1  # position from the estimated track
    assert "heal" not in kinds  # preparation refills are not heals
    assert kinds.count("drone_deployed") == 1  # swap / phase-end artefacts dropped
    assert len(position_rows(payload)) == 5
    assert clock_label(80.0) == "1:40" and clock_label(-31.0) == "Prep 0:31" and clock_label(205.0, True) == "~Post-Plant 0:20"


@pytest.fixture()
def app_server(tmp_path: Path):
    store = Store(tmp_path / "r6a.sqlite")
    payload = _payload()
    summary = round_summary(payload)
    with store.connect() as conn:
        match_pk = store.upsert_match(conn, "synthetic-match", str(tmp_path / "match"), summary, "test")
        store.replace_round(
            conn, match_pk, summary, payload, path=str(tmp_path / "match" / "R03.rec"), filename="R03.rec", file_size=1, file_mtime=1.0,
            quality=("synthetic",), player_rows=player_round_rows(payload), event_rows=event_rows(payload), position_rows=position_rows(payload),
        )
        store.finish_match(conn, match_pk)
    app = AppState(store, load_config(), tmp_path)
    server = make_server(app, "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}", store, match_pk
    server.shutdown()
    server.server_close()


def _get(url: str) -> tuple[int, bytes, str]:
    try:
        with urllib.request.urlopen(url) as resp:
            return resp.status, resp.read(), resp.headers.get("Content-Type", "")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(), exc.headers.get("Content-Type", "")


def _json(url: str, method: str = "GET", body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def test_api_serves_stored_data_and_the_frontend(app_server) -> None:
    base, store, match_pk = app_server
    status, data = _json(f"{base}/api/status")
    assert status == 200 and data["matches"] == 1 and data["rounds"] == 1 and data["players"] == 2
    status, data = _json(f"{base}/api/matches")
    assert status == 200 and data["items"][0]["map_name"] == "Bank" and data["items"][0]["players"] == ["Alpha", "Bravo"]
    status, match = _json(f"{base}/api/matches/{match_pk}")
    assert status == 200 and match["round_list"][0]["site"] == "B Lockers, B CCTV Room"
    assert match["round_list"][0]["player_count"] == 2 and [p["username"] for p in match["round_list"][0]["players"]] == ["Alpha", "Bravo"]
    assert match["players"][0]["username"] == "Alpha" and match["players"][0]["kills"] == 1
    status, rnd = _json(f"{base}/api/matches/{match_pk}/rounds/2")
    assert status == 200 and rnd["payload"]["playerPositions"][0]["username"] == "Alpha" and rnd["meta"]["quality"] == ["synthetic"]
    status, events = _json(f"{base}/api/events?match={match_pk}&types=kill,wall_hit")
    assert status == 200 and events["total"] == 3 and {e["type"] for e in events["items"]} == {"kill", "wall_hit"}
    status, body, ctype = _get(f"{base}/api/matches/{match_pk}/rounds/2/protocol")
    assert status == 200 and "Alpha (Ash)" in body.decode("utf-8") and ctype.startswith("text/plain")
    status, body, ctype = _get(f"{base}/api/export/matches/{match_pk}/csv")
    assert status == 200 and body.decode("utf-8").splitlines()[0].startswith("match_id,round_number")
    status, players = _json(f"{base}/api/players")
    assert status == 200 and {p["username"] for p in players["items"]} == {"Alpha", "Bravo"}
    status, pos = _json(f"{base}/api/positions?match={match_pk}")
    assert status == 200 and pos["count"] == 5 and pos["sides"][str(rnd["meta"]["id"])]["Alpha"] == "Attack"
    # notes round-trip
    status, note = _json(f"{base}/api/notes", "POST", {"match_pk": match_pk, "round_pk": rnd["meta"]["id"], "t": 80.0, "category": "mistake", "text": "late rotate"})
    assert status == 201 and note["id"]
    status, listed = _json(f"{base}/api/notes?match={match_pk}")
    assert status == 200 and listed["items"][0]["text"] == "late rotate"
    status, _ = _json(f"{base}/api/notes/{note['id']}", "DELETE")
    assert status == 200
    # frontend + unknown routes + path checks
    status, body, ctype = _get(f"{base}/")
    assert status == 200 and b"<title>" in body and ctype.startswith("text/html")
    status, data = _json(f"{base}/api/nothing")
    assert status == 404
    status, data = _json(f"{base}/api/browse?path=C:/Windows")
    assert status == 403
    status, data = _json(f"{base}/api/import", "POST", {"folders": ["C:/Windows"]})
    assert status == 403
    status, body, _ = _get(f"{base}/../pyproject.toml")
    assert status == 404
