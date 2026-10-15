"""Own decoder for interaction ends and reinforcement attribution (docs/REPLAY_FORMAT.md 17).

Every player's interaction component (link ``E8D1E539``, class ``579FB57B`` - the
same component that owns the weapon and gadget slots) carries a small state
machine: ``66AC7724`` (kind, 0 = idle), ``6FD528EB`` (phase), ``A4DC8DD4`` (flag)
and others. The kinds are generic (hundreds of interactions per round: picking
things up, barricading, reinforcing, ...), so the STATE says nothing about which
action a player is in. The END of an interaction does: it is one chain that
resets the component (``66AC7724 = 0``, ``6FD528EB = 0``, ``5118B327 = 1``,
``EA5F1410 = 1``, usually ``EBF61650 = 0``).

Measured on Y11S3 (4 matches, 41 rounds, 352 pool decrements): the defender who
placed a reinforcement writes that end chain 200-1400 bytes AFTER the team
pool write (`utility.decode_reinforcement_pool`), peak at 300-800 bytes; other
defenders have one in that window in about 1 % of the cases per defender. Rule:
the defender whose interaction end is nearest within `REINFORCE_END_WINDOW_BYTES`
after the pool write. Result: 265 unique, 75 with a second candidate in the
window (nearest wins), 12 none. Checked against an independent signal - the
reinforcement slot leaving the hand (``03994083`` / ``3BD73FC1`` 1 -> 0 within
1000 bytes after the decrement, which happens in 45 % of the cases because the
player often keeps the next reinforcement in hand): 168 of 177 agree (95 %).
No oracle names the reinforcer, so the capability stays ``partial``.
"""

from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass

from .framing import ENTITY_SIZE, TAG_ENTITY_FIELD, TAG_FIELD, find_all, read_chain, u64
from .ownership import Ownership, build_ownership, plausible_entity

KIND_FIELD = bytes.fromhex("66ac7724")
PHASE_FIELD = bytes.fromhex("6fd528eb")

#: Measured gap pool write -> reinforcer's interaction end: 200-1400 bytes (peak 300-800).
#: Two walls finishing within ~2 s write the pool twice BEFORE either end chain; a
#: wider window for such pairs was tried and only moved attributions from
#: ``probable`` to ``ambiguous`` (order inside the pair is unknowable), so the
#: window stays fixed and the first of such a pair stays unattributed.
REINFORCE_END_WINDOW_BYTES = 2000
#: A chain never spans more than this (32 fields of at most 260 bytes is the format limit).
_MAX_CHAIN_SPAN = 8400

PROBABLE = "probable"
AMBIGUOUS = "ambiguous"


@dataclass(frozen=True)
class InteractionEnd:
    """One reset of a player's interaction component (``66AC7724`` written as 0)."""

    offset: int  # chain header
    entity_id: int  # the interaction component
    player_entity_id: int


@dataclass(frozen=True)
class ReinforcementAttribution:
    """One pool decrement with the defender whose interaction ended right after it."""

    offset: int  # the pool write
    remaining: int
    player_entity_id: int | None  # nearest candidate, None when nobody fits
    candidates: tuple[int, ...]  # every defender with an end in the window, nearest first
    gap_bytes: int | None

    @property
    def confidence(self) -> str | None:
        if not self.candidates:
            return None
        return PROBABLE if len(self.candidates) == 1 else AMBIGUOUS


def _chain_header_before(payload: bytes, item_offset: int) -> int | None:
    """Header offset of the ``0x23`` chain that contains the ``0x22`` item at *item_offset*."""
    start = max(0, item_offset - _MAX_CHAIN_SPAN)
    at = payload.rfind(bytes((TAG_ENTITY_FIELD,)), start, item_offset)
    while at >= 0:
        if at + 1 + ENTITY_SIZE <= len(payload) and plausible_entity(u64(payload, at + 1)):
            if any(write.offset == item_offset for write in read_chain(payload, at)):
                return at
        at = payload.rfind(bytes((TAG_ENTITY_FIELD,)), start, at)
    return None


def decode_interaction_ends(
    payload: bytes,
    player_entities: set[int] | frozenset[int],
    ownership: Ownership | None = None,
    start: int = 0,
) -> tuple[InteractionEnd, ...]:
    """Every interaction end of every player, in payload order (from *start*)."""
    owners = ownership or build_ownership(payload)
    resolved: dict[int, int | None] = {}
    out: list[InteractionEnd] = []
    needle = KIND_FIELD + b"\x04" + b"\x00\x00\x00\x00"
    for pos in find_all(payload, needle, start):
        header: int | None = None
        if pos >= 1 + ENTITY_SIZE and payload[pos - 1 - ENTITY_SIZE] == TAG_ENTITY_FIELD:
            header = pos - 1 - ENTITY_SIZE
        elif pos >= 1 and payload[pos - 1] == TAG_FIELD:
            header = _chain_header_before(payload, pos - 1)
        if header is None:
            continue
        entity = u64(payload, header + 1)
        if not plausible_entity(entity):
            continue
        if entity not in resolved:
            resolved[entity], _ = owners.owner(entity, player_entities)
        player = resolved[entity]
        if player is None:
            continue
        out.append(InteractionEnd(header, entity, player))
    return tuple(out)


def attribute_reinforcements(
    pool: tuple,
    ends: tuple[InteractionEnd, ...],
    defenders: set[int] | frozenset[int],
    window: int = REINFORCE_END_WINDOW_BYTES,
) -> tuple[ReinforcementAttribution, ...]:
    """One entry per pool decrement (`utility.PoolWrite` sequence), in order.

    Every interaction end is used at most once: when two decrements share a
    window, the earlier one takes the nearest end and the later one the next
    unused end.
    """
    offsets: dict[int, list[int]] = {}
    for end in ends:
        if end.player_entity_id in defenders:
            offsets.setdefault(end.player_entity_id, []).append(end.offset)
    for values in offsets.values():
        values.sort()
    decrements = []
    previous: int | None = None
    for write in pool:
        if previous is not None and write.remaining < previous:
            decrements.append(write)
        previous = write.remaining
    used: set[tuple[int, int]] = set()
    out: list[ReinforcementAttribution] = []
    for write in decrements:
        found: list[tuple[int, int]] = []
        for player, values in offsets.items():
            at = bisect_left(values, write.offset)
            while at < len(values) and (player, values[at]) in used:
                at += 1
            if at < len(values) and values[at] - write.offset <= window:
                found.append((values[at] - write.offset, player))
        found.sort()
        if found:
            used.add((found[0][1], write.offset + found[0][0]))
        out.append(
            ReinforcementAttribution(
                write.offset,
                write.remaining,
                found[0][1] if found else None,
                tuple(player for _, player in found),
                found[0][0] if found else None,
            )
        )
    return tuple(out)
