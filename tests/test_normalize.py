"""Normalize-layer tests: sides, team membership, outcomes, identity.

All payloads here are SYNTHETIC dicts built inline - explicitly test data, never
presented as replay output. The measured corpus behaviour is asserted separately in
the `real_replay`-marked tests.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from r6analytics.config.loader import load_config
from r6analytics.model.entities import Side
from r6analytics.model.quality import Flag, QualityReport
from r6analytics.normalize.identity import consolidate_players
from r6analytics.normalize.operators import load_operator_knowledge
from r6analytics.normalize.rounds import build_round_info, derive_outcomes
from r6analytics.normalize.sides import resolve_sides


def _op(name: str, op_id: int) -> dict:
    return {"name": name, "id": op_id}


def _player(name: str, team: int | None, operator: dict | None, pid: str) -> dict:
    entry = {"username": name, "profileID": pid, "operator": operator, "spawn": "X"}
    if team is not None:
        entry["teamIndex"] = team
    return entry


def synthetic_payload(
    *,
    drop_team_index_for: str | None = None,
    attacker_ops: tuple[str, ...] = ("Thermite", "Ash", "Thatcher", "Iq", "Sledge"),
    defender_ops: tuple[str, ...] = ("Smoke", "Mute", "Bandit", "Jager", "Castle"),
    scores: tuple[int, int] = (1, 0),
    teams_roles: tuple[str, str] = ("Defense", "Attack"),
) -> dict:
    """Build a SYNTHETIC round payload shaped like the parser's output."""
    players = []
    for i, op_name in enumerate(attacker_ops):
        team = None if drop_team_index_for == f"a{i}" else 1
        players.append(_player(f"atk{i}", team, _op(op_name, 100 + i), f"profile-atk-{i}"))
    for i, op_name in enumerate(defender_ops):
        team = None if drop_team_index_for == f"d{i}" else 0
        players.append(_player(f"def{i}", team, _op(op_name, 200 + i), f"profile-def-{i}"))
    return {
        "matchID": "MATCH-001",
        "gameVersion": "Y10S1_Alpha02",
        "codeVersion": 9000883,
        "roundNumber": 1,
        "overtimeRoundNumber": 0,
        "map": {"name": "Bank", "id": 1},
        "gamemode": {"name": "Bomb", "id": 327933806},
        "site": "LOCKERS",
        "players": players,
        "teams": [
            {"name": "T0", "role": teams_roles[0], "score": scores[0], "startingScore": 0},
            {"name": "T1", "role": teams_roles[1], "score": scores[1], "startingScore": 0},
        ],
        "matchFeedback": [],
    }


@pytest.fixture(scope="module")
def knowledge():
    return load_operator_knowledge()


def test_sides_resolved_from_operator_vote(knowledge) -> None:
    quality = QualityReport()
    sides = resolve_sides(synthetic_payload(), knowledge, quality, scope="m:R01")
    assert sides == {0: Side.DEFENSE, 1: Side.ATTACK}
    assert not quality.has(Flag.SIDE_CONFLICT)


def test_side_conflict_is_flagged_and_vote_wins(knowledge) -> None:
    # payload claims team 0 attacks, but its five operators are all defenders
    payload = synthetic_payload(teams_roles=("Attack", "Defense"))
    quality = QualityReport()
    sides = resolve_sides(payload, knowledge, quality, scope="m:R01")
    assert sides == {0: Side.DEFENSE, 1: Side.ATTACK}
    assert quality.has(Flag.SIDE_CONFLICT)


def test_missing_team_index_is_flagged_not_defaulted(knowledge) -> None:
    """Regression: a player without teamIndex used to silently inherit team 0's side."""
    cfg = load_config()
    quality = QualityReport()
    payload = synthetic_payload(drop_team_index_for="a0")
    round_info = build_round_info(payload, Path("synthetic.rec"), knowledge, cfg, quality)
    orphan = next(p for p in round_info.players if p.username == "atk0")
    assert orphan.team_index == -1
    assert orphan.side is Side.UNKNOWN
    assert quality.has(Flag.TEAM_INDEX_MISSING)
    # the flagged player must not appear in either team's roster
    for team in round_info.teams:
        assert orphan.player_id not in team.player_ids


def test_roster_flagged_when_player_count_off(knowledge) -> None:
    cfg = load_config()
    quality = QualityReport()
    payload = synthetic_payload()
    payload["players"] = payload["players"][:9]
    build_round_info(payload, Path("synthetic.rec"), knowledge, cfg, quality)
    assert quality.has(Flag.INCOMPLETE_ROSTER)


def test_outcome_derived_from_score_sequence() -> None:
    cfg = load_config()
    knowledge = load_operator_knowledge()
    quality = QualityReport()
    r1 = build_round_info(
        synthetic_payload(scores=(0, 0)), Path("r1.rec"), knowledge, cfg, quality
    )
    r2 = build_round_info(
        {**synthetic_payload(scores=(1, 0)), "roundNumber": 2},
        Path("r2.rec"), knowledge, cfg, quality
    )
    outcomes = derive_outcomes((r1, r2), quality)
    # r1: scores 0-0, inconclusive (no delta yet, no win condition)
    assert outcomes[0].outcome.confident is False
    assert quality.has(Flag.OUTCOME_UNRELIABLE)
    # r2: exactly team 0's score rose by one -> confident
    assert outcomes[1].outcome.confident is True
    assert outcomes[1].outcome.winner_team_index == 0
    assert outcomes[1].outcome.source == "score_delta"


def test_round_own_starting_score_decides_even_for_a_lone_round() -> None:
    """A single file is enough: header starting score -> final score per round."""
    cfg = load_config()
    knowledge = load_operator_knowledge()
    quality = QualityReport()
    payload = synthetic_payload(scores=(3, 4))
    payload["teams"][0]["startingScore"] = 3
    payload["teams"][1]["startingScore"] = 3
    # a misplaced win condition (as the oracle emits in 4/27 rounds) must not win
    payload["teams"][0]["winCondition"] = "DefusedBomb"
    (only,) = derive_outcomes(
        (build_round_info(payload, Path("x.rec"), knowledge, cfg, quality),), quality
    )
    assert only.outcome.confident is True
    assert only.outcome.winner_team_index == 1
    assert only.outcome.source == "score_delta"
    assert not quality.has(Flag.OUTCOME_UNRELIABLE)


def test_won_flag_is_never_the_verdict() -> None:
    cfg = load_config()
    knowledge = load_operator_knowledge()
    quality = QualityReport()
    payload = synthetic_payload(scores=(1, 1))
    payload["teams"][0]["won"] = True
    payload["teams"][1]["won"] = True  # both claim victory -> ambiguous
    round_info = build_round_info(payload, Path("x.rec"), knowledge, cfg, quality)
    assert quality.has(Flag.TEAM_WON_FLAG_AMBIGUOUS)
    assert round_info.outcome.source == "unavailable"


def test_identity_keys_on_profile_id() -> None:
    cfg = load_config()
    knowledge = load_operator_knowledge()
    quality = QualityReport()
    p1 = build_round_info(synthetic_payload(), Path("a.rec"), knowledge, cfg, quality)
    renamed = synthetic_payload()
    for entry in renamed["players"]:
        entry["username"] = entry["username"] + "_new"
    p2 = build_round_info(renamed, Path("b.rec"), knowledge, cfg, quality)
    identities = consolidate_players((p1, p2))
    assert len(identities) == 10, "same profiles must merge despite renamed usernames"
    first = identities[0]
    assert first.rounds_played == 2
    assert len(first.usernames) == 2
    assert all(i.player_id.startswith("ubisoft:") for i in identities)

