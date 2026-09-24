"""End-to-end tests over a real match folder (skipped without the corpus).

The central assertions are NEGATIVE ones, in line with the project rules:

* UNIMPLEMENTED metrics must exist and must carry NO value;
* UNIMPLEMENTED event kinds must be ABSENT from the event stream;
* role assignments must be marked provisional while no behaviour confirms them;
* the published document must not contain player ids unless explicitly requested.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from r6analytics.analysis import analyze_match
from r6analytics.io.json_out import to_document
from r6analytics.model.events import UNIMPLEMENTED_EVENT_KINDS


@pytest.fixture(scope="module")
def match_folder(corpus_root: Path) -> Path:
    if not corpus_root.is_dir():
        pytest.skip(f"replay corpus not available at {corpus_root}")
    folders = [
        p
        for p in sorted(corpus_root.iterdir())
        if p.is_dir() and list(p.glob("*.rec"))
    ]
    if not folders:
        pytest.skip("no match folders in corpus")
    return folders[0]


@pytest.fixture(scope="module")
def analysis(match_folder: Path):
    return analyze_match(match_folder)


def test_every_round_produces_events_and_metrics(analysis) -> None:
    assert len(analysis.rounds) >= 1
    for round_analysis in analysis.rounds:
        assert round_analysis.events, f"{round_analysis.round_info.round_id} has no events"
        assert round_analysis.metrics, f"{round_analysis.round_info.round_id} has no metrics"


def test_unimplemented_metrics_have_no_value(analysis) -> None:
    unimplemented = [
        m for r in analysis.rounds for m in r.metrics if not m.implemented
    ]
    assert unimplemented, "the capability gate must block something on this build"
    for metric in unimplemented:
        assert metric.value is None, f"{metric.name} is UNIMPLEMENTED but has a value"
        assert metric.reason
        assert metric.requires
    names = {m.name for m in unimplemented}
    assert "breach_success_rate" in names
    assert "effective_breach_rate" in names


def test_implemented_metrics_carry_confidence(analysis) -> None:
    implemented = [m for r in analysis.rounds for m in r.metrics if m.implemented]
    assert implemented
    for metric in implemented:
        assert metric.definition, f"{metric.name} lacks a definition"
        assert metric.confidence is not None or metric.value is None


def test_unimplemented_event_kinds_are_absent(analysis) -> None:
    """No event stream may contain a kind declared UNIMPLEMENTED."""
    emitted = {str(e.kind) for r in analysis.rounds for e in r.events}
    overlap = emitted & set(UNIMPLEMENTED_EVENT_KINDS)
    assert not overlap, f"UNIMPLEMENTED event kinds were emitted: {overlap}"


def test_role_assignments_are_provisional_until_observed(analysis) -> None:
    assignments = [a for r in analysis.rounds for a in r.assignments]
    assert assignments, "hard breacher candidates should exist in the corpus"
    for assignment in assignments:
        assert assignment.provisional, (
            "an assignment without behavioural evidence must stay provisional"
        )
        assert assignment.evidence
        assert assignment.confidence in ("low", "medium")


def test_registry_declares_all_ten_roles(analysis) -> None:
    described = analysis.roles.describe()
    assert len(described) == 10
    implemented = [r for r in described if r["status"] == "implemented"]
    assert [r["role"] for r in implemented] == ["hard_breacher"]
    for declaration in described:
        if declaration["status"] == "declared_only":
            assert declaration["reason"], "declared-only roles must explain why"


def test_document_hides_player_ids_by_default(analysis) -> None:
    import re

    document = to_document(analysis)
    text = json.dumps(document)
    assert "ubisoft:" not in text, "player ids must not appear in publishable output"
    # usernames are identifiers too and must be pseudonymized
    real_usernames = {
        p.username
        for r in analysis.rounds
        for p in r.round_info.players
        if p.username
    }
    quoted = set(re.findall(r'"([^"]+)"', text))
    leaked = real_usernames & quoted
    assert not leaked, f"usernames leaked into publishable output: {sorted(leaked)[:5]}"
    assert "players" not in document
    with_ids = to_document(analysis, include_player_ids=True)
    assert with_ids.get("players")


def test_document_embeds_provenance(analysis) -> None:
    document = to_document(analysis)
    prov = document["provenance"]
    assert prov["parser"]["name"] == "r6-dissect"
    assert prov["config_hash"] == analysis.config_hash
    assert prov["thresholds_used"]
    assert prov["capabilities"]["capabilities"]["positions"]["status"] == "unavailable"
    assert document["metric_summary"]["unimplemented"] > 0


def test_outcomes_never_come_from_the_won_flag(analysis) -> None:
    for round_analysis in analysis.rounds:
        outcome = round_analysis.round_info.outcome
        assert outcome.source in ("score_delta", "win_condition"), (
            f"outcome source {outcome.source!r} must not be an unverified flag"
        )
