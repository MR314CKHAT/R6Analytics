"""Parser-facing ingest boundary.

The engine never talks to a specific parser. It consumes `RawRound` values, whose
only contract is "here is a payload dict from *some* parser, plus what that parser
can and cannot do".

Production payloads come from our own decoders (`own_adapter.py`, kind ``own``).
The pinned third-party parser (`reference_adapter.py`, kind ``oracle``) produces
the same shape and remains a dev-time comparison tool; nothing above this boundary
knows which one ran, except through `ParserIdentity` and the capability set.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from ..model.facts import CapabilityStatus, Provenance


@dataclass(frozen=True)
class ParserIdentity:
    """Who produced the payload, and can it be trusted for what."""

    name: str
    version: str
    sha256: str | None = None
    kind: str = "oracle"  # oracle | own
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        out = {"name": self.name, "version": self.version, "kind": self.kind}
        if self.sha256:
            out["sha256"] = self.sha256
        if self.note:
            out["note"] = self.note
        return out


@dataclass(frozen=True)
class RawRound:
    """One parsed replay file, still in the producing parser's own schema."""

    source_path: Path
    payload: dict[str, Any]
    parser: ParserIdentity
    provenance: Provenance = Provenance.REAL_REPLAY
    quality: tuple[str, ...] = field(default_factory=tuple)

    @property
    def filename(self) -> str:
        return self.source_path.name


@dataclass(frozen=True)
class Capability:
    """Status of one instrument, with the evidence note from the config."""

    name: str
    status: CapabilityStatus
    note: str = ""

    @property
    def allows_values(self) -> bool:
        return self.status.allows_values


class CapabilitySet:
    """Resolved capabilities for a specific game build."""

    def __init__(self, code_version: int, capabilities: dict[str, Capability], build_note: str = "") -> None:
        self.code_version = code_version
        self._capabilities = capabilities
        self.build_note = build_note

    def __contains__(self, name: str) -> bool:
        return name in self._capabilities

    def status(self, name: str) -> CapabilityStatus:
        cap = self._capabilities.get(name)
        if cap is None:
            return CapabilityStatus.UNAVAILABLE
        return cap.status

    def get(self, name: str) -> Capability:
        return self._capabilities.get(name, Capability(name, CapabilityStatus.UNAVAILABLE, "not described"))

    @property
    def names(self) -> list[str]:
        return sorted(self._capabilities)

    def to_dict(self) -> dict[str, Any]:
        return {
            "code_version": self.code_version,
            "build_note": self.build_note,
            "capabilities": {
                name: {"status": str(cap.status), "note": cap.note}
                for name, cap in sorted(self._capabilities.items())
            },
        }


class ReplayParser(Protocol):
    """Anything that can turn replay files into `RawRound` values."""

    @property
    def identity(self) -> ParserIdentity: ...

    def available(self) -> bool: ...

    def parse_round(self, path: Path) -> RawRound: ...

    def parse_match(self, root: Path) -> list[RawRound]: ...
