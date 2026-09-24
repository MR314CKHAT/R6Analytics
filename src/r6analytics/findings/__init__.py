"""Interpretations ("findings") generated from metrics - never merged with facts.

A finding is an *interpretation*: it names its supporting ids, states its
confidence and repeats the thresholds it relied on. It may not claim causality
the observables cannot support (see docs/ROLE_MODEL.md).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..model.facts import Confidence, Interpretation
from ..model.ids import interpretation_id


@dataclass(frozen=True)
class FindingContext:
    round_ids: tuple[str, ...]
    thresholds: dict[str, Any]
    implemented_metrics: dict[str, Any]  # metric name -> value (last round or aggregate)


def breacher_findings(ctx: FindingContext) -> list[Interpretation]:
    """Generate the hard-breacher interpretations the current data supports."""
    out: list[Interpretation] = []

    survival = ctx.implemented_metrics.get("breacher_survival")
    if survival is not None:
        scope = ctx.round_ids[0] if ctx.round_ids else "match"
        out.append(
            Interpretation(
                interpretation_id=interpretation_id(
                scope, "breacher_survival_observed", 0
            ),
                round_id=None,
                kind="breacher_survival_observed",
                statement=(
                    "Hard-breacher survival is observable from the kill feed; values "
                    "refer to assigned candidates, whose assignment itself is "
                    "provisional (operator prior only)."
                ),
                supporting=(),
                confidence=Confidence.MEDIUM,
                caveats=(
                    "assignment rests on operator prior; breach execution is not observable",
                    "survival = absence of a death event in the kill feed",
                ),
                thresholds={
                    k: v for k, v in ctx.thresholds.items() if k.startswith("quality.")
                },
            )
        )

    out.append(
        Interpretation(
            interpretation_id=interpretation_id(
                ctx.round_ids[0] if ctx.round_ids else "match",
                "breach_effectiveness_unmeasurable",
                1,
            ),
            round_id=None,
            kind="breach_effectiveness_unmeasurable",
            statement=(
                "Breach effectiveness (success, timing, team usage, execute "
                "integration) cannot be measured on this replay build: the engine "
                "reports UNIMPLEMENTED for those metrics rather than a number."
            ),
            supporting=(),
            confidence=Confidence.HIGH,
            caveats=(
                "capabilities utility_events, wall_destruction and positions are unavailable",
            ),
        )
    )
    return out
