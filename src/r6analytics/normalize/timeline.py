"""Clock model: turn recorded countdown values into phases and elapsed time.

Measured behaviour (docs/REPLAY_FORMAT.md section 6):

* `timeInSeconds` is the **current phase countdown**, not elapsed time. The string
  field `time` is exactly ``mm:ss`` of it (0 mismatches in 27 rounds).
* Preparation-phase events carry small values (<= 45), action-phase events large
  ones (<= 169). ``0`` marks round end.
* 25/27 rounds are monotonically non-increasing; 2 rounds contain a late out-of-order
  tail. Those rounds are **flagged**, never silently re-sorted.

The phase of a single value is therefore *not* knowable in isolation - it comes from
the sequence. That is why this module takes the whole ordered list.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

from ..config.models import ClockConfig
from ..model.events import ClockPhase
from ..model.quality import Flag


@dataclass(frozen=True)
class ClockObservation:
    """Classification of one recorded clock value."""

    clock_seconds_remaining: float
    phase: ClockPhase
    elapsed_action_seconds: float | None = None


@dataclass(frozen=True)
class ClockAssignment:
    """Result of classifying a round's clock sequence."""

    observations: tuple[ClockObservation, ...]
    boundary_index: int | None
    flags: tuple[Flag, ...] = field(default_factory=tuple)
    note: str = ""

    def phase_of(self, index: int) -> ClockPhase:
        return self.observations[index].phase

    @property
    def has_action_phase(self) -> bool:
        return any(o.phase is ClockPhase.ACTION for o in self.observations)


class ClockModel:
    """Deterministic phase assignment using configurable thresholds."""

    def __init__(self, config: ClockConfig) -> None:
        self._config = config

    @property
    def config(self) -> ClockConfig:
        return self._config

    def classify(self, clocks: Sequence[float | None]) -> ClockAssignment:
        values = [c for c in clocks if c is not None]
        flags: list[Flag] = []
        if not values:
            return ClockAssignment((), None, (Flag.CLOCK_UNKNOWN_PHASE,), "no clock values")

        boundary: int | None = None
        jump = self._config.phase_jump_threshold_seconds
        for index in range(1, len(values)):
            if values[index] > values[index - 1] + jump:
                boundary = index
                break

        notes: list[str] = []
        observations: list[ClockObservation] = []
        if boundary is not None:
            notes.append(
                f"preparation -> action boundary detected at index {boundary} "
                f"({values[boundary - 1]} -> {values[boundary]})"
            )
            for index, value in enumerate(values):
                if index < boundary:
                    phase = (
                        ClockPhase.PREPARATION
                        if value <= self._config.prep_clock_seconds
                        else ClockPhase.UNKNOWN
                    )
                    if phase is ClockPhase.UNKNOWN:
                        flags.append(Flag.CLOCK_UNKNOWN_PHASE)
                else:
                    phase = ClockPhase.ACTION
                observations.append(self._observe(value, phase))
        else:
            all_action = all(value > self._config.prep_clock_seconds for value in values)
            if all_action:
                notes.append("no boundary needed: every value exceeds the preparation clock")
                observations = [self._observe(v, ClockPhase.ACTION) for v in values]
            else:
                notes.append(
                    "phase not determinable: no preparation->action jump and values are "
                    "within the preparation range"
                )
                flags.append(Flag.CLOCK_UNKNOWN_PHASE)
                observations = [self._observe(v, ClockPhase.UNKNOWN) for v in values]

        # out-of-order detection: within a phase the countdown must not rise
        for index in range(1, len(observations)):
            prev, cur = observations[index - 1], observations[index]
            if cur.phase is ClockPhase.ACTION and prev.phase is ClockPhase.ACTION:
                if cur.clock_seconds_remaining > prev.clock_seconds_remaining:
                    flags.append(Flag.CLOCK_OUT_OF_ORDER)
                    notes.append(
                        f"out-of-order clock at index {index}: "
                        f"{prev.clock_seconds_remaining} -> {cur.clock_seconds_remaining}"
                    )
                    break

        return ClockAssignment(tuple(observations), boundary, tuple(dict.fromkeys(flags)), "; ".join(notes))

    def _observe(self, value: float, phase: ClockPhase) -> ClockObservation:
        elapsed: float | None = None
        if phase is ClockPhase.ACTION:
            if 0 <= value <= self._config.action_clock_seconds:
                elapsed = float(self._config.action_clock_seconds) - float(value)
        return ClockObservation(clock_seconds_remaining=value, phase=phase, elapsed_action_seconds=elapsed)
