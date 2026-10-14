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


@pytest.fixture(scope="module")
def legacy_analysis(legacy_corpus_files: list[Path]):
    """A Y10S1 match: the only build whose replays carry room labels."""
    return analyze_match(legacy_corpus_files[0].parent)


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


def _paths_in(obj) -> list:
    found = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key == "path" and isinstance(value, str):
                found.append(value)
            else:
                found += _paths_in(value)
    elif isinstance(obj, list):
        for item in obj:
            found += _paths_in(item)
    return found


def test_document_redacts_local_paths_by_default(analysis) -> None:
    """Publishable output must not leak the local filesystem layout."""
    paths = _paths_in(to_document(analysis))
    assert paths, "events must keep a provenance path"
    for value in paths:
        assert "/" not in value and "\\" not in value, f"directory leaked: {value}"
        assert ":" not in value, f"drive letter leaked: {value}"
        assert value.endswith(".rec"), f"path basename must stay a .rec name: {value}"

    internal = _paths_in(to_document(analysis, include_player_ids=True))
    assert any("/" in v or "\\" in v for v in internal), (
        "internal mode keeps the full path for the local operator"
    )


def test_document_embeds_provenance(analysis) -> None:
    document = to_document(analysis)
    prov = document["provenance"]
    # production path: our own decoder, no third-party parser involved
    assert prov["parser"]["kind"] == "own"
    assert prov["parser"]["name"] == "r6analytics-decoder"
    assert prov["config_hash"] == analysis.config_hash
    assert prov["thresholds_used"]
    assert prov["capabilities"]["capabilities"]["positions"]["status"] == "partial"  # estimated clock, docs 14
    assert prov["capabilities"]["capabilities"]["aim_direction"]["status"] == "unavailable"
    assert document["metric_summary"]["unimplemented"] > 0



def test_room_paths_reach_the_document(legacy_analysis) -> None:
    document = to_document(legacy_analysis)  # room labels exist on the Y10S1 corpus only
    for entry in document["rounds"]:
        rooms = entry["rooms"]
        assert len(rooms) == 10
        for player in rooms:
            assert player["player_id"].startswith("player_"), "rooms must be pseudonymized"
            assert player["path"]
            # action + post-plant time cannot exceed the action clock plus the defuser clock
            assert sum(player["seconds_in_room"].values()) <= 180 + 45 + 10


def test_outcomes_never_come_from_the_won_flag(analysis) -> None:
    for round_analysis in analysis.rounds:
        outcome = round_analysis.round_info.outcome
        assert outcome.source in ("score_delta", "win_condition"), (
            f"outcome source {outcome.source!r} must not be an unverified flag"
        )


def test_derived_facts_reach_the_document(analysis) -> None:
    """derive/ output is attached per round and serialised as its own array."""
    any_derived = False
    for round_analysis in analysis.rounds:
        if round_analysis.derived_facts:
            any_derived = True
        for fact in round_analysis.derived_facts:
            assert fact.method.rule_id in (
                "clock_phase_classification",
                "kill_trade_window",
                "first_death_on_action_clock",
            ), f"unknown rule {fact.method.rule_id}"
            assert fact.method.thresholds, "derived facts must repeat their thresholds"
            assert fact.inputs, "derived facts must list their input ids"
    assert any_derived, "phase derivation should produce facts for clocked rounds"

    document = to_document(analysis)
    for entry in document["rounds"]:
        assert "derived_facts" in entry
        for fact in entry["derived_facts"]:
            assert fact["method"]["rule_id"]
            assert "confidence" in fact
            assert "capability" in fact
    # separate arrays: derived facts never mixed into events or findings
    assert "derived_facts" not in document
    assert all("derived_id" not in e for r in document["rounds"] for e in r["events"])
