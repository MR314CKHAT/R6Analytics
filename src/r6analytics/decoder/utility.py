"""Own decoder for utility: reinforcement pool and gadget counters (point 9).

Measured on Y10S1 and Y11S3 (docs/REPLAY_FORMAT.md section 11.10):

* **Reinforcements** - the defending team entity carries field ``67DE20F8``: it is
  written with ``10`` at round start and counts down as walls/hatches are
  reinforced (a cancelled reinforcement gives one back). Team level only: the
  individual reinforcer is not attributable (interaction signals of several
  defenders overlap).
* **Gadget counters** - every player's interaction component
  (``1b [P] E8D1E539 [I] 579FB57B``) links item slots of class ``9F44690A``.
  The slot's field ``14D1BD4F`` is a remaining-count:

  ============  ==================  ==========================================
  Slot field    Slot                Example (Y10S1)
  ============  ==================  ==========================================
  ``4CD6A0C7``  operator gadget     Kapkan 4..0, Mute 3..0, Nomad 3 -> 2
  ``D890B5F7``  secondary gadget    1 -> 0 (grenade, wire, ...)
  ``EDE5ACBC``  drones (attackers)  0 -> 2
  ============  ==================  ==========================================

  A decrease is reported as a use. The gadget TYPE is not in the slot; some
  operators keep their count in other fields (e.g. Solis, Iana, Amaru) and are
  not covered - hence capability ``gadget_usage`` = partial.
"""

from __future__ import annotations

from dataclasses import dataclass
from struct import unpack

from .framing import (
    ENTITY_SIZE,
    TAG_ENTITY_FIELD,
    TAG_FIELD,
    find_all,
    iter_chain_child_links,
    iter_links,
    read_chain_through_links,
    u64,
)

_POOL_FIELD = bytes.fromhex("67de20f8")
_INTERACTION_FIELD = bytes.fromhex("e8d1e539")
_INTERACTION_CLASS = bytes.fromhex("579fb57b")
_SLOT_CLASS = bytes.fromhex("9f44690a")
_COUNT_FIELD = bytes.fromhex("14d1bd4f")
SLOT_KINDS = {
    bytes.fromhex("4cd6a0c7"): "operator_gadget",
    bytes.fromhex("d890b5f7"): "secondary_gadget",
    bytes.fromhex("ede5acbc"): "drone",
}

#: Measured: every round's pool is first written with this value.
REINFORCEMENTS_PER_ROUND = 10


@dataclass(frozen=True)
class PoolWrite:
    offset: int
    remaining: int


@dataclass(frozen=True)
class GadgetCount:
    offset: int
    player_entity_id: int
    slot: str
    remaining: int


def decode_reinforcement_pool(payload: bytes) -> tuple[PoolWrite, ...]:
    """Every write of the reinforcement pool, in payload order."""
    out: list[PoolWrite] = []
    for pos in find_all(payload, _POOL_FIELD + b"\x04"):
        entity_tag = pos - 1 - ENTITY_SIZE
        selected = entity_tag >= 0 and payload[entity_tag] == TAG_ENTITY_FIELD
        continued = pos >= 1 and payload[pos - 1] == TAG_FIELD
        if not (selected or continued) or pos + 9 > len(payload):
            continue
        out.append(PoolWrite(pos, unpack("<i", payload[pos + 5 : pos + 9])[0]))
    return tuple(out)


def _slots(payload: bytes, interactions: dict[int, int]) -> dict[int, tuple[int, str]]:
    """slot entity -> (player entity, slot kind)."""
    slots: dict[int, tuple[int, str]] = {}
    for interaction, player in interactions.items():
        ib = interaction.to_bytes(ENTITY_SIZE, "little")
        for pos in find_all(payload, b"\x1b" + ib):
            field = payload[pos + 9 : pos + 13]
            child = u64(payload, pos + 13)
            if field in SLOT_KINDS and payload[pos + 21 : pos + 25] == _SLOT_CLASS and child:
                slots.setdefault(child, (player, SLOT_KINDS[field]))
        for header in find_all(payload, bytes((TAG_ENTITY_FIELD,)) + ib):
            for field, child, cls in iter_chain_child_links(payload, header):
                if field in SLOT_KINDS and cls == _SLOT_CLASS and child:
                    slots.setdefault(child, (player, SLOT_KINDS[field]))
    return slots


def decode_gadget_counts(
    payload: bytes, player_entities: set[int] | frozenset[int]
) -> tuple[GadgetCount, ...]:
    """Remaining-count writes of every player's gadget slots, in payload order."""
    interactions = {
        link.child: link.parent
        for link in iter_links(payload, _INTERACTION_FIELD, _INTERACTION_CLASS)
        if link.parent in player_entities and link.child
    }
    out: list[GadgetCount] = []
    for slot, (player, kind) in _slots(payload, interactions).items():
        for header in find_all(payload, bytes((TAG_ENTITY_FIELD,)) + slot.to_bytes(ENTITY_SIZE, "little")):
            for write in read_chain_through_links(payload, header):
                if write.field == _COUNT_FIELD and len(write.value) == 4:
                    out.append(GadgetCount(write.offset, player, kind, unpack("<i", write.value)[0]))
    out.sort(key=lambda count: count.offset)
    return tuple(out)
