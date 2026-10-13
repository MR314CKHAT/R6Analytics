"""Round phase timeline as derived facts.

The clock model (normalize/timeline.py) classifies each recorded countdown value;
this module turns that classification into matchable phase spans:

* preparation -> action boundary index (from the jump threshold rule),
* action phase start clock / elapsed duration,
* post-plant phase (defuser countdown) when a plant completed,
* round end (clock 0 in the observed data).

It does NOT infer an "execute window": that would need positions/utility events.
The earliest attacker death during action is exposed as a conservative,
fully-observable *proxy* marker and labelled as such - never as the execute time.
"""

from __future__ import annotations

from typing import Any

from ..config.models import ClockConfig
from ..model.events import ClockPhase, EventKind, NormalizedEvent
from ..model.facts import CapabilityStatus, Confidence, DerivedFact, Provenance, RuleRef, SourceRef
from ..model.ids import derived_id

_PHASE_RULE = RuleRef(
    rule_id="clock_phase_classification",
    description=(
        "Classify each recorded countdown value as preparation/action/post_plant: "
        "values after a completed plant run on the defuser countdown; before it, the "
        "jump threshold separates preparation from action, and without a jump a "
        "sequence that starts above the preparation clock is on the action clock."
    ),
    thresholds={
        "prep_clock_seconds": "clock.prep_clock_seconds",
        "action_clock_seconds": "clock.action_clock_seconds",
        "phase_jump_threshold_seconds": "clock.phase_jump_threshold_seconds",
        "defuse_clock_seconds": "clock.defuse_clock_seconds",
    },
)


def derive_phases(
    round_id: str,
    events: tuple[NormalizedEvent, ...],
    clock: ClockConfig,
) -> list[DerivedFact]:
    """Phase-span derived facts for one round."""
    out: list[DerivedFact] = []
    clocked = [e for e in events if e.clock_seconds_remaining is not None]
    if not clocked:
        return out

    action_events = [e for e in clocked if e.phase is ClockPhase.ACTION]
    prep_events = [e for e in clocked if e.phase is ClockPhase.PREPARATION]
    post_plant_events = [e for e in clocked if e.phase is ClockPhase.POST_PLANT]

    if action_events:
        start_clock = max(e.clock_seconds_remaining for e in action_events)
        out.append(
            DerivedFact(
                derived_id=derived_id(round_id, "action_phase_start", 0),
                round_id=round_id,
                kind="action_phase_start",
                value={
                    "clock_seconds_remaining": start_clock,
                    "elapsed_action_seconds": max(
                        (e.elapsed_action_seconds or 0.0) for e in action_events
                    ),
                },
                method=_PHASE_RULE,
                inputs=tuple(e.event_id for e in action_events[:5]),
                confidence=Confidence.HIGH,
                capability=CapabilityStatus.DERIVED,
                unit="seconds_remaining",
                detail="first observed event on the action clock",
            )
        )

    if prep_events:
        out.append(
            DerivedFact(
                derived_id=derived_id(round_id, "preparation_phase_span", 1),
                round_id=round_id,
                kind="preparation_phase_span",
                value={
                    "events_in_prep": len(prep_events),
                    "max_clock": max(e.clock_seconds_remaining for e in prep_events),
                    "min_clock": min(e.clock_seconds_remaining for e in prep_events),
                },
                method=_PHASE_RULE,
                inputs=tuple(e.event_id for e in prep_events[:5]),
                confidence=Confidence.HIGH,
                capability=CapabilityStatus.DERIVED,
                detail="observed preparation-phase countdown range from event clocks",
            )
        )

    if post_plant_events:
        plant = next(
            (e for e in clocked if e.kind is EventKind.DEFUSER_PLANT_COMPLETE), None
        )
        out.append(
            DerivedFact(
                derived_id=derived_id(round_id, "post_plant_phase_span", 3),
                round_id=round_id,
                kind="post_plant_phase_span",
                value={
                    "plant_clock_seconds_remaining": (
                        plant.clock_seconds_remaining if plant else None
                    ),
                    "plant_elapsed_action_seconds": (
                        plant.elapsed_action_seconds if plant else None
                    ),
                    "events_in_post_plant": len(post_plant_events),
                    "min_clock": min(e.clock_seconds_remaining for e in post_plant_events),
                    "elapsed_is_lower_bound": any(
                        e.elapsed_is_lower_bound for e in post_plant_events
                    ),
                },
                method=_PHASE_RULE,
                inputs=tuple(
                    ([plant.event_id] if plant else [])
                    + [e.event_id for e in post_plant_events[:5]]
                ),
                confidence=Confidence.HIGH,
                capability=CapabilityStatus.DERIVED,
                detail=(
                    f"events after the plant completion run on the "
                    f"{clock.defuse_clock_seconds}s defuser countdown"
                ),
            )
        )

    # Conservative, observable proxy for "the round first lost a body on the
    # action clock". NOT the execute window - see module docstring. Deaths come
    # from the kill feed (player_id = killer, related = victim) because
    # `death_events` is unavailable on this build.
    kill_deaths = [
        (e, victim)
        for e in events
        if e.kind is EventKind.KILL and e.phase is ClockPhase.ACTION
        for victim in e.related_player_ids
    ]
    kill_deaths.sort(key=lambda pair: -(pair[0].clock_seconds_remaining or 0.0))
    first_death = kill_deaths[0] if kill_deaths else None
    if first_death is not None:
        death_event, victim = first_death
        out.append(
            DerivedFact(
                derived_id=derived_id(round_id, "first_action_death_proxy", 2),
                round_id=round_id,
                kind="first_action_death_proxy",
                value={
                    "clock_seconds_remaining": death_event.clock_seconds_remaining,
                    "event_id": death_event.event_id,
                    "victim_player": victim,
                },
                method=RuleRef(
                    rule_id="first_death_on_action_clock",
                    description=(
                        "Death event with the highest countdown value inside the action "
                        "phase; a conservative marker of when the round first lost a player."
                    ),
                    thresholds={"phase": "action"},
                ),
                inputs=(death_event.event_id,),
                confidence=Confidence.MEDIUM,
                capability=CapabilityStatus.DERIVED,
                detail=(
                    "PROXY only: this is not an execute-window measurement; the execute "
                    "window needs positions and utility events (UNIMPLEMENTED)."
                ),
            )
        )
    return out
