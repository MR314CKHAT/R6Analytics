"""Normalized, parser-independent entities.

These types are what the rest of the engine sees. Nothing here knows the name of a
parser, a payload key or a byte pattern.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any


class Side(StrEnum):
    ATTACK = "attack"
    DEFENSE = "defense"
    UNKNOWN = "unknown"

    @property
    def opposite(self) -> Side:
        if self is Side.ATTACK:
            return Side.DEFENSE
        if self is Side.DEFENSE:
            return Side.ATTACK
        return Side.UNKNOWN


@dataclass(frozen=True)
class OperatorSwapFact:
    """An attacker operator swap observed during the preparation phase."""

    clock_seconds_remaining: float
    operator_name: str
    operator_id: int | None = None


@dataclass(frozen=True)
class PlayerRound:
    """One player inside one round (operator, side, spawn)."""

    player_id: str
    username: str
    list_index: int
    team_index: int
    side: Side
    operator_name: str | None
    operator_id: int | None
    spawn: str | None
    profile_id: str | None
    swaps: tuple[OperatorSwapFact, ...] = ()

    @property
    def effective_operator(self) -> str | None:
        """Operator actually played, accounting for preparation-phase swaps."""
        if self.swaps:
            return self.swaps[-1].operator_name
        return self.operator_name

    @property
    def swapped(self) -> bool:
        return bool(self.swaps)


@dataclass(frozen=True)
class TeamRound:
    """One team inside one round."""

    index: int
    name: str
    side: Side
    score_after_round: int | None
    starting_score: int | None
    won_flag: bool
    win_condition: str | None
    players: tuple[PlayerRound, ...] = ()

    @property
    def player_ids(self) -> tuple[str, ...]:
        return tuple(p.player_id for p in self.players)


@dataclass(frozen=True)
class PlayerIdentity:
    """A player consolidated across all rounds of a match."""

    player_id: str
    profile_id: str | None
    usernames: tuple[str, ...]
    file_local_ids: tuple[str, ...]
    rounds_played: int
    sides: tuple[Side, ...]

    @property
    def display_name(self) -> str:
        """Most recent observed username. Display only - never an identifier."""
        return self.usernames[-1] if self.usernames else self.player_id


@dataclass(frozen=True)
class RoundOutcome:
    """How a round ended, with the source that established it."""

    winner_team_index: int | None
    winner_side: Side
    loser_team_index: int | None
    win_condition: str | None
    source: str  # score_delta | win_condition | won_flag | unavailable
    confident: bool
    note: str = ""


@dataclass(frozen=True)
class RoundInfo:
    """Everything structural about one round."""

    round_id: str
    match_id: str
    round_number: int
    overtime_round_number: int
    map_id: int | None
    map_name: str | None
    site: str | None
    gamemode_id: int | None
    is_bomb: bool
    teams: tuple[TeamRound, ...]
    players: tuple[PlayerRound, ...]
    outcome: RoundOutcome
    source_path: Path
    raw_payload: dict[str, Any] = field(default_factory=dict, repr=False)

    def team(self, index: int) -> TeamRound | None:
        for team in self.teams:
            if team.index == index:
                return team
        return None

    def player(self, player_id: str) -> PlayerRound | None:
        for entry in self.players:
            if entry.player_id == player_id:
                return entry
        return None

    @property
    def attackers(self) -> tuple[PlayerRound, ...]:
        return tuple(p for p in self.players if p.side is Side.ATTACK)

    @property
    def defenders(self) -> tuple[PlayerRound, ...]:
        return tuple(p for p in self.players if p.side is Side.DEFENSE)


@dataclass(frozen=True)
class MatchInfo:
    """Match-level identity shared by all rounds."""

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
    source_path: Path
