"""Own `.rec` container decoder.

Stage S1 of the roadmap in `docs/ARCHITECTURE.md`. Reader only, standard library
only, no third-party code and no third-party binaries.

Verified facts this module depends on (evidence: `docs/REPLAY_FORMAT.md`):

* The header is stored **uncompressed** at the start of the file and uses a framed
  string encoding: ``[u8 length][7 x 0x00][payload bytes]``, keys and values
  alternating. The props stream does not start at offset 0 (a fixed preamble
  precedes it), therefore the start is *located* by validated framing scan - never
  assumed.
* The payload is zstd. From Y8S4 onwards it is **chunked**: many concatenated zstd
  frames, located by scanning for the zstd magic ``28 B5 2F FD``.

Design rule ("no fake data"): when the framing cannot be located or a frame cannot
be decompressed, we raise `RecFormatError` instead of returning partial data. A
caller that wants a graded degradation must catch it and mark the round
`UNAVAILABLE`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from typing import Protocol

from .errors import RecFormatError

# --- format constants -------------------------------------------------------

ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"
STRING_SEPARATOR = b"\x00" * 7
FILE_MAGIC = b"dissect"

#: How far into the file we are willing to search for the props stream. The
#: verified corpus starts it at offset 43; the margin only guards against future
#: preamble growth.
MAX_PREAMBLE_SEARCH = 4096

#: A real header has hundreds of framed strings; anything smaller is a false hit.
MIN_HEADER_STRINGS = 25

_VERSION_RE = re.compile(rb"^Y\d+S\d+")

#: Known props keys (used only to sanity-check a candidate stream start).
KNOWN_KEYS = frozenset(
    {
        b"version",
        b"code",
        b"datetime",
        b"matchtype",
        b"worldid",
        b"recordingplayerid",
        b"recordingprofileid",
        b"additionaltags",
        b"gamemodeid",
        b"roundspermatch",
        b"roundspermatchovertime",
        b"roundnumber",
        b"overtimeroundnumber",
        b"teamname0",
        b"teamname1",
        b"startingteamscore0",
        b"startingteamscore1",
        b"teamscore0",
        b"teamscore1",
        b"gmsetting",
        b"playerid",
        b"playername",
        b"team",
        b"heroname",
        b"alliance",
        b"roleimage",
        b"rolename",
        b"roleportrait",
        b"playlistcategory",
        b"id",
        b"matchresult",
        # Y11S3 (code 9918362) adds these; the stream then starts with "playerid"
        b"profileid",
        b"maxnbplayersperteam",
        b"starttime",
        b"endtime",
    }
)

#: A candidate stream is accepted when at most this share of its keys is unknown
#: (a future build may add keys; a false hit has almost no known keys).
MAX_UNKNOWN_KEY_SHARE = 0.1


@dataclass(frozen=True)
class Frame:
    """One zstd frame inside the payload region."""

    offset: int  # absolute offset in the file
    size: int  # compressed byte count
    out_size: int  # decompressed byte count


@dataclass(frozen=True)
class StringPair:
    """A decoded key/value pair plus its byte provenance."""

    key: str
    value: str
    key_offset: int
    value_offset: int


class ZstdBackend(Protocol):
    """Decompression backend. Keeps the stdlib choice replaceable."""

    def decompress_frame(self, data: bytes) -> tuple[bytes, int] | None:
        """Decompress a single frame from the start of *data*.

        Returns ``(decompressed, consumed_bytes)`` or ``None`` when *data* does
        not begin with a complete frame.
        """


class StdlibZstdBackend:
    """zstd via the standard library (``compression.zstd``, PEP 784).

    This is why the project has zero runtime dependencies and requires Python 3.14+.
    A future backend (e.g. a `pyzstd` wheel for older interpreters) only has to
    implement `ZstdBackend`; no decoder code changes.
    """

    name = "stdlib-zstd"

    def __init__(self) -> None:
        from compression import zstd as _zstd

        self._zstd = _zstd

    def decompress_frame(self, data: bytes) -> tuple[bytes, int] | None:
        dec = self._zstd.ZstdDecompressor()
        try:
            chunk = dec.decompress(data)
        except self._zstd.ZstdError:
            return None
        while not dec.eof:
            try:
                more = dec.decompress(b"")
            except self._zstd.ZstdError:
                return None
            if not more:
                break
            chunk += more
        if not dec.eof:
            return None
        return chunk, len(data) - len(dec.unused_data)


# --- header (props stream) --------------------------------------------------


def _read_framed(data: bytes, pos: int) -> tuple[bytes, int] | None:
    """Read one ``[u8 len][7 x 0x00][len bytes]`` string, or None if malformed.

    Deliberately ASCII-agnostic: usernames may be non-ASCII, so only the structure
    is validated here; decoding happens later with a UTF-8 fallback.
    """
    if pos + 8 > len(data):
        return None
    length = data[pos]
    if data[pos + 1 : pos + 8] != STRING_SEPARATOR:
        return None
    end = pos + 8 + length
    if end > len(data):
        return None
    return data[pos + 8 : end], end


def _try_parse_props(
    data: bytes, start: int
) -> tuple[list[tuple[bytes, int, bytes, int]], int] | None:
    """Parse a candidate props stream. Returns (pairs, end_offset) or None."""
    pos = start
    strings: list[tuple[bytes, int]] = []
    while True:
        got = _read_framed(data, pos)
        if got is None:
            break
        raw, pos = got
        strings.append((raw, pos))
    if len(strings) < MIN_HEADER_STRINGS:
        return None
    keys = strings[0::2]
    unknown = sum(1 for k, _ in keys if k not in KNOWN_KEYS)
    if unknown > max(2, int(len(keys) * MAX_UNKNOWN_KEY_SHARE)) or keys[0][0] not in KNOWN_KEYS:
        return None
    pairs: list[tuple[bytes, int, bytes, int]] = []
    for i in range(0, len(strings) - 1, 2):
        (k, k_end), (v, v_end) = strings[i], strings[i + 1]
        pairs.append((k, k_end - len(k) - 8, v, v_end - len(v) - 8))
    return pairs, pos


def _locate_and_parse_props(
    data: bytes, search_limit: int = MAX_PREAMBLE_SEARCH
) -> tuple[list[tuple[bytes, int, bytes, int]], int]:
    for start in range(0, min(search_limit, len(data))):
        parsed = _try_parse_props(data, start)
        if parsed is not None:
            return parsed
    raise RecFormatError(
        f"no framed props stream found in the first {search_limit} bytes "
        f"(file magic={data[:8]!r})"
    )


def _decode_text(raw: bytes) -> str:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("utf-8", errors="replace")


# --- payload (chunked zstd) -------------------------------------------------


def _decompress_payload(
    data: bytes, start: int, backend: ZstdBackend
) -> tuple[bytes, list[Frame]]:
    frames: list[Frame] = []
    out = bytearray()
    pos = start
    while True:
        idx = data.find(ZSTD_MAGIC, pos)
        if idx < 0:
            break
        result = backend.decompress_frame(data[idx:])
        if result is None or result[1] <= 0:
            raise RecFormatError(
                f"zstd frame at offset {idx} did not decode completely "
                f"({len(data) - idx} trailing bytes)"
            )
        chunk, consumed = result
        frames.append(Frame(offset=idx, size=consumed, out_size=len(chunk)))
        out += chunk
        pos = idx + consumed
    if not frames:
        raise RecFormatError("no zstd frames found after the header")
    return bytes(out), frames


@dataclass(frozen=True)
class RecContainer:
    """A decoded `.rec` container: header props plus decompressed payload."""

    path: Path
    preamble: bytes
    props_pairs: tuple[StringPair, ...]
    header_end: int
    frames: tuple[Frame, ...]
    payload: bytes
    backend: str = "stdlib-zstd"

    @property
    def props(self) -> dict[str, str]:
        """First occurrence of each key (convenience view)."""
        out: dict[str, str] = {}
        for pair in self.props_pairs:
            out.setdefault(pair.key, pair.value)
        return out

    def props_all(self, key: str) -> list[str]:
        return [p.value for p in self.props_pairs if p.key == key]

    def prop_at(self, key: str) -> StringPair | None:
        for pair in self.props_pairs:
            if pair.key == key:
                return pair
        return None

    @property
    def payload_sha256(self) -> str:
        return sha256(self.payload).hexdigest()

    @property
    def compressed_size(self) -> int:
        return sum(f.size for f in self.frames)


def load(
    path: str | Path,
    *,
    backend: ZstdBackend | None = None,
    decode_payload: bool = True,
) -> RecContainer:
    """Decode a `.rec` file into header props plus the decompressed payload.

    Raises `RecFormatError` when the container cannot be decoded; it never returns
    partial data as if it were complete.
    """
    p = Path(path)
    data = p.read_bytes()
    if not data.startswith(FILE_MAGIC):
        raise RecFormatError(f"{p.name}: missing 'dissect' file magic")
    raw_pairs, header_end = _locate_and_parse_props(data)
    props_start = raw_pairs[0][1] if raw_pairs else 0
    pairs = tuple(
        StringPair(
            key=_decode_text(k),
            value=_decode_text(v),
            key_offset=k_off,
            value_offset=v_off,
        )
        for k, k_off, v, v_off in raw_pairs
    )
    if not decode_payload:
        zbackend = backend or StdlibZstdBackend()
        return RecContainer(p, data[:props_start], pairs, header_end, (), b"", zbackend.name)
    zbackend = backend or StdlibZstdBackend()
    payload, frames = _decompress_payload(data, header_end, zbackend)
    return RecContainer(
        p, data[:props_start], pairs, header_end, tuple(frames), payload, zbackend.name
    )


def available_backend() -> bool:
    """True when a zstd backend can be constructed in this interpreter."""
    try:
        StdlibZstdBackend()
    except Exception:  # noqa: BLE001 - availability probe
        return False
    return True


