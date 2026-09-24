"""Team side resolution (attack/defense) for one round payload.

Side resolution deserves attention: the payload gives `teams[].role`, but that value
is derived upstream from a single operator, so we cross-check it against the measured
operator side table (majority vote over the five players). Because the vote is 5-to-1
at worst, one odd operator cannot flip a team. A disagreement is recorded as
`Flag.SIDE_CONFLICT` and resolved in favour of the majority vote - visible, not silent.
"""

from __future__ import annotations

from typing import Any

from ..model.entities import Side
from ..model.quality import Flag, QualityReport
from .context import as_int, obj_name
from .operators import OperatorKnowledge

_SIDE_BY_LABEL = {"attack": Side.ATTACK, "defense": Side.DEFENSE}


def resolve_sides(
    payload: dict[str, Any],
    knowledge: OperatorKnowledge,
    quality: QualityReport,
    *,
    scope: str,
) -> dict[int, Side]:
    """Combine the payload's team roles with the measured operator sides."""
    raw_teams = payload.get("teams") or []
    declared = {
        index: _SIDE_BY_LABEL.get(str(team.get("role", "")).lower(), Side.UNKNOWN)
        for index, team in enumerate(raw_teams)
    }
    votes: dict[int, dict[Side, int]] = {
        index: {Side.ATTACK: 0, Side.DEFENSE: 0} for index in declared
    }
    for entry in payload.get("players") or []:
        team_index = as_int(entry.get("teamIndex"))
        side = knowledge.side_of(obj_name(entry.get("operator")))
        if team_index in votes and side in (Side.ATTACK, Side.DEFENSE):
            votes[team_index][side] += 1

    resolved: dict[int, Side] = {}
    for index, declared_side in declared.items():
        vote = votes.get(index, {})
        attack, defense = vote.get(Side.ATTACK, 0), vote.get(Side.DEFENSE, 0)
        implied = (
            Side.ATTACK if attack > defense else Side.DEFENSE if defense > attack else Side.UNKNOWN
        )
        if (
            declared_side is not Side.UNKNOWN
            and implied is not Side.UNKNOWN
            and implied is not declared_side
        ):
            quality.add(
                Flag.SIDE_CONFLICT,
                "team side derived from operators disagrees with the payload's team role",
                scope=scope,
                declared=str(declared_side),
                implied_by_operators=str(implied),
                vote_attack=attack,
                vote_defense=defense,
            )
            resolved[index] = implied
        else:
            resolved[index] = implied if implied is not Side.UNKNOWN else declared_side
    return resolved
