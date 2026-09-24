"""Byte-pattern scan engine for the decompressed replay payload.

Stage S1/S2. The engine is deliberately dumb and deterministic: it finds byte
patterns and reports offsets. All interpretation lives in dedicated decoders that
must validate their own payload structure before emitting a fact - a pattern hit
is *not* an event (measured: `atk_op_swap` hits 10 times per round while the round
contains 0 swaps).

Patterns are data, not code: see `config/patterns.toml`.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_PATTERNS_FILE = REPO_ROOT / "config" / "patterns.toml"


@dataclass(frozen=True)
class Pattern:
    """A registered byte pattern."""

    id: str
    label: str
    bytes: bytes
    emits_event: bool
    note: str
    verified: bool
    observed_hits_per_round: int | None = None

    @property
    def hex(self) -> str:
        return " ".join(f"{b:02X}" for b in self.bytes)


@dataclass(frozen=True)
class Hit:
    """One pattern occurrence inside the payload."""

    pattern_id: str
    offset: int

    def window(self, payload: bytes, before: int = 0, after: int = 0) -> bytes:
        """Return the bytes around the hit, clamped to the payload bounds."""
        start = max(0, self.offset - before)
        end = min(len(payload), self.offset + after)
        return payload[start:end]


@dataclass(frozen=True)
class PatternSet:
    """Loaded pattern set plus the scan options that influence comparability."""

    patterns: tuple[Pattern, ...]
    overlapping: bool
    source_doc: str

    def by_id(self, pattern_id: str) -> Pattern:
        for pattern in self.patterns:
            if pattern.id == pattern_id:
                return pattern
        raise KeyError(pattern_id)


def _parse_hex(raw: str) -> bytes:
    cleaned = raw.replace(" ", "").replace("\n", "")
    if len(cleaned) % 2 or not cleaned:
        raise ValueError(f"invalid hex pattern: {raw!r}")
    return bytes.fromhex(cleaned)


def load_patterns(path: str | Path | None = None) -> PatternSet:
    """Load the pattern registry from TOML."""
    file = Path(path) if path is not None else DEFAULT_PATTERNS_FILE
    with file.open("rb") as fh:
        data = tomllib.load(fh)
    scan = data.get("scan", {})
    patterns = tuple(
        Pattern(
            id=entry["id"],
            label=entry.get("label", entry["id"]),
            bytes=_parse_hex(entry["hex"]),
            emits_event=bool(entry.get("emits_event", False)),
            note=entry.get("note", ""),
            verified=bool(entry.get("verified", False)),
            observed_hits_per_round=entry.get("observed_hits_per_round"),
        )
        for entry in data.get("pattern", [])
    )
    if not patterns:
        raise ValueError(f"{file}: no [[pattern]] entries")
    return PatternSet(
        patterns=patterns,
        overlapping=bool(scan.get("overlapping", True)),
        source_doc=str(data.get("schema", {}).get("source_doc", "")),
    )


def scan_pattern(payload: bytes, pattern: Pattern, *, overlapping: bool = True) -> list[Hit]:
    """Find every occurrence of one pattern."""
    hits: list[Hit] = []
    step = 1 if overlapping else len(pattern.bytes)
    pos = 0
    needle = pattern.bytes
    while True:
        idx = payload.find(needle, pos)
        if idx < 0:
            break
        hits.append(Hit(pattern_id=pattern.id, offset=idx))
        pos = idx + step
    return hits


def scan(payload: bytes, pattern_set: PatternSet, *, patterns: tuple[str, ...] | None = None) -> list[Hit]:
    """Scan for all requested patterns, sorted by offset then pattern id."""
    wanted = pattern_set.patterns
    if patterns is not None:
        wanted = tuple(pattern_set.by_id(pid) for pid in patterns)
    hits: list[Hit] = []
    for pattern in wanted:
        hits.extend(scan_pattern(payload, pattern, overlapping=pattern_set.overlapping))
    hits.sort(key=lambda h: (h.offset, h.pattern_id))
    return hits


def count_hits(payload: bytes, pattern_set: PatternSet) -> dict[str, int]:
    """Hit count per pattern id (used by tests and the oracle diff)."""
    return {
        pattern.id: len(scan_pattern(payload, pattern, overlapping=pattern_set.overlapping))
        for pattern in pattern_set.patterns
    }
