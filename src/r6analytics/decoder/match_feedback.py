"""Structural decoder for verified match-feedback kill records.

A hit of the five-byte ``match_feedback`` pattern is only a candidate. On the
verified corpus the same prefix introduces several record variants. This module
accepts a record only when all of the following are present in the expected
order: feedback type ``0``; framed killer and target; the fixed five-field
status block; and the one-byte headshot indicator immediately after it.

The countdown is not stored in that record. It is the most recent preceding
validated tick. Unknown variants and malformed/truncated records are rejected;
a pattern hit alone never produces an event.

A record whose killer field is EMPTY (``22 D9 13 3C BA 00``) is a death without a
killer (suicide, fall, own gadget). Not seen on Y10S1; on Y11S3 every such record
coincides with the victim's health component switching to "dead" (decoder/health.py).
It is returned with ``killer_username = ""`` (`KillRecord.has_killer` is False).
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from struct import unpack_from
from typing import Any

from .scanner import PatternSet, load_patterns, scan_pattern

_FEEDBACK_PREFIX = b"\x59\x34\xe5\x8b\x04"
_KILL_TYPE = 0
_KILLER_FIELD = b"\x22\xd9\x13\x3c\xba"
_STATUS_FIELDS = (
    b"\x22\x78\x2e\x7b\x50\x04",
    b"\x22\x8d\xa8\x3d\xd1\x04",
    b"\x22\x53\xb8\x87\x31\x04",
    b"\x22\xa5\xad\x64\x0b\x04",
    b"\x22\x90\x3e\xbf\x37\x04",
)
_HEADSHOT_FIELD = b"\x22\xc3\x5b\xa4\x4e\x01"
_DEATH_FIELD = b"\x22\x10\xec\x19\x22"
_TARGET_FIELD = b"\x22\xac\x19\x0f\x70"
_MAX_KILLER_SCAN_BYTES = 96
_MAX_USERNAME_BYTES = 64


@dataclass(frozen=True)
class KillRecord:
    """One structurally verified kill and its inferred remaining-round clock."""

    offset: int
    killer_username: str
    target_username: str
    headshot: bool
    time_seconds: int
    tick_offset: int

    @property
    def has_killer(self) -> bool:
        return bool(self.killer_username)

    @property
    def clock(self) -> str:
        """Match the reference payload's ``mm:ss`` representation."""
        return f"{self.time_seconds // 60}:{self.time_seconds % 60:02d}"


@dataclass(frozen=True)
class TimeRecord:
    """Validated four-byte countdown anchor inside a ``time`` record."""

    offset: int
    seconds: int


def _u32(payload: bytes, offset: int) -> int:
    return unpack_from("<I", payload, offset)[0]


def decode_time_records(
    payload: bytes, pattern_set: PatternSet | None = None
) -> tuple[TimeRecord, ...]:
    """Decode only tick records whose declared field length is exactly four."""
    patterns = pattern_set or load_patterns()
    out: list[TimeRecord] = []
    for hit in scan_pattern(payload, patterns.by_id("time")):
        offset = hit.offset
        if offset + 9 > len(payload) or payload[offset + 4] != 4:
            continue
        out.append(TimeRecord(offset=offset, seconds=_u32(payload, offset + 5)))
    return tuple(out)



def _decode_framed_string(
    payload: bytes, offset: int, marker: bytes
) -> tuple[str, int] | None:
    end = offset + len(marker) + 1
    if end > len(payload) or payload[offset : offset + len(marker)] != marker:
        return None
    length = payload[end - 1]
    value_end = end + length
    if not 1 <= length <= _MAX_USERNAME_BYTES or value_end > len(payload):
        return None
    raw = payload[end:value_end]
    if b"\x00" in raw:
        return None
    try:
        value = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if not value.strip():
        return None
    return value, value_end


def _decode_kill_candidate(payload: bytes, offset: int) -> tuple[str, str, bool] | None:
    """Decode one feedback hit without assigning a clock."""
    if payload[offset : offset + len(_FEEDBACK_PREFIX)] != _FEEDBACK_PREFIX:
        return None
    type_offset = offset + len(_FEEDBACK_PREFIX)
    if type_offset + 4 > len(payload) or _u32(payload, type_offset) != _KILL_TYPE:
        return None

    # Type-0 records contain optional metadata before the two framed strings.
    # The verified kill suffix is the fixed status block plus its one-byte
    # headshot indicator; death/duplicate variants do not satisfy that suffix.
    killer_start = payload.find(
        _KILLER_FIELD, type_offset + 4, offset + _MAX_KILLER_SCAN_BYTES
    )
    if killer_start < 0:
        return None
    if payload[killer_start + len(_KILLER_FIELD) : killer_start + len(_KILLER_FIELD) + 1] == b"\x00":
        killer = ("", killer_start + len(_KILLER_FIELD) + 1)  # death without a killer
    else:
        killer = _decode_framed_string(payload, killer_start, _KILLER_FIELD)
    if killer is None:
        return None
    killer_username, after_killer = killer

    target_start = payload.find(
        _TARGET_FIELD, after_killer, after_killer + _MAX_KILLER_SCAN_BYTES
    )
    if target_start < 0:
        return None
    target = _decode_framed_string(payload, target_start, _TARGET_FIELD)
    if target is None:
        return None
    target_username, after_target = target
    status_offset = after_target
    for field in _STATUS_FIELDS:
        if payload[status_offset : status_offset + len(field)] != field:
            return None
        status_offset += len(field) + 4
    if payload[status_offset : status_offset + len(_HEADSHOT_FIELD)] != _HEADSHOT_FIELD:
        return None
    value_offset = status_offset + len(_HEADSHOT_FIELD)
    if value_offset >= len(payload) or payload[value_offset] not in (0, 1):
        return None
    return killer_username, target_username, bool(payload[value_offset])


def decode_kill_records(
    payload: bytes, pattern_set: PatternSet | None = None
) -> tuple[KillRecord, ...]:
    """Decode verified kill records in payload order.

    The latest preceding validated tick supplies ``time_seconds``. A candidate
    without such a tick is rejected rather than receiving a fabricated clock.
    """
    patterns = pattern_set or load_patterns()
    ticks = decode_time_records(payload, patterns)
    tick_offsets = [record.offset for record in ticks]
    out: list[KillRecord] = []
    feedback_hits = scan_pattern(payload, patterns.by_id("match_feedback"))
    for index, hit in enumerate(feedback_hits):
        candidate = _decode_kill_candidate(payload, hit.offset)
        if candidate is None:
            continue
        frame_end = (
            feedback_hits[index + 1].offset
            if index + 1 < len(feedback_hits)
            else len(payload)
        )
        if _DEATH_FIELD in payload[hit.offset:frame_end]:
            continue
        tick_index = bisect_right(tick_offsets, hit.offset) - 1
        if tick_index < 0:
            continue
        killer_username, target_username, headshot = candidate
        tick = ticks[tick_index]
        out.append(
            KillRecord(
                offset=hit.offset,
                killer_username=killer_username,
                target_username=target_username,
                headshot=headshot,
                time_seconds=tick.seconds,
                tick_offset=tick.offset,
            )
        )
    return tuple(out)


def kill_records_as_payload(records: tuple[KillRecord, ...]) -> list[dict[str, Any]]:
    """Return the subset of oracle-shaped ``matchFeedback`` objects we proved.

    Deaths without a killer are not kills and are left out (the adapter emits them
    as ``Death`` entries).
    """
    return [
        {
            "type": {"id": 0, "name": "Kill"},
            "username": record.killer_username,
            "target": record.target_username,
            "headshot": record.headshot,
            "time": record.clock,
            "timeInSeconds": record.time_seconds,
        }
        for record in records
        if record.has_killer
    ]
