"""Text protocol (``r6a protocol``): synthetic payload render + corpus smoke test."""

from __future__ import annotations

import pytest

from r6analytics.io.protocol_report import render_match, render_round


def _payload() -> dict:
    return {
        "roundNumber": 2,
        "map": {"name": "Bank"},
        "site": "B Lockers, B CCTV Room",
        "teams": [{"role": "Attack", "won": True, "winCondition": "DefusedBomb"}, {"role": "Defense", "won": False}],
        "players": [
            {"username": "Alpha", "teamIndex": 0, "operator": {"name": "Ash"}, "spawn": "Garden",
             "loadout": {"primary_weapon": {"name": "R4-C"}, "operator_gadget": {"name": "BREACHING ROUNDS"}},
             "spawnPosition": {"x": 60, "y": 0, "z": 0}},
            {"username": "Bravo", "teamIndex": 1, "operator": {"name": "Smoke"}, "spawn": None,
             "loadout": {"secondary_gadget": {"name": "BARBED WIRE"}}, "spawnPosition": {"x": 0, "y": 0, "z": 0}},
        ],
        "matchFeedback": [
            {"type": {"name": "Kill"}, "username": "Alpha", "target": "Bravo", "headshot": True, "timeInSeconds": 100, "phase": "action"},
            {"type": {"name": "DefuserPlantComplete"}, "username": "Alpha", "timeInSeconds": 50, "phase": "action"},
            {"type": {"name": "OperatorSwap"}, "username": "Alpha", "operator": {"name": "Ash"}, "timeInSeconds": 30, "phase": "preparation"},
        ],
        "healthEvents": [
            {"kind": "damage", "username": "Bravo", "amount": 40, "hpAfter": 70, "timeInSeconds": 102, "phase": "action", "attacker": "Alpha", "attribution": "probable"},
            {"kind": "damage", "username": "Bravo", "amount": 70, "hpAfter": 0, "timeInSeconds": 100, "phase": "action", "attacker": None, "attribution": None},
            {"kind": "heal", "username": "Alpha", "amount": 71, "hpAfter": 110, "timeInSeconds": 1, "phase": "preparation"},
            {"kind": "dead", "username": "Bravo", "hpAfter": 0, "timeInSeconds": 100, "phase": "action"},
        ],
        "shotEvents": [
            {"username": "Alpha", "rounds": 1, "timeInSeconds": 103, "phase": "action"},
            {"username": "Alpha", "rounds": 2, "timeInSeconds": 102, "phase": "action"},
            {"username": "Alpha", "rounds": 1, "timeInSeconds": 20, "phase": "post_plant"},
        ],
        "deployableEvents": [
            {"username": "Bravo", "kind": "gadget", "slot": "secondary_gadget", "event": "deployed", "timeInSeconds": 30, "phase": "preparation"},
            {"username": "Alpha", "kind": "drone", "slot": "drone", "event": "deployed", "timeInSeconds": 45, "phase": "preparation"},
            {"username": "Alpha", "kind": "drone", "slot": "drone", "event": "deployed", "timeInSeconds": 30, "phase": "preparation"},  # swap artefact
            {"username": "Alpha", "kind": "drone", "slot": "drone", "event": "deployed", "timeInSeconds": 1, "phase": "preparation"},  # phase-end artefact
        ],
        "reinforcements": {"start": 10, "used": 1, "changes": [{"timeInSeconds": 20, "phase": "preparation", "remaining": 9}]},
        "playerPositions": [
            {"username": "Alpha", "samples": [{"t": 0.0, "x": 60, "y": 0, "z": 0}, {"t": 60.0, "x": 20, "y": 0, "z": 3}, {"t": 100.0, "x": 5, "y": 0, "z": 0}]},
            {"username": "Bravo", "samples": [{"t": -45.0, "x": 0, "y": 0, "z": 0}, {"t": 100.0, "x": 2, "y": 0, "z": 0}]},
        ],
        "destructionEvents": [
            {"username": "Alpha", "large": True, "panel": {"x": 10, "y": 0, "z": 0}, "t": 70.0},
            {"username": "Alpha", "large": False, "panel": {"x": 10, "y": 1, "z": 0}, "t": 71.0},
        ],
        "movementClock": {"anchors": 3},
    }


def test_protocol_lists_every_fact_with_its_marker() -> None:
    text = "\n".join(render_round(_payload()))
    assert "=== Round 3 | Bank | Site B Lockers, B CCTV Room | Attack wins (DefusedBomb)" in text
    assert "Alpha (Ash) - spawn Garden - loadout: R4-C / BREACHING ROUNDS" in text
    assert "1:40 kills Bravo (Smoke) headshot, distance ~20 m" in text  # clock shows seconds remaining
    assert "1:42 hits Bravo for 40 (probable)" in text
    assert "takes 70 damage (source unknown" in text
    assert "0:50 PLANTS the defuser" in text
    assert "Post-plant 0:20 fires (1 round)" in text
    assert "1:43 fires (3 rounds)" in text  # burst of two writes within 2 s
    assert "~1:50 makes small hole(s), 2 hits, breach / shotgun" in text
    assert "Prep 0:30 places BARBED WIRE" in text
    assert "Prep 0:45 places drone" in text and text.count("places drone") == 1  # swap / phase-end artefacts dropped
    assert "heals" not in text  # preparation refills are not heals
    assert "Prep 0:30 swaps to Ash" in text
    assert "1 of 10 reinforcements" in text
    assert "far away (60 m, site level)" in text and "on site (5 m, site level)" in text
    assert "Total: 4 shots, 40 damage dealt (probable), 0 taken, 2 wall hits" in text
    assert render_match([_payload()]).endswith("\n")


@pytest.mark.real_replay
def test_protocol_renders_every_corpus_round(own_rounds) -> None:
    for raw in own_rounds.values():
        text = "\n".join(render_round(raw.payload))
        assert text.count("Total:") == len(raw.payload["players"]), raw.filename
        assert "Path:" in text
