"""Data-quality flags.

Every analysed round carries a report. Flags exist so that a *missing* instrument
can never be silently rendered as a zero, and so a human reviewer knows where to
look first (docs/KNOWN_LIMITATIONS.md).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from .facts import CapabilityStatus


class Severity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"

    @property
    def rank(self) -> int:
        return {Severity.INFO: 0, Severity.WARNING: 1, Severity.ERROR: 2}[self]


class Flag(StrEnum):
    """Known, named data-quality conditions (code strings, not prose)."""

    INCOMPLETE_ROSTER = "incomplete_roster"
    OPERATOR_MISSING = "operator_missing"
    TEAM_INDEX_MISSING = "team_index_missing"
    SIDE_CONFLICT = "side_conflict"
    CLOCK_UNKNOWN_PHASE = "clock_unknown_phase"
    CLOCK_OUT_OF_ORDER = "clock_out_of_order"
    TEAM_WON_FLAG_AMBIGUOUS = "team_won_flag_ambiguous"
    WIN_CONDITION_MISSING = "win_condition_missing"
    OUTCOME_FROM_SCORE_DELTA = "outcome_from_score_delta"
    OUTCOME_UNRELIABLE = "outcome_unreliable"
    PLANT_ATTRIBUTION_UNRELIABLE = "plant_attribution_unreliable"
    PARTIAL_MATCH = "partial_match"
    CAPABILITY_MISSING = "capability_missing"
    UNSUPPORTED_BUILD = "unsupported_build"
    DECODER_NOTE = "decoder_note"


@dataclass(frozen=True)
class QualityIssue:
    code: Flag
    message: str
    severity: Severity = Severity.WARNING
    scope: str | None = None  # round_id / match_id
    capability: CapabilityStatus | None = None
    detail: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "code": str(self.code),
            "message": self.message,
            "severity": str(self.severity),
        }
        if self.scope:
            out["scope"] = self.scope
        if self.capability is not None:
            out["capability"] = str(self.capability)
        if self.detail:
            out["detail"] = dict(self.detail)
        return out


@dataclass
class QualityReport:
    """Collected issues for one scope (match or round)."""

    issues: list[QualityIssue] = field(default_factory=list)

    def add(
        self,
        code: Flag,
        message: str,
        severity: Severity = Severity.WARNING,
        scope: str | None = None,
        capability: CapabilityStatus | None = None,
        **detail: Any,
    ) -> QualityIssue:
        issue = QualityIssue(code, message, severity, scope, capability, dict(detail))
        self.issues.append(issue)
        return issue

    def has(self, code: Flag) -> bool:
        return any(i.code == code for i in self.issues)

    @property
    def codes(self) -> list[str]:
        return sorted({str(i.code) for i in self.issues})

    @property
    def worst_severity(self) -> Severity | None:
        if not self.issues:
            return None
        return max((i.severity for i in self.issues), key=lambda s: s.rank)

    def to_dict(self) -> dict[str, Any]:
        return {
            "issue_count": len(self.issues),
            "codes": self.codes,
            "worst_severity": str(self.worst_severity) if self.issues else None,
            "issues": [i.to_dict() for i in self.issues],
        }
