"""Own decoder for deployable objects: gadgets, drones, reinforcements and their state.

Measured on Y10S1 and Y11S3 (docs/REPLAY_FORMAT.md 11.14): every deployable is
an entity of class ``2165E792`` declared as an ARRAY element (``1e`` link). The
array's field says what the pool holds, its owner says whose it is:

==============  ===========  =========================================================
Array field     Kind         Declared under
==============  ===========  =========================================================
``B010FA49``    gadget       a player's gadget slot (``D890B5F7`` secondary, ``4CD6A0C7`` operator gadget)
``42C233E7``    drone        a player's drone slot (``EDE5ACBC``) - two entities per drone
``952DB413``    reinforcement  the defending team (10 elements = the pool of 11.10)
``C9D37776``    drone_pool   a team entity (10 elements, mirrors the attackers' drones)
``50A98191``    team_mirror  a team entity (copies of the players' gadget states)
==============  ===========  =========================================================

Field ``FFFD5262`` is the state: ``0`` inactive, ``1`` deployed, ``2`` removed
(destroyed OR picked up - the data does not say which, and not by whom). A
reinforcement element switches to ``1`` exactly when the team pool (11.10)
counts down; it carries no wall reference, so the wall stays unknown.
"""

from __future__ import annotations

from dataclasses import dataclass
from struct import unpack

from .framing import ENTITY_SIZE, TAG_ENTITY_FIELD, find_all
from .ownership import Ownership, build_ownership
from .utility import SLOT_KINDS

DEPLOYABLE_CLASS = "2165e792"
STATE_FIELD = bytes.fromhex("fffd5262")

KIND_GADGET = "gadget"
KIND_DRONE = "drone"
KIND_REINFORCEMENT = "reinforcement"
KIND_DRONE_POOL = "drone_pool"
KIND_TEAM_MIRROR = "team_mirror"

ARRAY_KINDS = {
    "b010fa49": KIND_GADGET,
    "42c233e7": KIND_DRONE,
    "952db413": KIND_REINFORCEMENT,
    "c9d37776": KIND_DRONE_POOL,
    "50a98191": KIND_TEAM_MIRROR,
}
#: Kinds whose elements hang under a player (owner resolvable).
PLAYER_KINDS = frozenset({KIND_GADGET, KIND_DRONE})

STATE_INACTIVE = 0
STATE_DEPLOYED = 1
STATE_REMOVED = 2
STATE_NAMES = {STATE_INACTIVE: "inactive", STATE_DEPLOYED: "deployed", STATE_REMOVED: "removed"}

_SLOT_NAMES = {field.hex(): name for field, name in SLOT_KINDS.items()}


@dataclass(frozen=True)
class Deployable:
    entity_id: int
    kind: str
    owner_entity_id: int | None  # player entity for PLAYER_KINDS
    slot: str | None  # operator_gadget | secondary_gadget | drone (player kinds)


@dataclass(frozen=True)
class DeployableWrite:
    offset: int
    entity_id: int
    kind: str
    owner_entity_id: int | None
    slot: str | None
    state: int


def decode_deployable_entities(
    payload: bytes, player_entities: set[int] | frozenset[int], ownership: Ownership | None = None
) -> dict[int, Deployable]:
    owners = ownership or build_ownership(payload)
    out: dict[int, Deployable] = {}
    for entity, edge in owners.children_of_class(DEPLOYABLE_CLASS).items():
        kind = ARRAY_KINDS.get(edge.field) if edge.array else None
        if kind is None:
            continue
        owner, steps = owners.owner(entity, player_entities)
        slot = next((_SLOT_NAMES[s.field] for s in steps if s.field in _SLOT_NAMES), None)
        if kind in PLAYER_KINDS and owner is None:
            continue
        out[entity] = Deployable(entity, kind, owner if kind in PLAYER_KINDS else None, slot)
    return out


def decode_deployables(
    payload: bytes,
    player_entities: set[int] | frozenset[int],
    ownership: Ownership | None = None,
    start: int = 0,
) -> tuple[DeployableWrite, ...]:
    """Every state write of every deployable, in payload order (from *start*)."""
    entities = decode_deployable_entities(payload, player_entities, ownership)
    out: list[DeployableWrite] = []
    for pos in find_all(payload, STATE_FIELD + b"\x04", start):
        header = pos - 1 - ENTITY_SIZE
        if header < 0 or payload[header] != TAG_ENTITY_FIELD or pos + 9 > len(payload):
            continue
        entity = int.from_bytes(payload[header + 1 : pos], "little")
        item = entities.get(entity)
        if item is None:
            continue
        state = unpack("<i", payload[pos + 5 : pos + 9])[0]
        out.append(DeployableWrite(header, entity, item.kind, item.owner_entity_id, item.slot, state))
    return tuple(out)
