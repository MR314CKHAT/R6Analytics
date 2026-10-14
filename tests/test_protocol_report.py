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
    assert "=== Runde 3 | Bank | Site B Lockers, B CCTV Room | Angriff gewinnt (DefusedBomb)" in text
    assert "Alpha (Ash) - Spawn Garden - Loadout: R4-C / BREACHING ROUNDS" in text
    assert "1:40 tötet Bravo (Smoke) Kopfschuss, Abstand ~20 m" in text  # clock shows seconds remaining
    assert "1:42 trifft Bravo für 40 (wahrscheinlich)" in text
    assert "nimmt 70 Schaden (Quelle unbekannt" in text
    assert "0:50 PLANTET den Defuser" in text
    assert "Post-Plant 0:20 schießt (1 Schuss)" in text
    assert "1:43 schießt (3 Schuss)" in text  # burst of two writes within 2 s
    assert "~1:50 macht 2 Wandtreffer (Breach/Shotgun)" in text
    assert "Prep 0:30 setzt BARBED WIRE" in text
    assert "Prep 0:45 setzt Drohne" in text and text.count("setzt Drohne") == 1  # swap / phase-end artefacts dropped
    assert "heilt" not in text  # preparation refills are not heals
    assert "Prep 0:30 wechselt auf Ash" in text
    assert "1 von 10 Verstärkungen" in text
    assert "weit weg (60 m, Site-Ebene)" in text and "am Site (5 m, Site-Ebene)" in text
    assert "Summe: 4 Schuss, 40 Schaden verursacht (wahrscheinlich), 0 erlitten, 2 Wandtreffer" in text
    assert render_match([_payload()]).endswith("\n")


@pytest.mark.real_replay
def test_protocol_renders_every_corpus_round(own_rounds) -> None:
    for raw in own_rounds.values():
        text = "\n".join(render_round(raw.payload))
        assert text.count("Summe:") == len(raw.payload["players"]), raw.filename
        assert "Weg:" in text
