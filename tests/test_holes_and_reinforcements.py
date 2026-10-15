"""Hole events from wall hits and reinforcement attribution from packet gaps (both ESTIMATED)."""

from dataclasses import dataclass

from r6analytics.derive.holes import cluster_holes, describe_hole, hole_kind, rooms_around
from r6analytics.ingest.own_adapter import _reinforcement_events
from r6analytics.web.rooms import RoomIndex


def test_cluster_holes_groups_hits_by_player_place_and_time():
    hits = [{"t": 10 + i * 0.3, "x": 5 + (i % 2) * 0.4, "y": 5, "z": 1, "username": "A", "large": i < 3} for i in range(25)]
    hits += [{"t": 40, "x": 5.5, "y": 5, "z": 1, "username": "A", "large": False}]       # later: new hole
    hits += [{"t": 10.2, "x": 30, "y": 5, "z": 1, "username": "A", "large": False}]      # far away: new hole
    hits += [{"t": 10.1, "x": 5, "y": 5, "z": 1, "username": "B", "large": False}]       # other player
    hits += [{"t": None, "x": 5, "y": 5, "z": 1, "username": "A", "large": False}, {"t": 1, "x": 1, "y": 1, "z": 1, "username": None, "large": True}]
    holes = cluster_holes(hits)
    assert [(h["username"], h["hits"]) for h in holes] == [("A", 25), ("B", 1), ("A", 1), ("A", 1)]
    big = holes[0]
    assert big["kind"] == "large hole (est. walkable)" and big["large"] == 3 and big["tool"] == "breach / shotgun" and big["t"] == 10
    assert hole_kind(8) == "medium hole (est. vault / sight line)" and hole_kind(7) == "small hole(s)"


def test_describe_hole_names_the_rooms_on_both_sides():
    rooms = RoomIndex([
        {"map": "Bank", "name": "Kitchen", "points": [[0, 0], [10, 0], [10, 10], [0, 10]]},
        {"map": "Bank", "name": "Bar", "points": [[10, 0], [20, 0], [20, 10], [10, 10]]},
    ])
    room_of = rooms.resolver("Bank")
    hole = {"t": 1, "x": 10, "y": 5, "z": 1, "hits": 30, "large": 2, "kind": hole_kind(30), "tool": "breach / shotgun"}
    assert rooms_around(room_of, 10, 5, 1) == ["Bar", "Kitchen"] or rooms_around(room_of, 10, 5, 1) == ["Kitchen", "Bar"]
    text = describe_hole(hole, room_of)
    assert text.startswith("large hole (est. walkable) between ") and "Kitchen" in text and "Bar" in text and text.endswith(", 30 hits, breach / shotgun")
    assert describe_hole(hole) == "large hole (est. walkable), 30 hits, breach / shotgun"
    inside = {"t": 1, "x": 5, "y": 5, "z": 1, "hits": 2, "large": 0, "kind": hole_kind(2), "tool": None}
    assert describe_hole(inside, room_of) == "small hole(s) in Kitchen, 2 hits"
    assert describe_hole({**inside, "hits": 1}, room_of) == "small hole(s) in Kitchen, 1 hit"


@dataclass
class _Write:
    offset: int
    remaining: int


@dataclass
class _Sample:
    offset: int
    x: float
    y: float
    z: float


class _FakeClock:
    """Event clock: offset -> seconds remaining in preparation; elapsed = -seconds."""

    def at(self, offset):
        return 45 - offset // 100

    def phase(self, offset):
        return "preparation"

    def elapsed_action(self, offset):
        return float(-(45 - offset // 100))


def test_reinforcement_attributed_to_the_defender_with_a_packet_gap():
    # offsets map 1:1 to the estimated clock here (100 bytes = 1 s, prep starts at -45)
    estimate = lambda offset: -45.0 + offset / 100.0  # noqa: E731
    moving = [_Sample(o, o / 100.0, 0.0, 1.0) for o in range(0, 4000, 100)]            # walks the whole time
    still = [_Sample(o, 3.0, 3.0, 1.0) for o in range(0, 1000, 100)]                   # walks ...
    still += [_Sample(1500, 3.0, 3.0, 1.0)]                                             # 5 s gap, no displacement
    still += [_Sample(o, 3.0 + (o - 1500) / 100.0, 3.0, 1.0) for o in range(1600, 4000, 100)]
    positions = {11: moving, 12: still}
    pawn_of = {1: 11, 2: 12}
    side_of = {1: "Defense", 2: "Defense", 3: "Attack"}
    names = {1: "Walker", 2: "Builder"}
    pool = (_Write(50, 10), _Write(1250, 9), _Write(3000, 8))  # decrements at -32.5 s (inside the gap) and at -15 s
    events = _reinforcement_events(pool, _FakeClock(), estimate, positions, pawn_of, side_of, names.get)
    assert [e["remaining"] for e in events] == [9, 8]
    assert events[0]["username"] == "Builder" and events[0]["confidence"] == "estimated" and events[0]["position"] == {"x": 3.0, "y": 3.0, "z": 1.0}
    assert events[1]["username"] is None and events[1]["confidence"] is None and events[1]["candidates"] == []
    # a dead defender is never a candidate
    events = _reinforcement_events(pool, _FakeClock(), estimate, positions, pawn_of, side_of, names.get, {2: 100})
    assert events[0]["username"] is None
