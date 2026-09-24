"""The epistemic core: facts, derived facts and interpretations are *not* the same thing.

Design rules (docs/DATA_MODEL.md):

* `Fact`            - directly observed in the replay. Carries a `SourceRef` that
                      resolves to a file, a header property or a byte offset.
* `DerivedFact`     - computed from other facts by a named rule with explicit
                      thresholds. Always lists its input ids.
* `Interpretation`  - a reading of the evidence (a coaching statement). Always lists
                      supporting ids and caveats, and never claims certainty.

They are stored in separate collections and serialised into separate arrays. Nothing
here may ever be presented as more certain than its `confidence`/`capability` says.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class Provenance(StrEnum):
    """Where data came from. Distinguishes real from mock from missing."""

    REAL_REPLAY = "real_replay"
    MOCK = "mock"
    SYNTHETIC = "synthetic"
    UNAVAILABLE = "unavailable"


class Confidence(StrEnum):
    """How much we trust a statement."""

    OBSERVED = "observed"  # read straight out of the replay, no inference
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    UNRELIABLE = "unreliable"  # instrument exists but is known broken
    UNAVAILABLE = "unavailable"  # instrument does not exist

    @property
    def score(self) -> float | None:
        """Numeric trust level, or None when the statement must not be scored."""
        return {
            Confidence.OBSERVED: 1.0,
            Confidence.HIGH: 0.85,
            Confidence.MEDIUM: 0.6,
            Confidence.LOW: 0.35,
        }.get(self)


class CapabilityStatus(StrEnum):
    """Status of the underlying instrument (docs/REPLAY_FORMAT.md section 7)."""

    VERIFIED = "verified"
    DERIVED = "derived"
    PARTIAL = "partial"
    UNRELIABLE = "unreliable"
    UNAVAILABLE = "unavailable"

    @property
    def allows_values(self) -> bool:
        """Only verified/derived capabilities may back a numeric metric."""
        return self in (CapabilityStatus.VERIFIED, CapabilityStatus.DERIVED)


@dataclass(frozen=True)
class SourceRef:
    """Traceability anchor: where exactly a statement comes from."""

    kind: str  # header_prop | payload_offset | parser_event | derived | config
    detail: str
    path: str | None = None
    offset: int | None = None
    prop: str | None = None
    index: int | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"kind": self.kind, "detail": self.detail}
        for key in ("path", "offset", "prop", "index"):
            value = getattr(self, key)
            if value is not None:
                out[key] = value
        return out


@dataclass(frozen=True)
class RuleRef:
    """Which rule produced a derived fact, and with which thresholds."""

    rule_id: str
    description: str
    thresholds: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "description": self.description,
            "thresholds": dict(self.thresholds),
        }


@dataclass(frozen=True)
class Fact:
    """Something directly observed in the replay."""

    fact_id: str
    round_id: str | None
    kind: str
    value: Any
    source: SourceRef
    provenance: Provenance
    confidence: Confidence
    capability: CapabilityStatus
    unit: str | None = None
    clock: float | None = None
    phase: str | None = None
    player_id: str | None = None
    related_player_ids: tuple[str, ...] = ()
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "fact_id": self.fact_id,
            "kind": self.kind,
            "value": self.value,
            "unit": self.unit,
            "provenance": str(self.provenance),
            "confidence": str(self.confidence),
            "capability": str(self.capability),
            "source": self.source.to_dict(),
        }
        if self.round_id:
            out["round_id"] = self.round_id
        if self.clock is not None:
            out["clock_seconds_remaining"] = self.clock
        if self.phase:
            out["phase"] = self.phase
        if self.player_id:
            out["player_id"] = self.player_id
        if self.related_player_ids:
            out["related_player_ids"] = list(self.related_player_ids)
        if self.detail:
            out["detail"] = self.detail
        return out


@dataclass(frozen=True)
class DerivedFact:
    """Computed from facts by a named, configurable rule."""

    derived_id: str
    round_id: str | None
    kind: str
    value: Any
    method: RuleRef
    inputs: tuple[str, ...]
    confidence: Confidence
    capability: CapabilityStatus
    unit: str | None = None
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "derived_id": self.derived_id,
            "kind": self.kind,
            "value": self.value,
            "unit": self.unit,
            "method": self.method.to_dict(),
            "inputs": list(self.inputs),
            "confidence": str(self.confidence),
            "capability": str(self.capability),
        }
        if self.round_id:
            out["round_id"] = self.round_id
        if self.detail:
            out["detail"] = self.detail
        return out


@dataclass(frozen=True)
class Interpretation:
    """A reading of the evidence, never a measurement."""

    interpretation_id: str
    round_id: str | None
    kind: str
    statement: str
    supporting: tuple[str, ...]
    confidence: Confidence
    caveats: tuple[str, ...] = ()
    thresholds: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "interpretation_id": self.interpretation_id,
            "kind": self.kind,
            "statement": self.statement,
            "supporting": list(self.supporting),
            "confidence": str(self.confidence),
            "thresholds": dict(self.thresholds),
        }
        if self.round_id:
            out["round_id"] = self.round_id
        if self.caveats:
            out["caveats"] = list(self.caveats)
        return out

