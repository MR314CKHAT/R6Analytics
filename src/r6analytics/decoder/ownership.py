"""Entity ownership map: which player owns which entity (docs/REPLAY_FORMAT.md 11.12).

Attribution in this project is structural: "who" is the player entity reached by
walking parent links upwards. `framing.py` knows two declaration forms (``0x1b``
links and ``0x1a`` links inside ``0x23`` chains). Measured on Y10S1 and Y11S3,
two more forms carry most of the loadout:

* **array links** ``1e [field] [u32 index] [child] [class]`` inside a chain - the
  element belongs to the chain's entity (gadget instances, drones, the
  reinforcement pool are arrays of class ``2165E792``);
* **items that follow a** ``0x1b`` **link** (``22`` / ``26`` / ``1a`` / ``1e``) -
  the chain continues on the link's PARENT. Defenders' weapon slots are declared
  this way (``1b [I] EDE5ACBC [0] 0 1a 9327A12B [slot] 0EAA2BE0``), which is why a
  parser that ignores the form sees their weapons as unowned.

The map is built once per payload and reused by the weapon and deployable
decoders. Only ids shaped like the measured ones (``0x00000000F0xxxxxx``) are
accepted, so random bytes cannot create edges.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterator

from .framing import ENTITY_SIZE, TAG_ENTITY_FIELD, TAG_LINK, find_all, u64

TAG_FIELD = 0x22
TAG_ARRAY_FIELD = 0x26
TAG_CHILD_LINK = 0x1A
TAG_ARRAY_LINK = 0x1E

#: Measured entity id shape on both builds: high dword 0, top byte of the low dword 0xF0.
ENTITY_PREFIX = 0xF0
#: Guard against walking into garbage after a link.
MAX_ITEMS_AFTER_LINK = 80


def plausible_entity(value: int) -> bool:
    return bool(value) and (value >> 32) == 0 and (value >> 24) == ENTITY_PREFIX


@dataclass(frozen=True)
class Edge:
    """``child`` is declared under ``parent`` through ``field`` (hex) with ``child_class`` (hex)."""

    parent: int
    field: str
    child_class: str
    offset: int
    array: bool = False


def iter_items(payload: bytes, pos: int, limit: int = MAX_ITEMS_AFTER_LINK) -> Iterator[tuple[int, int]]:
    """``(tag, offset)`` of consecutive ``22``/``26``/``1a``/``1e`` items from *pos*.

    Stops at the first byte that is not one of these tags, which is how the end
    of a chain is recognised (the next record starts with ``23``/``1b``/...).
    """
    size = len(payload)
    for _ in range(limit):
        if pos >= size:
            return
        tag = payload[pos]
        if tag == TAG_FIELD and pos + 6 <= size:
            yield tag, pos
            pos += 6 + payload[pos + 5]
        elif tag == TAG_ARRAY_FIELD and pos + 10 <= size:
            yield tag, pos
            pos += 10 + payload[pos + 9]
        elif tag == TAG_CHILD_LINK and pos + 17 <= size:
            yield tag, pos
            pos += 17
        elif tag == TAG_ARRAY_LINK and pos + 21 <= size:
            yield tag, pos
            pos += 21
        else:
            return


class Ownership:
    """Parent map plus the upward walk used for attribution."""

    def __init__(self, parent_of: dict[int, Edge]) -> None:
        self.parent_of = parent_of

    def owner(self, entity: int, players: set[int] | frozenset[int], depth: int = 8) -> tuple[int | None, tuple[Edge, ...]]:
        """(player entity or None, edges walked from *entity* upwards)."""
        steps: list[Edge] = []
        current = entity
        for _ in range(depth):
            if current in players:
                return current, tuple(steps)
            edge = self.parent_of.get(current)
            if edge is None:
                return None, tuple(steps)
            steps.append(edge)
            current = edge.parent
        return None, tuple(steps)

    def children_of_class(self, child_class: str) -> dict[int, Edge]:
        return {child: edge for child, edge in self.parent_of.items() if edge.child_class == child_class}


def build_ownership(payload: bytes) -> Ownership:
    """Scan every declaration form once; the first declaration of a child wins."""
    parent_of: dict[int, Edge] = {}

    def add(child: int, parent: int, field: str, child_class: str, offset: int, array: bool) -> None:
        if plausible_entity(child) and plausible_entity(parent):
            parent_of.setdefault(child, Edge(parent, field, child_class, offset, array))

    def attach(entity: int, pos: int) -> None:
        for tag, at in iter_items(payload, pos):
            if tag == TAG_CHILD_LINK:
                add(u64(payload, at + 5), entity, payload[at + 1 : at + 5].hex(), payload[at + 13 : at + 17].hex(), at, False)
            elif tag == TAG_ARRAY_LINK:
                add(u64(payload, at + 9), entity, payload[at + 1 : at + 5].hex(), payload[at + 17 : at + 21].hex(), at, True)

    for pos in find_all(payload, bytes((TAG_LINK,))):
        if pos + 25 > len(payload):
            break
        parent = u64(payload, pos + 1)
        if not plausible_entity(parent):
            continue
        child = u64(payload, pos + 1 + ENTITY_SIZE + 4)
        add(child, parent, payload[pos + 9 : pos + 13].hex(), payload[pos + 21 : pos + 25].hex(), pos, False)
        attach(parent, pos + 25)
    for pos in find_all(payload, bytes((TAG_ENTITY_FIELD,))):
        if pos + 14 > len(payload):
            break
        entity = u64(payload, pos + 1)
        if not plausible_entity(entity):
            continue
        attach(entity, pos + 14 + payload[pos + 13])
    return Ownership(parent_of)
