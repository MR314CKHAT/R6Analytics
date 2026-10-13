"""Own decoder for player room locations (stage S6, room level).

The game tells every player which room they are in (the HUD location label).
The replay carries that label as text, so a player's path through the map can be
read room by room without decoding any coordinate.

VERIFIED on the 27-file corpus (docs/REPLAY_FORMAT.md section 11.7):

* Each player entity owns a *location* entity:
  ``23 [player] ... 1a 9D EB E8 A7 [location] 41 36 0C E6`` (270/270 players).
* Every room change is written to it as
  ``23 [location] AF 98 99 CA 08 [-1] 26 AF 98 99 CA [index 0] [len] [label]``;
  an empty label means "nowhere" (the player is dead or not in play).
* Plausibility: the actor of all 8 completed plants/disables is in one of the
  two site rooms at that moment (8/8), and a player's label empties at the
  kill-feed death.

Labels are stored with occasional double spaces (``1F  Kitchen Cooking``); they
are normalized to single spaces. A second location entity hangs off a child of
the player (field ``FB2CE469``); it follows drones/cameras/spectating and is
deliberately NOT decoded as the player's position.
"""

from __future__ import annotations

from dataclasses import dataclass

from .framing import ENTITY_SIZE, TAG_ENTITY_FIELD, find_all, iter_chain_child_links, entity_bytes

_LOCATION_FIELD = b"\x9d\xeb\xe8\xa7"
_LOCATION_CLASS = b"\x41\x36\x0c\xe6"
_LABEL_HASH = b"\xaf\x98\x99\xca"
#: ``af9899ca 08 [-1 as u64] 26 af9899ca [u32 0]`` - the fixed prefix of a room write.
_WRITE_PREFIX = _LABEL_HASH + b"\x08" + b"\xff" * 8 + b"\x26" + _LABEL_HASH + b"\x00\x00\x00\x00"


@dataclass(frozen=True)
class RoomSample:
    """One room change of one player."""

    offset: int
    player_entity_id: int
    room: str | None  # None = no room (dead / not in play)


def normalize_room(raw: str) -> str | None:
    label = " ".join(raw.split())
    return label or None


def location_owners(payload: bytes, player_entities: set[int] | frozenset[int]) -> dict[int, int]:
    """location entity -> player entity, from the player's own field chains."""
    owners: dict[int, int] = {}
    for player in player_entities:
        needle = bytes((TAG_ENTITY_FIELD,)) + entity_bytes(player)
        for header in find_all(payload, needle):
            for field, child, cls in iter_chain_child_links(payload, header):
                if field == _LOCATION_FIELD and cls == _LOCATION_CLASS and child:
                    owners.setdefault(child, player)
    return owners


def decode_room_samples(
    payload: bytes, player_entities: set[int] | frozenset[int]
) -> tuple[RoomSample, ...]:
    """Every room change of every player, in payload (= time) order."""
    owners = location_owners(payload, player_entities)
    out: list[RoomSample] = []
    for pos in find_all(payload, _WRITE_PREFIX):
        tag_at = pos - 1 - ENTITY_SIZE
        if tag_at < 0 or payload[tag_at] != TAG_ENTITY_FIELD:
            continue
        location = int.from_bytes(payload[tag_at + 1 : pos], "little")
        player = owners.get(location)
        if player is None:
            continue
        length_at = pos + len(_WRITE_PREFIX)
        if length_at >= len(payload):
            continue
        length = payload[length_at]
        raw = payload[length_at + 1 : length_at + 1 + length]
        if len(raw) != length:
            continue
        out.append(
            RoomSample(
                offset=tag_at,
                player_entity_id=player,
                room=normalize_room(raw.decode("utf-8", errors="replace")),
            )
        )
    return tuple(out)
