"""S1 scanner tests.

The most important assertion here is a *negative* one, straight from the evidence
log: a pattern hit is not an event. `atk_op_swap` occurs 10 times in sky R01 while
the round contains 0 operator swaps.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from r6analytics.decoder.container import load
from r6analytics.decoder.scanner import Hit, load_patterns, scan, scan_pattern

EXPECTED_R01_HITS = {
    "player_record": 10,
    "atk_op_swap": 10,
    "spawn": 946,
    "time": 209,
    "match_feedback": 12,
    "defuser_timer": 20,
    "fc_update": 119886,
    "spawn_record": 367,
    "scoreboard_score": 79,
    "scoreboard_assists": 14,
    "scoreboard_kills": 16,
}


def test_registry_loads_and_verifies_patterns(repo_root: Path) -> None:
    pattern_set = load_patterns(repo_root / "config" / "patterns.toml")
    assert pattern_set.overlapping is True
    assert pattern_set.source_doc == "docs/REPLAY_FORMAT.md"
    ids = [p.id for p in pattern_set.patterns]
    assert len(ids) == len(set(ids)), "pattern ids must be unique"
    verified = [p for p in pattern_set.patterns if p.verified]
    assert len(verified) == 11, "every registered pattern is measured and marked verified"
    for pattern in verified:
        assert pattern.observed_hits_per_round is not None
        assert len(pattern.bytes) >= 4
    assert pattern_set.by_id("match_feedback").hex == "59 34 E5 8B 04"


def test_scan_finds_planted_patterns_in_order() -> None:
    pattern_set = load_patterns()
    needle = pattern_set.by_id("player_record").bytes
    payload = b"\x00" * 5 + needle + b"\x01" * 3 + needle + b"\x02" * 2
    hits = scan(payload, pattern_set, patterns=("player_record",))
    assert [h.offset for h in hits] == [5, 13]
    assert all(isinstance(h, Hit) for h in hits)


def test_scan_handles_overlapping_occurrences() -> None:
    pattern_set = load_patterns()
    pattern = pattern_set.by_id("player_record")
    payload = pattern.bytes + pattern.bytes[1:] + pattern.bytes
    hits = scan_pattern(payload, pattern, overlapping=True)
    assert len(hits) == 2
    hits_non_overlapping = scan_pattern(payload, pattern, overlapping=False)
    assert len(hits_non_overlapping) == 2


def test_hit_window_is_clamped() -> None:
    pattern_set = load_patterns()
    pattern = pattern_set.by_id("time")
    payload = pattern.bytes + b"tail"
    hit = scan_pattern(payload, pattern)[0]
    assert hit.window(payload, before=64, after=64) == payload
    assert hit.window(payload, before=0, after=0) == b""


def test_empty_payload_yields_no_hits() -> None:
    pattern_set = load_patterns()
    assert scan(b"", pattern_set) == []


@pytest.mark.real_replay
def test_corpus_hit_counts_match_evidence_log(legacy_corpus_files: list[Path]) -> None:
    corpus_files = legacy_corpus_files  # the evidence log was measured on the Y10S1 corpus
    """Counts recorded in docs/REPLAY_FORMAT.md must be reproducible."""
    target = next(f for f in corpus_files if f.name.endswith("-R01.rec") and "06-04" in f.name)
    container = load(target)
    pattern_set = load_patterns()
    counts = {pid: len(scan_pattern(container.payload, pattern_set.by_id(pid)))
              for pid in EXPECTED_R01_HITS}
    assert counts == EXPECTED_R01_HITS


@pytest.mark.real_replay
def test_swap_hits_are_not_events(legacy_corpus_files: list[Path]) -> None:
    corpus_files = legacy_corpus_files  # measured on the Y10S1 corpus
    """Guard the 'pattern != event' rule so no decoder can forget it."""
    pattern_set = load_patterns()
    target = next(f for f in corpus_files if f.name.endswith("-R01.rec") and "06-04" in f.name)
    container = load(target)
    swap_hits = scan_pattern(container.payload, pattern_set.by_id("atk_op_swap"))
    assert len(swap_hits) == 10  # one block per player, NOT 10 swaps
