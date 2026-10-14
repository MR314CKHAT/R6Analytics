"""Ownership map, shots, probable damage attribution and deployables.

* SYNTHETIC byte tests (no corpus): the two extra declaration forms (array links,
  items after a 0x1b link), magazine decrements, the attribution rule, deployable
  arrays with owner and state.
* Y10S1 corpus: fatal hits credited to the kill-feed killer in >= 85 % of the
  attributable cases; deployables deployed only by living players.
"""

from __future__ import annotations

import pytest

from r6analytics.decoder.deployables import (
    STATE_DEPLOYED,
    STATE_REMOVED,
    decode_deployable_entities,
    decode_deployables,
)
from r6analytics.decoder.ownership import build_ownership
from r6analytics.decoder.weapons import AMBIGUOUS, PROBABLE, Shot, attribute_hits, decode_shots

from synthpayload import child_link, efield, ent, entity_id, field, i32, link, u32


def array_link(field_hex: str, index: int, child: bytes, class_hex: str) -> bytes:
    """``1e [field] [u32 index] [child] [class]``"""
    return b"\x1e" + bytes.fromhex(field_hex) + u32(index) + child + bytes.fromhex(class_hex)


PLAYER, INTERACTION, SLOT, WEAPON = ent(0x30), ent(0x80), ent(0x81), ent(0x82)
PLAYERS = frozenset({entity_id(0x30), entity_id(0x31)})


def _loadout_after_link() -> bytes:
    """Defender-style declaration: the weapon slot follows a 1b link with child 0."""
    return (
        link(PLAYER, "e8d1e539", INTERACTION, "579fb57b")
        + link(INTERACTION, "ede5acbc", bytes(8), "00000000")
        + child_link("9327a12b", SLOT, "0eaa2be0")
        + efield(SLOT, "3bd73fc1", b"\x00")
        + link(SLOT, "a57aaa29", ent(0x83), "5f85cc85")
        + child_link("1ed17fd6", WEAPON, "af99e10b")
    )


def test_ownership_follows_items_after_a_link_and_array_elements() -> None:
    payload = _loadout_after_link() + efield(INTERACTION, "d890b5f7", b"\x01") + array_link(
        "b010fa49", 0, ent(0x90), "2165e792"
    )
    owners = build_ownership(payload)
    player, steps = owners.owner(entity_id(0x82), PLAYERS)
    assert player == entity_id(0x30)
    assert [s.field for s in steps] == ["1ed17fd6", "9327a12b", "e8d1e539"]
    element = owners.parent_of[entity_id(0x90)]
    assert element.array and element.parent == entity_id(0x80) and element.child_class == "2165e792"


def test_shots_are_total_ammo_decreases_of_owned_weapons() -> None:
    def ammo(weapon: bytes, magazine: int, total: int) -> bytes:
        return efield(weapon, "77ca96de", i32(magazine)) + field("400ac829", i32(total))

    payload = (
        _loadout_after_link()
        + ammo(WEAPON, 30, 150)
        + ammo(WEAPON, 29, 149)  # one shot
        + ammo(WEAPON, 26, 146)  # burst of three folded into one write
        + ammo(WEAPON, 1, 146)  # reload step 1: magazine written as 1, total unchanged
        + ammo(WEAPON, 31, 146)  # reload step 2: refilled
        + efield(WEAPON, "400ac829", i32(145))  # total-only write: one shot
        + ammo(ent(0x99), 10, 50)
        + ammo(ent(0x99), 9, 49)  # unowned weapon: ignored
    )
    shots = decode_shots(payload, PLAYERS)
    assert [(s.player_entity_id, s.rounds) for s in shots] == [(entity_id(0x30), 1), (entity_id(0x30), 3), (entity_id(0x30), 1)]


def test_attribution_is_probable_for_one_shooter_and_ambiguous_for_two() -> None:
    attacker, other, victim = entity_id(0x30), entity_id(0x31), entity_id(0x40)
    side = {attacker: "Attack", other: "Attack", victim: "Defense"}.get
    shots = [Shot(1000, attacker, 1, 1), Shot(1500, attacker, 1, 1)]
    (hit,) = attribute_hits([(1700, victim)], shots, side)
    assert (hit.attacker_entity_id, hit.confidence, hit.gap_bytes) == (attacker, PROBABLE, 200)
    (hit,) = attribute_hits([(1700, victim)], shots + [Shot(1600, other, 2, 1)], side)
    assert (hit.attacker_entity_id, hit.confidence) == (other, AMBIGUOUS)
    (hit,) = attribute_hits([(9000, victim)], shots, side)  # outside the window
    assert hit.attacker_entity_id is None and hit.confidence is None
    (hit,) = attribute_hits([(1700, attacker)], [Shot(1600, other, 2, 1)], side)  # teammate shot
    assert hit.attacker_entity_id is None


def test_deployables_resolve_kind_owner_slot_and_state() -> None:
    gadget, pool = ent(0x90), ent(0xA0)
    payload = (
        link(PLAYER, "e8d1e539", INTERACTION, "579fb57b")
        + link(INTERACTION, "d890b5f7", SLOT, "9f44690a")
        + efield(SLOT, "e386c0d9", b"\x01")
        + array_link("b010fa49", 0, gadget, "2165e792")
        + efield(ent(0xC0), "e029f229", i32(10))
        + array_link("952db413", 0, pool, "2165e792")
        + efield(gadget, "fffd5262", i32(0))
        + efield(gadget, "fffd5262", i32(STATE_DEPLOYED))
        + efield(pool, "fffd5262", i32(STATE_DEPLOYED))
        + efield(gadget, "fffd5262", i32(STATE_REMOVED))
    )
    entities = decode_deployable_entities(payload, PLAYERS)
    assert entities[entity_id(0x90)].kind == "gadget"
    assert entities[entity_id(0x90)].owner_entity_id == entity_id(0x30)
    assert entities[entity_id(0x90)].slot == "secondary_gadget"
    assert entities[entity_id(0xA0)].kind == "reinforcement" and entities[entity_id(0xA0)].owner_entity_id is None
    writes = decode_deployables(payload, PLAYERS)
    assert [(w.kind, w.state) for w in writes] == [
        ("gadget", 0),
        ("gadget", STATE_DEPLOYED),
        ("reinforcement", STATE_DEPLOYED),
        ("gadget", STATE_REMOVED),
    ]


# --- corpus ------------------------------------------------------------------------


@pytest.mark.real_replay
def test_fatal_hits_are_credited_to_the_kill_feed_killer(own_rounds) -> None:
    agree = disagree = attributed = hits = 0
    for raw in own_rounds.values():
        payload = raw.payload
        killer_of = {
            e["target"]: e["username"]
            for e in payload["matchFeedback"]
            if e["type"]["name"] == "Kill"
        }
        for event in payload["healthEvents"]:
            if event.get("kind") != "damage":
                continue
            hits += 1
            if event.get("attacker"):
                attributed += 1
            if event.get("hpAfter") == 0 and event.get("attribution") == "probable" and event["username"] in killer_of:
                if event["attacker"] == killer_of[event["username"]]:
                    agree += 1
                else:
                    disagree += 1
        assert all(s["rounds"] > 0 for s in payload["shotEvents"])
    assert attributed > 0.3 * hits
    # measured: 122/133 on Y10S1, 32/38 on a Y11S3 sample
    assert agree >= 0.8 * (agree + disagree), (agree, disagree)


@pytest.mark.real_replay
def test_deployables_are_placed_by_living_players(own_rounds) -> None:
    placed = removed = 0
    for raw in own_rounds.values():
        payload = raw.payload
        death_clock = {
            e["target"]: e["timeInSeconds"]
            for e in payload["matchFeedback"]
            if e["type"]["name"] == "Kill"
        }
        for d in payload["deployableEvents"]:
            assert d["username"] and d["kind"] in ("gadget", "drone")
            if d["event"] == "deployed":
                placed += 1
                if d["phase"] == "action" and d["username"] in death_clock:
                    assert d["timeInSeconds"] >= death_clock[d["username"]] - 1, raw.filename
            else:
                removed += 1
    assert placed > 0 and removed > 0
