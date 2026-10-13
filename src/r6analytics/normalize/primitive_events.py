"""Raw payload -> normalized primitive events.

Only *facts* are produced here, and only for instruments whose capability allows
values. Two behaviours are enforced so the engine cannot invent anything:

1. A capability that does not `allow_values` (partial/unreliable/unavailable) never
   yields an event - except in the documented case where the event itself is sound
   but one of its *fields* is not. Defuser events from a parser whose attribution
   is not verified (the dev-time oracle) are exactly that case: the timing is
   verified, the credited player is not, so the event is emitted with
   `player_id = None` plus a quality flag. The own decoder attributes structurally.
2. Every event carries a `SourceRef` (payload index or field) and a confidence.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from typing import Any

from ..config.models import Config
from ..ingest.base import CapabilitySet
from ..model.entities import RoundInfo, Side
from ..model.events import EventKind, NormalizedEvent
from ..model.facts import CapabilityStatus, Confidence, Provenance, SourceRef
from ..model.ids import event_id as make_event_id
from ..model.quality import Flag, QualityReport, Severity
from .timeline import ClockAssignment, ClockModel

_FEEDBACK_KIND_MAP: dict[str, EventKind] = {
    "Kill": EventKind.KILL,
    "Death": EventKind.DEATH,
    "OperatorSwap": EventKind.OPERATOR_SWAP,
    "DefuserPlantStart": EventKind.DEFUSER_PLANT_START,
    "DefuserPlantComplete": EventKind.DEFUSER_PLANT_COMPLETE,
    "DefuserDisableStart": EventKind.DEFUSER_DISABLE_START,
    "DefuserDisableComplete": EventKind.DEFUSER_DISABLE_COMPLETE,
    "Downed": EventKind.DOWNED,
    "Revived": EventKind.REVIVED,
}

_DEFUSER_KINDS = frozenset(
    {
        EventKind.DEFUSER_PLANT_START,
        EventKind.DEFUSER_PLANT_COMPLETE,
        EventKind.DEFUSER_DISABLE_START,
        EventKind.DEFUSER_DISABLE_COMPLETE,
    }
)

_CAPABILITY_FOR_KIND: dict[EventKind, str] = {
    EventKind.KILL: "kill_feed",
    EventKind.DEATH: "death_events",
    EventKind.OPERATOR_SWAP: "operator_swap",
    EventKind.DEFUSER_PLANT_START: "plant_start_events",
    EventKind.DEFUSER_PLANT_COMPLETE: "defuser_event_timing",
    EventKind.DEFUSER_DISABLE_START: "plant_start_events",
    EventKind.DEFUSER_DISABLE_COMPLETE: "defuser_event_timing",
    EventKind.DOWNED: "dbno_events",
    EventKind.REVIVED: "dbno_events",
    EventKind.OPERATOR_SELECTED: "roster_and_operators",
    EventKind.SPAWN_SELECTED: "spawn_points",
    EventKind.ROUND_OUTCOME: "round_winner_from_score_delta",
}


@dataclass(frozen=True)
class EventBuildResult:
    """Events plus the clock assignment that produced their phases."""

    events: tuple[NormalizedEvent, ...]
    clock: ClockAssignment
    unresolved_usernames: tuple[str, ...] = ()


def _type_name(update: dict[str, Any]) -> str | None:
    raw = update.get("type")
    if isinstance(raw, dict):
        name = raw.get("name")
        return str(name) if name else None
    return str(raw) if isinstance(raw, str) and raw else None


def _operator_name(value: Any) -> str | None:
    if isinstance(value, dict):
        name = value.get("name")
        return str(name) if name else None
    return None


def build_roster_events(
    round_info: RoundInfo,
    capabilities: CapabilitySet,
) -> list[NormalizedEvent]:
    """Operator and spawn facts, in payload order."""
    scope = round_info.round_id
    path = str(round_info.source_path)
    events: list[NormalizedEvent] = []
    sequence = 0

    for player in round_info.players:
        capability = capabilities.status(_CAPABILITY_FOR_KIND[EventKind.OPERATOR_SELECTED])
        events.append(
            NormalizedEvent(
                event_id=make_event_id(scope, EventKind.OPERATOR_SELECTED, sequence),
                round_id=scope,
                kind=EventKind.OPERATOR_SELECTED,
                sequence=sequence,
                source=SourceRef(
                    kind="parser_event",
                    detail=f"players[{player.list_index}].operator",
                    path=path,
                    index=player.list_index,
                ),
                provenance=Provenance.REAL_REPLAY,
                confidence=Confidence.OBSERVED if capability.allows_values else Confidence.UNAVAILABLE,
                capability=capability,
                player_id=player.player_id,
                value={
                    "operator": player.operator_name,
                    "operator_id": player.operator_id,
                    "side": str(player.side),
                    "effective_operator": player.effective_operator,
                },
            )
        )
        sequence += 1

    for player in round_info.players:
        if not player.spawn:
            continue
        capability = capabilities.status(_CAPABILITY_FOR_KIND[EventKind.SPAWN_SELECTED])
        events.append(
            NormalizedEvent(
                event_id=make_event_id(scope, EventKind.SPAWN_SELECTED, sequence),
                round_id=scope,
                kind=EventKind.SPAWN_SELECTED,
                sequence=sequence,
                source=SourceRef(
                    kind="parser_event",
                    detail=f"players[{player.list_index}].spawn",
                    path=path,
                    index=player.list_index,
                ),
                provenance=Provenance.REAL_REPLAY,
                confidence=Confidence.OBSERVED if capability.allows_values else Confidence.UNAVAILABLE,
                capability=capability,
                player_id=player.player_id,
                value={"spawn": player.spawn, "side": str(player.side)},
                detail="attackers report a spawn point; defenders repeat their site label",
            )
        )
        sequence += 1

    return events


def build_feedback_events(
    round_info: RoundInfo,
    capabilities: CapabilitySet,
    quality: QualityReport,
) -> tuple[list[NormalizedEvent], list[str], list[int]]:
    """Clocked feedback events (kills, swaps, defuser). Returns events, unresolved, indices."""
    scope = round_info.round_id
    path = str(round_info.source_path)
    by_username = {p.username: p.player_id for p in round_info.players if p.username}
    feedback = round_info.raw_payload.get("matchFeedback") or []
    events: list[NormalizedEvent] = []
    unresolved: list[str] = []
    indices: list[int] = []

    for index, update in enumerate(feedback):
        kind = _FEEDBACK_KIND_MAP.get(_type_name(update) or "")
        if kind is None:
            continue
        capability = capabilities.status(_CAPABILITY_FOR_KIND[kind])
        if not capability.allows_values:
            continue

        clock = update.get("timeInSeconds")
        clock_value = float(clock) if isinstance(clock, (int, float)) else None
        username = str(update.get("username") or "")
        target = str(update.get("target") or "")
        player_id = by_username.get(username)
        related = (by_username[target],) if target in by_username else ()
        if username and player_id is None:
            unresolved.append(username)
        if target and target not in by_username:
            unresolved.append(target)

        value: dict[str, Any] = {}
        detail = ""
        confidence = Confidence.OBSERVED
        rooms_ok = capabilities.status("room_locations").allows_values
        if kind is EventKind.KILL:
            value = {
                "killer_username": username,
                "victim_username": target,
                "headshot": update.get("headshot"),
            }
            if rooms_ok:
                value["killer_room"] = update.get("killerRoom")
                value["victim_room"] = update.get("targetRoom")
        elif kind is EventKind.OPERATOR_SWAP:
            value = {"operator": _operator_name(update.get("operator"))}
        elif kind in _DEFUSER_KINDS:
            attribution = capabilities.status("defuser_attribution")
            if attribution.allows_values:
                value = {"credited_username": username}
                if rooms_ok:
                    value["room"] = update.get("room")
            else:
                value = {"credited_username_ignored": username, "attribution": str(attribution)}
                player_id = None
                confidence = Confidence.LOW
                detail = (
                    "completion time is verified; the credited player is not - the parser "
                    "falls back to player index 0 on this build"
                )
                quality.add(
                    Flag.PLANT_ATTRIBUTION_UNRELIABLE,
                    "defuser event carries no trustworthy planter/defuser identity",
                    scope=scope,
                    severity=Severity.WARNING,
                    capability=attribution,
                    credited=username,
                )
        elif kind is EventKind.DEATH:
            value = {"victim_username": username, "killer": None}
            if rooms_ok:
                value["room"] = update.get("room")
        elif kind in (EventKind.DOWNED, EventKind.REVIVED):
            value = {"username": username}
            if rooms_ok:
                value["room"] = update.get("room")

        indices.append(index)
        events.append(
            NormalizedEvent(
                event_id=make_event_id(scope, kind, len(events)),
                round_id=scope,
                kind=kind,
                sequence=len(events),
                source=SourceRef(kind="parser_event", detail=f"matchFeedback[{index}]", path=path, index=index),
                provenance=Provenance.REAL_REPLAY,
                confidence=confidence,
                capability=capability,
                clock_seconds_remaining=clock_value,
                player_id=(related[0] if kind is EventKind.DEATH and related else player_id),
                related_player_ids=related,
                value=value,
                detail=detail,
            )
        )
    return events, unresolved, indices


def build_events(
    round_info: RoundInfo,
    capabilities: CapabilitySet,
    config: Config,
    quality: QualityReport,
) -> EventBuildResult:
    """Full primitive event stream of one round, with clock phases assigned."""
    scope = round_info.round_id
    roster_events = build_roster_events(round_info, capabilities)
    feedback_events, unresolved, _ = build_feedback_events(round_info, capabilities, quality)

    clock_model = ClockModel(config.clock)
    plant_index = next(
        (i for i, e in enumerate(feedback_events) if e.kind is EventKind.DEFUSER_PLANT_COMPLETE),
        None,
    )
    assignment = clock_model.classify(
        [e.clock_seconds_remaining for e in feedback_events], plant_index=plant_index
    )
    clocked: list[NormalizedEvent] = [
        replace_clock(event, observation, index)
        for index, (event, observation) in enumerate(
            zip(feedback_events, assignment.observations, strict=True)
        )
    ]

    events = list(roster_events)
    for index, event in enumerate(clocked):
        events.append(replace_sequence(event, len(roster_events) + index))

    for flag in assignment.flags:
        quality.add(
            flag,
            "clock phase could not be established or the sequence is out of order",
            scope=scope,
            severity=Severity.WARNING,
            note=assignment.note,
        )

    if round_info.outcome.confident:
        capability = capabilities.status(_CAPABILITY_FOR_KIND[EventKind.ROUND_OUTCOME])
        events.append(
            NormalizedEvent(
                event_id=make_event_id(scope, EventKind.ROUND_OUTCOME, len(events)),
                round_id=scope,
                kind=EventKind.ROUND_OUTCOME,
                sequence=len(events),
                source=SourceRef(kind="derived", detail=round_info.outcome.source),
                provenance=Provenance.REAL_REPLAY,
                confidence=Confidence.HIGH,
                capability=capability,
                value={
                    "winner_side": str(round_info.outcome.winner_side),
                    "winner_team_index": round_info.outcome.winner_team_index,
                    "win_condition": round_info.outcome.win_condition,
                    "source": round_info.outcome.source,
                },
                detail=round_info.outcome.note,
            )
        )

    if unresolved:
        quality.add(
            Flag.CAPABILITY_MISSING,
            "some kill-feed usernames could not be mapped to a player in the roster",
            scope=scope,
            severity=Severity.WARNING,
            usernames=sorted(set(unresolved)),
        )

    return EventBuildResult(
        events=tuple(events),
        clock=assignment,
        unresolved_usernames=tuple(sorted(set(unresolved))),
    )


def replace_clock(event: NormalizedEvent, observation: Any, sequence: int) -> NormalizedEvent:
    """Copy an event with its clock classified (kept explicit for traceability)."""
    return dataclasses.replace(
        event,
        sequence=sequence,
        clock_seconds_remaining=observation.clock_seconds_remaining,
        phase=observation.phase,
        elapsed_action_seconds=observation.elapsed_action_seconds,
        elapsed_is_lower_bound=getattr(observation, "elapsed_is_lower_bound", False),
    )


def replace_sequence(event: NormalizedEvent, sequence: int) -> NormalizedEvent:
    return dataclasses.replace(event, sequence=sequence)


def attacker_ids(round_info: RoundInfo) -> tuple[str, ...]:
    return tuple(p.player_id for p in round_info.players if p.side is Side.ATTACK)


