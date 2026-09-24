"""Role layer: per-round, evidence-backed role assignment."""

from .base import (
    DEFENSE_ROLES,
    ATTACK_ROLES,
    RoleAssignment,
    RoleContext,
    RoleDeclaration,
    RoleId,
    RoleRegistry,
)
from .registry import build_default_registry

__all__ = [
    "ATTACK_ROLES",
    "DEFENSE_ROLES",
    "RoleAssignment",
    "RoleContext",
    "RoleDeclaration",
    "RoleId",
    "RoleRegistry",
    "build_default_registry",
]
