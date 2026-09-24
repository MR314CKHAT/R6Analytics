"""Hard Breacher role - the first fully wired role of the vertical slice.

Objective (docs/ROLE_MODEL.md): reliably convert a required breach into team
advantage and integrate it into the execute.

What can actually be assigned today, from verified observables only:

* WHO the hard breacher candidates are: operator prior (Ace/Thermite/Hibana and
  any second breacher) crossed with per-round observed operator. The assignment
  stays PROVISIONAL - the replay exposes no gadget usage, so "did they actually
  breach" cannot be observed yet (capability `utility_events` = unavailable).
* Whether the breacher SURVIVED the round, and whether they died before the
  action clock ran out - both from verified kill-feed facts.
* Whether the round was won - from the verified score-delta outcome.

Everything else in the breach chain (approach, prep, denial, completion, team
usage, execute integration) is intentionally NOT emitted here. It is listed as
UNIMPLEMENTED in the metric layer with its missing prerequisite.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..model.entities import Side
from ..model.events import EventKind
from ..model.facts import Confidence
from .base import ATTACK_ROLES, RoleAssignment, RoleContext, RoleId

#: Operators that put a player on the hard-breach line of responsibility.
#: Source: project owner's role model (config/operators.toml [role_hints]),
#: NOT measured behaviour - hence provisional assignments.
CANDIDATE_OPERATORS: frozenset[str] = frozenset({"Ace", "Thermite", "Hibana"})


@dataclass
class HardBreacherRole:
    role: RoleId = RoleId.HARD_BREACHER
    side: Side = Side.ATTACK

    def assign(self, ctx: RoleContext) -> list[RoleAssignment]:
        round_info = ctx.round_info
        assignments: list[RoleAssignment] = []

        deaths_by_player: dict[str, float] = {}
        for event in ctx.events:
            if event.kind is EventKind.DEATH and event.player_id:
                clock = event.clock_seconds_remaining
                if clock is not None:
                    deaths_by_player[event.player_id] = clock

        for player in round_info.players:
            if player.side is not Side.ATTACK:
                continue
            effective = player.effective_operator
            prior_roles = ctx.role_prior.get(player.player_id, ())
            is_candidate = (
                effective in CANDIDATE_OPERATORS or RoleId.HARD_BREACHER in prior_roles
            )
            if not is_candidate:
                continue

            evidence: list[str] = []
            notes: list[str] = []
            if effective in CANDIDATE_OPERATORS:
                evidence.append(f"operator:{effective}")
            if RoleId.HARD_BREACHER in prior_roles and effective not in CANDIDATE_OPERATORS:
                notes.append(
                    f"operator {effective!r} carries the hard_breacher prior but is not "
                    "in the measured candidate set"
                )

            died = player.player_id in deaths_by_player
            survived = not died
            if died:
                evidence.append(
                    f"death_observed:clock={deaths_by_player[player.player_id]:.0f}s"
                )
            else:
                evidence.append("survived_round_from_kill_feed")

            # The observed operator supports the prior, but no behaviour confirms
            # the breach itself - so confidence stops at LOW/MEDIUM and the
            # assignment is explicitly provisional.
            assignments.append(
                RoleAssignment(
                    round_id=round_info.round_id,
                    player_id=player.player_id,
                    role=self.role,
                    side=self.side,
                    confidence=Confidence.LOW,
                    evidence=tuple(evidence),
                    note="; ".join(notes)
                    or (
                        "provisional: operator prior only; breach execution is not "
                        "observable in this replay build"
                    ),
                    provisional=True,
                )
            )
        return assignments


def _has_attack_prior(prior: dict[str, tuple[RoleId, ...]]) -> bool:  # pragma: no cover
    return any(role in ATTACK_ROLES for roles in prior.values() for role in roles)
