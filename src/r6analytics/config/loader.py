"""Configuration loading (stdlib ``tomllib``, zero dependencies)."""

from __future__ import annotations

import tomllib
from hashlib import sha256
from pathlib import Path

from .models import (
    BreachConfig,
    ClockConfig,
    Config,
    ParserConfig,
    PathsConfig,
    QualityConfig,
    TradeConfig,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CONFIG = REPO_ROOT / "config" / "default.toml"


def load_config(path: str | Path | None = None) -> Config:
    """Load and validate the analysis configuration.

    The file hash is embedded so results can be attributed to an exact config
    revision (published analyses stay reproducible).
    """
    file = Path(path) if path is not None else DEFAULT_CONFIG
    raw_bytes = file.read_bytes()
    data = tomllib.loads(raw_bytes.decode("utf-8"))

    schema = data.get("schema", {})
    version = int(schema.get("version", 0))
    if version != 1:
        raise ValueError(f"{file}: unsupported config schema version {version!r} (expected 1)")

    paths = data["paths"]
    parser = data["parser"]
    clock = data["clock"]
    trade = data["trade"]
    breach = data["breach"]
    quality = data["quality"]

    return Config(
        schema_version=version,
        paths=PathsConfig(
            replay_root=str(paths["replay_root"]),
            out_dir=str(paths["out_dir"]),
        ),
        parser=ParserConfig(
            exe=str(parser["exe"]),
            timeout_seconds=int(parser["timeout_seconds"]),
        ),
        clock=ClockConfig(
            action_clock_seconds=int(clock["action_clock_seconds"]),
            prep_clock_seconds=int(clock["prep_clock_seconds"]),
            phase_jump_threshold_seconds=int(clock["phase_jump_threshold_seconds"]),
            round_end_clock_seconds=int(clock["round_end_clock_seconds"]),
            defuse_clock_seconds=int(clock.get("defuse_clock_seconds", 45)),
        ),
        trade=TradeConfig(
            window_seconds=float(trade["window_seconds"]),
            require_same_round=bool(trade["require_same_round"]),
            max_trade_chain_length=int(trade["max_trade_chain_length"]),
            require_same_room=bool(trade.get("require_same_room", False)),
        ),
        breach=BreachConfig(
            min_round_coverage_for_rate=float(breach["min_round_coverage_for_rate"]),
            effective_breach_requires_team_use=bool(breach["effective_breach_requires_team_use"]),
        ),
        quality=QualityConfig(
            expected_players_per_round=int(quality["expected_players_per_round"]),
            trust_team_won_flag=bool(quality["trust_team_won_flag"]),
            trust_win_condition=bool(quality["trust_win_condition"]),
        ),
        source_path=file,
        config_hash=sha256(raw_bytes).hexdigest(),
    )
