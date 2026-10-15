"""Own decoder for shots (ammo decrements per weapon) and probable damage attribution.

Measured on Y10S1 (27 rounds) and a Y11S3 sample (docs/REPLAY_FORMAT.md 11.13):

* Every weapon is an entity of class ``AF99E10B`` under a weapon slot (class
  ``0EAA2BE0``, fields ``9327A12B`` / ``03994083``) of the player's interaction
  component - so a weapon resolves to its player through the ownership map.
* Its field ``77CA96DE`` is the magazine and ``400AC829`` next to it the total
  ammo left (magazine + reserve). A SHOT decreases both; a RELOAD only moves
  rounds between them (the magazine is written as 1, then refilled, the total
  stays). Shots are therefore counted on the TOTAL: a decrease of the total is
  one shot (a burst can fold into one write; the decrease size is kept). Counting
  magazine decreases instead would turn every reload into a 20-30 round "burst"
  (measured on the current build).
* **Damage attribution** is NOT in the data: the victim's health component says
  how much, not by whom. What the replay does give is the timing: hits sit in
  the event section a few hundred bytes from the shooter's ammo write - BEFORE it
  on Y10S1, before or after it on the current build (Y11S3: median signed gap
  -92 bytes, 45/48 fatal hits within +-3000). The rule used here - "the enemy
  whose shot is nearest to the hp drop, within `SHOT_WINDOW_BYTES` either way" -
  was validated on fatal hits, where the kill feed names the shooter: 122/133
  agree on Y10S1 (92 %); 7 of the 11 misses had two enemies shooting at the same
  moment (reported as ``ambiguous``). Hits with no enemy shot in the window
  (melee, gadgets, explosions, unowned weapons) stay unattributed.

Nothing here is verified by an oracle; the capability is ``partial``.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from struct import unpack
from typing import Callable, Sequence

from .framing import ENTITY_SIZE, TAG_ENTITY_FIELD, find_all, read_chain, u64
from .ownership import Ownership, build_ownership, plausible_entity

MAGAZINE_FIELD = bytes.fromhex("77ca96de")
RESERVE_FIELD = bytes.fromhex("400ac829")
WEAPON_CLASS = "af99e10b"

#: Measured: |gap| shooter-ammo-write <-> victim-hp-write: median 300 bytes, 90th
#: percentile 1985, 99th 2767 (27 Y10S1 rounds); Y11S3 writes the shot before OR
#: after the hit (median signed gap -92 bytes), so the window is symmetric.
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
    """Every decrease of a weapon's TOTAL ammo (= shots) for weapons that resolve to a player.

    A reload only moves rounds from the reserve into the magazine (magazine
    written as 1, then refilled; the total stays), so the total is the only
    field whose decrease is a shot.
    """
    owners = ownership or build_ownership(payload)
    weapon_owner: dict[int, int | None] = {}
    last: dict[int, int] = {}
    out: list[Shot] = []
    headers: set[int] = set()
    for field in (MAGAZINE_FIELD, RESERVE_FIELD):
        for pos in find_all(payload, field + b"\x04", start):
            header = pos - 1 - ENTITY_SIZE
            if header >= 0 and payload[header] == TAG_ENTITY_FIELD:
                headers.add(header)
    for header in sorted(headers):
        weapon = u64(payload, header + 1)
        if not plausible_entity(weapon):
            continue
        total = None
        for write in read_chain(payload, header):
            if write.field == RESERVE_FIELD and len(write.value) == 4:
                total = unpack("<i", write.value)[0]
        if total is None:
            continue
        before = last.get(weapon)
        last[weapon] = total
        if before is None or total >= before:
            continue
        if weapon not in weapon_owner:
            weapon_owner[weapon] = owners.owner(weapon, player_entities)[0]
        player = weapon_owner[weapon]
        if player is not None:
            out.append(Shot(header, player, weapon, before - total))
    return tuple(out)


@dataclass(frozen=True)
class MagazineWrite:
    """The magazine of a player's weapon after one write (rounds loaded)."""

    offset: int
    player_entity_id: int
    weapon_entity_id: int
    rounds: int
    reload: bool  # the magazine grew (a reload) rather than shrank (shots)


def decode_magazines(
    payload: bytes,
    player_entities: set[int] | frozenset[int],
    ownership: Ownership | None = None,
    start: int = 0,
) -> tuple[MagazineWrite, ...]:
    """Every write of a weapon's MAGAZINE (field 77CA96DE) for weapons that resolve
    to a player, in payload order. The transient "1" that the game writes at the
    start of a reload is dropped when the next write of the same weapon refills it.
    """
    owners = ownership or build_ownership(payload)
    weapon_owner: dict[int, int | None] = {}
    headers: set[int] = set()
    for pos in find_all(payload, MAGAZINE_FIELD + b"\x04", start):
        header = pos - 1 - ENTITY_SIZE
        if header >= 0 and payload[header] == TAG_ENTITY_FIELD:
            headers.add(header)
    raw: list[tuple[int, int, int]] = []  # (offset, weapon, rounds)
    for header in sorted(headers):
        weapon = u64(payload, header + 1)
        if not plausible_entity(weapon):
            continue
        rounds = None
        for write in read_chain(payload, header):
            if write.field == MAGAZINE_FIELD and len(write.value) == 4:
                rounds = unpack("<i", write.value)[0]
        if rounds is not None:
            raw.append((header, weapon, rounds))
    out: list[MagazineWrite] = []
    last: dict[int, int] = {}
    pending: dict[int, tuple[int, int]] = {}  # weapon -> (offset, 1) transient reload write
    for offset, weapon, rounds in raw:
        if weapon not in weapon_owner:
            weapon_owner[weapon] = owners.owner(weapon, player_entities)[0]
        player = weapon_owner[weapon]
        if player is None:
            continue
        before = last.get(weapon)
        if before is not None and rounds == 1 and before > 1:
            pending[weapon] = (offset, rounds)  # reload in progress: wait for the refill
            last[weapon] = rounds
            continue
        if weapon in pending:
            pending.pop(weapon)
            out.append(MagazineWrite(offset, player, weapon, rounds, True))
        elif before is not None and rounds != before:
            out.append(MagazineWrite(offset, player, weapon, rounds, rounds > before))
        else:
            out.append(MagazineWrite(offset, player, weapon, rounds, False))
        last[weapon] = rounds
    return tuple(out)


@dataclass(frozen=True)
class HitAttribution:
    attacker_entity_id: int | None
    confidence: str | None  # PROBABLE | AMBIGUOUS | None
    gap_bytes: int | None
    candidates: tuple[int, ...] = ()  # every enemy that shot inside the window, nearest first


def attribute_hits(
    hits: Sequence[tuple[int, int]],
    shots: Sequence[Shot],
    side_of: Callable[[int], object],
    window: int = SHOT_WINDOW_BYTES,
) -> list[HitAttribution]:
    """For each ``(offset, victim entity)`` the enemy whose shot is nearest to it.

    The window is symmetric (the current build writes the shot before or after
    the hit). ``probable`` when every enemy shot in the window belongs to one
    player, ``ambiguous`` (nearest player reported) when several enemies shot,
    ``None`` when no enemy shot sits in the window. ``gap_bytes`` is signed
    (positive = shot written before the hit).
    """
    ordered = sorted(shots, key=lambda shot: shot.offset)
    offsets = [shot.offset for shot in ordered]
    out: list[HitAttribution] = []
    for offset, victim in hits:
        begin = bisect_left(offsets, offset - window)
        end = bisect_right(offsets, offset + window)
        victim_side = side_of(victim)
        candidates = [
            shot
            for shot in ordered[begin:end]
            if shot.player_entity_id != victim and side_of(shot.player_entity_id) != victim_side
        ]
        if not candidates:
            out.append(HitAttribution(None, None, None))
            continue
        nearest = min(candidates, key=lambda shot: abs(offset - shot.offset))
        ordered_ids: list[int] = []
        for shot in sorted(candidates, key=lambda shot: abs(offset - shot.offset)):
            if shot.player_entity_id not in ordered_ids:
                ordered_ids.append(shot.player_entity_id)
        confidence = PROBABLE if len(ordered_ids) == 1 else AMBIGUOUS
        out.append(HitAttribution(nearest.player_entity_id, confidence, offset - nearest.offset, tuple(ordered_ids)))
    return out
