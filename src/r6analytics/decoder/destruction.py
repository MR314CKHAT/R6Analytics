"""Own decoder for wall destruction in the movement section (docs/REPLAY_FORMAT.md 14.5).

Measured on Y10S1 round 1 of the first match and spot-checked on others:

* World objects (wall panels, doors, hatches) have 5-byte ids (not ``F0``
  prefixed). 160 of them per round get a spawn record (``60 73 85 FE`` type
  ``C0 1F``) with their world position at body offset +6.
* A destruction update is an FC-UPDATE packet of type ``40 01`` (small hole:
  bullets, melee) or ``40 02`` (large: breach charge, shotgun, hammer) on such
  an object; **body offset 36 holds the pawn that caused it**. 248 of 271
  ``40 01`` packets and 21 of 25 ``40 02`` packets carry a pawn; the rest are
  updates without an instigator. ``40 02`` bodies (387-707 bytes) shrink across
  updates of the same panel - the remaining wall polygon - and are not decoded.

What this gives: who (pawn -> player, `pawns.py`) made holes in which panel
(position known) and roughly when (`movement_clock.py`). Hole size and kind
(foot hole, head hole, rotation) would need the polygon.
"""

from __future__ import annotations

from dataclasses import dataclass
from struct import unpack_from

from .framing import find_all, u64

UPDATE_MAGIC = b"\x60\x73\x85\xfe"
SPAWN_TYPE = (0xC0, 0x1F)
SMALL_TYPE = (0x40, 0x01)
LARGE_TYPE = (0x40, 0x02)
PAWN_REF_OFFSET = 36  # in the packet body (after the 6-byte header)


def is_world_entity(value: int) -> bool:
    return bool(value) and (value >> 24) != 0xF0 and not (value >> 40)


@dataclass(frozen=True)
class WorldObject:
    entity_id: int
    position: tuple[float, float, float]


@dataclass(frozen=True)
class DestructionUpdate:
    offset: int
    entity_id: int  # world object (panel)
    pawn_entity_id: int | None
    large: bool  # 40 02 = large (polygon update), 40 01 = small


def decode_world_objects(payload: bytes, end: int | None = None) -> dict[int, WorldObject]:
    stop = len(payload) if end is None else end
    out: dict[int, WorldObject] = {}
    for pos in find_all(payload, UPDATE_MAGIC, 0, stop):
        if pos < 12 or pos + 18 > len(payload) or (payload[pos + 4], payload[pos + 5]) != SPAWN_TYPE:
            continue
        entity = u64(payload, pos - 12)
        if not is_world_entity(entity) or entity in out:
            continue
        x, y, z = unpack_from("<3f", payload, pos + 6)
        if abs(x) < 500 and abs(y) < 500 and abs(z) < 500:
            out[entity] = WorldObject(entity, (x, y, z))
    return out


def decode_destruction(
    payload: bytes, pawns: set[int] | frozenset[int], end: int | None = None
) -> tuple[DestructionUpdate, ...]:
    """Destruction updates of world objects, in payload (= time) order."""
    stop = len(payload) if end is None else end
    out: list[DestructionUpdate] = []
    for pos in find_all(payload, UPDATE_MAGIC, 0, stop):
        if pos < 12:
            continue
        kind = (payload[pos + 4], payload[pos + 5])
        if kind not in (SMALL_TYPE, LARGE_TYPE):
            continue
        entity = u64(payload, pos - 12)
        if not is_world_entity(entity):
            continue
        size = unpack_from("<I", payload, pos - 4)[0]
        ref_at = pos + 6 + PAWN_REF_OFFSET
        pawn = None
        if size >= PAWN_REF_OFFSET + 8 + 2 and ref_at + 8 <= len(payload):
            candidate = u64(payload, ref_at)
            if candidate in pawns:
                pawn = candidate
        out.append(DestructionUpdate(pos, entity, pawn, kind == LARGE_TYPE))
    return tuple(out)
