"""Decode per-player records from the replay payload (stage S3, partial).

VERIFIED on the 27-file corpus (docs/REPLAY_FORMAT.md section 10):

* Each ``player_record`` hit (pattern ``22 07 94 9B DC``) introduces one player.
  The first framed field (``22 07 94 9B DC``) carries the **username**.
* The framed field ``22 A9 26 0B E4`` (u64) carries the **initial operator id**,
  i.e. the operator picked in the preparation phase.

The initial operator is the pre-swap pick. Operator-swap events are separate and
are decoded in a later stage; the *effective* operator a player finishes the round
on is initial-with-swaps-applied. For players with no swap this id equals the
oracle-reported operator exactly (verified 250/250 non-swap). For swap players it
is the operator at record time - usually the pre-swap pick, but a same-operator
swap can leave it equal to the final operator, so equality there is NOT asserted.

NOT decoded here yet (documented, never guessed):

* ``profileID`` (Ubisoft GUID) and the numeric player id live in a separate nested
  player table (protobuf-like framing) that is not parsed yet;
* ``teamIndex`` comes from the header, but the header-to-payload join key is
  unreliable: ~25% of players renamed between header capture and payload capture,
  so a naive username join mis-joins a quarter of the roster;
* ``spawn`` is likewise in the nested table.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

from .scanner import PatternSet, load_patterns, scan_pattern

_USERNAME_HASH = b"\x07\x94\x9b\xdc"
_OPERATOR_HASH = b"\xa9\x26\x0b\xe4"
_MAX_FIELDS = 12


@dataclass(frozen=True)
class PlayerRecord:
    """One player as introduced by a ``player_record`` payload record."""

    offset: int
    username: str
    initial_operator_id: int | None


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


def decode_player_records(
    payload: bytes, pattern_set: PatternSet | None = None
) -> tuple[PlayerRecord, ...]:
    """Decode every ``player_record`` in payload order.

    A hit whose username field or operator field is malformed is skipped rather
    than emitted with fabricated values. ``initial_operator_id`` is ``None`` when
    the operator field cannot be located within the record.
    """
    patterns = pattern_set or load_patterns()
    out: list[PlayerRecord] = []
    for hit in scan_pattern(payload, patterns.by_id("player_record")):
        first = _read_field(payload, hit.offset)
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
        out.append(
            PlayerRecord(
                offset=hit.offset,
                username=username,
                initial_operator_id=operator_id,
            )
        )
    return tuple(out)