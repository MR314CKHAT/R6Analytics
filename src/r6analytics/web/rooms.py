"""User-drawn room polygons (world coordinates) -> room names for positions.

The replays carry no room names on the current build; the user draws polygons per
map on a calibrated blueprint image (web app, Settings -> Map images & rooms) and
every position can then be labelled. Polygons live in the settings table (key
``rooms``) as a list of ``{map, name, z_min, z_max, points: [[x, y], ...]}``;
``z_min``/``z_max`` are absolute world metres and optional.
"""

from __future__ import annotations

import json
from typing import Any, Callable


def point_in_polygon(x: float, y: float, points: list[list[float]]) -> bool:
    """Even-odd rule; points on the boundary count as inside."""
    inside = False
    n = len(points)
    if n < 3:
        return False
    j = n - 1
    for i in range(n):
        xi, yi = points[i]
        xj, yj = points[j]
        if (yi > y) != (yj > y):
            cross = (xj - xi) * (y - yi) / (yj - yi) + xi
            if x < cross:
                inside = not inside
            elif x == cross:
                return True
        j = i
    return inside


def clean_rooms(raw: Any) -> list[dict[str, Any]]:
    """Validate a room list from the API/settings; raises ValueError on bad input."""
    if not isinstance(raw, list):
        raise ValueError("rooms must be a list")
    out: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("each room must be an object")
        name = str(item.get("name") or "").strip()[:80]
        map_name = str(item.get("map") or "").strip()[:80]
        points = item.get("points")
        if not name or not map_name:
            raise ValueError("room needs a map and a name")
        if not isinstance(points, list) or len(points) < 3 or len(points) > 400:
            raise ValueError(f"room {name!r} needs 3..400 points")
        pts: list[list[float]] = []
        for p in points:
            if not isinstance(p, (list, tuple)) or len(p) != 2 or not all(isinstance(v, (int, float)) for v in p):
                raise ValueError(f"room {name!r}: points must be [x, y] numbers")
            pts.append([round(float(p[0]), 2), round(float(p[1]), 2)])
        entry: dict[str, Any] = {"map": map_name, "name": name, "points": pts}
        for key in ("z_min", "z_max"):
            value = item.get(key)
            if value is None or value == "":
                continue
            if not isinstance(value, (int, float)):
                raise ValueError(f"room {name!r}: {key} must be a number")
            entry[key] = float(value)
        if "z_min" in entry and "z_max" in entry and entry["z_min"] > entry["z_max"]:
            entry["z_min"], entry["z_max"] = entry["z_max"], entry["z_min"]
        out.append(entry)
    return out


class RoomIndex:
    """Room lookup by map name (case-insensitive), position and absolute z."""

    def __init__(self, rooms: list[dict[str, Any]]) -> None:
        self._by_map: dict[str, list[dict[str, Any]]] = {}
        for room in rooms:
            self._by_map.setdefault(str(room.get("map", "")).lower(), []).append(room)

    @classmethod
    def from_json(cls, raw: str | None) -> "RoomIndex":
        try:
            rooms = clean_rooms(json.loads(raw or "[]"))
        except (ValueError, TypeError):
            rooms = []
        return cls(rooms)

    def rooms_for(self, map_name: str | None) -> list[dict[str, Any]]:
        return list(self._by_map.get((map_name or "").lower(), []))

    def __bool__(self) -> bool:
        return any(self._by_map.values())

    def at(self, map_name: str | None, x: float, y: float, z: float | None = None) -> str | None:
        best: tuple[float, str] | None = None
        for room in self.rooms_for(map_name):
            lo, hi = room.get("z_min"), room.get("z_max")
            if z is not None:
                if lo is not None and z < lo - 0.01:
                    continue
                if hi is not None and z > hi + 0.01:
                    continue
            if not point_in_polygon(x, y, room["points"]):
                continue
            span = (hi - lo) if lo is not None and hi is not None else float("inf")
            if best is None or span < best[0]:
                best = (span, room["name"])
        return best[1] if best else None

    def resolver(self, map_name: str | None) -> Callable[[dict[str, Any]], str | None] | None:
        """``sample -> room name`` for one map, or None when the map has no rooms."""
        if not self.rooms_for(map_name):
            return None

        def room_of(sample: dict[str, Any]) -> str | None:
            try:
                return self.at(map_name, float(sample["x"]), float(sample["y"]), float(sample["z"]) if sample.get("z") is not None else None)
            except (KeyError, TypeError, ValueError):
                return None

        return room_of
