"""Metric framework: a metric may only return a number when its observables exist.

Enforcement: every metric declares `requires` capabilities. The evaluator checks
them against the resolved `CapabilitySet` BEFORE calling the implementation; if
any requirement is not `verified`/`derived`, the metric result is
`status = UNIMPLEMENTED` with a reason - never a fabricated value.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol

from ..ingest.base import CapabilitySet
from ..model.entities import RoundInfo
from ..model.events import NormalizedEvent
from ..model.facts import CapabilityStatus, Confidence
from ..roles.base import RoleAssignment, RoleId


class MetricStatus(StrEnum):
    IMPLEMENTED = "implemented"
    UNIMPLEMENTED = "unimplemented"


@dataclass(frozen=True)
class MetricResult:
    name: str
    status: MetricStatus
    definition: str
    value: Any = None
    unit: str | None = None
    confidence: Confidence | None = None
    requires: tuple[str, ...] = ()
    thresholds_used: dict[str, Any] = field(default_factory=dict)
    missing_capabilities: tuple[str, ...] = ()
    reason: str = ""
    evidence: tuple[str, ...] = ()  # event/round ids backing the value

    @property
    def implemented(self) -> bool:
        return self.status is MetricStatus.IMPLEMENTED

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "name": self.name,
            "status": str(self.status),
            "definition": self.definition,
        }
        if self.status is MetricStatus.IMPLEMENTED:
            out["value"] = self.value
            if self.unit:
                out["unit"] = self.unit
            if self.confidence is not None:
                out["confidence"] = str(self.confidence)
            if self.evidence:
                out["evidence"] = list(self.evidence)
        else:
            out["reason"] = self.reason
            out["requires"] = list(self.requires)
            if self.missing_capabilities:
                out["missing_capabilities"] = list(self.missing_capabilities)
        if self.requires:
            out.setdefault("requires", list(self.requires))
        if self.thresholds_used:
            out["thresholds_used"] = dict(self.thresholds_used)
        return out


@dataclass(frozen=True)
class MetricContext:
    round_info: RoundInfo
    events: tuple[NormalizedEvent, ...]
    assignments: tuple[RoleAssignment, ...]
    capabilities: CapabilitySet
    thresholds: dict[str, Any] = field(default_factory=dict)

    @property
    def role_events(self) -> tuple[NormalizedEvent, ...]:
        return self.events


class MetricImpl(Protocol):
    name: str
    definition: str
    requires: tuple[str, ...]

    def compute(self, ctx: MetricContext) -> MetricResult: ...


def unimplemented(
    name: str,
    definition: str,
    requires: tuple[str, ...],
    ctx: MetricContext,
    reason: str,
) -> MetricResult:
    """Build a MetricResult for a metric whose observables are missing."""
    missing = tuple(
        cap
        for cap in requires
        if ctx.capabilities.status(cap) not in (CapabilityStatus.VERIFIED, CapabilityStatus.DERIVED)
    )
    return MetricResult(
        name=name,
        status=MetricStatus.UNIMPLEMENTED,
        definition=definition,
        requires=requires,
        missing_capabilities=missing,
        reason=reason,
        thresholds_used=dict(ctx.thresholds),
    )


def evaluate(metric: MetricImpl, ctx: MetricContext) -> MetricResult:
    """Gate a metric implementation behind its declared capabilities."""
    missing = tuple(
        cap
        for cap in metric.requires
        if ctx.capabilities.status(cap) not in (CapabilityStatus.VERIFIED, CapabilityStatus.DERIVED)
    )
    if missing:
        detail = "; ".join(
            f"{cap}: {str(ctx.capabilities.status(cap))}" for cap in missing
        )
        return MetricResult(
            name=metric.name,
            status=MetricStatus.UNIMPLEMENTED,
            definition=metric.definition,
            requires=metric.requires,
            missing_capabilities=missing,
            reason=f"missing observables -> {detail}",
            thresholds_used=dict(ctx.thresholds),
        )
    return metric.compute(ctx)


def hard_breacher_assignments(ctx: MetricContext) -> tuple[RoleAssignment, ...]:
    return tuple(a for a in ctx.assignments if a.role is RoleId.HARD_BREACHER)
