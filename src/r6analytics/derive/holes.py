"""Wall hits -> hole events (ESTIMATED size), optionally named by room polygons.

A destruction update hits one wall panel; a breach charge or a shotgun blast
produces many updates within a second, a rotate takes dozens. This groups the hits
of one player that lie within ``RADIUS_M`` of each other and ``GAP_S`` of estimated
time into one hole event and estimates its kind from the hit count. The thresholds
come from the hit-count distribution over 232 Y11S3 rounds (clusters: 6418 under 5
hits, 1889 with 5-9, 827 with 10-14, 428 with 15-19, 500 with 20+); the game's own
hole geometry is NOT decoded (docs/KNOWN_LIMITATIONS.md), so the kind stays an
estimate and is labelled as such everywhere.
"""

from __future__ import annotations

import math
from typing import Any, Callable, Iterable

RADIUS_M = 2.0
GAP_S = 5.0
#: hit count -> estimated kind (lower bound inclusive)
KINDS = ((20, "large hole (est. walkable)"), (8, "medium hole (est. vault / sight line)"), (1, "small hole(s)"))
NEIGHBOUR_M = 1.2  # radius sampled around the panel to find the rooms on both sides of a wall


def hole_kind(hits: int) -> str:
    for lower, label in KINDS:
        if hits >= lower:
            return label
    return "small hole(s)"


def cluster_holes(hits: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """``hits``: {t, x, y, z, username, large} -> hole events sorted by time.

    Hits without a username or time are ignored (they cannot be attributed).
    """
    by_user: dict[str, list[dict[str, Any]]] = {}
    for h in hits:
        if not h.get("username") or h.get("t") is None or h.get("x") is None:
            continue
        by_user.setdefault(h["username"], []).append(h)
    out: list[dict[str, Any]] = []
    for user, items in by_user.items():
        items.sort(key=lambda h: h["t"])
        clusters: list[dict[str, Any]] = []
        for h in items:
            for c in clusters:
                if h["t"] - c["t_last"] <= GAP_S and math.hypot(h["x"] - c["x"], h["y"] - c["y"]) <= RADIUS_M and abs(h["z"] - c["z"]) <= 2.5:
                    n = c["hits"]
                    c["x"] = (c["x"] * n + h["x"]) / (n + 1)
                    c["y"] = (c["y"] * n + h["y"]) / (n + 1)
                    c["z"] = (c["z"] * n + h["z"]) / (n + 1)
                    c["hits"] = n + 1
                    c["large"] += 1 if h.get("large") else 0
                    c["t_last"] = h["t"]
                    break
            else:
                clusters.append({"username": user, "t": h["t"], "t_last": h["t"], "x": h["x"], "y": h["y"], "z": h["z"], "hits": 1, "large": 1 if h.get("large") else 0})
        for c in clusters:
            c["kind"] = hole_kind(c["hits"])
            c["tool"] = "breach / shotgun" if c["large"] else None
            c["x"], c["y"], c["z"] = round(c["x"], 2), round(c["y"], 2), round(c["z"], 2)
            out.append(c)
    out.sort(key=lambda c: c["t"])
    return out


def rooms_around(room_of: Callable[[dict[str, Any]], str | None], x: float, y: float, z: float, radius: float = NEIGHBOUR_M) -> list[str]:
    """Rooms found on a circle around a wall panel: 2 names = the wall sits between them."""
    found: list[str] = []
    for k in range(8):
        a = 2 * math.pi * k / 8
        name = room_of({"x": x + radius * math.cos(a), "y": y + radius * math.sin(a), "z": z})
        if name and name not in found:
            found.append(name)
    return found


def describe_hole(hole: dict[str, Any], room_of: Callable[[dict[str, Any]], str | None] | None = None) -> str:
    """``large hole (est. walkable) between Kitchen and Bar, 34 hits, breach / shotgun``"""
    where = ""
    if room_of:
        rooms = rooms_around(room_of, hole["x"], hole["y"], hole["z"])
        if len(rooms) >= 2:
            where = f" between {rooms[0]} and {rooms[1]}"
        elif rooms:
            where = f" in {rooms[0]}"
    tool = f", {hole['tool']}" if hole.get("tool") else ""
    hits = f"{hole['hits']} hit" if hole["hits"] == 1 else f"{hole['hits']} hits"
    return f"{hole['kind']}{where}, {hits}{tool}"
