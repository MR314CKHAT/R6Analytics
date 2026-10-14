"""Stage S5 gates: the own decoder replaces the oracle.

Three groups:

* corpus soundness (needs the corpus only): every round decodes completely, and
  the claims our decoders make hold internally (sides, alive-at-the-time
  attribution, scoreboard continuity, header cross-checks);
* oracle parity (needs the oracle too): field-by-field equality on everything both
  produce, and *documented* differences only where the oracle is measurably wrong;
* end-to-end: `analyze_match` fed by the own decoder vs the oracle agrees on
  outcomes, kills and trades.
"""

from __future__ import annotations

import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import pytest

from r6analytics.analysis import analyze_match
from r6analytics.ingest.own_adapter import OwnDecoderAdapter
from r6analytics.model.events import EventKind

from conftest import CachedParser


def _fold(text: str) -> str:
    text = text.replace("Ø", "O").replace("ø", "o")
    return "".join(
        ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch)
    ).casefold()


def _feedback(payload: dict, *names: str) -> list[dict]:
    return [u for u in payload["matchFeedback"] if u["type"]["name"] in names]


def test_own_adapter_identity_needs_no_third_party_code() -> None:
    adapter = OwnDecoderAdapter()
    assert adapter.available()
    assert adapter.identity.kind == "own"


# --- corpus soundness ------------------------------------------------------------


@pytest.mark.real_replay
def test_every_round_decodes_completely(own_rounds) -> None:
    """Invariants on the rotating primary corpus (no exact counts; reconnects allowed)."""
    players = 0
    allowed_notes = ("has no payload record", "has no header row", "pawn mapping", "site not decoded", "taken from the header rolename")
    for path, raw in own_rounds.items():
        assert raw.parser.kind == "own"
        for note in raw.quality:
            assert any(key in note for key in allowed_notes), f"{path.name}: decoder note {note!r}"
        payload = raw.payload
        assert payload["map"]["name"], path.name
        assert sum(t["won"] for t in payload["teams"]) == 1, path.name
        for player in payload["players"]:
            players += 1
            if player["teamIndex"] is None:
                continue  # payload record without a header row (reconnect): team unknown
            assert player["id"] and player["teamIndex"] in (0, 1)
            if player.get("roleName"):
                assert player["operator"]["name"], f"{path.name}: {player['username']}"
    assert players >= 5 * len(own_rounds)


@pytest.mark.real_replay
def test_effective_operator_equals_header_rolename(own_rounds) -> None:
    checked = 0
    for raw in own_rounds.values():
        for player in raw.payload["players"]:
            if not player.get("roleName") or not player["operator"]["name"]:
                continue  # reconnects: no header row / no operator
            assert _fold(player["operator"]["name"]) == _fold(player["roleName"]), (
                f"{raw.filename}: {player['username']} decoded {player['operator']['name']} "
                f"but header says {player['roleName']}"
            )
            checked += 1
    assert checked >= 9 * len(own_rounds)


@pytest.mark.real_replay
def test_defuser_actors_are_on_the_right_side_and_alive(own_rounds) -> None:
    events = 0
    for raw in own_rounds.values():
        payload = raw.payload
        role_of_team = {i: t["role"] for i, t in enumerate(payload["teams"])}
        side = {p["username"]: role_of_team.get(p["teamIndex"]) for p in payload["players"]}  # None: reconnect without header row
        dead: set[str] = set()
        for update in payload["matchFeedback"]:
            name = update["type"]["name"]
            if name == "Kill":
                dead.add(update["target"])
            elif name.startswith("Defuser"):
                events += 1
                actor = update["username"]
                expected = "Attack" if name.startswith("DefuserPlant") else "Defense"
                assert side[actor] == expected, f"{raw.filename}: {name} by {actor}"
                assert actor not in dead, f"{raw.filename}: {name} by dead player {actor}"
    completions = sum(
        len(_feedback(r.payload, "DefuserPlantComplete", "DefuserDisableComplete"))
        for r in own_rounds.values()
    )
    assert events >= completions > 0


@pytest.mark.real_replay
def test_scoreboard_deaths_match_the_kill_feed_and_carry_over(own_rounds) -> None:
    by_match: dict[Path, list] = defaultdict(list)
    for path, raw in own_rounds.items():
        by_match[path.parent].append(raw)
    rows = consistent = 0
    for rounds in by_match.values():
        rounds.sort(key=lambda r: r.payload["roundNumber"])
        previous_last: dict[str, dict] = {}
        previous_number = None
        for raw in rounds:
            profile = {p["username"]: p["profileID"] for p in raw.payload["players"]}
            consecutive = previous_number is not None and raw.payload["roundNumber"] == previous_number + 1
            for entry in raw.payload["stats"]:
                board = entry.get("scoreboard")
                if board is None:
                    continue  # reconnects without a scoreboard row
                rows += 1
                consistent += board["round"]["deaths"] == int(entry["died"])
                first = {k: board["cumulative"][k] - board["round"][k] for k in board["round"]}
                before = previous_last.get(profile.get(entry["username"]))
                if consecutive and before is not None:
                    assert first == {k: before[k] for k in first}, (
                        f"{raw.filename}: {entry['username']} scoreboard does not continue"
                    )
            previous_last = {
                profile[e["username"]]: e["scoreboard"]["cumulative"]
                for e in raw.payload["stats"]
                if e.get("scoreboard")
            }
            previous_number = raw.payload["roundNumber"]
    # measured on the current build: 1971/2018 rows agree (the rest are reconnects)
    assert rows > 0 and consistent >= 0.95 * rows, (consistent, rows)


@pytest.mark.real_replay
def test_room_paths_cover_every_player_and_event(legacy_rounds) -> None:
    own_rounds = legacy_rounds  # room labels exist on the Y10S1 corpus only
    players = kills = defuser = 0
    for raw in own_rounds.values():
        payload = raw.payload
        site_rooms = set(payload["site"].split(", "))
        assert len(payload["playerRooms"]) == 10, raw.filename
        for entry in payload["playerRooms"]:
            players += 1
            assert entry["rooms"], f"{raw.filename}: {entry['username']} has no room"
            assert all(r["room"] and r["phase"] for r in entry["rooms"])
        for update in payload["matchFeedback"]:
            name = update["type"]["name"]
            if name == "Kill":
                kills += 1
                assert update["killerRoom"] and update["targetRoom"], raw.filename
            elif name in ("DefuserPlantComplete", "DefuserDisableComplete"):
                defuser += 1
                # the actor must stand in one of the two site rooms
                assert update["room"] in site_rooms, f"{raw.filename}: {update['room']}"
        assert payload["roundEnd"]["timeInSeconds"] >= 0
    assert (players, kills, defuser) == (270, 199, 8)


@pytest.mark.real_replay
def test_room_paths_end_at_death(legacy_rounds) -> None:
    own_rounds = legacy_rounds  # room labels exist on the Y10S1 corpus only
    for raw in own_rounds.values():
        payload = raw.payload
        died_at = {}
        for update in _feedback(payload, "Kill"):
            died_at.setdefault(update["target"], update["timeInSeconds"])
        for entry in payload["playerRooms"]:
            name = entry["username"]
            if name not in died_at:
                continue
            last = entry["rooms"][-1]
            # the death room is the last room of the path
            death = next(u for u in _feedback(payload, "Kill") if u["target"] == name)
            assert last["room"] == death["targetRoom"], f"{raw.filename}: {name}"


# --- oracle parity ------------------------------------------------------------------


@pytest.mark.oracle
@pytest.mark.real_replay
def test_payload_parity_with_the_oracle(legacy_rounds, oracle_rounds) -> None:
    own_rounds = legacy_rounds  # the oracle reads the Y10S1 corpus only
    """Everything the oracle gets right, we reproduce exactly."""
    kills = players = 0
    for path, raw in own_rounds.items():
        ours, theirs = raw.payload, oracle_rounds[path].payload
        for key, value in theirs.items():
            if key in ("teams", "players", "matchFeedback", "stats"):
                continue
            assert ours[key] == value, f"{path.name}: {key}"
        for a, b in zip(theirs["teams"], ours["teams"], strict=True):
            for key in ("name", "startingScore", "score", "role"):
                assert a[key] == b[key], f"{path.name}: team {key}"
        our_players = {p["username"]: p for p in ours["players"]}
        assert set(our_players) == {p["username"] for p in theirs["players"]}
        for p in theirs["players"]:
            players += 1
            for key in ("profileID", "teamIndex", "spawn"):
                assert our_players[p["username"]][key] == p[key], f"{path.name}: {key}"
        # our kill entries add killerRoom/targetRoom; compare the oracle's keys
        their_kills = _feedback(theirs, "Kill")
        our_kills = [{k: u[k] for k in their_kills[0]} for u in _feedback(ours, "Kill")] if their_kills else []
        assert our_kills == their_kills, path.name
        kills += len(their_kills)
        done = ("DefuserPlantComplete", "DefuserDisableComplete")
        assert [(u["type"], u["timeInSeconds"]) for u in _feedback(ours, *done)] == [
            (u["type"], u["timeInSeconds"]) for u in _feedback(theirs, *done)
        ], path.name
        our_stats = {s["username"]: s for s in ours["stats"]}
        for s in theirs["stats"]:
            for key in ("kills", "died", "headshots", "headshotPercentage", "1vX"):
                assert our_stats[s["username"]].get(key) == s.get(key), (
                    f"{path.name}: stats {key} for {s['username']}"
                )
    assert (kills, players) == (199, 270)


@pytest.mark.oracle
@pytest.mark.real_replay
def test_differences_are_only_where_the_oracle_is_measurably_wrong(legacy_rounds, oracle_rounds) -> None:
    own_rounds = legacy_rounds  # the oracle reads the Y10S1 corpus only
    tally = Counter()
    for path, raw in own_rounds.items():
        ours, theirs = raw.payload, oracle_rounds[path].payload
        by_name = {p["username"]: p for p in ours["players"]}
        for p in theirs["players"]:
            mine = by_name[p["username"]]
            if p["operator"]["id"] != mine["operator"]["id"]:
                tally["operator"] += 1
                # header rolename is the referee; it always agrees with us
                assert _fold(mine["operator"]["name"]) == _fold(mine["roleName"])
                assert _fold(p["operator"]["name"]) != _fold(mine["roleName"])
            if p["id"] != mine["id"]:
                tally["player_id"] += 1
                assert p.get("alliance") == 0, "oracle id differs only for unjoined players"
        if sum(t["won"] for t in theirs["teams"]) != 1:
            tally["double_won"] += 1
        oracle_swaps = [
            (u["username"], u["timeInSeconds"], u["operator"]["id"])
            for u in _feedback(theirs, "OperatorSwap")
        ]
        our_swaps = {
            (u["username"], u["timeInSeconds"], u["operator"]["id"])
            for u in _feedback(ours, "OperatorSwap")
        }
        for swap in oracle_swaps:
            if swap not in our_swaps:
                tally["oracle_swap_misattributed"] += 1
        tally["our_swaps"] += len(our_swaps)
        tally["oracle_swaps"] += len(oracle_swaps)
        for update in _feedback(theirs, "DefuserPlantComplete", "DefuserDisableComplete"):
            first_player = theirs["players"][0]["username"]
            if update["username"] == first_player:
                tally["oracle_defuser_players0"] += 1
    assert tally == Counter(
        operator=11,
        player_id=84,
        double_won=4,
        oracle_swap_misattributed=2,
        our_swaps=36,
        oracle_swaps=29,
        oracle_defuser_players0=8,
    )


# --- end-to-end -------------------------------------------------------------------------


def _round_key(analysis) -> dict:
    out = {}
    for r in analysis.rounds:
        kills = [
            (e.player_id, e.related_player_ids, e.clock_seconds_remaining, str(e.phase))
            for e in r.events
            if e.kind is EventKind.KILL
        ]
        trades = sorted(
            (f.value["traded_player"], f.value["trader"]) for f in r.derived_facts if f.kind == "kill_trade"
        )
        out[r.round_info.round_number] = {
            "winner": (r.round_info.outcome.winner_team_index, str(r.round_info.outcome.winner_side)),
            "kills": kills,
            "trades": trades,
        }
    return out


@pytest.mark.oracle
@pytest.mark.real_replay
def test_analysis_from_own_decoder_matches_the_oracle_run(legacy_rounds, oracle_rounds, legacy_corpus_files) -> None:
    own_rounds, corpus_files = legacy_rounds, legacy_corpus_files  # the oracle reads the Y10S1 corpus only
    own = CachedParser(own_rounds, OwnDecoderAdapter().identity)
    oracle_identity = next(iter(oracle_rounds.values())).parser
    oracle = CachedParser(oracle_rounds, oracle_identity)
    matches = sorted({p.parent for p in corpus_files})
    for folder in matches:
        a = analyze_match(folder, parser=own)
        b = analyze_match(folder, parser=oracle)
        assert a.parser["kind"] == "own" and b.parser["kind"] == "oracle"
        assert _round_key(a) == _round_key(b), folder.name
        # the own decoder knows who planted; the oracle path must not claim it
        planted = [
            e for r in a.rounds for e in r.events if e.kind is EventKind.DEFUSER_PLANT_COMPLETE
        ]
        assert all(e.player_id for e in planted)
        oracle_planted = [
            e for r in b.rounds for e in r.events if e.kind is EventKind.DEFUSER_PLANT_COMPLETE
        ]
        assert all(e.player_id is None for e in oracle_planted)
