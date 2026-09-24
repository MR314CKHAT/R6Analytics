"""Validation layer tests: JSONL labels vs engine extractors."""

from __future__ import annotations

import json
from pathlib import Path

from r6analytics.validation import Label, load_labels, validate_labels


def test_load_labels_skips_comments_and_blank_lines(tmp_path: Path) -> None:
    path = tmp_path / "labels.jsonl"
    path.write_text(
        "# comment\n"
        "\n"
        '{"round_file": "R01", "fact": "winner_side", "value": "attack"}\n',
        encoding="utf-8",
    )
    labels = load_labels(path)
    assert labels == [Label("R01", "winner_side", "attack")]


def test_load_labels_tolerates_bom(tmp_path: Path) -> None:
    """Windows editors add a BOM; it must not break parsing."""
    path = tmp_path / "labels.jsonl"
    path.write_bytes(
        b"\xef\xbb\xbf" + json.dumps(
            {"round_file": "R01", "fact": "event_count", "value": 3}
        ).encode("utf-8")
        + b"\n"
    )
    labels = load_labels(path)
    assert labels[0].value == 3


def test_validate_reports_mismatch_and_missing_extractor() -> None:
    labels = [
        Label("R01", "winner_side", "attack"),
        Label("R01", "unknown_fact", 1),
    ]
    extractors = {"winner_side": lambda rf: "defense"}
    issues = validate_labels(labels, extractors)
    assert len(issues) == 2
    by_fact = {i.fact: i for i in issues}
    assert by_fact["winner_side"].expected == "attack"
    assert by_fact["winner_side"].actual == "defense"
    assert by_fact["unknown_fact"].actual == "<no extractor>"


def test_validate_clean_labels_produce_no_issues() -> None:
    labels = [Label("R01", "winner_side", "defense")]
    extractors = {"winner_side": lambda rf: "defense"}
    assert validate_labels(labels, extractors) == []
