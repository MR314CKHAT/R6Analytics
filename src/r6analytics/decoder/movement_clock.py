"""Estimated clock for the movement section (docs/REPLAY_FORMAT.md 14.4).

The movement section (first ~80 % of the payload) carries no tick. What it does
carry is order: packets are chronological. An elapsed-time estimate therefore
comes from **anchors** - payload offsets whose round time is known from the
event section:

* the first position packet of each attacker = end of the preparation phase;
* the last position packet of a player who died = the clock of that death
  (health state ``dead``);
* the last position packet of the section = the round end.

Between anchors the clock is interpolated linearly in payload offset, which is
proportional to the packet count, not to time. Players stop moving when they
stand still, so the estimate drifts by a few seconds between anchors; every
value this module returns is marked ``estimated``.
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass


@dataclass(frozen=True)
class Anchor:
    offset: int
    elapsed_seconds: float  # from the start of the action phase; negative = preparation


class MovementClock:
    """Piecewise-linear offset -> elapsed seconds, built from anchors."""

    def __init__(self, anchors: list[Anchor]) -> None:
        cleaned: list[Anchor] = []
        for anchor in sorted(anchors, key=lambda a: (a.offset, a.elapsed_seconds)):
            if cleaned and anchor.offset <= cleaned[-1].offset:
                continue
            if cleaned and anchor.elapsed_seconds < cleaned[-1].elapsed_seconds:
                continue  # keep the clock monotonic
            cleaned.append(anchor)
        self.anchors = cleaned
        self._offsets = [a.offset for a in cleaned]

    @property
    def usable(self) -> bool:
        return len(self.anchors) >= 2

    def elapsed(self, offset: int) -> float | None:
        if not self.usable:
            return None
        i = bisect_right(self._offsets, offset) - 1
        if i < 0:
            a, b = self.anchors[0], self.anchors[1]
        elif i >= len(self.anchors) - 1:
            a, b = self.anchors[-2], self.anchors[-1]
        else:
            a, b = self.anchors[i], self.anchors[i + 1]
        if b.offset == a.offset:
            return a.elapsed_seconds
        t = (offset - a.offset) / (b.offset - a.offset)
        return a.elapsed_seconds + t * (b.elapsed_seconds - a.elapsed_seconds)

    def offset_for(self, elapsed_seconds: float) -> int | None:
        """Inverse lookup (first offset whose estimate reaches *elapsed_seconds*)."""
        if not self.usable:
            return None
        for a, b in zip(self.anchors, self.anchors[1:]):
            if a.elapsed_seconds <= elapsed_seconds <= b.elapsed_seconds:
                if b.elapsed_seconds == a.elapsed_seconds:
                    return a.offset
                t = (elapsed_seconds - a.elapsed_seconds) / (b.elapsed_seconds - a.elapsed_seconds)
                return int(a.offset + t * (b.offset - a.offset))
        return self.anchors[0].offset if elapsed_seconds < self.anchors[0].elapsed_seconds else self.anchors[-1].offset
