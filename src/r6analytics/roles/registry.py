"""Default role registry: all ten roles known, one implemented.

The other nine are *declared* with their objective and the explicit reason they
are not implemented yet - so tooling and docs can enumerate the full model
without any of them silently producing numbers.
"""

from __future__ import annotations

from ..model.entities import Side
from .base import RoleDeclaration, RoleId, RoleRegistry
from .hard_breacher import HardBreacherRole

_POSITIONS = "needs positions, map control and utility events (capabilities unavailable)"
_ROAMING = "needs positions and map control over time (capability positions unavailable)"
_CONNECTOR = "needs positions to evaluate connectivity between sites and lanes"

_DECLARATIONS: tuple[RoleDeclaration, ...] = (
    RoleDeclaration(
        RoleId.SHIELD_CHEESE,
        Side.ATTACK,
        "create safe space and information for the team by being the first contact",
        "needs damage/DBNO and utility events to score space creation",
    ),
    RoleDeclaration(
        RoleId.LURK,
        Side.ATTACK,
        "deny defender rotations and gather flank information away from the main push",
        _POSITIONS,
    ),
    RoleDeclaration(
        RoleId.EXECUTE_UTIL,
        Side.ATTACK,
        "deliver execute utility (smoke/flash/fire) onto site in the execute window",
        "needs utility usage events (capability utility_events unavailable)",
    ),
    RoleDeclaration(
        RoleId.SPACE_TAKER,
        Side.ATTACK,
        "convert operator kit into controllable map space for the team",
        _POSITIONS,
    ),
    RoleDeclaration(
        RoleId.EXTENDED_ROAMER,
        Side.DEFENSE,
        "stretch the attack by holding extended map control outside the site",
        _ROAMING,
    ),
    RoleDeclaration(
        RoleId.LURK_ROAMER,
        Side.DEFENSE,
        "delay and gather info from close-to-site roaming positions",
        _ROAMING,
    ),
    RoleDeclaration(
        RoleId.CONNECTOR,
        Side.DEFENSE,
        "link sites and rotations so info and support can flow during the defense",
        _CONNECTOR,
    ),
    RoleDeclaration(
        RoleId.ANCHOR,
        Side.DEFENSE,
        "hold the site and convert utility into site survival in the execute",
        "needs utility and damage events on site",
    ),
    RoleDeclaration(
        RoleId.POWER_POSITION,
        Side.DEFENSE,
        "make a position itself costly to contest through placed utility",
        "needs utility placement events and position data",
    ),
)


def build_default_registry() -> RoleRegistry:
    registry = RoleRegistry()
    registry.register(HardBreacherRole())
    for declaration in _DECLARATIONS:
        registry.declare(declaration)
    return registry
