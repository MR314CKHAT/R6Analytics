"""`r6a rooms` text report on a SYNTHETIC round payload (no corpus needed)."""

from __future__ import annotations

from r6analytics.io.room_report import render_round


def test_report_lists_paths_deaths_and_events() -> None:
    payload = {
        "roundNumber": 2,
        "map": {"name": "ThemePark"},
        "site": "1F Armory, 1F Throne Room",
        "teams": [
            {"role": "Defense", "won": True, "winCondition": "DisabledDefuser"},
            {"role": "Attack", "won": False},
        ],
        "players": [
            {"username": "def1", "teamIndex": 0, "operator": {"name": "Mute"}},
            {"username": "atk1", "teamIndex": 1, "operator": {"name": "Ash"}},
        ],
        "playerRooms": [
            {"username": "def1", "rooms": [
                {"timeInSeconds": 45, "phase": "preparation", "room": "1F Armory"},
                {"timeInSeconds": 22, "phase": "post_plant", "room": "1F Throne Room"},
            ]},
            {"username": "atk1", "rooms": [
                {"timeInSeconds": 170, "phase": "action", "room": "EXT Roof"},
            ]},
        ],
        "matchFeedback": [
            {"type": {"name": "Kill"}, "username": "def1", "target": "atk1", "headshot": True,
             "time": "0:21", "killerRoom": "1F Armory", "targetRoom": "EXT Roof"},
            {"type": {"name": "DefuserDisableComplete"}, "username": "def1",
             "time": "0:11", "room": "1F Armory"},
        ],
    }
    text = "\n".join(render_round(payload))
    assert "Round 3 | ThemePark | site: 1F Armory, 1F Throne Room | defense won (DisabledDefuser)" in text
    assert "def1 (Mute) - survived" in text
    assert "atk1 (Ash) - died 0:21 in EXT Roof" in text
    assert "prep       0:45 1F Armory" in text
    assert "post-plant 0:22 1F Throne Room" in text
    assert "def1 [1F Armory] killed atk1 [EXT Roof] (headshot)" in text
    assert "def1 DISABLED the defuser [1F Armory]" in text
