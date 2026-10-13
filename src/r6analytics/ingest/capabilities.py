"""Capability resolution: what may be measured on which build.

This module is the enforcement point for the project's core rule:

    a metric whose underlying observable is not `verified`/`derived`
    must return UNIMPLEMENTED, never a number.

Capabilities come from `config/parser_capabilities.toml`: the base matrix (what the
format allows with our own decoder), version rules (game build ranges) and parser
rules (measured weaknesses of a parser kind, e.g. the dev-time oracle). A parser
that cannot read the build at all downgrades everything it provides.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from ..model.facts import CapabilityStatus
from .base import Capability, CapabilitySet

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_FILE = REPO_ROOT / "config" / "parser_capabilities.toml"


@dataclass(frozen=True)
class VersionRule:
    """A build-range override with a written reason."""

    min_code: int
    max_code: int | None
    reason: str
    overrides: dict[str, CapabilityStatus] = field(default_factory=dict)

    def applies(self, code_version: int) -> bool:
        if code_version < self.min_code:
            return False
        return self.max_code is None or code_version <= self.max_code


def _status(value: str) -> CapabilityStatus:
    try:
        return CapabilityStatus(value)
    except ValueError as exc:  # pragma: no cover - config typo guard
        raise ValueError(f"unknown capability status {value!r}") from exc


@dataclass(frozen=True)
class ParserRule:
    """A downgrade that applies to one parser kind (``own`` | ``oracle``)."""

    kind: str
    reason: str
    overrides: dict[str, CapabilityStatus] = field(default_factory=dict)


def load_parser_rules(path: str | Path | None = None) -> list[ParserRule]:
    file = Path(path) if path is not None else DEFAULT_FILE
    with file.open("rb") as fh:
        data = tomllib.load(fh)
    return [
        ParserRule(
            kind=str(rule["kind"]),
            reason=str(rule.get("reason", "")),
            overrides={k: _status(v) for k, v in rule.get("set", {}).items()},
        )
        for rule in data.get("parser_rule", [])
    ]


def load_capability_config(
    path: str | Path | None = None,
) -> tuple[dict[str, Capability], list[VersionRule], dict[str, object]]:
    file = Path(path) if path is not None else DEFAULT_FILE
    with file.open("rb") as fh:
        data = tomllib.load(fh)
    if int(data.get("schema", {}).get("version", 0)) != 1:
        raise ValueError(f"{file}: unsupported schema version")
    base = {
        name: Capability(name=name, status=_status(entry["status"]), note=entry.get("note", ""))
        for name, entry in data.get("capability", {}).items()
    }
    rules = [
        VersionRule(
            min_code=int(rule["min_code"]),
            max_code=int(rule["max_code"]) if rule.get("max_code") is not None else None,
            reason=str(rule.get("reason", "")),
            overrides={k: _status(v) for k, v in rule.get("set", {}).items()},
        )
        for rule in data.get("version_rule", [])
    ]
    return base, rules, dict(data.get("build", {}))


def resolve_capabilities(
    code_version: int,
    *,
    parser_supported: bool = True,
    parser_kind: str = "own",
    path: str | Path | None = None,
) -> CapabilitySet:
    """Resolve the capability matrix for one game build.

    When `parser_supported` is False (build outside the adapter's known range), every
    capability that depends on payload decoding is downgraded to `unavailable`; the
    header-derived ones stay, because our own container layer is build-agnostic.

    `parser_kind` selects the parser rules (measured weaknesses of that parser);
    the default ``own`` is the production decoder.
    """
    base, rules, build = load_capability_config(path)
    resolved: dict[str, Capability] = {name: cap for name, cap in base.items()}

    header_only_survivors = {
        "match_metadata",
        "roster_and_operators",
        "spawn_points",
        "team_sides",
    }
    if not parser_supported:
        for name, cap in base.items():
            if name in header_only_survivors:
                continue
            resolved[name] = Capability(
                name=name,
                status=CapabilityStatus.UNAVAILABLE,
                note=f"build {code_version} is outside the adapter's verified range",
            )

    applied: list[str] = []
    for rule in rules:
        if rule.applies(code_version):
            applied.append(rule.reason)
            for name, status in rule.overrides.items():
                previous = resolved.get(name, Capability(name, CapabilityStatus.UNAVAILABLE))
                resolved[name] = Capability(name=name, status=status, note=rule.reason or previous.note)

    parser_applied: list[str] = []
    for prule in load_parser_rules(path):
        if prule.kind != parser_kind:
            continue
        parser_applied.append(prule.reason)
        for name, status in prule.overrides.items():
            resolved[name] = Capability(name=name, status=status, note=prule.reason)

    note = build.get("measured_on_version", "")
    if applied:
        note = f"{note} | version rules: {'; '.join(applied)}"
    if parser_applied:
        note = f"{note} | parser rules ({parser_kind}): {'; '.join(parser_applied)}"
    return CapabilitySet(code_version=code_version, capabilities=resolved, build_note=str(note))


def capability_statuses() -> dict[str, str]:
    """The base matrix without version/parser rules (used by `r6a capabilities`)."""
    base, _, _ = load_capability_config()
    return {name: str(cap.status) for name, cap in sorted(base.items())}
