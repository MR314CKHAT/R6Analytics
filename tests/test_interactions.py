"""Interaction ends on the player's interaction component and reinforcement attribution."""

from r6analytics.decoder.interactions import (
    REINFORCE_END_WINDOW_BYTES,
    attribute_reinforcements,
    decode_interaction_ends,
)
from r6analytics.decoder.ownership import build_ownership
from r6analytics.decoder.utility import PoolWrite, decode_reinforcement_pool

PLAYER_A, PLAYER_B, PLAYER_C = 0xF0000001, 0xF0000002, 0xF0000003
COMP_A, COMP_B, COMP_C = 0xF0000011, 0xF0000012, 0xF0000013
TEAM = 0xF0000099
INTERACTION_LINK = bytes.fromhex("e8d1e539")
INTERACTION_CLASS = bytes.fromhex("579fb57b")
KIND = bytes.fromhex("66ac7724")
PHASE = bytes.fromhex("6fd528eb")
POOL = bytes.fromhex("67de20f8")
POOL_FIELD_AT = 9  # a pool write's offset is its field hash: 0x23 + 8-byte entity before it


def _link(parent: int, child: int) -> bytes:
    return b"\x1b" + parent.to_bytes(8, "little") + INTERACTION_LINK + child.to_bytes(8, "little") + INTERACTION_CLASS


def _chain(entity: int, *fields: tuple[bytes, bytes]) -> bytes:
    out = b"\x23" + entity.to_bytes(8, "little")
    for index, (name, value) in enumerate(fields):
        if index:
            out += b"\x22"
        out += name + bytes((len(value),)) + value
    return out


def _u32(value: int) -> bytes:
    return value.to_bytes(4, "little")


def _payload() -> tuple[bytes, dict[str, int]]:
    """Three defenders; pool 10 -> 9 -> 8 -> 7 -> 6 with ends placed around the decrements."""
    parts: list[bytes] = [_link(PLAYER_A, COMP_A), _link(PLAYER_B, COMP_B), _link(PLAYER_C, COMP_C)]
    marks: dict[str, int] = {}

    def add(name: str, chunk: bytes) -> None:
        marks[name] = sum(len(p) for p in parts)
        parts.append(chunk)

    def pad(n: int) -> None:
        parts.append(b"\x00" * n)

    add("pool10", _chain(TEAM, (POOL, _u32(10))))
    pad(100)
    add("end_before", _chain(COMP_B, (KIND, _u32(0)), (PHASE, _u32(0))))  # before the decrement: never a candidate
    pad(50)
    add("dec9", _chain(TEAM, (POOL, _u32(9))))
    pad(400)
    add("end_a", _chain(COMP_A, (PHASE, _u32(0)), (KIND, _u32(0))))  # kind reset as a 0x22 continuation
    pad(1200)
    add("end_b", _chain(COMP_B, (KIND, _u32(0))))  # second candidate in the window
    pad(5000)
    add("dec8", _chain(TEAM, (POOL, _u32(8))))
    pad(600)
    add("end_c", _chain(COMP_C, (KIND, _u32(0))))
    pad(5000)
    add("dec7", _chain(TEAM, (POOL, _u32(7))))
    pad(REINFORCE_END_WINDOW_BYTES + 10)
    add("end_late", _chain(COMP_A, (KIND, _u32(0))))  # outside the window
    pad(100)
    add("kind_set", _chain(COMP_A, (KIND, _u32(2))))  # not an end
    pad(5000)
    add("dec6", _chain(TEAM, (POOL, _u32(6))))
    pad(300)
    add("dec5", _chain(TEAM, (POOL, _u32(5))))  # two walls finishing together ...
    pad(200)
    add("end_a2", _chain(COMP_A, (KIND, _u32(0))))
    pad(300)
    add("end_c2", _chain(COMP_C, (KIND, _u32(0))))  # ... take two different ends
    pad(5000)
    add("dec4", _chain(TEAM, (POOL, _u32(4))))
    pad(3000)
    add("dec3", _chain(TEAM, (POOL, _u32(3))))  # both ends only after the second write ...
    pad(700)
    add("end_b2", _chain(COMP_B, (KIND, _u32(0))))
    pad(700)
    add("end_c3", _chain(COMP_C, (KIND, _u32(0))))  # ... the first stays unattributed, the second takes the nearest
    return b"".join(parts), marks


def test_interaction_ends_resolve_to_players_through_the_component_link():
    payload, marks = _payload()
    ends = decode_interaction_ends(payload, frozenset({PLAYER_A, PLAYER_B, PLAYER_C}), build_ownership(payload))
    assert [(e.offset, e.player_entity_id) for e in ends] == [
        (marks["end_before"], PLAYER_B),
        (marks["end_a"], PLAYER_A),
        (marks["end_b"], PLAYER_B),
        (marks["end_c"], PLAYER_C),
        (marks["end_late"], PLAYER_A),
        (marks["end_a2"], PLAYER_A),
        (marks["end_c2"], PLAYER_C),
        (marks["end_b2"], PLAYER_B),
        (marks["end_c3"], PLAYER_C),
    ]
    assert all(e.entity_id in (COMP_A, COMP_B, COMP_C) for e in ends)
    # an unknown player's component is skipped
    assert decode_interaction_ends(payload, frozenset({PLAYER_A})) == tuple(e for e in ends if e.player_entity_id == PLAYER_A)


def test_reinforcements_go_to_the_nearest_interaction_end_after_the_pool_write():
    payload, marks = _payload()
    pool = decode_reinforcement_pool(payload)
    assert [w.remaining for w in pool] == [10, 9, 8, 7, 6, 5, 4, 3]
    ends = decode_interaction_ends(payload, frozenset({PLAYER_A, PLAYER_B, PLAYER_C}))
    attrs = attribute_reinforcements(pool, ends, {PLAYER_A, PLAYER_B, PLAYER_C})
    assert [a.remaining for a in attrs] == [9, 8, 7, 6, 5, 4, 3]
    first, second, third, fourth, fifth, sixth, seventh = attrs
    assert first.player_entity_id == PLAYER_A and first.candidates == (PLAYER_A, PLAYER_B) and first.confidence == "ambiguous"
    assert first.gap_bytes == marks["end_a"] - (marks["dec9"] + POOL_FIELD_AT)
    assert second.player_entity_id == PLAYER_C and second.candidates == (PLAYER_C,) and second.confidence == "probable"
    assert third.player_entity_id is None and third.candidates == () and third.confidence is None and third.gap_bytes is None
    # two decrements within one window take two different ends, in order
    assert (fourth.player_entity_id, fifth.player_entity_id) == (PLAYER_A, PLAYER_C)
    # ends only after the second of two writes: the first stays unattributed
    assert sixth.player_entity_id is None and sixth.candidates == ()
    assert seventh.player_entity_id == PLAYER_B and seventh.candidates == (PLAYER_B, PLAYER_C) and seventh.confidence == "ambiguous"
    assert seventh.gap_bytes == marks["end_b2"] - (marks["dec3"] + POOL_FIELD_AT)
    # only defenders are candidates
    assert attribute_reinforcements(pool, ends, {PLAYER_B})[0].candidates == (PLAYER_B,)
    assert attribute_reinforcements(pool, ends, set())[0].player_entity_id is None


def test_attribution_accepts_plain_pool_writes():
    pool = (PoolWrite(0, 10), PoolWrite(1000, 9), PoolWrite(1500, 9), PoolWrite(2000, 10), PoolWrite(2500, 9))
    attrs = attribute_reinforcements(pool, (), {PLAYER_A})
    # a refund (9 -> 10) is not a decrement; repeated values are not either
    assert [(a.offset, a.remaining) for a in attrs] == [(1000, 9), (2500, 9)]
