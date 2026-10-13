"""Decode per-player records and operator swaps from the payload (stage S3).

VERIFIED on the 27-file corpus (docs/REPLAY_FORMAT.md sections 10-11):

* Each ``player_record`` hit (pattern ``22 07 94 9B DC``) introduces one player.
  The first framed field carries the **username** (270/270).
* The record is the field list of the **player entity**, declared just before it
  by the link ``1b [player] 27 C0 8D CA [0 x 12]`` (270/270).
* ``22 A9 26 0B E4`` (u64) inside the record is the operator at record time, i.e.
  the initial pick (250/250 non-swap players equal the final operator).
* The record's segment (up to the next record) holds the **profile id**
  (``8A 50 9B D0``, 36-char GUID, 270/270) and the **numeric player id**
  (``EE D4 45 C8``, u64, 270/270), which equals the header ``playerid`` - the
  stable header<->payload join key.
* The segment also holds a spawn-label entity (class ``ED 2C 64 69``). It is the
  selected spawn for attackers (135/135); for defenders the value is stale and
  carries no meaning - the defender "spawn" is the round's site.

Operator swaps are writes to the same operator field on a *player entity* after
the record: ``23 [player] F9 39 11 F2 08 [u64] 22 A9 26 0B E4 08 [operator]``.
Measured: 36 swap writes; every player's initial operator with its swaps applied
equals the header ``rolename`` (270/270), while the reference parser credits two
of its 29 swaps to the wrong player and misses seven.
"""

from __future__ import annotations

import re
import struct
from dataclasses import dataclass

from .framing import ENTITY_SIZE, TAG_ENTITY_FIELD, TAG_LINK, find_all, u64
from .scanner import PatternSet, load_patterns, scan_pattern

_USERNAME_HASH = b"\x07\x94\x9b\xdc"
_OPERATOR_HASH = b"\xa9\x26\x0b\xe4"
_PLAYER_LINK_FIELD = b"\x27\xc0\x8d\xca"
_PROFILE_FIELD = b"\x8a\x50\x9b\xd0\x24"
_PLAYER_ID_FIELD = b"\xee\xd4\x45\xc8\x08"
_SPAWN_CLASS = b"\xed\x2c\x64\x69"
_SPAWN_FIELD = b"\xaf\x98\x99\xca"
_SWAP_PREFIX_FIELD = b"\xf9\x39\x11\xf2"
_MAX_FIELDS = 12
#: How far before a record we look for its entity declaration (measured: 26 bytes).
_DECLARATION_WINDOW = 64
#: Segment length used for the last record of a round (measured segments: 3-5 kB).
_LAST_SEGMENT = 8192
_GUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


@dataclass(frozen=True)
class PlayerRecord:
    """One player as introduced by a ``player_record`` payload record.

    Every field beyond ``username`` is ``None`` when its structure was not found -
    never a guessed value.
    """

    offset: int
    username: str
    initial_operator_id: int | None
    entity_id: int | None = None
    profile_id: str | None = None
    player_id: int | None = None
    spawn: str | None = None


@dataclass(frozen=True)
class OperatorSwap:
    """An operator write on a player entity after its record (a swap)."""

    offset: int
    entity_id: int
    operator_id: int


def _read_field(payload: bytes, offset: int) -> tuple[bytes, int, int, int] | None:
    """Read one ``0x22 [4-byte hash] [u8 length] [value]`` field.

    Returns ``(hash, length, value_start, value_end)`` or ``None`` when the bytes
    at ``offset`` are not a well-formed field.
    """
    if offset + 6 > len(payload) or payload[offset] != 0x22:
        return None
    field_hash = payload[offset + 1 : offset + 5]
    length = payload[offset + 5]
    value_start = offset + 6
    value_end = value_start + length
    if value_end > len(payload):
        return None
    return field_hash, length, value_start, value_end


def _declared_entity(payload: bytes, record_offset: int) -> int | None:
    """Player entity from ``1b [entity] 27c08dca [0 x 12]`` right before the record."""
    window_start = max(0, record_offset - _DECLARATION_WINDOW)
    found: int | None = None
    for pos in find_all(payload, _PLAYER_LINK_FIELD + bytes(12), window_start, record_offset):
        tag_at = pos - 1 - ENTITY_SIZE
        if tag_at >= 0 and payload[tag_at] == TAG_LINK:
            found = u64(payload, tag_at + 1)
    return found


def _profile_id(segment: bytes) -> str | None:
    pos = segment.find(_PROFILE_FIELD)
    if pos < 0:
        return None
    raw = segment[pos + len(_PROFILE_FIELD) : pos + len(_PROFILE_FIELD) + 36]
    try:
        value = raw.decode("ascii")
    except UnicodeDecodeError:
        return None
    return value if _GUID_RE.match(value) else None


def _player_id(segment: bytes) -> int | None:
    pos = segment.find(_PLAYER_ID_FIELD)
    if pos < 0 or pos + len(_PLAYER_ID_FIELD) + 8 > len(segment):
        return None
    return u64(segment, pos + len(_PLAYER_ID_FIELD))


def _spawn(segment: bytes) -> str | None:
    """``1a [h4] [E] ed2c6469 23 [E] af9899ca [len] [label]`` inside the segment."""
    for pos in find_all(segment, _SPAWN_CLASS + bytes((TAG_ENTITY_FIELD,))):
        declared_at = pos - ENTITY_SIZE
        if declared_at < 5 or segment[declared_at - 5] != 0x1A:
            continue
        written_at = pos + 5
        if segment[declared_at:pos] != segment[written_at : written_at + ENTITY_SIZE]:
            continue
        field_at = written_at + ENTITY_SIZE
        if segment[field_at : field_at + 4] != _SPAWN_FIELD:
            continue
        length = segment[field_at + 4]
        raw = segment[field_at + 5 : field_at + 5 + length]
        if len(raw) != length:
            return None
        return raw.decode("utf-8", errors="replace")
    return None


def decode_player_records(
    payload: bytes, pattern_set: PatternSet | None = None
) -> tuple[PlayerRecord, ...]:
    """Decode every ``player_record`` in payload order.

    A hit whose username field is malformed is skipped rather than emitted with
    fabricated values. Sub-fields that cannot be located stay ``None``.
    """
    patterns = pattern_set or load_patterns()
    hits = [h.offset for h in scan_pattern(payload, patterns.by_id("player_record"))]
    out: list[PlayerRecord] = []
    for index, offset in enumerate(hits):
        first = _read_field(payload, offset)
        if first is None or first[0] != _USERNAME_HASH:
            continue
        _, length, value_start, value_end = first
        if not 1 <= length <= 64 or b"\x00" in payload[value_start:value_end]:
            continue
        try:
            username = payload[value_start:value_end].decode("utf-8")
        except UnicodeDecodeError:
            continue
        operator_id: int | None = None
        pos = value_end
        for _ in range(_MAX_FIELDS):
            nxt = _read_field(payload, pos)
            if nxt is None:
                break
            field_hash, flen, fvs, fve = nxt
            if field_hash == _OPERATOR_HASH and flen == 8:
                operator_id = struct.unpack_from("<Q", payload, fvs)[0]
                break
            pos = fve
        segment_end = hits[index + 1] if index + 1 < len(hits) else offset + _LAST_SEGMENT
        segment = payload[offset:segment_end]
        out.append(
            PlayerRecord(
                offset=offset,
                username=username,
                initial_operator_id=operator_id,
                entity_id=_declared_entity(payload, offset),
                profile_id=_profile_id(segment),
                player_id=_player_id(segment),
                spawn=_spawn(segment),
            )
        )
    return tuple(out)


def decode_operator_swaps(
    payload: bytes,
    player_entities: set[int] | frozenset[int],
    pattern_set: PatternSet | None = None,
) -> tuple[OperatorSwap, ...]:
    """Operator writes addressed to a known player entity, in payload order.

    Record-internal operator fields are excluded structurally: inside a record the
    field is a plain ``0x22`` continuation of the record, never preceded by an
    entity-selecting ``0x23`` header.
    """
    patterns = pattern_set or load_patterns()
    out: list[OperatorSwap] = []
    for hit in scan_pattern(payload, patterns.by_id("atk_op_swap")):
        h = hit.offset
        if h + 14 > len(payload) or payload[h + 5] != 8:
            continue
        # 23 [player] f93911f2 08 [u64] | 22 a9260be4 08 [operator]
        tag_at = h - 22
        if tag_at < 0 or payload[tag_at] != TAG_ENTITY_FIELD:
            continue
        if payload[h - 13 : h - 9] != _SWAP_PREFIX_FIELD or payload[h - 9] != 8:
            continue
        entity = u64(payload, tag_at + 1)
        if entity not in player_entities:
            continue
        out.append(OperatorSwap(offset=h, entity_id=entity, operator_id=u64(payload, h + 6)))
    # The same field can also be written directly: 23 [player] a9260be4 08 [op].
    for pos in find_all(payload, _OPERATOR_HASH + b"\x08"):
        tag_at = pos - 1 - ENTITY_SIZE
        if tag_at < 0 or payload[tag_at] != TAG_ENTITY_FIELD:
            continue
        entity = u64(payload, tag_at + 1)
        if entity in player_entities and pos + 13 <= len(payload):
            out.append(OperatorSwap(offset=tag_at, entity_id=entity, operator_id=u64(payload, pos + 5)))
    out.sort(key=lambda swap: swap.offset)
    return tuple(out)
