"""Own decoder for shots (ammo decrements per weapon) and probable damage attribution.

Measured on Y10S1 (27 rounds) and a Y11S3 sample (docs/REPLAY_FORMAT.md 11.13):

* Every weapon is an entity of class ``AF99E10B`` under a weapon slot (class
  ``0EAA2BE0``, fields ``9327A12B`` / ``03994083``) of the player's interaction
  component - so a weapon resolves to its player through the ownership map.
* Its field ``77CA96DE`` is the magazine: it is written on every shot with the
  new round count (``400AC829`` next to it is the total). A decrease is one shot
  (or a burst folded into one write); a reload raises it again and is ignored.
* **Damage attribution** is NOT in the data: the victim's health component says
  how much, not by whom. What the replay does give is the timing: hits sit in
  the event section a few hundred bytes after the shooter's ammo write. The rule
  used here - "the enemy whose shot is nearest before the hp drop, within
  `SHOT_WINDOW_BYTES`" - was validated on fatal hits, where the kill feed names
  the shooter: 122/133 agree (92 %); 7 of the 11 misses had two enemies shooting
  at the same moment (reported as ``ambiguous``). Hits with no enemy shot in the
  window (melee, gadgets, explosions, unowned weapons) stay unattributed.

Nothing here is verified by an oracle; the capability is ``partial``.
"""

from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass
from struct import unpack
from typing import Callable, Sequence

from .framing import ENTITY_SIZE, TAG_ENTITY_FIELD, find_all, u64
from .ownership import Ownership, build_ownership, plausible_entity

MAGAZINE_FIELD = bytes.fromhex("77ca96de")
RESERVE_FIELD = bytes.fromhex("400ac829")
WEAPON_CLASS = "af99e10b"

#: Measured: median gap shooter-ammo-write -> victim-hp-write 300 bytes, 90th
#: percentile 1985, 99th 2767 (27 Y10S1 rounds, 683 attributed hits).
SHOT_WINDOW_BYTES = 3000

PROBABLE = "probable"
AMBIGUOUS = "ambiguous"


@dataclass(frozen=True)
class Shot:
    """One magazine decrease on a player's weapon."""

    offset: int
    player_entity_id: int
    weapon_entity_id: int
    rounds: int  # size of the decrease


def decode_shots(
    payload: bytes,
    player_entities: set[int] | frozenset[int],
    ownership: Ownership | None = None,
    start: int = 0,
) -> tuple[Shot, ...]:
    """Every magazine decrease of a weapon that resolves to a player, in payload order."""
    owners = ownership or build_ownership(payload)
    weapon_owner: dict[int, int | None] = {}
    last: dict[int, int] = {}
    out: list[Shot] = []
    for pos in find_all(payload, MAGAZINE_FIELD + b"\x04", start):
        header = pos - 1 - ENTITY_SIZE
        if header < 0 or payload[header] != TAG_ENTITY_FIELD or pos + 9 > len(payload):
            continue
        weapon = u64(payload, header + 1)
        if not plausible_entity(weapon):
            continue
        value = unpack("<i", payload[pos + 5 : pos + 9])[0]
        before = last.get(weapon)
        last[weapon] = value
        if before is None or value >= before:
            continue
        if weapon not in weapon_owner:
            weapon_owner[weapon] = owners.owner(weapon, player_entities)[0]
        player = weapon_owner[weapon]
        if player is not None:
            out.append(Shot(header, player, weapon, before - value))
    return tuple(out)


@dataclass(frozen=True)
class HitAttribution:
    attacker_entity_id: int | None
    confidence: str | None  # PROBABLE | AMBIGUOUS | None
    gap_bytes: int | None


def attribute_hits(
    hits: Sequence[tuple[int, int]],
    shots: Sequence[Shot],
    side_of: Callable[[int], object],
    window: int = SHOT_WINDOW_BYTES,
) -> list[HitAttribution]:
    """For each ``(offset, victim entity)`` the enemy whose shot is nearest before it.

    ``probable`` when every enemy shot in the window belongs to one player,
    ``ambiguous`` (nearest player reported) when several enemies shot, ``None``
    when no enemy shot sits in the window.
    """
    ordered = sorted(shots, key=lambda shot: shot.offset)
    offsets = [shot.offset for shot in ordered]
    out: list[HitAttribution] = []
    for offset, victim in hits:
        end = bisect_left(offsets, offset)
        begin = bisect_left(offsets, offset - window)
        victim_side = side_of(victim)
        candidates = [
            shot
            for shot in ordered[begin:end]
            if shot.player_entity_id != victim and side_of(shot.player_entity_id) != victim_side
        ]
        if not candidates:
            out.append(HitAttribution(None, None, None))
            continue
        nearest = candidates[-1]
        shooters = {shot.player_entity_id for shot in candidates}
        confidence = PROBABLE if len(shooters) == 1 else AMBIGUOUS
        out.append(HitAttribution(nearest.player_entity_id, confidence, offset - nearest.offset))
    return out
