"""S3 player-record decoder tests and the real-corpus oracle parity gate."""

from __future__ import annotations

import struct
from pathlib import Path

import pytest

from r6analytics.config.loader import load_config
from r6analytics.decoder.container import load
from r6analytics.decoder.players import decode_player_records
from r6analytics.ingest.reference_adapter import ReferenceParserAdapter

_REC = bytes.fromhex("22 07 94 9B DC")
_OP = bytes.fromhex("22 A9 26 0B E4")


def _record(username: str, operator_id: int) -> bytes:
    u = username.encode()
    return (
        _REC + bytes((len(u),)) + u
        + bytes.fromhex("22 A2 BD F5 7A") + b"\x08" + struct.pack("<Q", operator_id - 65)
        + _OP + b"\x08" + struct.pack("<Q", operator_id)
        + bytes.fromhex("22 B6 B7 1D D2") + b"\x04" + struct.pack("<I", 1)
        + b"\x1a"
    )


def test_decodes_username_and_initial_operator() -> None:
    payload = _record("Sixight", 104189664038) + _record("spoitnofake", 288200867444)
    records = decode_player_records(payload)
    assert [(r.username, r.initial_operator_id) for r in records] == [
        ("Sixight", 104189664038),
        ("spoitnofake", 288200867444),
    ]


def test_truncated_username_is_skipped() -> None:
    assert decode_player_records(_REC + b"\x05ab") == ()


def test_missing_operator_field_yields_none_not_a_guess() -> None:
    u = "NoOp".encode()
    records = decode_player_records(_REC + bytes((len(u),)) + u + b"\x1a")
    assert len(records) == 1
    assert records[0].initial_operator_id is None


@pytest.mark.oracle
@pytest.mark.real_replay
def test_player_records_match_oracle(legacy_corpus_files: list[Path]) -> None:
    corpus_files = legacy_corpus_files  # the oracle reads the Y10S1 corpus only
    adapter = ReferenceParserAdapter(load_config())
    total = operator_checked = swap_cases = 0
    for rec in corpus_files:
        oracle = adapter.parse_round(rec).payload
        ours = {r.username: r for r in decode_player_records(load(rec).payload)}
        swaps = {
            f["username"]
            for f in oracle.get("matchFeedback", [])
            if f.get("type", {}).get("name") == "OperatorSwap"
        }
        for p in oracle.get("players", []):
            total += 1
            assert p["username"] in ours, f"{rec.name}: {p['username']} not decoded"
            ours_rec = ours[p["username"]]
            final_id = p["operator"]["id"]
            if p["username"] in swaps:
                swap_cases += 1
                # a9260be4 is the operator at record time; for swappers it is
                # usually the pre-swap pick, but a same-operator swap can leave
                # it equal to the final operator, so we only require a value.
                assert ours_rec.initial_operator_id is not None, (
                    f"{rec.name}: {p['username']} has no operator field"
                )
            else:
                operator_checked += 1
                assert ours_rec.initial_operator_id == final_id, (
                    f"{rec.name}: {p['username']} "
                    f"{ours_rec.initial_operator_id} != oracle {final_id}"
                )
    assert total == 270
    assert swap_cases > 0, "corpus must contain operator-swap rounds"
    assert operator_checked == total - swap_cases