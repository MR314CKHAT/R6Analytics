"""Typed view over `config/default.toml`.

Every threshold used anywhere in the engine must be reachable here, so that no
magic number can hide inside module code (see the rule at the top of the TOML file).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class PathsConfig:
    replay_root: str
    out_dir: str


@dataclass(frozen=True)
class ParserConfig:
    exe: str
    timeout_seconds: int


@dataclass(frozen=True)
class ClockConfig:
    action_clock_seconds: int
    prep_clock_seconds: int
    phase_jump_threshold_seconds: int
    round_end_clock_seconds: int
    defuse_clock_seconds: int = 45


@dataclass(frozen=True)
class TradeConfig:
    window_seconds: float
    require_same_round: bool
    max_trade_chain_length: int
    require_same_room: bool = False


@dataclass(frozen=True)
class BreachConfig:
    min_round_coverage_for_rate: float
    effective_breach_requires_team_use: bool


@dataclass(frozen=True)
class QualityConfig:
    expected_players_per_round: int
    trust_team_won_flag: bool
    trust_win_condition: bool


@dataclass(frozen=True)
class Config:
    """Loaded, immutable configuration plus its identity hash."""

    schema_version: int
    paths: PathsConfig
    parser: ParserConfig
    clock: ClockConfig
    trade: TradeConfig
    breach: BreachConfig
    quality: QualityConfig
    source_path: Path
    config_hash: str

    def thresholds_used(self) -> dict[str, object]:
        """Flat view of the numbers that affect analysis output.

        Embedded in every result document so that a published analysis can be
        reproduced later and so that any threshold in a finding is traceable.
        """
        return {
            "clock.action_clock_seconds": self.clock.action_clock_seconds,
            "clock.prep_clock_seconds": self.clock.prep_clock_seconds,
            "clock.phase_jump_threshold_seconds": self.clock.phase_jump_threshold_seconds,
            "clock.round_end_clock_seconds": self.clock.round_end_clock_seconds,
            "clock.defuse_clock_seconds": self.clock.defuse_clock_seconds,
            "trade.window_seconds": self.trade.window_seconds,
            "trade.require_same_round": self.trade.require_same_round,
            "trade.max_trade_chain_length": self.trade.max_trade_chain_length,
            "trade.require_same_room": self.trade.require_same_room,
            "breach.min_round_coverage_for_rate": self.breach.min_round_coverage_for_rate,
            "breach.effective_breach_requires_team_use": (
                self.breach.effective_breach_requires_team_use
            ),
            "quality.expected_players_per_round": self.quality.expected_players_per_round,
            "quality.trust_team_won_flag": self.quality.trust_team_won_flag,
            "quality.trust_win_condition": self.quality.trust_win_condition,
        }
