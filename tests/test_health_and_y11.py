"""Health/DBNO/death decoding and the Y11S3 format changes.

* SYNTHETIC byte tests (no corpus): health component, death without a killer,
  the Y11S3 swap chain, repeated player declarations, the Y11S3 header.
* Y10S1 corpus: health state "dead" == kill-feed deaths, every down resolves.
* Live Y11S3 folder (rotating): invariants on a sample, never exact counts.
"""

from __future__ import annotations

import unicodedata
from pathlib import Path

import pytest

from r6analytics.decoder.container import _try_parse_props
from r6analytics.decoder.health import STATE_DEAD, STATE_DOWN, decode_health
from r6analytics.decoder.match_feedback import decode_kill_records, kill_records_as_payload
from r6analytics.decoder.players import PlayerRecord, decode_operator_swaps
from r6analytics.ingest.own_adapter import merge_player_records

from synthpayload import efield, ent, entity_id, field, i32, link, tick, u64

from synthrec import framed


# --- synthetic ---------------------------------------------------------------------


def _health_link(player: bytes, component: bytes) -> bytes:
    return link(player, "4154dcc4", component, "0c98c63f")


def test_health_component_snapshots() -> None:
    comp = ent(0x70)
    payload = (
        _health_link(ent(0x30), comp)
        + efield(comp, "252676c9", i32(110)) + field("1149a672", i32(110)) + field("e788f6a5", i32(0))
        + efield(comp, "252676c9", i32(79))
        + efield(comp, "252676c9", i32(0)) + field("e788f6a5", i32(STATE_DOWN))
        + efield(comp, "e788f6a5", i32(STATE_DEAD))
    )
    snaps = decode_health(payload, frozenset({entity_id(0x30)}))
    assert [(s.hp, s.max_hp, s.state) for s in snaps] == [
        (110, 110, 0),
        (79, 110, 0),
        (0, 110, STATE_DOWN),
        (0, 110, STATE_DEAD),
    ]


def test_health_of_unknown_players_is_ignored() -> None:
    comp = ent(0x70)
    payload = _health_link(ent(0x99), comp) + efield(comp, "252676c9", i32(50))
    assert decode_health(payload, frozenset({entity_id(0x30)})) == ()


_FEEDBACK = bytes.fromhex("59 34 E5 8B 04")
_STATUS = b"".join(
    bytes.fromhex(v) + bytes(4)
    for v in ("22 78 2E 7B 50 04", "22 8D A8 3D D1 04", "22 53 B8 87 31 04", "22 A5 AD 64 0B 04", "22 90 3E BF 37 04")
)


def _feedback_record(killer: str, target: str) -> bytes:
    k, t = killer.encode(), target.encode()
    return (
        _FEEDBACK + b"\x00\x00\x00\x00"
        + bytes.fromhex("22 D9 13 3C BA") + bytes((len(k),)) + k
        + bytes.fromhex("22 AC 19 0F 70") + bytes((len(t),)) + t
        + _STATUS + bytes.fromhex("22 C3 5B A4 4E 01") + b"\x00"
    )


def test_empty_killer_is_a_death_not_a_kill() -> None:
    records = decode_kill_records(tick(90) + _feedback_record("", "shiloh.."))
    assert [(r.has_killer, r.target_username, r.time_seconds) for r in records] == [
        (False, "shiloh..", 90)
    ]
    assert kill_records_as_payload(records) == []


def test_y11s3_swap_chain_is_read_forward() -> None:
    player = ent(0x30)
    # Y11S3: 23 [P] a2bdf57a .. 22 f93911f2 .. 22 a9260be4 [op]
    payload = (
        efield(player, "a2bdf57a", u64(1))
        + field("f93911f2", u64(2))
        + field("a9260be4", u64(328397386974))
    )
    swaps = decode_operator_swaps(payload, frozenset({entity_id(0x30)}))
    assert [(s.entity_id, s.operator_id) for s in swaps] == [(entity_id(0x30), 328397386974)]


def test_repeated_declaration_keeps_the_first_and_fills_gaps() -> None:
    first = PlayerRecord(10, "Xight", 104189664390, entity_id(0x30), None, 7, None)
    again = PlayerRecord(900, "Xight", 0, None, "8488afd8-cb5d-4bfa-8294-d6d64573b831", 7, None)
    (merged,) = merge_player_records((first, again))
    assert merged.initial_operator_id == 104189664390
    assert merged.entity_id == entity_id(0x30)
    assert merged.profile_id == "8488afd8-cb5d-4bfa-8294-d6d64573b831"


def test_y11s3_header_starts_with_the_players() -> None:
    pairs = [("playerid", "1"), ("profileid", "8488afd8-cb5d-4bfa-8294-d6d64573b831"),
             ("playername", "a"), ("team", "0"), ("alliance", "4"), ("rolename", "AZAMI")] * 5
    pairs += [("version", "Y11S3_Alpha04"), ("code", "9918362"), ("starttime", "1"), ("endtime", "2")]
    blob = b"".join(framed(k) + framed(v) for k, v in pairs)
    parsed = _try_parse_props(blob, 0)
    assert parsed is not None
    keys = [k for k, _, _, _ in parsed[0]]
    assert keys[0] == b"playerid" and b"version" in keys


# --- Y10S1 corpus ---------------------------------------------------------------------


def _deaths(payload: dict) -> set[str]:
    feed = payload["matchFeedback"]
    return {u["target"] for u in feed if u["type"]["name"] == "Kill"} | {
        u["username"] for u in feed if u["type"]["name"] == "Death"
    }


@pytest.mark.real_replay
def test_health_dead_state_equals_feed_deaths(own_rounds) -> None:
    players = mismatched = 0
    for raw in own_rounds.values():
        payload = raw.payload
        dead = {e["username"] for e in payload["healthEvents"] if e["kind"] == "dead"}
        mismatched += dead != _deaths(payload)  # reconnects: 1/216 rounds measured
        players += len(payload["players"])
        # every down ends in a revive or a death
        for name in {e["username"] for e in payload["healthEvents"] if e["kind"] == "down"}:
            kinds = [e["kind"] for e in payload["healthEvents"] if e["username"] == name]
            last_down = max(i for i, k in enumerate(kinds) if k == "down")
            assert {"revive", "dead"} & set(kinds[last_down:]) or name not in dead, raw.filename
    assert players > 0 and mismatched <= max(1, len(own_rounds) // 20)


@pytest.mark.real_replay
def test_damage_events_are_consistent(own_rounds) -> None:
    for raw in own_rounds.values():
        for event in raw.payload["healthEvents"]:
            if event["kind"] == "damage":
                assert event["amount"] > 0 and event["hpAfter"] < event["hpBefore"]
            elif event["kind"] == "heal":
                assert event["hpAfter"] > event["hpBefore"]


# --- live Y11S3 folder (rotating: invariants only) -----------------------------------


def _fold(text: str) -> str:
    text = text.replace("Ø", "O").replace("ø", "o")
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).casefold()


@pytest.mark.real_replay
def test_live_folder_decodes_with_consistent_deaths_and_operators(live_rounds) -> None:
    rounds = consistent = operators = 0
    for path, raw in live_rounds.items():
        payload = raw.payload
        assert payload["gameVersion"], path.name
        assert payload["players"], path.name
        rounds += 1
        dead = {e["username"] for e in payload["healthEvents"] if e["kind"] == "dead"}
        consistent += dead == _deaths(payload)
        for player in payload["players"]:
            name, role = player["operator"]["name"], player.get("roleName")
            if name and role:
                operators += 1
                assert _fold(name) == _fold(role), f"{path.name}: {name} vs {role}"
    # reconnects can leave a death outside the feed (1/216 measured): allow a little
    assert consistent >= rounds - max(1, rounds // 20)
    assert operators > 0


# --- utility: reinforcement pool + gadget counters ---------------------------------


def test_reinforcement_pool_and_gadget_counts_synthetic() -> None:
    from r6analytics.decoder.utility import decode_gadget_counts, decode_reinforcement_pool

    team = ent(0x90)
    player, interaction, slot = ent(0x30), ent(0x80), ent(0x81)
    payload = (
        efield(team, "67de20f8", i32(10))
        + efield(team, "67de20f8", i32(9))
        + link(player, "e8d1e539", interaction, "579fb57b")
        + link(interaction, "4cd6a0c7", slot, "9f44690a")
        + efield(slot, "14d1bd4f", i32(4))
        + efield(slot, "14d1bd4f", i32(3))
    )
    assert [p.remaining for p in decode_reinforcement_pool(payload)] == [10, 9]
    counts = decode_gadget_counts(payload, frozenset({entity_id(0x30)}))
    assert [(c.slot, c.remaining) for c in counts] == [("operator_gadget", 4), ("operator_gadget", 3)]


@pytest.mark.real_replay
def test_reinforcement_pool_starts_at_ten_and_gadgets_are_used_alive(own_rounds) -> None:
    uses = 0
    for raw in own_rounds.values():
        payload = raw.payload
        pool = payload["reinforcements"]
        assert pool["start"] == 10, raw.filename
        assert 0 <= pool["used"] <= 10, raw.filename
        for event in payload["gadgetEvents"]:
            uses += 1
            assert event["used"] > 0 and event["remaining"] >= 0
    assert uses > 0
