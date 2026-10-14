"""The win condition is DERIVED from decoded events (the header has none)."""

from r6analytics.ingest.own_adapter import derive_win_condition

END_AT_ZERO = {"time": "0:00", "timeInSeconds": 0, "phase": "action"}
END_EARLY = {"time": "1:12", "timeInSeconds": 72, "phase": "action"}
END_POST_PLANT = {"time": "0:03", "timeInSeconds": 3, "phase": "post_plant"}


def test_defuse_beats_everything_for_the_defence():
    assert derive_win_condition("Defense", True, True, True, END_POST_PLANT) == "DisabledDefuser"


def test_every_opponent_in_the_kill_feed_is_an_elimination():
    assert derive_win_condition("Attack", False, False, True, END_EARLY) == "KilledOpponents"
    assert derive_win_condition("Defense", False, False, True, END_EARLY) == "KilledOpponents"
    # a plant that was never disabled still counts as elimination when the defenders all died
    assert derive_win_condition("Attack", True, False, True, END_POST_PLANT) == "KilledOpponents"


def test_bomb_and_time():
    assert derive_win_condition("Attack", True, False, False, END_POST_PLANT) == "DefusedBomb"
    assert derive_win_condition("Defense", False, False, False, END_AT_ZERO) == "Time"


def test_unknown_cases_stay_none():
    # defence won early without a defuse and without killing everyone (e.g. decode gap)
    assert derive_win_condition("Defense", False, False, False, END_EARLY) is None
    # attack won without plant and without eliminating everyone
    assert derive_win_condition("Attack", False, False, False, END_AT_ZERO) is None
    assert derive_win_condition(None, False, False, False, None) is None
