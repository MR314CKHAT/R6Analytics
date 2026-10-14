"""Own decoder for the movement section: pawn spawn records, positions, pawn -> player.

Measured on Y10S1 (27 rounds) and Y11S3 (docs/REPLAY_FORMAT.md section 14).

**Pawn spawn record** (``61 73 85 FE``, one per player, 482 / 478 bytes)::

    [pawn u64][size u32] 61 73 85 FE [pawn echo u64][0 u32][u32] [x y z f32×3] ... [quat]
    [companion u64] 05 00 00 00 [20-byte constant] [operator game id u64] [0 u32] [0x17 u32]
    [loadout: 24 × (game id u64, slot crc32 u32, category u32)]

The record binds the **pawn** (the entity whose FC-UPDATE packets carry the
player's world position) to the **operator** the player spawned as, which is
unique per side and round - so pawn -> player is a lookup by operator name,
not a heuristic. Checked against an independent ordering (death order vs end of
the position track): 169/174 agree, the 5 disagreements are the ordering's
known weak cases; side (spawn timing) agrees 234/234.

**Positions**: FC-UPDATE packets ``60 73 85 FE`` of type ``B8 03`` carry world
``x y z`` floats at body offset +6 (metres; z steps match the floors). 10 pawns
per round have hundreds to thousands of them. The movement section carries **no
clock**; `movement_clock.py` estimates one from anchors.

Loadout slots (crc32 of the slot name): PrimaryWeapon, SecondaryWeapon,
OperatorGadget, SecondaryGadget, Reinforcement; names via ``config/game_items.toml``.
"""

from __future__ import annotations

from dataclasses import dataclass
from struct import unpack_from

from .framing import find_all, u64

SPAWN_MAGIC = b"\x61\x73\x85\xfe"
UPDATE_MAGIC = b"\x60\x73\x85\xfe"
#: 20-byte constant that precedes the operator id in every pawn spawn record (both builds).
PAWN_CONSTANT = bytes.fromhex("d96bd5f756cea924513b13b2a6c5a8dd7a8ac28f")
POSITION_TYPE = (0xB8, 0x03)
#: Spawn record head: the magic sits at most this many bytes before the constant.
MAX_HEAD = 120
LOADOUT_RECORDS = 24

SLOT_NAMES = {
    3268402276: "primary_weapon",
    1893246388: "secondary_weapon",
    497232904: "operator_gadget",
    2947831256: "secondary_gadget",
    2606078005: "reinforcement",
}


@dataclass(frozen=True)
class PawnSpawn:
    offset: int
    pawn_entity_id: int
    companion_entity_id: int
    operator_game_id: int
    position: tuple[float, float, float]
    loadout: dict[str, int]  # slot name -> game id (0 = empty)


@dataclass(frozen=True)
class PositionSample:
    offset: int
    x: float
    y: float
    z: float


def decode_pawn_spawns(payload: bytes, end: int | None = None) -> tuple[PawnSpawn, ...]:
    """Every pawn spawn record before *end* (default: whole payload), in payload order."""
    out: list[PawnSpawn] = []
    stop = len(payload) if end is None else end
    for pos in find_all(payload, PAWN_CONSTANT, 0, stop):
        magic = payload.rfind(SPAWN_MAGIC, max(0, pos - MAX_HEAD), pos)
        if magic < 12 or pos + 36 > len(payload):
            continue
        pawn = u64(payload, magic - 12)
        if pawn != u64(payload, magic + 4) or not pawn:
            continue
        x, y, z = unpack_from("<3f", payload, magic + 20)
        loadout: dict[str, int] = {}
        at = pos + 36
        for _ in range(LOADOUT_RECORDS):
            if at + 16 > len(payload):
                break
            game_id = u64(payload, at)
            slot = unpack_from("<I", payload, at + 8)[0]
            name = SLOT_NAMES.get(slot)
            if name is not None:
                loadout[name] = game_id
            at += 16
        out.append(
            PawnSpawn(
                offset=magic,
                pawn_entity_id=pawn,
                companion_entity_id=u64(payload, pos - 12),
                operator_game_id=u64(payload, pos + 20),
                position=(x, y, z),
                loadout=loadout,
            )
        )
    return tuple(out)


def decode_positions(
    payload: bytes,
    pawns: set[int] | frozenset[int],
    end: int | None = None,
    limit: float = 500.0,
) -> dict[int, list[PositionSample]]:
    """World positions of *pawns* from ``B8 03`` packets, in payload order."""
    out: dict[int, list[PositionSample]] = {pawn: [] for pawn in pawns}
    stop = len(payload) if end is None else end
    for pos in find_all(payload, UPDATE_MAGIC, 0, stop):
        if pos < 12 or pos + 18 > len(payload) or payload[pos + 4] != POSITION_TYPE[0] or payload[pos + 5] != POSITION_TYPE[1]:
            continue
        pawn = u64(payload, pos - 12)
        samples = out.get(pawn)
        if samples is None:
            continue
        x, y, z = unpack_from("<3f", payload, pos + 6)
        if abs(x) < limit and abs(y) < limit and abs(z) < limit:
            samples.append(PositionSample(pos, x, y, z))
    return out


def map_pawns_to_players(
    spawns: tuple[PawnSpawn, ...],
    operator_name_of_game_id: dict[int, str],
    player_operators: dict[int, list[str] | set[str]],
    position_counts: dict[int, int] | None = None,
) -> dict[int, int]:
    """pawn entity -> player entity, by the operator the pawn spawned as.

    *player_operators* maps a player entity to the UPPER-CASE names of the
    operators it played this round, most relevant first: the FINAL operator
    (attackers' records are written at the end of preparation, after swaps),
    then the initial pick, then anything in between. Matching runs in that
    order of priority so that a player who swapped away from X and a player
    who swapped to X are told apart. A player with two spawn records (e.g. a
    hologram) keeps the one with the most positions.
    """
    counts = position_counts or {}
    ordered = {player: list(names) for player, names in player_operators.items()}
    depth = max((len(names) for names in ordered.values()), default=0)
    named = [
        (spawn, (operator_name_of_game_id.get(spawn.operator_game_id) or "").upper())
        for spawn in spawns
    ]
    assigned: dict[int, tuple[int, int]] = {}  # player -> (pawn, positions)
    taken_spawns: set[int] = set()
    for rank in range(depth):
        for spawn, name in named:
            if not name or spawn.offset in taken_spawns:
                continue
            players = [
                p for p, names in ordered.items()
                if p not in assigned and len(names) > rank and names[rank] == name
            ]
            if len(players) == 1:
                assigned[players[0]] = (spawn.pawn_entity_id, counts.get(spawn.pawn_entity_id, 0))
                taken_spawns.add(spawn.offset)
    # a second record of an already assigned player (hologram): keep the busier pawn
    for spawn, name in named:
        if not name or spawn.offset in taken_spawns:
            continue
        players = [p for p, names in ordered.items() if name in names]
        if len(players) == 1 and players[0] in assigned:
            score = counts.get(spawn.pawn_entity_id, 0)
            if score > assigned[players[0]][1]:
                assigned[players[0]] = (spawn.pawn_entity_id, score)
    return {pawn: player for player, (pawn, _) in assigned.items()}
