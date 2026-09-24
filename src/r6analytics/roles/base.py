"""Role framework: assignment is per round, evidence-driven, confidence-scored.

Rules encoded here (docs/ROLE_MODEL.md):

* operator != role. The operator table only supplies *candidates* (a prior).
* A role assignment belongs to ONE round of ONE player, never to a player forever.
* Every assignment carries a confidence and the evidence (event ids / reasons)
  that produced it, so any later score remains traceable to replay timestamps.
* Roles whose observables do not exist in the replay data still exist as
  declarations, but their metrics return UNIMPLEMENTED - never a made-up number.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol

from ..model.entities import RoundInfo, Side
from ..model.events import NormalizedEvent
from ..model.facts import Confidence


class RoleId(StrEnum):
    """The project's canonical ten roles."""

    # attack
    SHIELD_CHEESE = "shield_cheese"
    HARD_BREACHER = "hard_breacher"
    LURK = "lurk"
    EXECUTE_UTIL = "execute_util"
    SPACE_TAKER = "space_taker"
    # defense
    EXTENDED_ROAMER = "extended_roamer"
    LURK_ROAMER = "lurk_roamer"
    CONNECTOR = "connector_player"
    ANCHOR = "anchor"
    POWER_POSITION = "power_position"


ATTACK_ROLES: frozenset[RoleId] = frozenset(
    {
        RoleId.SHIELD_CHEESE,
        RoleId.HARD_BREACHER,
        RoleId.LURK,
        RoleId.EXECUTE_UTIL,
        RoleId.SPACE_TAKER,
    }
)
DEFENSE_ROLES: frozenset[RoleId] = frozenset(
    {
        RoleId.EXTENDED_ROAMER,
        RoleId.LURK_ROAMER,
        RoleId.CONNECTOR,
        RoleId.ANCHOR,
        RoleId.POWER_POSITION,
    }
)


@dataclass(frozen=True)
class RoleAssignment:
    """Who filled which role in which round, and why we think so."""

    round_id: str
    player_id: str
    role: RoleId
    side: Side
    confidence: Confidence
    evidence: tuple[str, ...] = ()
    note: str = ""
    provisional: bool = False  # True when only the operator prior supports it

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "round_id": self.round_id,
            "player_id": self.player_id,
            "role": str(self.role),
            "side": str(self.side),
            "confidence": str(self.confidence),
            "provisional": self.provisional,
        }
        if self.evidence:
            out["evidence"] = list(self.evidence)
        if self.note:
            out["note"] = self.note
        return out


@dataclass(frozen=True)
class RoleContext:
    """Everything a role implementation may look at for one round."""

    round_info: RoundInfo
    events: tuple[NormalizedEvent, ...]
    role_prior: dict[str, tuple[RoleId, ...]]  # player_id -> candidate roles from operator


class RoleImpl(Protocol):
    role: RoleId
    side: Side  # which side this role exists on

    def assign(self, ctx: RoleContext) -> list[RoleAssignment]: ...


@dataclass(frozen=True)
class RoleDeclaration:
    """A role that exists in the model but is not implemented yet."""

    role: RoleId
    side: Side
    objective: str
    reason: str  # why no implementation exists yet

    def assign(self, ctx: RoleContext) -> list[RoleAssignment]:  # pragma: no cover
        return []


@dataclass
class RoleRegistry:
    """All ten roles; exactly one implementation active for the first slice."""

    _impls: dict[RoleId, RoleImpl] = field(default_factory=dict)
    _declarations: dict[RoleId, RoleDeclaration] = field(default_factory=dict)

    def register(self, impl: RoleImpl) -> None:
        self._impls[impl.role] = impl

    def declare(self, declaration: RoleDeclaration) -> None:
        self._declarations[declaration.role] = declaration

    @property
    def implemented(self) -> tuple[RoleId, ...]:
        return tuple(sorted(self._impls, key=str))

    @property
    def declared_only(self) -> tuple[RoleId, ...]:
        return tuple(sorted(set(self._declarations) - set(self._impls), key=str))

    def get_impl(self, role: RoleId) -> RoleImpl | None:
        return self._impls.get(role)

    def describe(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for role in sorted(set(self._impls) | set(self._declarations), key=str):
            impl = self._impls.get(role)
            decl = self._declarations.get(role)
            out.append(
                {
                    "role": str(role),
                    "side": str(impl.side if impl else decl.side if decl else Side.UNKNOWN),
                    "status": "implemented" if impl else "declared_only",
                    "objective": decl.objective if decl else "",
                    "reason": decl.reason if decl else "",
                }
            )
        return out
