"""Match-level context shared by every round, plus payload reading helpers.

Split out of `rounds.py` so that side resolution (`sides.py`) and round building
(`rounds.py`) can both depend on these without importing each other.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..model.ids import match_id_of


def obj_name(value: Any) -> str | None:
    """Read a ``{name, id}`` object or a plain string from the payload."""
    if isinstance(value, dict):
        name = value.get("name")
        return str(name) if name is not None else None
    if isinstance(value, str) and value:
        return value
    return None


def obj_id(value: Any) -> int | None:
    if isinstance(value, dict):
        raw = value.get("id")
        try:
            return int(raw) if raw is not None else None
        except (TypeError, ValueError):
            return None
    return None


def as_int(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


@dataclass(frozen=True)
class MatchContext:
    """Fields shared by every round of a match."""

    match_id: str
    game_version: str
    code_version: int | None
    timestamp: str | None
    map_id: int | None
    map_name: str | None
    gamemode_name: str | None
    match_type_name: str | None
    rounds_per_match: int | None
    rounds_per_match_overtime: int | None
    team_names: tuple[str, ...]


def match_context(payload: dict[str, Any]) -> MatchContext:
    teams = payload.get("teams") or []
    timestamp = payload.get("timestamp")
    return MatchContext(
        match_id=match_id_of(str(payload.get("matchID", ""))),
        game_version=str(payload.get("gameVersion", "")),
        code_version=as_int(payload.get("codeVersion")),
        timestamp=str(timestamp) if timestamp else None,
        map_id=obj_id(payload.get("map")),
        map_name=obj_name(payload.get("map")),
        gamemode_name=obj_name(payload.get("gamemode")),
        match_type_name=obj_name(payload.get("matchType")),
        rounds_per_match=as_int(payload.get("roundsPerMatch")),
        rounds_per_match_overtime=as_int(payload.get("roundsPerMatchOvertime")),
        team_names=tuple(str(t.get("name", "")) for t in teams),
    )
