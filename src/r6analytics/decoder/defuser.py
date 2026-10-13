"""Own defuser decoder: plant/disable timing AND attribution (stage S4).

VERIFIED on the 27-file corpus (docs/REPLAY_FORMAT.md section 11.4):

* Every player entity owns one *defuser-interaction* entity, linked by
  ``1b [player] 27 C0 8D CA [interaction] B2 21 6B F3`` (10 per round, re-linked
  at action start).
* A plant or disable runs on the acting player's own interaction entity:
  ``23 [interaction] E5 8C 06 E9 04 [state]`` starts it (state ``0`` = plant,
  ``1`` = disable, ``2`` = idle), then every frame writes
  ``E9 A3 7F EB 04 [f32 progress]`` followed by the timer string
  ``22 A9 C8 58 D9 [len] "6.976"`` counting down to zero.
* An action is **complete** when its timer reaches ``0.00x``. Completed actions
  end at <= 0.006 s; the closest aborted one stops at 0.059 s. This reproduces the
  reference parser's 6 plant + 2 disable completions exactly (type and clock).

Attribution is structural - the owner of the interaction entity - so it does not
share the reference parser's fallback to ``players[0]`` (8/8 events misattributed
there). Measured: all 19 plant/disable sequences resolve to a player on the
correct side who is alive at that clock (plants: attackers, disables: defenders).
"""

from __future__ import annotations

from dataclasses import dataclass

from .framing import ENTITY_SIZE, TAG_ENTITY_FIELD, TAG_FIELD, iter_links, u32, u64
from .scanner import PatternSet, load_patterns, scan_pattern

_OWNER_FIELD = b"\x27\xc0\x8d\xca"
_INTERACTION_CLASS = b"\xb2\x21\x6b\xf3"
_STATE_FIELD = b"\xe5\x8c\x06\xe9"
_PROGRESS_FIELD = b"\xe9\xa3\x7f\xeb"
_MAX_TIMER_LEN = 16

STATE_PLANT = 0
STATE_DISABLE = 1
STATE_IDLE = 2

#: A timer below this value means the action finished ("0.00x"); see module doc.
COMPLETION_THRESHOLD_SECONDS = 0.01


@dataclass(frozen=True)
class TimerWrite:
    offset: int
    entity_id: int
    seconds_left: float


@dataclass(frozen=True)
class DefuserAction:
    """One plant or disable attempt on one player's interaction entity."""

    kind: str  # "plant" | "disable"
    owner_entity_id: int
    interaction_entity_id: int
    start_offset: int
    end_offset: int
    first_timer: float
    last_timer: float
    completion_offset: int | None

    @property
    def completed(self) -> bool:
        return self.completion_offset is not None


def interaction_owners(payload: bytes) -> dict[int, int]:
    """interaction entity -> owning player entity."""
    return {
        link.child: link.parent
        for link in iter_links(payload, _OWNER_FIELD, _INTERACTION_CLASS)
        if link.child
    }


_CHAINED_FIELDS = (_PROGRESS_FIELD, _STATE_FIELD)


def _timer_entity(payload: bytes, hit: int) -> int | None:
    """Entity of the timer write at *hit* (the ``0x22`` of ``a9c858d9``).

    The timer is a ``0x22`` continuation of a chain that starts with an
    entity-selecting ``0x23``. Measured chains (each link ``[hash] 04 [4 bytes]``):

    * ``23 [E] e9a37feb .. | 22 a9c858d9``                (progress, timer)
    * ``23 [E] e58c06e9 .. 22 e9a37feb .. | 22 a9c858d9``  (state, progress, timer)
    * ``23 [E] e58c06e9 .. | 22 a9c858d9``                (state, final timer)

    Walk back over those fixed-size links to the ``0x23`` header.
    """
    tag_at = hit
    for _ in range(len(_CHAINED_FIELDS) + 1):
        field_at = tag_at - 9
        if field_at < 1 + ENTITY_SIZE:
            return None
        if payload[field_at : field_at + 4] not in _CHAINED_FIELDS or payload[field_at + 4] != 4:
            return None
        if payload[field_at - 1] == TAG_FIELD:
            tag_at = field_at - 1
            continue
        entity_tag = field_at - 1 - ENTITY_SIZE
        if payload[entity_tag] == TAG_ENTITY_FIELD:
            return u64(payload, entity_tag + 1)
        return None
    return None


def decode_timer_writes(
    payload: bytes, interactions: set[int] | frozenset[int], pattern_set: PatternSet | None = None
) -> tuple[TimerWrite, ...]:
    """Non-empty defuser timer strings that resolve to a known interaction entity."""
    patterns = pattern_set or load_patterns()
    out: list[TimerWrite] = []
    for hit in scan_pattern(payload, patterns.by_id("defuser_timer")):
        h = hit.offset
        if h + 6 > len(payload):
            continue
        length = payload[h + 5]
        if not 1 <= length <= _MAX_TIMER_LEN:
            continue
        raw = payload[h + 6 : h + 6 + length]
        try:
            seconds = float(raw.decode("ascii"))
        except (UnicodeDecodeError, ValueError):
            continue
        entity = _timer_entity(payload, h)
        if entity is None or entity not in interactions:
            continue
        out.append(TimerWrite(offset=h, entity_id=entity, seconds_left=seconds))
    return tuple(out)


def decode_state_writes(
    payload: bytes, interactions: set[int] | frozenset[int]
) -> tuple[tuple[int, int, int], ...]:
    """``(offset, interaction entity, state)`` for every state write."""
    out: list[tuple[int, int, int]] = []
    pos = payload.find(_STATE_FIELD + b"\x04")
    while pos >= 0:
        tag_at = pos - 1 - ENTITY_SIZE
        if tag_at >= 0 and payload[tag_at] == TAG_ENTITY_FIELD and pos + 9 <= len(payload):
            entity = u64(payload, tag_at + 1)
            if entity in interactions:
                out.append((tag_at, entity, u32(payload, pos + 5)))
        pos = payload.find(_STATE_FIELD + b"\x04", pos + 1)
    return tuple(out)


def decode_defuser_actions(
    payload: bytes, pattern_set: PatternSet | None = None
) -> tuple[DefuserAction, ...]:
    """Every plant/disable attempt in payload order, with its owner and outcome."""
    owners = interaction_owners(payload)
    if not owners:
        return ()
    interactions = frozenset(owners)
    states = decode_state_writes(payload, interactions)
    timers = decode_timer_writes(payload, interactions, pattern_set)

    # Starts: state writes 0 (plant) / 1 (disable). The idle state (2) is NOT a
    # boundary: the final "0.00x" timer write is chained right after it.
    starts: dict[int, list[tuple[int, str]]] = {}
    for offset, entity, state in states:
        if state in (STATE_PLANT, STATE_DISABLE):
            kind = "plant" if state == STATE_PLANT else "disable"
            starts.setdefault(entity, []).append((offset, kind))

    groups: list[list[TimerWrite]] = []
    open_group: dict[int, list[TimerWrite]] = {}
    for write in timers:
        group = open_group.get(write.entity_id)
        new_start = group is not None and any(
            group[-1].offset < offset < write.offset for offset, _ in starts.get(write.entity_id, ())
        )
        # a fresh countdown (value jumps up) or a new start write = new attempt
        if group is None or new_start or write.seconds_left > group[-1].seconds_left + 0.5:
            group = []
            groups.append(group)
            open_group[write.entity_id] = group
        group.append(write)

    out: list[DefuserAction] = []
    for writes in groups:
        entity = writes[0].entity_id
        preceding = [kind for offset, kind in starts.get(entity, ()) if offset < writes[0].offset]
        if not preceding:
            continue  # a countdown without a start state is not attributable to a kind
        completion = next(
            (w.offset for w in writes if w.seconds_left < COMPLETION_THRESHOLD_SECONDS), None
        )
        out.append(
            DefuserAction(
                kind=preceding[-1],
                owner_entity_id=owners[entity],
                interaction_entity_id=entity,
                start_offset=writes[0].offset,
                end_offset=writes[-1].offset,
                first_timer=writes[0].seconds_left,
                last_timer=writes[-1].seconds_left,
                completion_offset=completion,
            )
        )
    out.sort(key=lambda action: action.start_offset)
    return tuple(out)
