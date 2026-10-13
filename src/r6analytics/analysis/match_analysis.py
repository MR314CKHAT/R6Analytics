"""End-to-end match analysis: parse -> normalize -> events -> roles -> metrics.

Single entry point used by the CLI and by tests. Returns a JSON-serializable
document; every section declares what it is based on (parser identity,
capabilities, thresholds, quality flags), so a published analysis stays
reproducible and auditable.

The default parser is our own decoder (`ingest/own_adapter.py`, kind ``own``);
the third-party oracle is only used when a caller passes it explicitly.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..config.loader import load_config
from ..config.models import Config
from ..derive.phases import derive_phases
from ..derive.trade import derive_trades
from ..ingest.base import RawRound, ReplayParser
from ..ingest.capabilities import resolve_capabilities
from ..ingest.own_adapter import OwnDecoderAdapter
from ..maps.registry import MapRegistry, load_map_registry
from ..metrics.base import MetricContext, MetricResult
from ..metrics.hard_breacher import (
    assert_no_forbidden_values,
    compute_hard_breacher_metrics,
)
from ..model.entities import MatchInfo, RoundInfo
from ..model.events import NormalizedEvent
from ..model.facts import DerivedFact
from ..model.quality import Flag, QualityReport, Severity
from ..normalize.identity import consolidate_players
from ..normalize.operators import OperatorKnowledge, load_operator_knowledge
from ..normalize.primitive_events import build_events
from ..normalize.health import PlayerHealth, build_health_summaries
from ..normalize.rooms import PlayerRoomPath, build_room_paths
from ..normalize.rounds import build_round_info, derive_outcomes
from ..roles.base import RoleAssignment, RoleContext, RoleId, RoleRegistry
from ..roles.prior import build_role_prior
from ..roles.registry import build_default_registry


@dataclass
class RoundAnalysis:
    round_info: RoundInfo
    events: tuple[NormalizedEvent, ...]
    assignments: tuple[RoleAssignment, ...]
    metrics: tuple[MetricResult, ...]
    derived_facts: tuple[DerivedFact, ...] = ()
    rooms: tuple[PlayerRoomPath, ...] = ()
    health: tuple[PlayerHealth, ...] = ()
    utility: dict[str, Any] = field(default_factory=dict)


@dataclass
class MatchAnalysis:
    match_info: MatchInfo
    rounds: tuple[RoundAnalysis, ...]
    players: tuple[Any, ...]
    quality: QualityReport
    capabilities: dict[str, Any]
    parser: dict[str, Any]
    thresholds: dict[str, Any]
    config_hash: str
    roles: RoleRegistry = field(default_factory=build_default_registry)

    @property
    def all_metrics(self) -> list[MetricResult]:
        return [m for r in self.rounds for m in r.metrics]


def _name(value: Any) -> str | None:
    if isinstance(value, dict):
        return str(value.get("name")) if value.get("name") else None
    return str(value) if value else None


def _match_info(rounds: tuple[RoundInfo, ...], folder: Path) -> MatchInfo:
    first = rounds[0].raw_payload
    head = rounds[0]
    return MatchInfo(
        match_id=head.match_id,
        game_version=str(first.get("gameVersion", "")),
        code_version=first.get("codeVersion"),
        timestamp=str(first.get("timestamp")) if first.get("timestamp") else None,
        map_id=head.map_id,
        map_name=head.map_name,
        gamemode_name=_name(first.get("gamemode")),
        match_type_name=_name(first.get("matchType")),
        rounds_per_match=first.get("roundsPerMatch"),
        rounds_per_match_overtime=first.get("roundsPerMatchOvertime"),
        team_names=tuple(t.name for t in rounds[0].teams),
        source_path=folder,
    )


def _utility(round_info: RoundInfo, capabilities: Any) -> dict[str, Any]:
    """Team reinforcements (verified). Gadget usage is partial and stays out."""
    if not capabilities.status("reinforcements").allows_values:
        return {}
    pool = round_info.raw_payload.get("reinforcements") or {}
    if pool.get("start") is None:
        return {}
    return {
        "reinforcements_used": pool.get("used"),
        "reinforcement_clocks": [
            {"clock_seconds_remaining": c["timeInSeconds"], "phase": c["phase"], "remaining": c["remaining"]}
            for c in pool.get("changes", [])
        ],
    }


def analyze_match(
    folder: Path,
    *,
    config: Config | None = None,
    parser: ReplayParser | None = None,
    knowledge: OperatorKnowledge | None = None,
    registry: MapRegistry | None = None,
    role_registry: RoleRegistry | None = None,
) -> MatchAnalysis:
    """Run the full pipeline over one match folder (all its ``*.rec`` rounds)."""
    cfg = config or load_config()
    adapter = parser or OwnDecoderAdapter(cfg)
    ops = knowledge or load_operator_knowledge()
    maps = registry or load_map_registry()
    roles = role_registry or build_default_registry()

    raw_rounds: list[RawRound] = adapter.parse_match(folder)
    quality = QualityReport()

    code_version = int(raw_rounds[0].payload.get("codeVersion") or 0)
    capabilities = resolve_capabilities(
        code_version,
        parser_supported=adapter.available(),
        parser_kind=adapter.identity.kind,
    )

    built: list[RoundInfo] = []
    for raw in raw_rounds:
        round_info = build_round_info(raw.payload, raw.source_path, ops, cfg, quality)
        for note in raw.quality:  # anything the decoder could not decode, by name
            quality.add(
                Flag.DECODER_NOTE,
                note,
                scope=round_info.round_id,
                severity=Severity.WARNING,
            )
        built.append(round_info)
    ordered = derive_outcomes(tuple(built), quality)

    round_analyses: list[RoundAnalysis] = []
    for round_info in ordered:
        # map/site registry coverage - missing entries are flagged, not fatal
        if maps.by_payload_name(round_info.map_name) is None:
            quality.add(
                Flag.CAPABILITY_MISSING,
                f"map {round_info.map_name!r} is not in config/maps.toml; "
                "site/spawn semantics will not resolve for this round",
                scope=round_info.round_id,
                severity=Severity.WARNING,
            )

        event_result = build_events(round_info, capabilities, cfg, quality)
        ctx_roles = RoleContext(
            round_info=round_info,
            events=event_result.events,
            role_prior=build_role_prior(round_info, ops),
        )
        assignments: list[RoleAssignment] = []
        for role_id in RoleId:
            impl = roles.get_impl(role_id)
            if impl is None:
                continue
            assignments.extend(impl.assign(ctx_roles))

        metric_ctx = MetricContext(
            round_info=round_info,
            events=event_result.events,
            assignments=tuple(assignments),
            capabilities=capabilities,
            thresholds=cfg.thresholds_used(),
        )
        metric_results = compute_hard_breacher_metrics(metric_ctx)
        assert_no_forbidden_values(metric_results)

        # derived facts: phase spans + kill trades (named rules, explicit thresholds)
        derived: list[DerivedFact] = derive_phases(
            round_info.round_id, event_result.events, cfg.clock
        )
        derived.extend(derive_trades(round_info, event_result.events, cfg.trade))

        round_analyses.append(
            RoundAnalysis(
                round_info=round_info,
                events=event_result.events,
                assignments=tuple(assignments),
                metrics=tuple(metric_results),
                derived_facts=tuple(derived),
                rooms=build_room_paths(round_info, event_result.events, capabilities, cfg.clock),
                health=build_health_summaries(round_info, capabilities),
                utility=_utility(round_info, capabilities),
            )
        )

    return MatchAnalysis(
        match_info=_match_info(ordered, folder),
        rounds=tuple(round_analyses),
        players=consolidate_players(ordered),
        quality=quality,
        capabilities=capabilities.to_dict(),
        parser=adapter.identity.to_dict(),
        thresholds=cfg.thresholds_used(),
        config_hash=cfg.config_hash,
        roles=roles,
    )

