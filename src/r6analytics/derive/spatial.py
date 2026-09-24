"""Spatial seam: what WILL be derivable once positions exist - and what is not yet.

Rationale (docs/KNOWN_LIMITATIONS.md): 119,886 FC-UPDATE packets per round prove
that position data is present in the payload, but no coordinate has been decoded.
Anything spatial therefore lives behind this seam:

* callers ask a `SpatialQuery`;
* the seam answers with `available=False` and the capability reason until a
  decoder lands - it NEVER returns fabricated coordinates or distances.

When the S6 positions spike lands, the same queries will be answered for real;
the call sites do not change.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..model.facts import CapabilityStatus


@dataclass(frozen=True)
class SpatialQuery:
    """One spatial question about a player/round."""

    kind: str  # player_position | distance_to_site | path_used | region_occupancy
    round_id: str
    player_id: str | None = None
    clock_seconds_remaining: float | None = None
    params: dict[str, Any] | None = None


@dataclass(frozen=True)
class SpatialResult:
    available: bool
    value: Any = None
    reason: str = ""
    capability: CapabilityStatus = CapabilityStatus.UNAVAILABLE

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "available": self.available,
            "capability": str(self.capability),
        }
        if self.available:
            out["value"] = self.value
        else:
            out["reason"] = self.reason
        return out


_BLOCKED_REASON = (
    "positions are not decoded: FC-UPDATE packets exist in the payload but no "
    "coordinate extraction has been implemented (stage S6 spike)"
)


def spatial_summary(queries: list[SpatialQuery]) -> list[SpatialResult]:
    """Answer spatial queries through the seam (currently: all unavailable)."""
    return [
        SpatialResult(available=False, reason=_BLOCKED_REASON)
        for _ in queries
    ]


def position_decoder_status() -> dict[str, Any]:
    """Machine-readable status of the seam itself (used by docs/CLI output)."""
    return {
        "status": "unimplemented",
        "capability": str(CapabilityStatus.UNAVAILABLE),
        "reason": _BLOCKED_REASON,
        "evidence_data_exists": "119886 FC-UPDATE packets observed per round",
        "next_step": "S6 positions spike (research stage after S5)",
    }
