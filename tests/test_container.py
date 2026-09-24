"""S1 container tests: framing, provenance offsets, zstd chunks, error paths.

Synthetic tests always run. Corpus tests are marked `real_replay` and skip when the
local corpus is absent (no replay file is ever committed).
"""

from __future__ import annotations

import random
from pathlib import Path

import pytest
import synthrec
from synthrec import framed, synthetic_rec, write_synthetic_rec

from r6analytics.decoder import RecFormatError
from r6analytics.decoder.container import available_backend, load


def test_stdlib_zstd_backend_available() -> None:
    """Python >= 3.14 ships zstd; this is why the project has zero deps."""
    assert available_backend() is True


def test_synthetic_container_roundtrip(tmp_path: Path) -> None:
    chunks = [b"alpha" * 100, b"beta" * 500, b"gamma" * 20]
    path = write_synthetic_rec(tmp_path / "synth.rec", payload_chunks=chunks)

    container = load(path)

    # props are parsed in order, with repeats preserved
    assert container.props["version"] == "Y10S1_Alpha02"
    assert container.props["worldid"] == "276279025182"
    assert container.props["roundnumber"] == "0"
    assert list(container.props) == [k for k, _ in synthrec.DEFAULT_PROPS]

    # one zstd frame per chunk, payload concatenated in order
    assert len(container.frames) == 3
    assert container.payload == b"".join(chunks)
    assert sum(f.out_size for f in container.frames) == len(container.payload)

    # every frame lies after the header
    assert all(f.offset >= container.header_end for f in container.frames)


def test_provenance_offsets_point_at_real_bytes(tmp_path: Path) -> None:
    """Each StringPair must be resolvable back to its bytes (traceability)."""
    path = write_synthetic_rec(tmp_path / "synth.rec")
    container = load(path)
    raw = path.read_bytes()

    for pair in container.props_pairs:
        key_start = pair.key_offset
        assert raw[key_start + 8 : key_start + 8 + len(pair.key)].decode() == pair.key
        assert raw[pair.key_offset] == len(pair.key.encode())
        assert raw[pair.key_offset + 1 : pair.key_offset + 8] == b"\x00" * 7
        value_start = pair.value_offset
        assert raw[value_start + 8 : value_start + 8 + len(pair.value)].decode() == pair.value


def test_header_end_matches_end_of_last_string(tmp_path: Path) -> None:
    path = write_synthetic_rec(tmp_path / "synth.rec")
    container = load(path)
    last_value = container.props_pairs[-1]
    expected_end = last_value.value_offset + 8 + len(last_value.value)
    assert container.header_end == expected_end


def test_decode_payload_false_stays_cheap(tmp_path: Path) -> None:
    path = write_synthetic_rec(tmp_path / "synth.rec", payload_chunks=[b"x" * 1000])
    container = load(path, decode_payload=False)
    assert container.payload == b""
    assert container.frames == ()
    assert container.props["code"] == "9000883"


def test_missing_file_magic_raises(tmp_path: Path) -> None:
    path = tmp_path / "not-a-rec.rec"
    path.write_bytes(b"NOPE" + b"\x00" * 100)
    with pytest.raises(RecFormatError, match="file magic"):
        load(path)


def test_missing_props_stream_raises(tmp_path: Path) -> None:
    path = tmp_path / "empty.rec"
    path.write_bytes(b"dissect" + b"\x00" * 5000)
    with pytest.raises(RecFormatError, match="no framed props stream"):
        load(path)


def test_truncated_frame_raises(tmp_path: Path) -> None:
    """A half frame must fail loudly instead of silently yielding partial data."""
    # incompressible payload so the frame is far larger than the truncation,
    # otherwise we would delete the whole frame (tested separately below)
    payload = random.Random(1234).randbytes(8192)
    good = synthetic_rec(payload_chunks=[payload])
    path = tmp_path / "truncated.rec"
    path.write_bytes(good[:-32])
    with pytest.raises(RecFormatError, match="did not decode completely"):
        load(path)


def test_missing_frame_raises(tmp_path: Path) -> None:
    """If the payload region holds no frame at all, say so - do not return b''."""
    good = synthetic_rec(payload_chunks=[b"q" * 4096])
    path = tmp_path / "no-frames.rec"
    path.write_bytes(good[:-64])  # tiny compressed frame -> magic itself is gone
    with pytest.raises(RecFormatError, match="no zstd frames found"):
        load(path)


def test_invalid_long_string_raises(tmp_path: Path) -> None:
    """Framed strings are length-prefixed by one byte; >255 must not be encoded."""
    with pytest.raises(ValueError):
        framed("x" * 256)


def test_non_ascii_values_survive(tmp_path: Path) -> None:
    """Usernames may be non-ASCII: structure validation must not require ASCII."""
    props = tuple(synthrec.DEFAULT_PROPS) + (("playername", "Tëst_玩家"),)
    path = write_synthetic_rec(tmp_path / "unicode.rec", props=props)
    container = load(path, decode_payload=False)
    assert container.props["playername"] == "Tëst_玩家"


@pytest.mark.real_replay
def test_corpus_headers_all_parse(corpus_files: list[Path]) -> None:
    """Header-only load must succeed for the whole corpus and stay consistent."""
    versions = set()
    worlds = set()
    for file in corpus_files:
        container = load(file, decode_payload=False)
        props = container.props
        versions.add(props["version"])
        worlds.add(props["worldid"])
        assert props["version"].startswith("Y")
        assert props["worldid"].isdigit()
        assert props["gamemodeid"] == "327933806"  # Bomb
        assert int(props["roundspermatch"]) == 6
        # 5 v 5 roster is always present in the header
        assert len(container.props_all("playerid")) == 10
        assert len(container.props_all("rolename")) >= 5
        assert container.header_end > 43
    assert len(versions) == 1, f"mixed game versions in corpus: {versions}"
    assert len(worlds) == 5, f"expected the 5 known maps, got {len(worlds)}"


@pytest.mark.real_replay
def test_corpus_full_payload_one_round(corpus_files: list[Path]) -> None:
    """One full decode, to prove the chunk discovery on real data."""
    container = load(corpus_files[0])
    assert len(container.payload) > 1_000_000
    assert len(container.frames) > 10
    assert container.compressed_size > 1_000_000
    assert all(f.offset >= container.header_end for f in container.frames)
    assert len(container.payload_sha256) == 64
