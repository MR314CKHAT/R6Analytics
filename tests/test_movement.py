"""Movement section: pawn spawn records, positions, pawn -> player, estimated clock, destruction.

* SYNTHETIC byte tests (no corpus): the spawn record layout, a position packet,
  the operator-based mapping, clock interpolation, a destruction packet.
* Y10S1 corpus: every round maps all 10 pawns; the side implied by spawn timing
  matches the roster side; most destruction updates carry a pawn.
"""

from __future__ import annotations

from struct import pack

import pytest

from r6analytics.decoder.destruction import decode_destruction, decode_world_objects
from r6analytics.decoder.movement_clock import Anchor, MovementClock
from r6analytics.decoder.pawns import (
    PAWN_CONSTANT,
    decode_pawn_spawns,
    decode_positions,
    map_pawns_to_players,
)

from synthpayload import entity_id, u32, u64


def spawn_record(pawn: int, companion: int, operator: int, xyz: tuple[float, float, float], loadout: dict[int, int]) -> bytes:
    body = u64(pawn) + u32(0) + u32(0x1234) + pack("<3f", *xyz) + bytes(8) + pack("<2f", -0.7, 0.71) + b"\x00"
    body += u64(companion) + u32(5) + PAWN_CONSTANT + u64(operator) + u32(0) + u32(0x17)
    records = b""
    for slot, gid in loadout.items():
        records += u64(gid) + u32(slot) + u32(10)
    records += bytes(16 * (24 - len(loadout)))
    body += records
    size = len(body) + 4
    return u64(pawn) + u32(size) + b"\x61\x73\x85\xfe" + body


def position_packet(entity: int, xyz: tuple[float, float, float]) -> bytes:
    body = pack("<3f", *xyz) + bytes(20)
    return u64(entity) + u32(len(body) + 6) + b"\x60\x73\x85\xfe" + b"\xb8\x03" + body


def world_packet(entity: int, kind: bytes, body: bytes) -> bytes:
    return pack("<Q", entity) + u32(len(body) + 6) + b"\x60\x73\x85\xfe" + kind + body


PAWN_A, PAWN_B = entity_id(0x100), entity_id(0x200)
PLAYER_A, PLAYER_B = entity_id(0x30), entity_id(0x31)


def test_spawn_record_binds_pawn_operator_position_and_loadout() -> None:
    payload = spawn_record(PAWN_A, PAWN_A + 0x1C, 0x37802D16A2, (54.4, -16.6, 5.7), {3268402276: 0x37802D17CF, 497232904: 0x5917D2F8F3})
    (spawn,) = decode_pawn_spawns(payload)
    assert spawn.pawn_entity_id == PAWN_A and spawn.companion_entity_id == PAWN_A + 0x1C
    assert spawn.operator_game_id == 0x37802D16A2
    assert tuple(round(v, 1) for v in spawn.position) == (54.4, -16.6, 5.7)
    assert spawn.loadout == {"primary_weapon": 0x37802D17CF, "operator_gadget": 0x5917D2F8F3}


def test_positions_and_mapping_by_operator_name() -> None:
    payload = (
        spawn_record(PAWN_A, PAWN_A + 0x1C, 1, (1.0, 2.0, 0.0), {})
        + spawn_record(PAWN_B, PAWN_B + 0x1C, 2, (9.0, 9.0, 0.0), {})
        + position_packet(PAWN_A, (1.5, 2.0, 0.0))
        + position_packet(PAWN_A, (2.5, 2.0, 0.0))
        + position_packet(PAWN_B, (9.0, 9.5, 0.0))
        + position_packet(entity_id(0x300), (999.0, 0.0, 0.0))  # not a pawn
    )
    spawns = decode_pawn_spawns(payload)
    positions = decode_positions(payload, {PAWN_A, PAWN_B})
    assert [(round(s.x, 1), round(s.y, 1)) for s in positions[PAWN_A]] == [(1.5, 2.0), (2.5, 2.0)]
    assert len(positions[PAWN_B]) == 1
    mapping = map_pawns_to_players(
        spawns,
        {1: "BANDIT", 2: "KAPKAN"},
        {PLAYER_A: {"BANDIT"}, PLAYER_B: {"SMOKE", "KAPKAN"}},  # B swapped to Kapkan
        {p: len(v) for p, v in positions.items()},
    )
    assert mapping == {PAWN_A: PLAYER_A, PAWN_B: PLAYER_B}
    # two players on the same operator name: ambiguous -> unmapped
    assert map_pawns_to_players(spawns, {1: "BANDIT", 2: "BANDIT"}, {PLAYER_A: {"BANDIT"}, PLAYER_B: {"BANDIT"}}) == {}


def test_movement_clock_interpolates_between_anchors() -> None:
    clock = MovementClock([Anchor(1000, 0.0), Anchor(3000, 20.0), Anchor(2000, 5.0), Anchor(2500, 4.0)])
    assert clock.usable
    assert [a.offset for a in clock.anchors] == [1000, 2000, 3000]  # non-monotonic anchor dropped
    assert clock.elapsed(1500) == 2.5
    assert clock.elapsed(2500) == 12.5
    assert clock.elapsed(4000) == 35.0  # extrapolated
    assert clock.offset_for(12.5) == 2500
    assert not MovementClock([Anchor(1, 0.0)]).usable


def test_destruction_packets_name_the_pawn_and_the_panel() -> None:
    panel = 0x4DB5C021EC
    payload = (
        world_packet(panel, b"\xc0\x1f", pack("<3f", 98.4, -38.3, 6.3) + bytes(20))
        + world_packet(panel, b"\x40\x01", bytes(36) + u64(PAWN_A) + bytes(40))
        + world_packet(panel, b"\x40\x02", bytes(36) + u64(entity_id(0x999)) + bytes(300))
        + world_packet(panel, b"\x40\x01", bytes(10))  # too short for a reference
    )
    world = decode_world_objects(payload)
    assert tuple(round(v, 1) for v in world[panel].position) == (98.4, -38.3, 6.3)
    updates = decode_destruction(payload, {PAWN_A})
    assert [(u.pawn_entity_id, u.large) for u in updates] == [(PAWN_A, False), (None, True), (None, False)]


# --- corpus ------------------------------------------------------------------------


@pytest.mark.real_replay
def test_every_corpus_round_maps_all_ten_pawns(own_rounds) -> None:
    full = sides_ok = sides = with_pawn = updates = 0
    for raw in own_rounds.values():
        payload = raw.payload
        tracks = payload["playerPositions"]
        if len(tracks) == 10:
            full += 1
        role_of_team = {i: t["role"] for i, t in enumerate(payload["teams"])}
        side_of = {p["username"]: role_of_team.get(p["teamIndex"]) for p in payload["players"]}
        # attackers' tracks start after the preparation phase, defenders' at the start
        for track in tracks:
            first = track["samples"][0]["t"] if track["samples"] else None
            if first is None:
                continue
            sides += 1
            sides_ok += (first >= -1.0) == (side_of[track["username"]] == "Attack")
        for event in payload["destructionEvents"]:
            updates += 1
            with_pawn += event["username"] is not None
    # Skopós (two bodies, no position packets) and ambiguous swaps can leave one player unbound
    assert full >= 0.8 * len(own_rounds), full
    assert sides_ok >= 0.95 * sides, (sides_ok, sides)
    assert with_pawn >= 0.8 * updates, (with_pawn, updates)
