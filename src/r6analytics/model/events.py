"""Normalized event vocabulary.

An event is a *thing that happened at a clock value*. It carries:

* a stable id (`round_id:kind#seq`),
* the raw clock from the replay plus a derived phase and elapsed action time,
* confidence + capability, so nothing can be read as more certain than it is,
* a `SourceRef` back into the replay or the parser payload.

Unknown or unreliable events are simply absent (or flagged) - never invented.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from .facts import CapabilityStatus, Confidence, Provenance, SourceRef


class EventKind(StrEnum):
    """Implemented event vocabulary (docs/DATA_MODEL.md)."""

    ROUND_START = "round_start"
    OPERATOR_SELECTED = "operator_selected"
    OPERATOR_SWAP = "operator_swap"
    SPAWN_SELECTED = "spawn_selected"
    KILL = "kill"
    DEATH = "death"
    DEFUSER_PLANT_START = "defuser_plant_start"
    DEFUSER_PLANT_COMPLETE = "defuser_plant_complete"
    DEFUSER_DISABLE_START = "defuser_disable_start"
    DEFUSER_DISABLE_COMPLETE = "defuser_disable_complete"
    DOWNED = "downed"  # DBNO
    REVIVED = "revived"
    ROUND_OUTCOME = "round_outcome"


class ClockPhase(StrEnum):
    """Which countdown the recorded clock value belongs to (measured, see docs)."""

    PREPARATION = "preparation"
    ACTION = "action"
    POST_PLANT = "post_plant"  # defuser countdown after a completed plant
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class NormalizedEvent:
    """One normalized event."""

    event_id: str
    round_id: str
    kind: EventKind
    sequence: int
    source: SourceRef
    provenance: Provenance
    confidence: Confidence
    capability: CapabilityStatus
    clock_seconds_remaining: float | None = None
    phase: ClockPhase = ClockPhase.UNKNOWN
    elapsed_action_seconds: float | None = None
    elapsed_is_lower_bound: bool = False
    player_id: str | None = None
    related_player_ids: tuple[str, ...] = ()
    value: dict[str, Any] = field(default_factory=dict)
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "event_id": self.event_id,
            "round_id": self.round_id,
            "kind": str(self.kind),
            "sequence": self.sequence,
            "phase": str(self.phase),
            "provenance": str(self.provenance),
            "confidence": str(self.confidence),
            "capability": str(self.capability),
            "source": self.source.to_dict(),
        }
        if self.clock_seconds_remaining is not None:
            out["clock_seconds_remaining"] = self.clock_seconds_remaining
        if self.elapsed_action_seconds is not None:
            out["elapsed_action_seconds"] = self.elapsed_action_seconds
            if self.elapsed_is_lower_bound:
                out["elapsed_is_lower_bound"] = True
        if self.player_id:
            out["player_id"] = self.player_id
        if self.related_player_ids:
            out["related_player_ids"] = list(self.related_player_ids)
        if self.value:
            out["value"] = dict(self.value)
        if self.detail:
            out["detail"] = self.detail
        return out


def death_times(events: "tuple[NormalizedEvent, ...]") -> dict[str, float]:
    """Clock value at which each player died, from EVERY available instrument.

    On this build `death_events` is unavailable (version rule for CodeVersion >=
    Y9S1), so deaths normally come from the KILL feed: `player_id` is the killer
    and `related_player_ids[0]` is the victim. Standalone DEATH events are still
    honoured when a future build emits them. Survivors are simply absent - never
    given a sentinel time.
    """
    out: dict[str, float] = {}
    for event in events:
        if event.clock_seconds_remaining is None:
            continue
        if event.kind is EventKind.KILL:
            for victim in event.related_player_ids:
                out.setdefault(victim, event.clock_seconds_remaining)
        elif event.kind is EventKind.DEATH and event.player_id:
            out.setdefault(event.player_id, event.clock_seconds_remaining)
    return out


#: Events whose underlying instrument is deliberately not implemented yet.
#: Kept as explicit vocabulary so findings can say *why* something is missing.
UNIMPLEMENTED_EVENT_KINDS: dict[str, str] = {
    "breach_location_reached": "needs player positions",
    "breach_started": "needs gadget/utility events",
    "breach_completed": "needs wall destruction or gadget events",
    "breach_failed": "needs wall destruction or gadget events",
    "breach_denied": "needs gadget/utility events",
    "breach_delayed": "needs a breach timeline to delay against",
    "breacher_under_pressure": "needs positions and damage events",
    "team_used_breach": "needs positions and line-of-sight awareness",
    "execute_started": "needs positions and utility events",
    "breach_converted_to_site_advantage": "needs positions and map control model",
    "utility_used": "gadget usage is not decoded",
    "hit_registered": "bullet hits are not decoded",
    "objective_located": "message-based feedback is dropped for CodeVersion >= Y9S1",
}
