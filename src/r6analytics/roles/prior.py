"""Turn the measured operator table into per-player role *candidates*.

Strictly a prior: `role_hint_ids` in the operator knowledge returns candidate role
ids for an operator name; this module maps them onto this round's player ids. It
never assigns - it only feeds `RoleContext.role_prior`, and every assignment that
rests on this prior alone is marked `provisional`.
"""

from __future__ import annotations

from ..model.entities import RoundInfo
from .base import RoleId
from ..normalize.operators import OperatorKnowledge


def build_role_prior(
    round_info: RoundInfo,
    knowledge: OperatorKnowledge,
    role_ids: type[RoleId] | None = None,
) -> dict[str, tuple[RoleId, ...]]:
    valid = {r.value for r in RoleId}
    prior: dict[str, tuple[RoleId, ...]] = {}
    for player in round_info.players:
        operator = player.effective_operator
        if not operator:
            continue
        hints = tuple(
            RoleId(hint)
            for hint in knowledge.role_hint_ids(operator)
            if hint in valid
        )
        if hints:
            prior[player.player_id] = hints
    return prior
