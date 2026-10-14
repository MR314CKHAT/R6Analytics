"""S2 structural kill-decoder tests and the real-replay oracle gate."""

from __future__ import annotations

from pathlib import Path
from struct import pack

import pytest

from r6analytics.config.loader import load_config
from r6analytics.decoder.container import load
from r6analytics.decoder.match_feedback import decode_kill_records, kill_records_as_payload
from r6analytics.ingest.reference_adapter import ReferenceParserAdapter

_TIME = bytes.fromhex("1F 07 EF C9")
_FEEDBACK = bytes.fromhex("59 34 E5 8B 04")
_KILLER = bytes.fromhex("22 D9 13 3C BA")
_TARGET = bytes.fromhex("22 AC 19 0F 70")
_STATUS = b"".join(
    bytes.fromhex(value) + bytes(4)
    for value in (
        "22 78 2E 7B 50 04",
        "22 8D A8 3D D1 04",
        "22 53 B8 87 31 04",
        "22 A5 AD 64 0B 04",
        "22 90 3E BF 37 04",
    )
)
_HEADSHOT = bytes.fromhex("22 C3 5B A4 4E 01")


def _tick(seconds: int) -> bytes:
    return _TIME + b"\x04" + pack("<I", seconds)


def _kill(
    killer: str,
    target: str,
    *,
    headshot: bool,
    feedback_type: int = 0,
) -> bytes:
    killer_raw = killer.encode()
    target_raw = target.encode()
    record = (
        _FEEDBACK
        + pack("<I", feedback_type)
        + _KILLER
        + bytes((len(killer_raw),))
        + killer_raw
        + _TARGET
        + bytes((len(target_raw),))
        + target_raw
        + _STATUS
        + _HEADSHOT
        + bytes((int(headshot),))
    )
    return record


def test_decoder_reads_kill_fields_and_preceding_clock() -> None:
    records = decode_kill_records(
        _tick(144) + _kill("ive.l", "Mr.GucciCoochie", headshot=True)
        + _tick(84) + _kill("Theo_ml02", "Sierra117xx", headshot=False)
    )

    assert kill_records_as_payload(records) == [
        {
            "type": {"id": 0, "name": "Kill"},
            "username": "ive.l",
            "target": "Mr.GucciCoochie",
            "headshot": True,
            "time": "2:24",
            "timeInSeconds": 144,
        },
        {
            "type": {"id": 0, "name": "Kill"},
            "username": "Theo_ml02",
            "target": "Sierra117xx",
            "headshot": False,
            "time": "1:24",
            "timeInSeconds": 84,
        },
    ]


def test_repeated_pair_is_not_globally_deduplicated() -> None:
    records = decode_kill_records(
        _tick(100)
        + _kill("A", "B", headshot=True)
        + _tick(50)
        + _kill("A", "B", headshot=False)
    )
    assert [(r.killer_username, r.target_username, r.time_seconds) for r in records] == [
        ("A", "B", 100),
        ("A", "B", 50),
    ]


@pytest.mark.parametrize(
    "record",
    [
        _kill("A", "B", headshot=True, feedback_type=1),
        _kill("A", "B", headshot=True)[:-1] + b"\x02",
    ],
)
def test_non_kill_variants_are_rejected(record: bytes) -> None:
    assert decode_kill_records(_tick(90) + record) == ()


def test_kill_without_preceding_tick_is_rejected() -> None:
    assert decode_kill_records(_kill("A", "B", headshot=False)) == ()


def test_death_variant_is_rejected_without_losing_repeated_real_kills() -> None:
    death_marker = bytes.fromhex("22 10 EC 19 22")
    assert decode_kill_records(
        _tick(90) + _kill("A", "B", headshot=True) + death_marker
    ) == ()


def test_truncated_or_invalid_headshot_is_rejected() -> None:
    valid = _kill("A", "B", headshot=True)
    assert decode_kill_records(_tick(90) + valid[:-2]) == ()
    invalid = bytearray(_kill("A", "B", headshot=True))
    invalid[invalid.index(_HEADSHOT) + len(_HEADSHOT)] = 2
    assert decode_kill_records(_tick(90) + bytes(invalid)) == ()


@pytest.mark.oracle
@pytest.mark.real_replay
def test_all_corpus_kills_match_reference_exactly(
    legacy_corpus_files: list[Path],
) -> None:
    corpus_files = legacy_corpus_files  # the oracle reads the Y10S1 corpus only
    adapter = ReferenceParserAdapter(load_config())
    mismatches: list[str] = []
    total = 0

    for rec in corpus_files:
        oracle = adapter.parse_round(rec).payload
        expected = [
            item
            for item in oracle.get("matchFeedback", [])
            if item.get("type", {}).get("name") == "Kill"
        ]
        actual = kill_records_as_payload(decode_kill_records(load(rec).payload))
        total += len(expected)
        if actual != expected:
            mismatches.append(rec.name)

    assert not mismatches, "kill decoder mismatch: " + ", ".join(mismatches)
    assert total == 199
