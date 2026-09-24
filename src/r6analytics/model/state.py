"""Deterministic, queryable round state.

Requirement (docs/PROJECT_SPEC.md): the state of a round must be reconstructible at
an arbitrary point. Because the replay clock is a *countdown*, "at time t" means
"at the moment when `clock_seconds_remaining == t`" - so bigger numbers are earlier.

Everything here is a pure function of the event collection: no hidden ordering, no
wall-clock assumptions, no randomness.
"""

from __future__ import annotations

from dataclasses import dataclass

from .entities import PlayerRound, RoundInfo, Side
from .events import ClockPhase, EventKind, NormalizedEvent
from .quality import QualityReport


@dataclass(frozen=True)
class RoundState:
    """Queryable view of one round."""

    round_info: RoundInfo
    events: tuple[NormalizedEvent, ...]
    quality: QualityReport

    # --- basic access ------------------------------------------------------

    def of_kind(self, kind: EventKind) -> tuple[NormalizedEvent, ...]:
        return tuple(e for e in self.events if e.kind is kind)

    def event(self, event_id: str) -> NormalizedEvent | None:
        for event in self.events:
            if event.event_id == event_id:
                return event
        return None

    def first(self, kind: EventKind) -> NormalizedEvent | None:
        found = self.of_kind(kind)
        return found[0] if found else None

    def last(self, kind: EventKind) -> NormalizedEvent | None:
        found = self.of_kind(kind)
        return found[-1] if found else None

    def player(self, player_id: str) -> PlayerRound | None:
        return self.round_info.player(player_id)

    def operator_of(self, player_id: str) -> str | None:
        entry = self.player(player_id)
        return entry.effective_operator if entry else None

    def side_of(self, player_id: str) -> Side:
        entry = self.player(player_id)
        return entry.side if entry else Side.UNKNOWN

    # --- timeline queries (countdown clock) --------------------------------

    def events_between(self, earlier_clock: float, later_clock: float) -> tuple[NormalizedEvent, ...]:
        """Events with ``later_clock <= clock <= earlier_clock`` (both inclusive)."""
        low, high = min(earlier_clock, later_clock), max(earlier_clock, later_clock)
        return tuple(
            e
            for e in self.events
            if e.clock_seconds_remaining is not None and low <= e.clock_seconds_remaining <= high
        )

    def action_events(self) -> tuple[NormalizedEvent, ...]:
        return tuple(e for e in self.events if e.phase is ClockPhase.ACTION)

    def kills(self) -> tuple[NormalizedEvent, ...]:
        return self.of_kind(EventKind.KILL)

    def death_clock(self, player_id: str) -> float | None:
        """When this player died (countdown value), or None if they survived."""
        for event in self.kills():
            if player_id in event.related_player_ids:
                return event.clock_seconds_remaining
        for event in self.of_kind(EventKind.DEATH):
            if event.player_id == player_id:
                return event.clock_seconds_remaining
        return None

    def deaths(self) -> dict[str, float]:
        out: dict[str, float] = {}
        for event in self.kills():
            for victim in event.related_player_ids:
                if event.clock_seconds_remaining is not None:
                    out[victim] = event.clock_seconds_remaining
        for event in self.of_kind(EventKind.DEATH):
            if event.player_id and event.clock_seconds_remaining is not None:
                out.setdefault(event.player_id, event.clock_seconds_remaining)
        return out

    def alive_at(self, clock_seconds_remaining: float) -> tuple[str, ...]:
        """Player ids alive at the moment the countdown showed this value."""
        deaths = self.deaths()
        alive = [
            p.player_id
            for p in self.round_info.players
            if deaths.get(p.player_id) is None
            or deaths[p.player_id] < clock_seconds_remaining  # died later in real time
        ]
        return tuple(alive)

    def alive_at_of_side(self, clock_seconds_remaining: float, side: Side) -> tuple[str, ...]:
        return tuple(
            pid for pid in self.alive_at(clock_seconds_remaining) if self.side_of(pid) is side
        )

    def survivors(self) -> tuple[str, ...]:
        """Players who were never recorded as dying."""
        deaths = self.deaths()
        return tuple(p.player_id for p in self.round_info.players if p.player_id not in deaths)

    def deaths_before_clock(self, clock_seconds_remaining: float) -> dict[str, float]:
        """Deaths that happened at or after this clock value (i.e. earlier in time)."""
        return {
            pid: clock
            for pid, clock in self.deaths().items()
            if clock >= clock_seconds_remaining
        }
