"""Hard Breacher metrics: the ten names from the spec, honestly split.

IMPLEMENTED (built from verified observables only):

* breacher_survival            - did the assigned breacher survive the round?
* breacher_death_timing        - clock value of the breacher's death, if any,
                                 classified against the preparation/action phase.
* breach_to_plant_relationship - co-occurrence of an observed plant completion and
                                 the round outcome; the planter is named only when
                                 capability `defuser_attribution` allows values
                                 (own decoder: verified, oracle: unreliable).
* role_confidence              - confidence distribution over the assignments.

UNIMPLEMENTED (declaration exists, observable does not):

* breach_success_rate, effective_breach_rate, breach_timing,
  breach_to_execute_delay, team_utilization_of_breach, breach_failure_context,
  breacher_pressure_context - every one requires `utility_events`,
  `wall_destruction` and/or `positions`, all `unavailable` on this build
  (docs/KNOWN_LIMITATIONS.md). Their formal definitions live here so the shape
  exists before the data does.
"""

from __future__ import annotations

from dataclasses import dataclass
from statistics import mean

from ..model.entities import Side
from ..model.events import ClockPhase, EventKind, death_times
from ..model.facts import Confidence
from .base import (
    MetricContext,
    MetricImpl,
    MetricResult,
    MetricStatus,
    evaluate,
    hard_breacher_assignments,
    unimplemented,
)

_NEEDS_BREACH_EVENTS = ("utility_events", "wall_destruction")
_NEEDS_BREACH_AND_PLANT = ("utility_events", "positions")


@dataclass
class BreacherSurvival:
    name: str = "breacher_survival"
    definition: str = (
        "Share of rounds in which an assigned hard breacher was still alive at round "
        "end. Source: kill-feed deaths (capability kill_feed = verified); a player "
        "with no death event is treated as survived."
    )
    requires: tuple[str, ...] = ("kill_feed", "round_winner_from_score_delta")

    def compute(self, ctx: MetricContext) -> MetricResult:
        assignments = hard_breacher_assignments(ctx)
        if not assignments:
            return MetricResult(
                name=self.name,
                status=MetricStatus.IMPLEMENTED,
                definition=self.definition,
                value=None,
                reason="no hard breacher assigned in this round",
                requires=self.requires,
            )
        deaths = death_times(ctx.events)
        breacher_ids = tuple(a.player_id for a in assignments)
        survived = tuple(pid for pid in breacher_ids if pid not in deaths)
        evidence = tuple(
            e.event_id
            for e in ctx.events
            if e.kind is EventKind.KILL
            and any(pid in e.related_player_ids for pid in breacher_ids)
        )
        return MetricResult(
            name=self.name,
            status=MetricStatus.IMPLEMENTED,
            definition=self.definition,
            value=len(survived) == len(breacher_ids),
            unit="bool",
            confidence=Confidence.HIGH,
            requires=self.requires,
            evidence=evidence,
        )


@dataclass
class BreacherDeathTiming:
    name: str = "breacher_death_timing"
    definition: str = (
        "Clock seconds remaining when the assigned hard breacher died, plus the "
        "phase classification from the round clock model. Absent (value=None) when "
        "the breacher survived."
    )
    requires: tuple[str, ...] = ("kill_feed",)

    def compute(self, ctx: MetricContext) -> MetricResult:
        assignments = hard_breacher_assignments(ctx)
        breacher_ids = {a.player_id for a in assignments}
        death_clocks = death_times(ctx.events)
        deaths = [
            pid for pid in breacher_ids if pid in death_clocks
        ]
        if not assignments:
            return MetricResult(
                name=self.name, status=MetricStatus.IMPLEMENTED,
                definition=self.definition, value=None,
                reason="no hard breacher assigned in this round", requires=self.requires,
            )
        if not deaths:
            return MetricResult(
                name=self.name, status=MetricStatus.IMPLEMENTED,
                definition=self.definition, value=None,
                unit="seconds_remaining",
                confidence=Confidence.HIGH,
                reason="breacher survived; no death event", requires=self.requires,
            )
        dead_pid = deaths[0]
        clock = death_clocks[dead_pid]
        phase = next(
            (
                e.phase
                for e in ctx.events
                if e.kind is EventKind.KILL
                and dead_pid in e.related_player_ids
                and e.clock_seconds_remaining == clock
            ),
            ClockPhase.UNKNOWN,
        )
        evidence = tuple(
            e.event_id
            for e in ctx.events
            if e.kind is EventKind.KILL and dead_pid in e.related_player_ids
        )
        return MetricResult(
            name=self.name,
            status=MetricStatus.IMPLEMENTED,
            definition=self.definition,
            value={
                "clock_seconds_remaining": clock,
                "phase": str(phase),
                "died_before_action_phase": phase is ClockPhase.PREPARATION,
                "player_id": dead_pid,
            },
            confidence=Confidence.HIGH,
            requires=self.requires,
            evidence=evidence,
        )


@dataclass
class BreachToPlantRelationship:
    name: str = "breach_to_plant_relationship"
    definition: str = (
        "Whether a defuser plant completion was observed in a round where a hard "
        "breacher was assigned, and whether that round was won. The planter is "
        "reported only when capability defuser_attribution allows values; it is "
        "never inferred."
    )
    requires: tuple[str, ...] = ("defuser_event_timing", "round_winner_from_score_delta")

    def compute(self, ctx: MetricContext) -> MetricResult:
        if not hard_breacher_assignments(ctx):
            return MetricResult(
                name=self.name, status=MetricStatus.IMPLEMENTED,
                definition=self.definition, value=None,
                reason="no hard breacher assigned in this round", requires=self.requires,
            )
        plants = [e for e in ctx.events if e.kind is EventKind.DEFUSER_PLANT_COMPLETE]
        outcome_event = next(
            (e for e in ctx.events if e.kind is EventKind.ROUND_OUTCOME), None
        )
        winner_side = outcome_event.value.get("winner_side") if outcome_event else None
        attribution_ok = ctx.capabilities.status("defuser_attribution").allows_values
        planter = plants[0].player_id if plants and attribution_ok else None
        breacher_ids = {a.player_id for a in hard_breacher_assignments(ctx)}
        return MetricResult(
            name=self.name,
            status=MetricStatus.IMPLEMENTED,
            definition=self.definition,
            value={
                "plant_observed": bool(plants),
                "plant_clock_seconds_remaining": (
                    plants[0].clock_seconds_remaining if plants else None
                ),
                "attack_won": winner_side == str(Side.ATTACK),
                "planter_player_id": planter,
                "planter_is_assigned_breacher": (
                    planter in breacher_ids if planter is not None else None
                ),
                "planter_attribution": (
                    "verified" if attribution_ok else "unavailable (defuser_attribution not verified)"
                ),
                # deliberately NOT 'breach caused plant' - no causal link is observable
                "causal_link_established": False,
            },
            confidence=Confidence.MEDIUM,
            requires=self.requires,
            thresholds_used=dict(ctx.thresholds),
            evidence=tuple(e.event_id for e in plants),
            reason=(
                "correlation only: without breach events no breach->plant chain can be proven"
            ),
        )


@dataclass
class RoleConfidence:
    name: str = "role_confidence"
    definition: str = (
        "Mean confidence score over this round's hard-breacher assignments, with the "
        "share still marked provisional (operator prior only)."
    )
    requires: tuple[str, ...] = ("roster_and_operators",)

    def compute(self, ctx: MetricContext) -> MetricResult:
        assignments = hard_breacher_assignments(ctx)
        if not assignments:
            return MetricResult(
                name=self.name, status=MetricStatus.IMPLEMENTED,
                definition=self.definition, value=None,
                reason="no hard breacher assigned in this round", requires=self.requires,
            )
        scores = [a.confidence.score for a in assignments if a.confidence.score is not None]
        return MetricResult(
            name=self.name,
            status=MetricStatus.IMPLEMENTED,
            definition=self.definition,
            value={
                "mean_confidence": mean(scores) if scores else None,
                "provisional_share": (
                    sum(1 for a in assignments if a.provisional) / len(assignments)
                ),
                "assignments": len(assignments),
            },
            confidence=Confidence.MEDIUM,
            requires=self.requires,
        )


@dataclass
class _Declarative:
    """An UNIMPLEMENTED metric: formal definition + missing prerequisite."""

    name: str
    definition: str
    requires: tuple[str, ...]
    blocked_reason: str

    def compute(self, ctx: MetricContext) -> MetricResult:
        return unimplemented(
            self.name, self.definition, self.requires, ctx, self.blocked_reason
        )


_IMPLEMENTED: tuple[MetricImpl, ...] = (
    BreacherSurvival(),
    BreacherDeathTiming(),
    BreachToPlantRelationship(),
    RoleConfidence(),
)

_DECLARATIVE: tuple[_Declarative, ...] = (
    _Declarative(
        "breach_success_rate",
        "Share of rounds in which a required breach was completed (wall actually "
        "opened by a hard-breach tool).",
        _NEEDS_BREACH_EVENTS,
        "breach completion cannot be observed: no wall-destruction or gadget event exists",
    ),
    _Declarative(
        "effective_breach_rate",
        "Share of completed breaches where the team meaningfully used the opening "
        "within the configured contextual window (see config [breach]).",
        _NEEDS_BREACH_AND_PLANT,
        "needs breach completion first, plus positions to prove team usage of the opening",
    ),
    _Declarative(
        "breach_timing",
        "Clock timestamp of breach completion relative to action-phase start and to "
        "the execute window.",
        _NEEDS_BREACH_EVENTS,
        "no breach start/completion timestamps exist in this build",
    ),
    _Declarative(
        "breach_to_execute_delay",
        "Seconds between breach completion and the first execute-entry event.",
        _NEEDS_BREACH_AND_PLANT,
        "needs breach completion and execute-entry events (positions + utility)",
    ),
    _Declarative(
        "team_utilization_of_breach",
        "Count/share of teammates whose path or line of sight used the breach "
        "opening within the configured window.",
        _NEEDS_BREACH_AND_PLANT,
        "needs positions to observe teammates moving through or using the opening",
    ),
    _Declarative(
        "breach_failure_context",
        "Classification of failed breaches (denied/late/never attempted) with the "
        "responsible observable cause.",
        _NEEDS_BREACH_EVENTS,
        "failure requires observing the breach attempt itself",
    ),
    _Declarative(
        "breacher_pressure_context",
        "Whether the breacher was under fire (damage, suppression, utility) while "
        "preparing the breach.",
        ("damage_events", "positions"),
        "no damage or position data; pressure cannot be inferred from deaths alone",
    ),
)


def all_metrics() -> tuple[MetricImpl | _Declarative, ...]:
    return _IMPLEMENTED + _DECLARATIVE


def compute_hard_breacher_metrics(ctx: MetricContext) -> list[MetricResult]:
    """Evaluate every hard-breacher metric under the capability gate."""
    return [evaluate(metric, ctx) for metric in all_metrics()]


def assert_no_forbidden_values(results: list[MetricResult]) -> None:
    """Guard: an UNIMPLEMENTED metric must never carry a value."""
    for result in results:
        if result.status is MetricStatus.UNIMPLEMENTED and result.value is not None:
            raise AssertionError(
                f"metric {result.name} is UNIMPLEMENTED but carries a value - "
                "the engine must not fabricate numbers"
            )


