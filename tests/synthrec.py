"""Builder for SYNTHETIC `.rec` containers used by unit tests.

Provenance is explicit and enforced by naming: everything produced here is
**SYNTHETIC** test data, never real replay data. It exists to exercise container
error paths and framing rules without shipping (or needing) any `.rec` file.

Layout produced::

    [43-byte preamble: "dissect" + zero padding]
    [framed props string  : u8 len][7 x 0x00][payload]
    [zstd frames          : one per payload chunk]

The 43-byte preamble length mirrors the measured real value so that the
"locate the props stream, never assume its offset" logic is genuinely exercised
(offsets 7/15/23/31/39 contain a zero stream that could be mistaken for framing).
"""

from __future__ import annotations

import tomllib
from pathlib import Path

from compression import zstd

PREAMPLE_SIZE = 43

DEFAULT_PROPS: tuple[tuple[str, str], ...] = (
    ("version", "Y10S1_Alpha02"),
    ("code", "9000883"),
    ("datetime", "2025-06-04-00-05-09"),
    ("matchtype", "2"),
    ("worldid", "276279025182"),
    ("recordingplayerid", "10884303691444609197"),
    ("recordingprofileid", "00000000-0000-4000-8000-000000000000"),
    ("additionaltags", "423855620"),
    ("gamemodeid", "327933806"),
    ("roundspermatch", "6"),
    ("roundspermatchovertime", "3"),
    ("roundnumber", "0"),
    ("overtimeroundnumber", "0"),
    ("teamname0", "OPPONENTS"),
    ("teamname1", "YOUR TEAM"),
    ("teamscore0", "0"),
    ("teamscore1", "1"),
)


def framed(text: str) -> bytes:
    """Encode one framed string: u8 length, 7 x 0x00, UTF-8 payload."""
    raw = text.encode("utf-8")
    if len(raw) > 255:
        raise ValueError("framed strings are length-prefixed by a single byte")
    return bytes([len(raw)]) + b"\x00" * 7 + raw


def props_blob(props: tuple[tuple[str, str], ...] = DEFAULT_PROPS) -> bytes:
    return b"".join(framed(k) + framed(v) for k, v in props)


def zstd_frames(chunks: list[bytes]) -> bytes:
    return b"".join(zstd.compress(chunk) for chunk in chunks)


def synthetic_rec(
    payload_chunks: list[bytes] | None = None,
    props: tuple[tuple[str, str], ...] = DEFAULT_PROPS,
    preamble_size: int = PREAMPLE_SIZE,
) -> bytes:
    """Build a SYNTHETIC .rec byte string."""
    preamble = b"dissect" + b"\x00" * (preamble_size - len(b"dissect"))
    return preamble + props_blob(props) + zstd_frames(payload_chunks or [b"payload-bytes"])


def write_synthetic_rec(path: Path, **kwargs) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(synthetic_rec(**kwargs))
    return path


def pattern_config(repo_root: Path) -> dict:
    with (repo_root / "config" / "patterns.toml").open("rb") as fh:
        return tomllib.load(fh)
