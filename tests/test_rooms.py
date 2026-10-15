"""User-drawn room polygons -> room names (web app)."""

import json

import pytest

from r6analytics.io.protocol_report import render_round
from r6analytics.web.rooms import RoomIndex, clean_rooms, point_in_polygon
from test_protocol_report import _payload

SQUARE = [[0, 0], [10, 0], [10, 10], [0, 10]]


def test_point_in_polygon_even_odd_and_boundary():
    assert point_in_polygon(5, 5, SQUARE)
    assert not point_in_polygon(15, 5, SQUARE)
    assert point_in_polygon(10, 5, SQUARE)  # boundary counts as inside
    concave = [[0, 0], [10, 0], [10, 10], [5, 5], [0, 10]]
    assert point_in_polygon(2, 8, concave) and not point_in_polygon(5, 8, concave)
    assert not point_in_polygon(1, 1, [[0, 0], [1, 1]])  # degenerate


def test_clean_rooms_validates_and_rounds():
    rooms = clean_rooms([{"map": "Bank", "name": " Lobby ", "points": [[0, 0.123], [10, 0], [10, 10]], "z_min": 3, "z_max": 1}])
    assert rooms == [{"map": "Bank", "name": "Lobby", "points": [[0.0, 0.12], [10.0, 0.0], [10.0, 10.0]], "z_min": 1.0, "z_max": 3.0}]
    with pytest.raises(ValueError):
        clean_rooms([{"map": "Bank", "name": "x", "points": [[0, 0], [1, 1]]}])
    with pytest.raises(ValueError):
        clean_rooms([{"map": "", "name": "x", "points": SQUARE}])
    with pytest.raises(ValueError):
        clean_rooms([{"map": "Bank", "name": "x", "points": [[0, "a"], [1, 1], [2, 2]]}])
    with pytest.raises(ValueError):
        clean_rooms("nope")


def test_room_index_prefers_the_tightest_level_and_ignores_other_maps():
    index = RoomIndex.from_json(json.dumps([
        {"map": "Bank", "name": "Lobby", "points": SQUARE},
        {"map": "Bank", "name": "Lobby 2F", "points": SQUARE, "z_min": 3.0, "z_max": 6.0},
        {"map": "Chalet", "name": "Kitchen", "points": SQUARE},
    ]))
    assert index and index.at("bank", 5, 5, 0.0) == "Lobby"
    assert index.at("Bank", 5, 5, 4.0) == "Lobby 2F"  # tighter z range wins
    assert index.at("Bank", 5, 5, None) in ("Lobby", "Lobby 2F")
    assert index.at("Bank", 50, 50, 0.0) is None and index.at("Oregon", 5, 5, 0.0) is None
    assert index.resolver("Oregon") is None
    room_of = index.resolver("Bank")
    assert room_of({"x": 5, "y": 5, "z": 0}) == "Lobby" and room_of({"x": "bad"}) is None
    assert not RoomIndex.from_json("not json")


def test_protocol_names_rooms_when_a_resolver_is_given():
    payload = _payload()
    track = payload["playerPositions"][0]["samples"]
    xs = [s["x"] for s in track]
    ys = [s["y"] for s in track]
    rooms = RoomIndex([{"map": "Bank", "name": "Vault", "points": [[min(xs) - 1, min(ys) - 1], [max(xs) + 1, min(ys) - 1], [max(xs) + 1, max(ys) + 1], [min(xs) - 1, max(ys) + 1]]}])
    text = "\n".join(render_round(payload, rooms.resolver("Bank")))
    assert "Vault: " in text and "kills Bravo (Smoke) headshot, distance ~20 m from Vault" in text
    assert "Vault" not in "\n".join(render_round(payload))
