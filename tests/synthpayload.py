"""Builders for SYNTHETIC decompressed payload bytes (entity/field framing).

Everything produced here is SYNTHETIC test data that mirrors the measured layout
in docs/REPLAY_FORMAT.md section 11 - never real replay bytes. The hashes are the
measured field/class hashes; entity ids and values are made up.
"""

from __future__ import annotations

from struct import pack


def ent(number: int) -> bytes:
    """An 8-byte entity id shaped like the measured ones (0xF0xxxxxx)."""
    return pack("<Q", 0xF0000000 | number)


def entity_id(number: int) -> int:
    return 0xF0000000 | number


def field(hash_hex: str, value: bytes) -> bytes:
    """``22 [hash] [len] [value]``"""
    return b"\x22" + bytes.fromhex(hash_hex) + bytes((len(value),)) + value


def efield(entity: bytes, hash_hex: str, value: bytes) -> bytes:
    """``23 [entity] [hash] [len] [value]``"""
    return b"\x23" + entity + bytes.fromhex(hash_hex) + bytes((len(value),)) + value


def link(parent: bytes, field_hex: str, child: bytes, class_hex: str) -> bytes:
    """``1b [parent] [field] [child] [class]``"""
    return b"\x1b" + parent + bytes.fromhex(field_hex) + child + bytes.fromhex(class_hex)


def child_link(field_hex: str, child: bytes, class_hex: str) -> bytes:
    """``1a [field] [child] [class]``"""
    return b"\x1a" + bytes.fromhex(field_hex) + child + bytes.fromhex(class_hex)


def u32(value: int) -> bytes:
    return pack("<I", value)


def i32(value: int) -> bytes:
    return pack("<i", value)


def u64(value: int) -> bytes:
    return pack("<Q", value)


def f32(value: float) -> bytes:
    return pack("<f", value)


def tick(seconds: int) -> bytes:
    """Round clock record (pattern ``time``)."""
    return bytes.fromhex("1F 07 EF C9") + b"\x04" + u32(seconds)


def player_block(
    entity: bytes,
    username: str,
    operator_id: int,
    profile_id: str,
    numeric_id: int,
    spawn: str | None = None,
    spawn_entity: bytes | None = None,
) -> bytes:
    """Declaration + record + the segment fields our decoder reads."""
    name = username.encode()
    out = link(entity, "27c08dca", bytes(8), "00000000")
    out += field("dcc8868d", b"\x01")
    out += field("07949bdc", name)
    out += field("a2bdf57a", u64(operator_id - 65))
    out += field("a9260be4", u64(operator_id))
    out += field("b6b71dd2", u32(1))
    if spawn is not None:
        se = spawn_entity or ent(0xEEEE)
        out += child_link("977dec49", se, "ed2c6469") + efield(se, "af9899ca", spawn.encode())
    out += b"\x23" + ent(0x2F) + bytes.fromhex("8a509bd0") + b"\x24" + profile_id.encode()
    out += efield(ent(0x2F), "eed445c8", u64(numeric_id))
    return out


def swap(entity: bytes, operator_id: int) -> bytes:
    """Operator swap on a player entity (measured shape)."""
    return efield(entity, "f93911f2", u64(0x3D3EE13A2A)) + field("a9260be4", u64(operator_id))


def interaction_link(player: bytes, interaction: bytes) -> bytes:
    return link(player, "27c08dca", interaction, "b2216bf3")


def defuser_start(interaction: bytes, state: int, timer: str) -> bytes:
    """``23 [I] e58c06e9 state | 22 e9a37feb progress | 22 a9c858d9 timer``"""
    return (
        efield(interaction, "e58c06e9", u32(state))
        + field("e9a37feb", f32(0.0))
        + field("a9c858d9", timer.encode())
    )


def defuser_frame(interaction: bytes, timer: str) -> bytes:
    """``23 [I] e9a37feb progress | 22 a9c858d9 timer``"""
    return efield(interaction, "e9a37feb", f32(0.5)) + field("a9c858d9", timer.encode())


def defuser_final(interaction: bytes, timer: str) -> bytes:
    """``23 [I] e58c06e9 2 (idle) | 22 a9c858d9 timer`` - the measured final frame."""
    return efield(interaction, "e58c06e9", u32(2)) + field("a9c858d9", timer.encode())


def scoreboard_link(player: bytes, row: bytes) -> bytes:
    return link(player, "eb219b38", row, "18a591a1")


def scoreboard_write(row: bytes, **values: int) -> bytes:
    hashes = {
        "kills": "1cd2b19d",
        "deaths": "cd9c5d72",
        "assists": "4d737f9e",
        "score": "ecda4f80",
    }
    items = list(values.items())
    name, value = items[0]
    out = efield(row, hashes[name], i32(value))
    for name, value in items[1:]:
        out += field(hashes[name], i32(value))
    return out


def site_record(entity: bytes, label: str) -> bytes:
    return (
        child_link("90f55e89", entity, "a4316a42")
        + efield(entity, "af9899ca", label.encode())
        + field("76fee40a", u32(3))
    )


def location_link(player: bytes, location: bytes) -> bytes:
    """Player chain that links its location entity (``1a 9debe8a7 [L] 41360ce6``)."""
    return (
        efield(player, "c7a4355b", u32(0))
        + field("b459582c", b"\x00")
        + child_link("9debe8a7", location, "41360ce6")
    )


def room_write(location: bytes, room: str) -> bytes:
    """``23 [L] af9899ca 08 [-1] 26 af9899ca [0] [len] [room] 26 af9899ca [1] 01 00``"""
    label = room.encode()
    return (
        efield(location, "af9899ca", b"\xff" * 8)
        + b"\x26" + bytes.fromhex("af9899ca") + u32(0) + bytes((len(label),)) + label
        + b"\x26" + bytes.fromhex("af9899ca") + u32(1) + b"\x01\x00"
    )
