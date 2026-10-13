"""Entity/field framing of the decompressed payload (stage S3/S4).

Measured on the 27-file corpus (docs/REPLAY_FORMAT.md section 11). The payload is
a replication stream of *entities* (u64 ids) carrying *fields* (4-byte hashes).
Only the tags this project relies on are listed; anything else is skipped by the
decoders, never guessed:

==========  ===================================================  ===============================
Tag         Layout                                               Meaning
==========  ===================================================  ===============================
``0x22``    ``[hash4] [u8 len] [value]``                         field write on the current entity
``0x23``    ``[entity u64] [hash4] [u8 len] [value]``            field write that selects an entity
``0x1a``    ``[hash4] [child u64] [class4]``                     current entity's field -> child
``0x1b``    ``[parent u64] [hash4] [child u64] [class4]``        parent's field -> child entity
``0x26``    ``[hash4] [u32 index] [u8 len] [value]``             array element write
``0x1e``    ``[hash4] [u32 index] [child u64] [class4]``         array element -> child entity
==========  ===================================================  ===============================

A link (``0x1b``) is how ownership is expressed: a player entity points at its
scoreboard row, its defuser-interaction entity, and so on. Decoders therefore
resolve "who" structurally - by following links from a player entity - instead
of by byte distance.
"""

from __future__ import annotations

from dataclasses import dataclass
from struct import unpack_from
from typing import Iterator

TAG_FIELD = 0x22
TAG_ENTITY_FIELD = 0x23
TAG_CHILD_LINK = 0x1A
TAG_LINK = 0x1B
ENTITY_SIZE = 8

#: Upper bound for one field chain after a ``0x23`` header. Real chains are a
#: handful of fields; the cap only protects against walking into garbage.
MAX_CHAIN_FIELDS = 32


def u32(payload: bytes, offset: int) -> int:
    return unpack_from("<I", payload, offset)[0]


def i32(payload: bytes, offset: int) -> int:
    return unpack_from("<i", payload, offset)[0]


def u64(payload: bytes, offset: int) -> int:
    return unpack_from("<Q", payload, offset)[0]


def find_all(payload: bytes, needle: bytes, start: int = 0, end: int | None = None) -> Iterator[int]:
    """Every (overlapping) occurrence of *needle* in ``payload[start:end]``."""
    stop = len(payload) if end is None else min(end, len(payload))
    pos = payload.find(needle, start, stop)
    while pos >= 0:
        yield pos
        pos = payload.find(needle, pos + 1, stop)


@dataclass(frozen=True)
class Link:
    """``0x1b [parent] [field] [child] [class]`` - an ownership edge."""

    offset: int
    parent: int
    field: bytes
    child: int
    child_class: bytes


def iter_links(
    payload: bytes,
    field_hash: bytes,
    child_class: bytes | None = None,
    *,
    start: int = 0,
    end: int | None = None,
) -> Iterator[Link]:
    """All ``0x1b`` links that use *field_hash* (and optionally *child_class*).

    Located by the field hash (rare 4-byte value) and validated by the tag byte
    nine bytes earlier, which is far cheaper than a regex over 40-75 MB payloads.
    """
    for pos in find_all(payload, field_hash, start, end):
        tag_at = pos - 1 - ENTITY_SIZE
        if tag_at < 0 or payload[tag_at] != TAG_LINK:
            continue
        child_at = pos + 4
        class_at = child_at + ENTITY_SIZE
        if class_at + 4 > len(payload):
            continue
        cls = payload[class_at : class_at + 4]
        if child_class is not None and cls != child_class:
            continue
        yield Link(
            offset=tag_at,
            parent=u64(payload, tag_at + 1),
            field=field_hash,
            child=u64(payload, child_at),
            child_class=cls,
        )


@dataclass(frozen=True)
class FieldWrite:
    """One field value written to a known entity."""

    offset: int
    entity: int
    field: bytes
    value: bytes


def read_chain(payload: bytes, header_offset: int) -> list[FieldWrite]:
    """Parse ``0x23 [entity] field (0x22 field)*`` starting at *header_offset*.

    Returns the writes in order; stops at the first byte that is not a well-formed
    ``0x22`` continuation. A malformed header yields an empty list.
    """
    if payload[header_offset] != TAG_ENTITY_FIELD:
        return []
    entity_at = header_offset + 1
    pos = entity_at + ENTITY_SIZE
    if pos + 5 > len(payload):
        return []
    entity = u64(payload, entity_at)
    writes: list[FieldWrite] = []
    start = header_offset
    for _ in range(MAX_CHAIN_FIELDS):
        if pos + 5 > len(payload):
            break
        field_hash = payload[pos : pos + 4]
        length = payload[pos + 4]
        value_at = pos + 5
        value_end = value_at + length
        if value_end > len(payload):
            break
        writes.append(FieldWrite(start, entity, field_hash, payload[value_at:value_end]))
        if value_end >= len(payload) or payload[value_end] != TAG_FIELD:
            break
        start = value_end
        pos = value_end + 1
    return writes


TAG_ARRAY_FIELD = 0x26
TAG_ARRAY_LINK = 0x1E


def read_chain_through_links(payload: bytes, header_offset: int) -> list[FieldWrite]:
    """Like `read_chain`, but continues across ``0x1a``/``0x1e``/``0x26`` items.

    Field writes (``0x22``) after a link or array item still belong to the same
    entity; they are returned too. Stops at any other tag.
    """
    if payload[header_offset] != TAG_ENTITY_FIELD or header_offset + 14 > len(payload):
        return []
    entity = u64(payload, header_offset + 1)
    writes: list[FieldWrite] = []
    start, pos = header_offset, header_offset + 1 + ENTITY_SIZE
    for _ in range(MAX_CHAIN_FIELDS * 2):
        if pos + 5 > len(payload):
            break
        value_end = pos + 5 + payload[pos + 4]
        if value_end > len(payload):
            break
        writes.append(FieldWrite(start, entity, payload[pos : pos + 4], payload[pos + 5 : value_end]))
        pos = value_end
        while pos < len(payload) and payload[pos] in (TAG_CHILD_LINK, TAG_ARRAY_LINK, TAG_ARRAY_FIELD):
            tag = payload[pos]
            if tag == TAG_CHILD_LINK:
                pos += 17
            elif tag == TAG_ARRAY_LINK:
                pos += 21
            elif pos + 10 <= len(payload):
                pos += 10 + payload[pos + 9]
            else:
                return writes
        if pos >= len(payload) or payload[pos] != TAG_FIELD:
            break
        start, pos = pos, pos + 1
    return writes


def iter_chain_child_links(payload: bytes, header_offset: int) -> Iterator[tuple[bytes, int, bytes]]:
    """``(field, child, class)`` of every ``0x1a`` link inside one entity chain.

    Forward-parses the chain that starts with the ``0x23`` header at
    *header_offset*. Item sizes are fixed by their tag (``0x22`` and ``0x26`` carry
    a length byte, ``0x1a`` is 17 bytes, ``0x1e`` 21 bytes); any other tag ends the
    chain. Because ``0x1a`` has no explicit parent, its parent is the entity of
    this header - which is why the parse must start at a known header.
    """
    if payload[header_offset] != TAG_ENTITY_FIELD:
        return
    pos = header_offset + 1 + ENTITY_SIZE
    if pos + 5 > len(payload):
        return
    pos += 5 + payload[pos + 4]
    for _ in range(MAX_CHAIN_FIELDS * 2):
        if pos >= len(payload):
            return
        tag = payload[pos]
        if tag == TAG_FIELD and pos + 6 <= len(payload):
            pos += 6 + payload[pos + 5]
        elif tag == TAG_CHILD_LINK and pos + 17 <= len(payload):
            yield payload[pos + 1 : pos + 5], u64(payload, pos + 5), payload[pos + 13 : pos + 17]
            pos += 17
        elif tag == TAG_ARRAY_FIELD and pos + 10 <= len(payload):
            pos += 10 + payload[pos + 9]
        elif tag == TAG_ARRAY_LINK:
            pos += 21
        else:
            return


def iter_entity_chains(payload: bytes, entity: int) -> Iterator[list[FieldWrite]]:
    """Every ``0x23``-headed field chain addressed to *entity*."""
    needle = bytes((TAG_ENTITY_FIELD,)) + entity.to_bytes(ENTITY_SIZE, "little")
    for pos in find_all(payload, needle):
        chain = read_chain(payload, pos)
        if chain:
            yield chain


def entity_bytes(entity: int) -> bytes:
    return entity.to_bytes(ENTITY_SIZE, "little")
