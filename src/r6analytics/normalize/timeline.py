"""Clock model: turn recorded countdown values into phases and elapsed time.

Measured behaviour (docs/REPLAY_FORMAT.md sections 6 and 11.6):

* `timeInSeconds` is the **current phase countdown**, not elapsed time. The string
  field `time` is exactly ``mm:ss`` of it (0 mismatches in 27 rounds).
* The round clock runs three countdowns in this order: preparation (45 s), action
  (180 s) and, after a completed plant, the **defuser countdown** (45 s). ``0``
  marks round end. A plant can complete after the action clock expired (it then
  reads ``0``).

The phase of a single value is therefore *not* knowable in isolation - it comes from
the sequence. That is why this module takes the whole ordered list, plus the
position of the plant completion when one was observed. What used to be reported
as a "late out-of-order tail" (e.g. ``... 8, 0, 38, 25``) is the post-plant phase.

Rules, in order:

1. Everything after the plant completion is ``post_plant`` (must fit the defuser
   countdown, else ``unknown`` + flag).
2. Before it, a jump larger than ``phase_jump_threshold_seconds`` is the
   preparation -> action boundary.
3. Without such a jump all pre-plant values share one phase. If the first value
   exceeds the preparation clock it can only be on the action clock - and since
   the clock never returns to preparation, so are all later ones. If every value
   fits the preparation clock the phase is not determinable (``unknown`` + flag).

`elapsed_action_seconds` is one monotonic axis over action and post-plant time:
action events give ``action_clock - value``; post-plant events continue from the
plant moment, ``(action_clock - plant_clock) + (defuse_clock - value)``. When the
plant completed after the action clock expired, that is a lower bound (time spent
planting at ``0:00`` is not recorded) and the observation says so.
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
    elapsed_is_lower_bound: bool = False


@dataclass(frozen=True)
class ClockAssignment:
    """Result of classifying a round's clock sequence."""

    observations: tuple[ClockObservation, ...]
    boundary_index: int | None
    flags: tuple[Flag, ...] = field(default_factory=tuple)
    note: str = ""
    plant_index: int | None = None

    def phase_of(self, index: int) -> ClockPhase:
        return self.observations[index].phase

    @property
    def has_action_phase(self) -> bool:
        return any(o.phase is ClockPhase.ACTION for o in self.observations)

    @property
    def has_post_plant_phase(self) -> bool:
        return any(o.phase is ClockPhase.POST_PLANT for o in self.observations)


class ClockModel:
    """Deterministic phase assignment using configurable thresholds."""

    def __init__(self, config: ClockConfig) -> None:
        self._config = config

    @property
    def config(self) -> ClockConfig:
        return self._config

    def classify(
        self, clocks: Sequence[float | None], *, plant_index: int | None = None
    ) -> ClockAssignment:
        """Classify an ordered clock sequence.

        `plant_index` is the position (in *clocks*) of the defuser plant completion,
        if one was observed. Everything after it runs on the defuser countdown.
        """
        values = [c for c in clocks if c is not None]
        flags: list[Flag] = []
        if not values:
            return ClockAssignment((), None, (Flag.CLOCK_UNKNOWN_PHASE,), "no clock values")
        if plant_index is not None and not 0 <= plant_index < len(values):
            plant_index = None

        pre = values if plant_index is None else values[: plant_index + 1]
        post = [] if plant_index is None else values[plant_index + 1 :]
        prep_clock = self._config.prep_clock_seconds

        boundary: int | None = None
        jump = self._config.phase_jump_threshold_seconds
        for index in range(1, len(pre)):
            if pre[index] > pre[index - 1] + jump:
                boundary = index
                break

        notes: list[str] = []
        observations: list[ClockObservation] = []
        if boundary is not None:
            notes.append(
                f"preparation -> action boundary detected at index {boundary} "
                f"({pre[boundary - 1]} -> {pre[boundary]})"
            )
            for index, value in enumerate(pre):
                if index < boundary:
                    phase = ClockPhase.PREPARATION if value <= prep_clock else ClockPhase.UNKNOWN
                    if phase is ClockPhase.UNKNOWN:
                        flags.append(Flag.CLOCK_UNKNOWN_PHASE)
                else:
                    phase = ClockPhase.ACTION
                observations.append(self._observe(value, phase))
        elif pre[0] > prep_clock:
            notes.append(
                "no boundary needed: the first value exceeds the preparation clock, so the "
                "sequence is on the action clock"
            )
            observations = [self._observe(v, ClockPhase.ACTION) for v in pre]
        elif plant_index is not None and len(pre) == 1:
            notes.append("only the plant completion precedes the defuser countdown: action clock")
            observations = [self._observe(pre[0], ClockPhase.ACTION)]
        else:
            notes.append(
                "phase not determinable: no preparation->action jump and every value fits "
                "the preparation clock"
            )
            flags.append(Flag.CLOCK_UNKNOWN_PHASE)
            observations = [self._observe(v, ClockPhase.UNKNOWN) for v in pre]

        if post:
            plant_obs = observations[-1]
            notes.append(
                f"plant completed at index {plant_index} (clock {plant_obs.clock_seconds_remaining}); "
                f"{len(post)} later value(s) on the {self._config.defuse_clock_seconds}s "
                "defuser countdown"
            )
            for value in post:
                if 0 <= value <= self._config.defuse_clock_seconds:
                    observations.append(self._observe_post_plant(value, plant_obs))
                else:
                    flags.append(Flag.CLOCK_UNKNOWN_PHASE)
                    observations.append(self._observe(value, ClockPhase.UNKNOWN))

        # out-of-order detection: within a phase the countdown must not rise
        for index in range(1, len(observations)):
            prev, cur = observations[index - 1], observations[index]
            if cur.phase is prev.phase and cur.phase in (ClockPhase.ACTION, ClockPhase.POST_PLANT):
                if cur.clock_seconds_remaining > prev.clock_seconds_remaining:
                    flags.append(Flag.CLOCK_OUT_OF_ORDER)
                    notes.append(
                        f"out-of-order clock at index {index}: "
                        f"{prev.clock_seconds_remaining} -> {cur.clock_seconds_remaining}"
                    )
                    break

        return ClockAssignment(
            tuple(observations),
            boundary,
            tuple(dict.fromkeys(flags)),
            "; ".join(notes),
            plant_index=plant_index,
        )

    def _observe(self, value: float, phase: ClockPhase) -> ClockObservation:
        elapsed: float | None = None
        if phase is ClockPhase.ACTION:
            if 0 <= value <= self._config.action_clock_seconds:
                elapsed = float(self._config.action_clock_seconds) - float(value)
        return ClockObservation(clock_seconds_remaining=value, phase=phase, elapsed_action_seconds=elapsed)

    def _observe_post_plant(self, value: float, plant: ClockObservation) -> ClockObservation:
        elapsed: float | None = None
        lower_bound = False
        if plant.elapsed_action_seconds is not None:
            elapsed = plant.elapsed_action_seconds + (
                float(self._config.defuse_clock_seconds) - float(value)
            )
            lower_bound = plant.clock_seconds_remaining <= self._config.round_end_clock_seconds
        return ClockObservation(
            clock_seconds_remaining=value,
            phase=ClockPhase.POST_PLANT,
            elapsed_action_seconds=elapsed,
            elapsed_is_lower_bound=lower_bound,
        )
