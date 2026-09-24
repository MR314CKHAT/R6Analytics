"""Label-driven validation: JSONL files of human-observed facts vs engine output.

Format (one JSON object per line):

    {"round_file": "Match-...-R01.rec", "fact": "round_winner", "value": "T1"}
    {"round_file": "Match-...-R01.rec", "fact": "operator_swap_count", "value": 3}
    {"round_file": "Match-...-R01.rec", "fact": "plant_observed", "value": true}

Validation NEVER feeds analysis - it only compares labels against what the engine
produced, so a wrong threshold or a broken rule shows up as a failing label.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable


@dataclass(frozen=True)
class Label:
    round_file: str
    fact: str
    value: Any


@dataclass(frozen=True)
class ValidationIssue:
    round_file: str
    fact: str
    expected: Any
    actual: Any

    def to_dict(self) -> dict[str, Any]:
        return {
            "round_file": self.round_file,
            "fact": self.fact,
            "expected": self.expected,
            "actual": self.actual,
        }


def load_labels(path: Path) -> list[Label]:
    labels: list[Label] = []
    # utf-8-sig: Windows editors often add a BOM; it must not break JSON parsing.
    with path.open("r", encoding="utf-8-sig") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            obj = json.loads(line)
            labels.append(
                Label(
                    round_file=str(obj["round_file"]),
                    fact=str(obj["fact"]),
                    value=obj.get("value"),
                )
            )
    return labels


def validate_labels(
    labels: list[Label],
    extractors: dict[str, Callable[[str], Any]],
) -> list[ValidationIssue]:
    """Compare labels against engine values; a missing extractor is an issue."""
    issues: list[ValidationIssue] = []
    for label in labels:
        extractor = extractors.get(label.fact)
        if extractor is None:
            issues.append(
                ValidationIssue(label.round_file, label.fact, label.value, "<no extractor>")
            )
            continue
        actual = extractor(label.round_file)
        if actual != label.value:
            issues.append(
                ValidationIssue(label.round_file, label.fact, label.value, actual)
            )
    return issues

