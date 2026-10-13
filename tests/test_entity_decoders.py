"""S3/S4 entity-level decoders on SYNTHETIC payload bytes (no corpus needed).

Layouts mirror docs/REPLAY_FORMAT.md section 11; ids and values are made up.
"""

from __future__ import annotations

from pathlib import Path

from r6analytics.decoder.container import RecContainer, StringPair
from r6analytics.decoder.defuser import decode_defuser_actions
from r6analytics.decoder.framing import iter_links, read_chain
from r6analytics.decoder.header import decode_header
from r6analytics.decoder.players import decode_operator_swaps, decode_player_records
from r6analytics.decoder.scoreboard import decode_scoreboard
from r6analytics.decoder.site import decode_site_records, site_for_defending_team

from synthpayload import (
    defuser_final,
    defuser_frame,
    defuser_start,
    efield,
    ent,
    entity_id,
    field,
    interaction_link,
    link,
    player_block,
    scoreboard_link,
    scoreboard_write,
    site_record,
    swap,
    tick,
    u32,
)

GUID_A = "8488afd8-cb5d-4bfa-8294-d6d64573b831"
GUID_B = "a3d5b2ef-a604-4e7d-99d7-38270f6ac9e2"


# --- framing ------------------------------------------------------------------


def test_links_are_found_by_field_and_class() -> None:
    payload = b"\x00" + link(ent(1), "eb219b38", ent(2), "18a591a1") + link(
        ent(3), "eb219b38", ent(4), "deadbeef"
    )
    links = list(iter_links(payload, bytes.fromhex("eb219b38"), bytes.fromhex("18a591a1")))
    assert [(l.parent, l.child) for l in links] == [(entity_id(1), entity_id(2))]


def test_read_chain_follows_0x22_continuations() -> None:
    payload = efield(ent(7), "1cd2b19d", u32(3)) + field("4d737f9e", u32(1)) + b"\x1a"
    chain = read_chain(payload, 0)
    assert [(w.entity, w.field.hex(), w.value) for w in chain] == [
        (entity_id(7), "1cd2b19d", u32(3)),
        (entity_id(7), "4d737f9e", u32(1)),
    ]


# --- players + swaps ------------------------------------------------------------


def _two_players() -> bytes:
    return (
        b"\x00" * 16
        + player_block(ent(0x30), "Sixight", 104189661861, GUID_A, 111, spawn="Tower")
        + b"\x00" * 32
        + player_block(ent(0x31), "spoitnofake", 92270644267, GUID_B, 222)
    )


def test_player_record_fields_are_decoded() -> None:
    records = decode_player_records(_two_players())
    assert [(r.username, r.entity_id, r.profile_id, r.player_id, r.spawn) for r in records] == [
        ("Sixight", entity_id(0x30), GUID_A, 111, "Tower"),
        ("spoitnofake", entity_id(0x31), GUID_B, 222, None),
    ]
    assert [r.initial_operator_id for r in records] == [104189661861, 92270644267]


def test_swap_needs_a_known_player_entity() -> None:
    payload = _two_players() + tick(20) + swap(ent(0x31), 92270644215) + swap(ent(0x99), 1)
    swaps = decode_operator_swaps(payload, frozenset({entity_id(0x30), entity_id(0x31)}))
    assert [(s.entity_id, s.operator_id) for s in swaps] == [(entity_id(0x31), 92270644215)]


def test_record_operator_field_is_not_a_swap() -> None:
    swaps = decode_operator_swaps(_two_players(), frozenset({entity_id(0x30), entity_id(0x31)}))
    assert swaps == ()


# --- defuser ----------------------------------------------------------------------


def _defuser_round(final: str = "0.004") -> bytes:
    planter, defender = ent(0x30), ent(0x40)
    i_plant, i_defuse = ent(0x80), ent(0x81)
    return (
        interaction_link(planter, i_plant)
        + interaction_link(defender, i_defuse)
        + tick(72)
        + defuser_start(i_plant, 0, "6.983")
        + defuser_frame(i_plant, "3.500")
        + tick(65)
        + defuser_final(i_plant, final)
        + tick(30)
        + defuser_start(i_defuse, 1, "6.900")
        + defuser_frame(i_defuse, "4.400")
    )


def test_defuser_actions_are_attributed_to_the_entity_owner() -> None:
    actions = decode_defuser_actions(_defuser_round())
    assert [(a.kind, a.owner_entity_id, a.completed) for a in actions] == [
        ("plant", entity_id(0x30), True),
        ("disable", entity_id(0x40), False),
    ]
    assert actions[0].last_timer == 0.004


def test_plant_that_stops_short_of_zero_is_not_completed() -> None:
    actions = decode_defuser_actions(_defuser_round(final="0.059"))
    assert actions[0].kind == "plant" and not actions[0].completed


def test_timer_without_a_start_state_is_ignored() -> None:
    payload = interaction_link(ent(0x30), ent(0x80)) + defuser_frame(ent(0x80), "5.000")
    assert decode_defuser_actions(payload) == ()


def test_timer_on_an_unlinked_entity_is_ignored() -> None:
    payload = interaction_link(ent(0x30), ent(0x80)) + defuser_start(ent(0x99), 0, "6.9")
    assert decode_defuser_actions(payload) == ()


# --- scoreboard ---------------------------------------------------------------------


def test_scoreboard_rows_keep_first_and_last_values() -> None:
    payload = (
        scoreboard_link(ent(0x30), ent(0x50))
        + scoreboard_write(ent(0x50), kills=2, deaths=1, assists=0, score=900)
        + b"\x00" * 8
        + scoreboard_write(ent(0x50), kills=3, score=1150)
        + scoreboard_write(ent(0x50), deaths=2)
    )
    (row,) = decode_scoreboard(payload)
    assert row.owner_entity_id == entity_id(0x30)
    assert row.last == {"kills": 3, "deaths": 2, "assists": 0, "score": 1150}
    assert row.round_delta("kills") == 1
    assert row.round_delta("deaths") == 1
    assert row.round_delta("score") == 250


# --- site -----------------------------------------------------------------------------


def test_site_is_the_record_of_the_defending_team() -> None:
    payload = site_record(ent(0x90), "") + b"\x00" * 4 + site_record(
        ent(0x91), "2F Exhibition Room<br/>2F Office"
    )
    records = decode_site_records(payload)
    assert len(records) == 2
    assert site_for_defending_team(records, 1).label == "2F Exhibition Room, 2F Office"
    assert site_for_defending_team(records, 0) is None  # empty label = never defended
    assert site_for_defending_team(records, None) is None


# --- header ------------------------------------------------------------------------------


def _container(pairs: list[tuple[str, str]]) -> RecContainer:
    props = tuple(StringPair(k, v, 0, 0) for k, v in pairs)
    return RecContainer(Path("synthetic.rec"), b"", props, 0, (), b"")


def test_header_groups_players_and_derives_winner() -> None:
    pairs = [
        ("version", "Y10S1_Alpha02"),
        ("code", "9000883"),
        ("datetime", "2025-06-04-00-16-02"),
        ("teamname0", "OPPONENTS"),
        ("startingteamscore0", "0"),
        ("teamname1", "YOUR TEAM"),
        ("startingteamscore1", "3"),
        ("playerid", "1"), ("playername", "a"), ("team", "0"), ("alliance", "4"),
        ("rolename", "CAPITÃO"),
        ("id", "74f4514d-ffd5-416f-91e0-7051ce632ab2"),  # match key between groups
        ("playerid", "2"), ("playername", "b"), ("team", "1"), ("alliance", "3"),
        ("teamscore0", "0"),
        ("teamscore1", "4"),
    ]
    header = decode_header(_container(pairs))
    assert header.timestamp == "2025-06-04T00:16:02Z"
    assert [(p.player_id, p.team, p.side) for p in header.players] == [
        (1, 0, "Defense"),
        (2, 1, "Attack"),
    ]
    assert header.match_id == "74f4514d-ffd5-416f-91e0-7051ce632ab2"
    assert header.round_winner() == 1
    assert header.team_side(0) == "Defense"


# --- rooms ----------------------------------------------------------------------------------


def test_room_changes_are_attributed_through_the_location_link() -> None:
    from r6analytics.decoder.rooms import decode_room_samples

    from synthpayload import location_link, room_write

    payload = (
        location_link(ent(0x30), ent(0x60))
        + location_link(ent(0x31), ent(0x61))
        + room_write(ent(0x60), "2F  Tea Room")  # double space as stored in replays
        + room_write(ent(0x61), "EXT Main Entrance")
        + room_write(ent(0x60), "2F Hallway")
        + room_write(ent(0x99), "1F Lobby")  # unlinked entity: ignored
        + room_write(ent(0x60), "")  # empty label = nowhere (dead)
    )
    samples = decode_room_samples(payload, frozenset({entity_id(0x30), entity_id(0x31)}))
    assert [(s.player_entity_id, s.room) for s in samples] == [
        (entity_id(0x30), "2F Tea Room"),
        (entity_id(0x31), "EXT Main Entrance"),
        (entity_id(0x30), "2F Hallway"),
        (entity_id(0x30), None),
    ]
