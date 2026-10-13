"""Own decoder for player health: damage, heals, DBNO, death (point 9 of TODO).

VERIFIED on the Y10S1 corpus (27 files) and spot-checked on Y11S3
(docs/REPLAY_FORMAT.md section 11.8):

* Each player entity owns a health component:
  ``1b [player] 41 54 DC C4 [health] 0C 98 C6 3F`` (270/270 players).
* It is updated with ``23 [health] [hash] 04 [i32]`` chains:

  ============  =============  ===============================================
  Hash          Field          Evidence
  ============  =============  ===============================================
  ``252676C9``  hp             falls with every hit; 0 at death
  ``1149A672``  max hp         100 / 110 / 125 (operator speed class)
  ``013FD2DA``  max hp + 20    120 / 130 / 145 (overheal cap)
  ``E788F6A5``  state          0 ok, 1 overhealed (hp > max, 65/66), 2 wounded
                               (hp <= 20, 158/158), 3 down (DBNO), 4 dead
  ============  =============  ===============================================

* state 4 coincides with the kill-feed death for 270/270 players (Y10S1).
* Before spawning the component holds hp 0 / state 2; the first write that
  gives the player hp is the spawn, not a heal.

What is NOT decoded: who dealt the damage (the component only holds the victim's
own values), and the weapon/gadget that caused it.
"""

from __future__ import annotations

from dataclasses import dataclass
from struct import unpack

from .framing import find_all, iter_links, read_chain

_COMPONENT_FIELD = b"\x41\x54\xdc\xc4"
_COMPONENT_CLASS = b"\x0c\x98\xc6\x3f"
_HP = bytes.fromhex("252676c9")
_MAX_HP = bytes.fromhex("1149a672")
_STATE = bytes.fromhex("e788f6a5")

STATE_OK = 0
STATE_OVERHEALED = 1
STATE_WOUNDED = 2
STATE_DOWN = 3
STATE_DEAD = 4

STATE_NAMES = {
    STATE_OK: "ok",
    STATE_OVERHEALED: "overhealed",
    STATE_WOUNDED: "wounded",
    STATE_DOWN: "down",
    STATE_DEAD: "dead",
}


@dataclass(frozen=True)
class HealthSnapshot:
    """A player's health after one update chain."""

    offset: int
    player_entity_id: int
    hp: int | None
    max_hp: int | None
    state: int | None


def health_owners(payload: bytes, player_entities: set[int] | frozenset[int]) -> dict[int, int]:
    """health component -> player entity."""
    return {
        link.child: link.parent
        for link in iter_links(payload, _COMPONENT_FIELD, _COMPONENT_CLASS)
        if link.parent in player_entities and link.child
    }


def decode_health(
    payload: bytes, player_entities: set[int] | frozenset[int]
) -> tuple[HealthSnapshot, ...]:
    """Health snapshots of every player in payload (= time) order."""
    out: list[HealthSnapshot] = []
    for component, player in health_owners(payload, player_entities).items():
        hp = max_hp = state = None
        chains = []
        for header in find_all(payload, b"\x23" + component.to_bytes(8, "little")):
            chain = read_chain(payload, header)
            if chain:
                chains.append(chain)
        chains.sort(key=lambda chain: chain[0].offset)
        for chain in chains:
            touched = False
            for write in chain:
                if len(write.value) != 4:
                    continue
                value = unpack("<i", write.value)[0]
                if write.field == _HP:
                    hp, touched = value, True
                elif write.field == _MAX_HP:
                    max_hp, touched = value, True
                elif write.field == _STATE:
                    state, touched = value, True
            if touched:
                out.append(HealthSnapshot(chain[0].offset, player, hp, max_hp, state))
    out.sort(key=lambda snap: snap.offset)
    return tuple(out)
